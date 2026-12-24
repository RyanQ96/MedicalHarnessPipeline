"""Opt-in batch execution. One resource owner, short-lived question views, no global meter."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from copy import copy, deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import time

from medharness import export, full_writer
from medharness.pipeline import Harness as FastHarness
from .dispatch import (Broker, Fault, GPT, LocalPair, PublicArchive, QWEN, check, encode,
                       fast_mode, public_only, scrub)
from .metrics import digest, replay, seal_public

_DEFAULT = object()


def __getattr__(name):
    # Preserve legacy import identities without loading a second pipeline on Fast.
    if name in ('Harness', 'LLM'):
        from .runtime import pipeline
        return getattr(pipeline, name)
    raise AttributeError(name)


def _resolve_factory(factory, admission):
    if factory is _DEFAULT and admission:
        return FastHarness, True
    if factory is FastHarness:  # Explicit canonical injection was always synthetic.
        return factory, False
    from .runtime import pipeline
    check(Path(pipeline.__file__).resolve() == Path(__file__).resolve().parents[2] / 'medharness/pipeline.py',
          'wrong_checkout')
    if factory is _DEFAULT:
        factory = pipeline.Harness
    return factory, factory is pipeline.Harness


def limits(workers=6, qwen=6, verifier=4, queue=32, wait_s=900, budget=200):
    for value, low, high in [(workers, 1, 64), (qwen, 1, 64), (verifier, 1, 64),
                             (queue, 0, 256), (wait_s, 1, 3600), (budget, 1, 200)]:
        check(type(value) is int and low <= value <= high, 'invalid_limit')
    return dict(workers=workers, queue=queue, wait_s=wait_s, budget=budget,
                **{QWEN: qwen, GPT: verifier})


def validate(cfg, pairs, caps):
    check(caps == limits(caps['workers'], caps[QWEN], caps[GPT], caps['queue'],
                         caps['wait_s'], caps['budget']), 'invalid_limits')
    check(pairs and len(pairs) <= 10000, 'empty_or_oversized_batch')
    ids = set()
    for qid, text in pairs:
        check(isinstance(qid, str) and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,126}', qid)
              and qid not in ids and isinstance(text, str) and text.strip(), 'bad_question')
        ids.add(qid)
    check('team_id' in cfg and 'submission_id' in cfg, 'missing_export_metadata')
    mode = fast_mode(cfg)
    check(cfg['llm']['model'] == QWEN and (mode == 'qwen' or cfg['verifier']['model'] == GPT), 'bad_pair')
    if mode:
        check(not cfg.get('full_writer', {}).get('enabled') and not cfg.get('scope_synthesis')
              and not cfg.get('reconsider') and not cfg.get('policy', {}).get('max_rounds')
              and not cfg['llm'].get('thinking'), 'incompatible_fast_config')
        check(mode == 'qwen' or cfg['verifier'].get('reasoning_effort') == 'low', 'expected_low')
    check(cfg.get('full_writer', {}).get('outcome_map', 'off') == 'off', 'no_shared_tickets')
    for section in cfg.values():
        if isinstance(section, dict) and section is not cfg.get('run'):
            for k in ('workers', 'paper_workers'):
                check(type(section.get(k, 1)) is int and 1 <= section.get(k, 1) <= 16, 'inner_workers')


def fast_one(h, qid, text, dispatch):
    calls = {}

    def backend(stage, raw):
        value, usage = dispatch('fast_' + stage, raw)
        calls[stage] = (sha256(raw).hexdigest(), usage)
        return dict(prompt=usage['prompt'], completion=usage['completion'], finish=usage['finish'], value=value)

    state = h.run(qid, text, fast_backend=backend)
    check((state.qid, state.question) == (qid, text), 'wrong_state')
    summary = state.events[-1]
    check(summary['stage'] == 'fast_summary' and summary['admission'] == fast_mode(h.cfg), 'wrong_fast_summary')
    events = [e for e in state.events if e.get('attempt') and e.get('usage')]
    check(len(events) == len(calls), 'fast_call_count')
    for event in events:
        attempt, usage = event['attempt'], event['usage']
        stage = attempt['stage']
        check(stage in calls and event['stage'] == 'fast_' + stage, 'unknown_fast_attempt')
        request_hash, receipt = calls.pop(stage)
        check(request_hash == attempt['request_sha256'] and all(
            attempt[k] == usage[k] == receipt[k] for k in ('model', 'prompt', 'completion', 'finish')),
            'fast_usage_mismatch')
        usage['ticket'] = receipt['ticket']
    if summary['status'] == 'delivered':
        stages = [e['attempt']['stage'] for e in events]
        check(stages in (['plan', 'screen', 'read', 'write', 'local', 'whole'],
                         ['plan', 'screen', 'read', 'supplement', 'write', 'local', 'whole'])
              and summary['attempts'] == len(events) and not summary['usage_unknown']
              and summary['delivered'] and not summary['empty'], 'incomplete_fast_delivery')
    return state


def run_one(base, qid, text, dispatch):
    h = copy(base)  # share Tantivy, locked DenseIndex and locked CrossEncoder, never the mutable state
    h.cfg = deepcopy(base.cfg)
    if fast_mode(h.cfg):
        return fast_one(h, qid, text, dispatch)
    from .runtime.llm import LLM
    for role in ('llm', 'verifier'):
        h.cfg[role]['dispatch'] = dispatch
    h.llm = LLM(**h.cfg['llm'])
    option = h.cfg.get('full_writer', {})
    enabled = option.get('enabled') is True
    if enabled:
        # Harness.run calls deliver as its final operation, without a backend argument.
        # Defer just that operation so we can use deliver's documented backend seam.
        h.cfg['full_writer'] = dict(option, enabled=False)
    state = h.run(qid, text)
    check((state.qid, state.question) == (qid, text), 'wrong_state')
    if enabled:
        h.cfg['full_writer'] = option

        # deliver logs the Writer request digest but rebuilds usage from scratch.
        # Reattach the exact ticket, without ever matching by token count or finish order.
        writer_calls = []

        def writer(tag, raw):
            value, usage = dispatch(tag, raw)
            writer_calls.append((tag, sha256(raw).hexdigest(), usage))
            return dict(usage, value=value)

        full_writer.deliver(h, state, backend=writer)
        events = [e for e in state.events if e['stage'].startswith('full_writer_') and e.get('usage')]
        check(len(events) == len(writer_calls), 'writer_call_count')
        for event, (tag, request_hash, usage) in zip(events, writer_calls, strict=True):
            check(event['stage'] == 'full_writer_' + tag and event['request_sha256'] == request_hash
                  and all(event['usage'][k] == usage[k] for k in ('model', 'prompt', 'completion')),
                  'writer_receipt_mismatch')
            event['usage']['ticket'] = usage['ticket']
    return state


def render(state, cfg):
    # check_revision.valid=False is a scientific rejection, not a failed transport.
    check(not any(e.get('error') or e.get('verifier_unavailable')
                  or (e['stage'].startswith('full_writer_') and e.get('valid') is False)
                  for e in state.events), 'event_error')
    if cfg.get('full_writer', {}).get('enabled') is True:
        check(state.events and state.events[-1]['stage'] == 'full_writer'
              and state.events[-1]['fallback'] is False, 'writer_fallback')
    row = export.render(state, cfg['team_id'], cfg['submission_id'],
                        cfg.get('export', {}).get('citation_field', 'record_id'))
    check(state.answer and all(a['text'].strip() and a['spans'] for a in state.answer)
          and row['references'] and not export.verbatim_issues(state)
          and not export.audit([row])['warnings'], 'invalid_export')
    return row


def save_lines(path, rows):
    with path.open('x', encoding='utf-8') as f:
        for row in rows:
            f.write(encode(row) + '\n')


def execute(cfg, pairs, out, caps, backend, *, factory=_DEFAULT, origin=None, runner_start=None,
            external_start=False):
    if runner_start is None:
        runner_start = time.monotonic()
    origin = runner_start if origin is None else origin
    check(0 < origin <= runner_start <= time.monotonic() and (not external_start or origin < runner_start),
          'invalid_clock')
    validate(cfg, pairs, caps)
    admission = fast_mode(cfg)
    factory, native = _resolve_factory(factory, admission)
    if admission:
        from inspect import signature
        check('fast_backend' in signature(factory.run).parameters, 'integrate_fast_core_first')
        caps = dict(caps, budget=min(7, caps['budget']))
        if admission == 'qwen':
            caps[GPT] = 0
    out = Path(out)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    (out / 'traces').mkdir()
    mode = 'local_pair' if type(backend) is LocalPair and native else 'synthetic'
    results = [None] * len(pairs)
    with (out / 'requests.jsonl').open('x', encoding='utf-8') as handle:
        broker = Broker(backend, handle, caps, origin, admission, archive=PublicArchive(out))
        submitted = broker.now()  # all input rows are available before the one shared initialization
        try:
            base = factory(cfg)
            if admission and factory is FastHarness:
                base.llm = None  # Fast only uses fast_backend; fail closed on ordinary chat.
        except Exception as exc:
            broker.fatal = 'startup_' + type(exc).__name__
            base = None

        def one(slot):
            qid, text = pairs[slot]
            detail = dict(qid=qid, slot=slot, submitted_s=submitted, start_s=broker.now(), error=None)
            dispatch = broker.bind(qid)
            state = None
            try:
                check(not broker.fatal, 'batch_stopped')
                state = run_one(base, qid, text, dispatch)
                if admission:
                    summary = state.events[-1]
                    detail.update(fast_status=summary['status'], incomplete=summary['incomplete'])
                    check(summary['status'] == 'delivered', 'fast_' + summary['status'])
                broker.verify(qid, state.events)
                row = render(state, cfg)
            except Exception as exc:
                detail['error'] = str(exc) if isinstance(exc, Fault) else type(exc).__name__
            finally:
                detail['error'] = broker.close(qid) or detail['error']
            # A legitimate abstention is still a complete state. Keep the original
            # fast_summary last, never substitute the empty export for this trace.
            trace = dict(qid=qid, events=[], state_known=False)
            if state is not None and (state.qid, state.question) == (qid, text):
                try:
                    trace = dict(state.to_json(), cost=state.cost(),
                                 verbatim_issues=export.verbatim_issues(state) if detail['error'] else [])
                    if not public_only(trace):
                        trace = dict(scrub(trace), state_known=False)
                except (KeyError, TypeError, ValueError, RecursionError):
                    trace = dict(qid=qid, events=[], state_known=False)
            try:
                save_lines(out / 'traces' / f'{qid}.json', [trace])
            except (OSError, ValueError, TypeError, RecursionError) as exc:
                detail['error'] = detail['error'] or type(exc).__name__
            if detail['error']:
                row = export.empty_row(qid, text, cfg['team_id'], cfg['submission_id'])
            detail.update(end_s=broker.now(), attempts=broker.counts[qid])
            return row, detail

        # Only workers live futures; refill on completion, not in input order.
        with ThreadPoolExecutor(max_workers=caps['workers']) as pool:
            pending = {}
            next_slot = 0
            while pending or next_slot < len(pairs):
                while next_slot < len(pairs) and len(pending) < caps['workers']:
                    pending[pool.submit(one, next_slot)] = next_slot
                    next_slot += 1
                for future in wait(pending, return_when=FIRST_COMPLETED).done:
                    results[pending.pop(future)] = future.result()
    rows, questions = zip(*results)
    check([(row['metadata']['info_need_id'], row['metadata']['info_need']) for row in rows]
          == list(pairs), 'export_order')
    check(not export.audit(rows)['warnings'], 'batch_export')
    with (out / 'answers.jsonl').open('x', encoding='utf-8') as answers:
        for row, q in zip(rows, questions, strict=True):
            answers.write(encode(row) + '\n')
            answers.flush()
            q['delivered_s'] = broker.now()
    save_lines(out / 'questions.jsonl', questions)
    save_lines(out / 'errors.jsonl', (q for q in questions if q['error']))
    meta = dict(batch=broker.batch, ids=[q for q, _ in pairs], limits=caps, mode=mode, admission=admission,
                queue_peak=broker.queue_peak, fatal=broker.fatal, external_start=external_start,
                pre_runner_s=runner_start - origin, config_sha256=sha256(encode(cfg).encode()).hexdigest(),
                input_sha256=sha256(encode(pairs).encode()).hexdigest(),
                digests={name: digest(out / name) for name in
                         ('answers.jsonl', 'errors.jsonl', 'questions.jsonl', 'requests.jsonl')})
    meta['public'] = seal_public(out, meta)
    meta['batch_wall_s'] = broker.now()  # through all joins, final ordered exports and checksums
    save_lines(out / 'batch.json', [meta])
    result = replay(out)
    save_lines(out / 'metrics.json', [result])
    return result
