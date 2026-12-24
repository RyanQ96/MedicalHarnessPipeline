"""Offline Dev-A V2 → result-first differential audit. No HTTP, model, or live index.

The only outcome is a reuse plan. Run with python -IB scripts/fast_prefix04.py.
Never add these historical calls to a fresh throughput or quality measurement.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from medharness import fast_core, pipeline
from scripts.batch04 import metrics
from scripts.batch04.dispatch import QWEN, encode

RUN = ROOT.parent / 'fast-launch-09b/once-devA-fast-v2'
CANDIDATE = '523c21f99fefdff1cc092b1761efbad7b5191bb3'
FINAL = '06736425333450d5cf38c917dc087ced73d877c98534fe575b6b15e0f693f48a'
BATCH = '6481b7a9f818d8b9da325ec166a348c4dd74dfbc6d8dcf5cc90efa369fb7442a'
BASE = '14d4202254425f41e54a8e98d9db63e97fd05e5e'
BASE_DIGEST = 'e96a9d4eb7edec9fd79dc479533995e94967e2c0932d74de130cdff150d6d055'
CORE = '40f8bcd69b4a49ae3f236476fd2989b5e163b48c1396b30166c631f4bea26725'
CONFIG = 'e8b79b447748fe42905eeacd6bdd71d58e29f798dc001797b0ffbfc5dc9ae349'


class Unknown(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Unknown(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def pinned(path, expected):
    require(not path.is_symlink() and path.is_file(), 'missing_or_symlink:' + path.name)
    raw = path.read_bytes()
    require(digest(raw) == expected, 'digest:' + path.name)
    return raw


def sources():
    names = 'fast_core fast_evidence fast_whole pipeline _writer_contract full_writer export index prompts corpus'
    paths = [f'medharness/{name}.py' for name in names.split()] + [
        'scripts/batch04/metrics.py', 'scripts/batch04/dispatch.py', 'configs/fast_v2.toml']
    hashes = {p: digest((ROOT / p).read_bytes()) for p in paths}
    require(digest(json.dumps(hashes, sort_keys=True).encode()) == BASE_DIGEST, 'base_source_drift')
    require(all(Path(module.__file__).resolve().is_relative_to(ROOT) for module in
                (fast_core, fast_core.evidence, pipeline, metrics)), 'wrong_tree')
    def git(*args):
        return subprocess.check_output(['git', '--no-replace-objects', *args], cwd=ROOT,
                                       env=dict(os.environ, GIT_NO_LAZY_FETCH='1'))

    require(git('rev-parse', CANDIDATE + '^').strip().decode() == BASE, 'candidate_parent')
    changes = git('diff', '--no-ext-diff', '--name-only', BASE, CANDIDATE, '--', 'medharness', 'configs')
    require(changes.splitlines() == [b'configs/fast_v3.toml', b'medharness/fast_core.py'], 'candidate_scope')
    require(digest(git('cat-file', 'blob', CANDIDATE + ':configs/fast_v3.toml')) == CONFIG, 'candidate_config')
    path = CANDIDATE + ':medharness/fast_core.py'
    # Load the reviewed blob rather than a moving worktree. Relative imports use the pinned V2 helpers.
    raw = git('cat-file', 'blob', path)
    require(digest(raw) == CORE, 'candidate_source')
    candidate = ModuleType('medharness._prefix_candidate')
    candidate.__package__ = 'medharness'
    exec(compile(raw, path, 'exec'), candidate.__dict__)
    require(candidate.CAP == fast_core.CAP and candidate.MAXIMUM == fast_core.MAXIMUM, 'budget_drift')
    return candidate, dict(base=BASE, candidate=CANDIDATE, files=hashes, base_digest=BASE_DIGEST,
                           candidate_core=CORE, candidate_config=CONFIG, script=digest(Path(__file__).read_bytes()))


class RecordedRetrieval:
    """Project the frozen evidence by round; prove visible equivalence by a V2 control.

    Final docs do not timestamp individual passages. We never infer passage arrival:
    a changed visible window, frontier or wire invalidates the control. This is not
    an index replay and cannot support changes in acquisition or queries.
    """
    spans_of = pipeline.Harness.spans_of

    def __init__(self, trace, overlap):
        self.trace = trace
        self.cfg = dict(llm=dict(model=QWEN, thinking=False),
                        fast=dict(enabled=True, admission='qwen', whole='keyed', reader_overlap=overlap))
        self.error = None

    def retrieve(self, state, queries, tag, rrf_k=60):
        i = len(state.rounds)
        expected = dict(queries=queries, tag=tag)
        if (i >= len(self.trace['rounds']) or self.trace['rounds'][i] != expected or
                (state.qid, state.question) != (self.trace['qid'], self.trace['question']) or
                (tag, rrf_k) not in (('initial', 60), ('SEARCH_EXPANDED', 20))):
            self.error = 'retrieval_drift'
            raise Unknown(self.error)
        self.state = state
        state.rounds.append(expected)
        state.docs = {k: doc for k, doc in self.trace['docs'].items()
                      if any(str(j) in doc['rounds'] for j in range(i + 1))}


class Branch(BaseException):
    """Stop *before* returning any response; Fast catches Exception as a transport failure."""
    def __init__(self, stage, raw):
        self.stage, self.raw = stage, raw


class Prefix:
    def __init__(self, rows):
        self.rows = rows
        self.used = []
        self.closed = False

    def __call__(self, stage, raw):
        require(not self.closed, 'closed_prefix')
        n = len(self.used)
        if n == len(self.rows) or self.rows[n]['tag'] != 'fast_' + stage or self.rows[n]['raw'] != raw:
            self.closed = True
            raise Branch(stage, raw)
        r = self.rows[n]
        require(r['replayable'] and r['request_sha256'] == digest(raw) and r['ordinal'] == n + 1,
                'untrusted_ticket')
        self.used.append(r['ticket'])
        return {k: r[k] for k in ('prompt', 'completion', 'finish', 'value')}


def bind(trace, rows, final):
    qid = trace['qid']
    attempts = [e for e in trace['events'] if 'attempt' in e]
    summary = trace['events'][-1]
    require(final['qid'] == qid and final['state_known'] and final['unknown_usage'] == 0
            and summary['stage'] == 'fast_summary' and summary['status'] == final['status']
            and summary['admission'] == 'qwen' and not summary['incomplete'] and not summary['usage_unknown']
            and len(rows) == len(attempts) == summary['attempts'] == final['attempts']
            and [r['ticket'] for r in rows] == final['public_tickets'], 'trace_binding')
    for i, (e, r) in enumerate(zip(attempts, rows, strict=True), 1):
        a, u = e['attempt'], e['usage']
        require(r['qid'] == qid and r['ordinal'] == i and r['replayable'] and r['dispatched']
                and r['tag'] == e['stage'] == 'fast_' + a['stage'] and a['outcome'] == 'ok'
                and r['model'] == QWEN and u['ticket'] == r['ticket']
                and all(r[k] == u[k] == a[k] for k in ('model', 'prompt', 'completion', 'finish'))
                and digest(r['raw']) == a['request_sha256'] == r['request_sha256']
                and encode(e['result']) == encode(r['value']), 'receipt_binding')
    require(sum(r['prompt'] for r in rows) == final['known_prompt'] == summary['metered_prompt'] and
            sum(r['completion'] for r in rows) == final['known_completion'] == summary['metered_completion'],
            'token_binding')


def observable(events):
    names = {'fast_frontier', 'fast_challenge', 'fast_window', 'fast_static', 'fast_route', 'fast_whole_check'}
    return [{k: v for k, v in e.items() if k != 'seconds'} for e in events if e['stage'] in names]


def matches(state, trace):
    old, new = trace['events'][-1], state.events[-1]
    return (state.rounds == trace['rounds'] and state.answer == trace['answer'] and state.plan == trace['plan']
            and state.spans == trace['spans'] and observable(state.events) == observable(trace['events'])
            and all(new.get(k) == old.get(k) for k in ('status', 'cards', 'aliases', 'challenge', 'query',
                                                       'delivered', 'whole_rejected', 'incomplete', 'attempts')))


def confirm_export(state, line):
    from medharness import export
    meta = json.loads(line)['metadata']
    team, submission = meta['team_id'], meta['submission_id']
    if state.events[-1]['status'] == 'delivered':
        require(state.answer and not export.verbatim_issues(state), 'invalid_delivery')
        row = export.render(state, team, submission, 'record_id')
    else:
        require(not state.answer, 'unexpected_failure_answer')
        row = export.empty_row(state.qid, state.question, team, submission)
    require((encode(row) + '\n').encode() == line, 'export_drift')
    return digest(line)


def control(core, trace, rows, line):
    h = RecordedRetrieval(trace, 'reject')
    source = Prefix(rows)
    try:
        state = core.run(h, trace['qid'], trace['question'], backend=source)
    except Branch as exc:
        raise Unknown('control_wire:' + exc.stage) from None
    require(not h.error and len(source.used) == len(rows) and matches(state, trace), 'control_state')
    confirm_export(state, line)


def compare(candidate, trace, rows, line):
    # No drift or missing bytes are allowed to pass as a scientific fork.
    control(fast_core, trace, rows, line)
    control(candidate, trace, rows, line)
    h = RecordedRetrieval(trace, 'result_first')
    source = Prefix(rows)
    fork = wire = export_sha = None
    try:
        state = candidate.run(h, trace['qid'], trace['question'], backend=source)
    except Branch as exc:
        require(not h.error and exc.stage == 'write', 'unexpected_fork:' + exc.stage)
        old = rows[len(source.used)] if len(source.used) < len(rows) else None
        require(old is None or old['tag'] == 'fast_write', 'stage_drift')
        state = h.state
        before = [e for e in trace['events'] if e['stage'] in ('fast_frontier', 'fast_challenge', 'fast_window')]
        require(state.rounds == trace['rounds'] and state.spans == trace['spans']
                and observable(state.events) == observable(before), 'retrieval_or_window_drift')
        body = json.loads(exc.raw)
        payload = json.loads(body['messages'][-1]['content'])
        cards = payload['observations']
        require(payload['question'] == trace['question'] and len(cards) > len(trace['events'][-1]['cards']),
                'unexpected_writer_change')
        wire = dict(stage=exc.stage, previous_raw=old['raw'] if old else None, next_raw=exc.raw)
        fork = dict(stage=exc.stage, previous_sha256=old['request_sha256'] if old else None,
                    next_sha256=digest(exc.raw), old_cards=len(trace['events'][-1]['cards']), new_cards=len(cards),
                    required_next='write', conditional_after=['local', 'whole'])
    else:
        require(not h.error and len(source.used) == len(rows) and matches(state, trace), 'unexplained_state_drift')
        export_sha = confirm_export(state, line)
    used = rows[:len(source.used)]
    return dict(qid=trace['qid'], baseline_status=trace['events'][-1]['status'],
                full_reuse=fork is None, branch=fork, identical_export_line_sha256=export_sha,
                normalized=[e['normalized'] for e in state.events if e['stage'] == 'fast_bind'],
                prefix=[dict(ticket=r['ticket'], stage=r['tag'][5:], request_sha256=r['request_sha256'],
                             value_sha256=r['value_sha256']) for r in used],
                invalidated=[r['ticket'] for r in rows[len(used):]],
                historical_prompt=sum(r['prompt'] for r in used),
                historical_completion=sum(r['completion'] for r in used)), wire


def reconstruct():
    """Return (audit, forks_by_qid). Only divergent questions have previous_raw/next_raw.

    These are public request bytes in memory, not a live backend, launch ticket, response
    or new benchmark. No old downstream response is exposed on a changed branch.
    """
    candidate, hashes = sources()
    final = json.loads(pinned(RUN / 'final.json', FINAL))
    out = RUN / 'batch'
    meta = json.loads(pinned(out / 'batch.json', BATCH))
    require(final['batch_sha256'] == BATCH and final['requests_sha256'] == meta['digests']['requests.jsonl']
            and final['answers_sha256'] == meta['digests']['answers.jsonl'] and final['public'] == meta['public']
            and final['public_replayable'] and final['evidence_complete'] and final['wire_match']
            and meta['public']['complete'] and meta['admission'] == 'qwen' and meta['mode'] == 'local_pair'
            and meta['ids'] == [r['qid'] for r in final['questions']] and len(meta['ids']) == 6,
            'untrusted_batch')
    result, inputs, forks = [], [], {}
    lines = pinned(out / 'answers.jsonl', final['answers_sha256']).splitlines(keepends=True)
    for row, line in zip(final['questions'], lines, strict=True):
        qid = row['qid']
        trace = json.loads(pinned(out / 'traces' / (qid + '.json'), row['trace_sha256']))
        inputs.append((qid, trace['question']))
        rows = metrics.public_calls(out, qid, batch_sha256=BATCH)
        bind(trace, rows, row)
        question, fork = compare(candidate, trace, rows, line)
        if fork is not None:
            forks[qid] = fork
        result.append(question)
    require(digest(encode(inputs).encode()) == meta['input_sha256'], 'wrong_input_order')
    reused = sum(len(q['prefix']) for q in result)
    discarded = sum(len(q['invalidated']) for q in result)
    require(reused + discarded == final['ledger_posts'] == meta['public']['tickets']
            == final['public_replayable'], 'count_drift')
    changed = len(forks)
    return dict(scope='offline_differential_only', eligible_for_cold_or_quality_claim=False,
                fresh_inference_calls=0, final_sha256=FINAL, batch_sha256=BATCH, sources=hashes,
                reused=reused, invalidated=discarded, changed=changed,
                conditional_new_calls=[changed, 3 * changed], questions=result), forks


if __name__ == '__main__':
    try:
        print(encode(reconstruct()[0]))
    except Exception as exc:
        # Do not print an unverifiable partial plan, prompt fragments or raw values.
        print(encode(dict(scope='offline_differential_only', unknown=True,
                          reason=str(exc) if isinstance(exc, Unknown) else type(exc).__name__)))
        raise SystemExit(2)
