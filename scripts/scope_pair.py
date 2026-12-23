"""Offline Scope Guard fork at the last verified common request (d38f0e9).

The source is a *settled* question, not a model endpoint. No caller-supplied
backend: advance() takes already completed public observations, in order.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator
from medharness import full_writer, reconsider, scope_synthesis as scope
from medharness.pipeline import State
from scripts.full_writer_meter import _PRIVATE

BASE = 'd38f0e981496f1117f718b63b92f56e47e022830'
PICKS = ('scope_pick', 'scope_revision', 'scope_appeal')
PUBLIC = {'index', 'request', 'model', 'prompt', 'completion', 'finish', 'status', 'error', 'content'}


class Invalid(ValueError):
    """Stop rather than skip, synthesize a response or treat damage as a fork."""


def require(ok, reason):
    if not ok:
        raise Invalid(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'duplicate JSON key')
    return obj


def reject_number(_):
    raise Invalid('nonfinite JSON')


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_number)


def read(path, pin=None):
    require(path.is_absolute() and path.resolve() == path and path.is_file(), f'unsafe/missing {path.name}')
    raw = path.read_bytes()
    require(pin is None or digest(raw) == pin, f'digest mismatch: {path.name}')
    return decode(raw)


@dataclass(frozen=True)
class Request:
    stage: str
    raw: bytes = field(repr=False)

    def summary(self):
        body = decode(self.raw)
        return dict(stage=self.stage, sha256=digest(self.raw), model=body['model'], cap=body['max_tokens'])


@dataclass(frozen=True)
class Observation:
    request: Request
    receipt: dict = field(repr=False)

    def check(self, index=None, event=None):
        r = self.receipt
        body = decode(self.request.raw)
        stage = self.request.stage
        require(set(r) == PUBLIC and type(r['index']) is int and r['index'] > 0
                and (index is None or r['index'] == index), f'{stage}: receipt shape/index')
        require(r['request'] == digest(self.request.raw) and r['model'] == body['model']
                and r['error'] is None and r['status'] == 200 and r['finish'] == 'stop'
                and type(r['prompt']) is int and r['prompt'] > 0
                and type(r['completion']) is int and 0 < r['completion'] <= body['max_tokens'],
                f'{stage}: request/receipt mismatch or unfinished')
        text = r['content']
        require(isinstance(text, str) and not _PRIVATE.search(text), f'{stage}: not public')
        value = decode(text)
        # Never validate against an untrusted disk schema (e.g. external $ref).
        # The trace pass checks public data; _walk checks schema after byte equality.
        require(not _PRIVATE.search(json.dumps(value, ensure_ascii=False)), f'{stage}: not public')
        if event is None:
            schema = body['response_format']['json_schema']['schema']
            require(Draft202012Validator(schema).is_valid(value), f'{stage}: invalid structured reply')
        usage = {k: r[k] for k in ('model', 'prompt', 'completion', 'finish')}
        if event is not None:
            require(event['stage'] == stage and event['error'] is None and event['response'] == value
                    and all(event['usage'][k] == v for k, v in usage.items()), f'{stage}: trace mismatch')
        return value, usage


def wire(stage, role, system, data, schema, limit):
    """study_binding.ask -> study_reader._ask -> llm.chat serialization only."""
    messages = [dict(role='system', content=system),
                dict(role='user', content=json.dumps(data, ensure_ascii=False))]
    body = dict(model=role['model'], messages=messages, seed=role.get('seed', 0),
                temperature=role.get('temperature', 0.0), max_tokens=limit)
    if role.get('reasoning_effort'):
        body['reasoning_effort'] = role['reasoning_effort']
    else:
        body['chat_template_kwargs'] = dict(enable_thinking=role.get('thinking', False))
    body['response_format'] = dict(type='json_schema', json_schema=dict(name='output', schema=schema))
    return Request(stage, json.dumps(body).encode())


@dataclass
class Seed:
    state: State
    shared: tuple
    cfg: dict


def restore(trace, pre, cfg):
    """Only immutable trace fields + captured pre-finish state. Preserve insertion order."""
    n = pre['events']
    events = trace['events']
    require(type(n) is int and 2 <= n <= len(events) and pre['view'] == 'G'
            and [i for i, e in enumerate(events) if e['stage'] == 'scope_pool'] == [n - 1]
            and events[n - 2]['stage'] == 'scope_review', 'bad scope_pool boundary')
    s = State(**{k: trace[k] for k in ('qid', 'question', 'docs', 'spans', 'plan', 'rounds')},
              **{k: pre[k] for k in ('answer', 'evidence', 'done')}, events=events[:n])
    require(all(isinstance(x, list) for x in (s.answer, s.done, s.evidence))
            and all(i in s.spans for i in s.evidence)
            and all(i in s.spans for row in s.answer for i in row['spans']), 'bad state')
    nodes = {e['key']: e for e in s.events if e['stage'] == 'study_map'}
    base = events[n - 1]
    candidates = base['candidates']
    facets = scope.clean_facets(events[n - 2]['response'], candidates)
    ids = {i for f in facets for i in f['ids']}
    pool = {i: row for i, row in candidates.items() if i in ids}
    require(list(nodes) == pre['nodes'] and list(pool) == pre['pool'] == base['eligible']
            and base['facets'] == facets, 'ordered pool/nodes/facets drift')
    require(cfg['scope_synthesis'] == dict(view='G', complementary=True, guard_challenged_fills=True)
            and cfg['reconsider'] == dict(mode='check', confirm=True)
            and cfg['full_writer'] == dict(enabled=True, order='uses_first', revision='preserve_explicit',
                                           outcome_map='off') and cfg['focus']['max_sentences'] == 10
            and not cfg.get('report_identity'), 'unsupported experiment')
    return Seed(s, (pool, nodes, facets), cfg)


def review(seed):
    # The last upstream request is serial; do not guess its ordinal from A1.
    s = seed.state
    candidates = s.events[-1]['candidates']
    info = {k: scope.metadata(s, k, seed.shared[1]) for row in candidates.values() for k in scope.keys(s, row)}
    options = {i: dict(finding=row['text'], reports=scope.keys(s, row)) for i, row in candidates.items()}
    return wire('scope_review', seed.cfg['llm'], scope._SCOPE,
                dict(question=s.question, reports=info, options=options), scope._SCOPE_SCHEMA, 1050)


@dataclass
class Frontier:
    state: State
    consumed: int
    selected: list
    pending: Request | None

    def summary(self):
        merge = next((e for e in reversed(self.state.events) if e['stage'] == 'scope_merge'), None)
        # Before merge we can only be paused inside compare(), i.e. not fallback.
        return dict(selected=self.selected, scope_fallback=merge['fallback'] if merge else False,
                    next=self.pending.summary() if self.pending else None, ended=self.pending is None)


class Pause(Exception):
    pass


def _walk(seed, guard, tape, *, fork=False):
    """Strict except when comparing the opposite arm to an already checked tape."""
    require(type(guard) is bool, 'expected boolean arm')
    s, shared, cfg = deepcopy((seed.state, seed.shared, seed.cfg))
    cfg['scope_synthesis']['guard_challenged_fills'] = guard
    h = SimpleNamespace(cfg=cfg, llm=cfg['llm'])
    pos = 0
    selected = None
    compare = scope.compare
    start = len(s.events)

    def capture(harness, state, records):
        nonlocal selected
        selected = list(records)  # contrast can pause finish before scope_merge is logged
        return compare(harness, state, records)

    def take(req):
        nonlocal pos
        if pos == len(tape):
            raise Pause(req)
        obs = tape[pos]
        if req != obs.request:
            if fork and req.stage not in PICKS and obs.request.stage not in PICKS:
                raise Pause(req)
            raise Invalid(f'wire mismatch at {pos}: expected {req.stage}, got {obs.request.stage}')
        result = obs.check()
        pos += 1
        return result

    def call(state, role, stage, system, data, schema, limit):
        value, usage = take(wire(stage, role, system, data, schema, limit))
        state.log(stage, time.time(), dict(usage, seconds=0.0), error=None, response=value)
        return value

    def writer(tag, raw):
        value, usage = take(Request('full_writer_' + tag, raw))
        return dict(value=value, **usage)

    pending = None
    writer_start = None
    try:
        # Only these production functions are used. Replace constructors with inert
        # role dictionaries, never construct an inference client. Single process/thread.
        with (patch.object(scope, 'LLM', dict), patch.object(reconsider, 'LLM', dict),
              patch.object(scope, '_call', call), patch.object(scope, 'compare', capture)):
            scope.finish(h, s, shared, 'G')
            selected = s.events[-1]['selected']
            reconsider.run(h, s)
        writer_start = len(s.events)
        full_writer.deliver(h, s, backend=writer)
        require(s.events[-1]['stage'] == 'full_writer' and not s.events[-1].get('error'), 'writer failed')
    except Pause as pause:
        pending, = pause.args
        if writer_start is not None:
            # deliver logs a failed attempt and a summary in finally, even on pause.
            require(s.events[-2]['stage'] == pending.stage and s.events[-1]['stage'] == 'full_writer',
                    'unexpected writer unwind')
            del s.events[-2:]
    require(selected is not None, 'incomplete pick/revision/appeal prefix')
    require(pos == len(tape) or (fork and tape[pos].request.stage not in PICKS), 'extra observations')
    require(not any(e.get('error') for e in s.events[start:]), 'failed replay')
    return Frontier(s, pos, selected, pending)


@dataclass
class Pair:
    seed: Seed = field(repr=False)
    common: tuple[Observation, ...] = field(repr=False)
    off: Frontier = field(repr=False)
    on: Frontier = field(repr=False)

    def summary(self):
        off, on = self.off, self.on
        changed = off.pending != on.pending
        result = ('first_changed_request' if changed else
                  'same_next_unobserved' if on.pending else 'both_ended')
        return dict(qid=self.seed.state.qid, triggered=off.selected != on.selected,
                    withheld=[i for i in off.selected if i not in on.selected],
                    reusable=[dict(index=o.receipt['index'], **o.request.summary()) for o in self.common],
                    boundary=result, off=off.summary(), on=on.summary())


def advance(pair, *, guard, suffix=()):
    """00: supply *only* fresh public observations for this arm. No dispatch or cache lookup."""
    suffix = tuple(suffix)
    for i, observation in enumerate(suffix, 1):
        require(observation.receipt.get('index') == i, 'expected arm-local suffix indices 1..N')
    return _walk(pair.seed, guard, pair.common + suffix)


def pair_from_source(seed, recorded_on, tape, tail):
    """Validate the entire recorded scope/reconsider path before finding a fork."""
    source = _walk(seed, recorded_on, tape)
    n = len(seed.state.events)
    actual = source.state.events[n:]
    if source.pending:
        require(source.pending.stage == 'full_writer_write' and len(tail) > len(actual)
                and all(e['stage'].startswith('full_writer_') for e in tail[len(actual):-1])
                and tail[len(actual)]['stage'] == source.pending.stage
                and tail[len(actual)]['request_sha256'] == digest(source.pending.raw), 'missing/model frontier')
    else:
        require(actual[-1]['reason'] == 'no_single_report' and len(tail) == len(actual)
                and tail[-1]['reason'] == 'no_single_report', 'unexpected deterministic end')
        actual = actual[:-1]
    require(tail[-1]['stage'] == 'full_writer' and tail[-1]['original'] == source.state.answer
            and tail[-1]['prior_evidence'] == source.state.evidence, 'pre-writer state drift')
    for i, e in enumerate(actual):
        def stable(row):
            return {k: v for k, v in row.items() if k not in ('seconds', 'usage')}
        require(stable(e) == stable(tail[i]), f'source event drift: {e["stage"]}')
    other = _walk(seed, not recorded_on, tape, fork=True)
    common = tuple(tape[:other.consumed])
    # Do not give either continuation a response at or after divergence.
    recorded = source if len(common) == len(tape) else _walk(seed, recorded_on, common)
    off, on = (other, recorded) if recorded_on else (recorded, other)
    return Pair(seed, common, off, on)


def from_files(folder, trace, pre, cfg, count, *, recorded_on=True):
    seed = restore(trace, pre, cfg)
    tail = trace['events'][pre['events']:]
    events = [seed.state.events[-2]]
    for e in tail:
        if e['stage'].startswith('full_writer'):
            break
        if e.get('usage'):
            events.append(e)
    require(len(events) <= count <= 200, 'bad upstream count')
    up = folder / 'upstream'
    for name, suffix in [('requests', '.request'), ('receipts', '.json')]:
        directory = up / name
        require(directory.resolve() == directory and
                {f.name for f in directory.iterdir()} == {f'{i:05d}{suffix}' for i in range(1, count+1)},
                f'missing/extra {name}')
    tape = []
    for i, event in enumerate(events, count - len(events) + 1):
        path = up / 'requests' / f'{i:05d}.request'
        require(path.resolve() == path and path.is_file(), 'unsafe request')
        req = Request(event['stage'], path.read_bytes())
        obs = Observation(req, read(up / 'receipts' / f'{i:05d}.json'))
        obs.check(i, event)
        if event is events[0]:
            require(req == review(seed), 'scope_review anchor drift')
            obs.check()
        else:
            tape.append(obs)
    return pair_from_source(seed, recorded_on, tape, tail)


def load_fresh(name, settled_sha):
    """Read one staged copy under data/local only, with an externally supplied settled pin."""
    require(re.fullmatch(r'[A-Za-z0-9_-]+', name) and re.fullmatch('[a-f0-9]{64}', settled_sha),
            'expected a local directory name and settled SHA256')
    folder = ROOT / 'data' / 'local' / name
    summary = read(folder / 'settled.lock', settled_sha)
    qid = summary['qid']
    require(re.fullmatch(r'[A-Za-z0-9_-]+', qid), 'unsafe qid')
    pre = read(folder / 'pre-merge.json', summary['prefix'])
    trace = read(folder / 'run' / 'traces' / (qid + '.json'), summary['trace'])
    manifest = read(folder / 'run' / 'manifest.json')
    require(trace['qid'] == qid and manifest['git'] == dict(commit=BASE, dirty=False), 'wrong source')
    pair = from_files(folder, trace, pre, manifest['config'], summary['posts'] - len(summary['writer']))
    require(summary['withheld'] == pair.summary()['withheld'] and summary['selected'] == pair.on.selected,
            'settled decision mismatch')
    return pair


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('name', help='single staged folder name under data/local')
    cli.add_argument('settled_sha', help='independent per-question settled.lock SHA256')
    args = cli.parse_args()
    print(json.dumps(load_fresh(args.name, args.settled_sha).summary(), indent=2))
