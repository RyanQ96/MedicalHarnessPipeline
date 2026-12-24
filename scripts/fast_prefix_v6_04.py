"""Offline Dev A: verify merged V3 controls and the V6 Writer text-only deletion.

python -IB scripts/fast_prefix_v6_04.py emits an audit, not a measurement or a
launch permit. Before a separately reviewed source pin, no candidate is opened.
"""
from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from medharness import export, fast_core, pipeline
from scripts.batch04 import metrics
from scripts.batch04.dispatch import encode, QWEN

V2 = ROOT.parent / 'fast-launch-09b/once-devA-fast-v2/batch'
V3 = ROOT.parent / 'fast-suffix-06/once-v3-A125'
BASE = '523c21f99fefdff1cc092b1761efbad7b5191bb3'
BASE_DIGEST = '08c47b629696c635f462dc343cf963e418888e09821b5ed9670e0cc4583cb1b0'
# Independently calculated from validated V3 POSTs; not candidate measurements.
EXPECTED = (
    '82db184f9456751dab74c97ee5581ae1533e998dc8b900ce6c5fc192b050d5d9',
    '755f324a6f5135d5d88d37ac74bf8850d187c386a8ed21370c53d68b03e44530',
    '0ef842c661007349e8d870d53d7d0fb79cc9989d6597c8e974c496dcc228ab81',
    '3e13bd31ef7f695fd685817559059ca7976528681c34672fa7a678764fbfcd0b',
    '017cab2a965edb56bd17e1091b3d1a5a652c785b42478116df73a1cde8a27dda',
    '1954ba84e1594c25b36d543b81a1d83abd23a19e0c5ba0c09f2b88526739250b',
)
FINAL = '381ccaa47a196d596972dd16c5d2ad7e3f669c8217b0a6a4bc5e426ec9660488'
COMBINED = '61e4cce6524e5431793406152417e39b401cb0f9df6af4bcec92ddf0d97ab2ff'
V2_BATCH = '6481b7a9f818d8b9da325ec166a348c4dd74dfbc6d8dcf5cc90efa369fb7442a'
V3_BATCH = 'fd80ef5c375e3b76c69d3f216fbd398dab49783f84339176984dd7cd36982ca2'
PREVIOUS = '62217e1d69ce5100c12c3e19f2b8cf4d7d87e681a65c21db7f07e4f9fea18bda'
IDS = ['W12_EXT_01', 'W16_EXT_03', 'W14_EXT_11', 'W17_EXT_07', 'W12_EXT_15', 'W17_EXT_11']
INCREMENTAL = [IDS[i] for i in (0, 1, 4)]
SUFFIX = ['fast_write', 'fast_local', 'fast_whole']


class Unknown(ValueError):
    pass


def require(ok, why):
    if not ok:
        raise Unknown(why)


def digest(data):
    return sha256(data).hexdigest()


def pinned(path, expected):
    require(path.is_file() and not path.is_symlink(), 'missing_or_symlink')
    data = path.read_bytes()
    require(digest(data) == expected, 'hash:' + path.name)
    return data


CANDIDATE = '36bd936928b19fd93cd23cfe9e26a00f91aefe7a'
CORE = '32cc88bbcb0f0d463523ed4b901fd01fbd064db66af4c0973397b1d6396d4038'
CONFIG = 'df6b9753ce5170403e89ac542bc4c148d25a4206354700b4d6309360cd728293'
PROJECTION = '91f01ada8415f02a9ae6118414cc681204e28cdd'
PROJECTION_SOURCE = '1a3d2ce95f4ebf84b69243da0561d35276c19412cc15e924a10d76498fd277a1'


def sources():
    names = 'fast_core fast_evidence fast_whole pipeline _writer_contract full_writer export index prompts corpus'
    files = [f'medharness/{name}.py' for name in names.split()] + [
        'scripts/batch04/metrics.py', 'scripts/batch04/dispatch.py', 'configs/fast_v3.toml']
    hashes = {p: digest((ROOT / p).read_bytes()) for p in files}
    require(digest(json.dumps(hashes, sort_keys=True).encode()) == BASE_DIGEST, 'base_source_drift')
    require(all(Path(m.__file__).resolve().is_relative_to(ROOT) for m in
                (fast_core, fast_core.evidence, pipeline, export, metrics)), 'wrong_checkout')

    def git(*args):
        return subprocess.check_output(['git', '--no-replace-objects', *args], cwd=ROOT,
                                       env=dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0'))

    for commit in (CANDIDATE, PROJECTION):
        require(git('rev-parse', commit + '^').strip().decode() == BASE, 'unexpected_parent')
    changes = git('diff', '--no-ext-diff', '--name-only', BASE, CANDIDATE, '--', 'medharness', 'configs')
    require(changes.splitlines() == [b'configs/fast_v6.toml', b'medharness/fast_core.py'], 'candidate_scope')
    original = git('cat-file', 'blob', PROJECTION + ':scripts/fast_prefix_v6_04.py')
    require(digest(original) == PROJECTION_SOURCE, 'projection_source')
    frozen, = [ast.literal_eval(s.value) for s in ast.parse(original).body if isinstance(s, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == 'EXPECTED' for t in s.targets)]
    require(frozen == EXPECTED, 'precommitted_wires_changed')
    require(digest(git('cat-file', 'blob', CANDIDATE + ':configs/fast_v6.toml')) == CONFIG, 'candidate_config')
    path = CANDIDATE + ':medharness/fast_core.py'
    raw = git('cat-file', 'blob', path)
    require(digest(raw) == CORE, 'candidate_source')
    candidate = ModuleType('medharness._v6_audit')
    candidate.__package__ = 'medharness'
    exec(compile(raw, path, 'exec'), candidate.__dict__)
    require(candidate.WRITE == fast_core.WRITE and candidate.CAP == fast_core.CAP, 'candidate_contract')
    return candidate, dict(base=BASE, candidate=CANDIDATE, base_digest=BASE_DIGEST, files=hashes,
                           candidate_core=CORE, candidate_config=CONFIG, script=digest(Path(__file__).read_bytes()),
                           projection=PROJECTION, projection_source=PROJECTION_SOURCE)



def retrieval_view(trace):
    # Only the frozen retrieval output, not the V3 draft, outcomes or downstream tickets.
    return {k: trace[k] for k in ('qid', 'question', 'docs', 'rounds')}


class RecordedRetrieval:
    spans_of = pipeline.Harness.spans_of

    def __init__(self, trace, overlap='result_first', *, writer='without_text'):
        require(overlap == 'result_first' and writer in ('original', 'full', 'without_text'), 'invalid_arm')
        self.trace = retrieval_view(trace)
        self.cfg = dict(llm=dict(model=QWEN, thinking=False), fast=dict(enabled=True, admission='qwen',
                        whole='keyed', reader_overlap=overlap))
        if writer != 'original':
            self.cfg['fast']['writer_input'] = writer
        self.state = None
        self.error = None

    def retrieve(self, state, queries, tag, rrf_k=60):
        i = len(state.rounds)
        item = dict(queries=queries, tag=tag)
        if ((state.qid, state.question) != (self.trace['qid'], self.trace['question'])
                or i >= len(self.trace['rounds']) or item != self.trace['rounds'][i]
                or (tag, rrf_k) not in (('initial', 60), ('SEARCH_EXPANDED', 20))):
            self.error = 'retrieval_drift'
            raise Unknown(self.error)
        self.state = state
        state.rounds.append(item)
        # Passage-level arrival times are not inferred. Both full V3 controls must
        # match every frontier/window, visible span, request and exported byte.
        state.docs = {k: doc for k, doc in self.trace['docs'].items()
                      if any(str(j) in doc['rounds'] for j in range(i + 1))}


def observable(events):
    stages = {'fast_frontier', 'fast_challenge', 'fast_window', 'fast_static', 'fast_route', 'fast_whole_check'}
    return [{k: v for k, v in e.items() if k != 'seconds'} for e in events if e['stage'] in stages]


def prefix_tags(qid):
    return ['fast_plan', 'fast_screen', 'fast_read'] + (['fast_supplement'] if qid == IDS[4] else [])


def answer(row):
    return {k: deepcopy(row[k]) for k in ('prompt', 'completion', 'finish', 'value')}


def validate_ticket(r, qid, batch, ordinal):
    require(r['qid'] == qid and r['batch'] == batch and r['ordinal'] == ordinal
            and r['ticket'] == f"{batch}-{r['index']}" and r['replayable'] and r['dispatched']
            and r['finish'] == 'stop' and r['model'] == QWEN and r['usage_known'] and not r['error']
            and r['request_known'] and r['value_sha256'] and digest(r['raw']) == r['request_sha256'],
            'untrusted_ticket')


class Prefix:
    """Single-use per question. It cannot even be constructed with a historical suffix."""
    def __init__(self, rows):
        require(bool(rows), 'empty_prefix')
        qid = rows[0]['qid']
        require(qid in IDS and [r['tag'] for r in rows] == prefix_tags(qid), 'illegal_prefix')
        for n, row in enumerate(rows, 1):
            validate_ticket(row, qid, rows[0]['batch'], n)
        self._rows = deepcopy(rows)
        self.used = []
        self.failed = False

    @property
    def complete(self):
        return not self.failed and len(self.used) == len(self._rows)

    def __call__(self, stage, raw):
        n = len(self.used)
        if (self.failed or n >= len(self._rows) or self._rows[n]['tag'] != 'fast_' + stage
                or self._rows[n]['raw'] != raw):
            self.failed = True
            raise Unknown('prefix_mismatch')
        row = self._rows[n]
        self.used.append(row['ticket'])
        return answer(row)


def reference(row):
    return dict(ticket=row['ticket'], stage=row['tag'][5:], request_sha256=row['request_sha256'],
                value_sha256=row['value_sha256'])


def assemble(qid, old, fresh, decision, batches):
    """Respect the two independent ordinal spaces. Never fall back to a revoked V2 vote."""
    changed = qid in INCREMENTAL
    cut = len(prefix_tags(qid))
    require(decision['qid'] == qid and decision['full_reuse'] is (not changed), 'wrong_lineage')
    require([r['tag'] for r in old] == prefix_tags(qid) + ([] if qid == IDS[1] else SUFFIX), 'old_stages')
    for n, row in enumerate(old, 1):
        validate_ticket(row, qid, batches[0], n)
    retained = old[:cut] if changed else old
    require([reference(r) for r in retained] == decision['prefix'] and
            [r['ticket'] for r in old[len(retained):]] == decision['invalidated'], 'prefix_pin')
    require([r['tag'] for r in fresh] == (SUFFIX if changed else []), 'missing_or_foreign_suffix')
    for n, row in enumerate(fresh, 1):
        validate_ticket(row, qid, batches[1], n)
    if changed:
        require(fresh[0]['request_sha256'] == decision['branch']['next_sha256'], 'new_write_pin')
    return retained + fresh


def match_trace(trace, calls):
    events = [e for e in trace['events'] if e.get('attempt')]
    require(len(events) == len(calls), 'trace_attempts')
    for row, event in zip(calls, events, strict=True):
        a, u = event['attempt'], event['usage']
        require(trace['qid'] == row['qid'] and row['ticket'] == u['ticket'] and a['outcome'] == 'ok'
                and row['tag'] == event['stage'] == 'fast_' + a['stage']
                and a['request_sha256'] == row['request_sha256'] and encode(event['result']) == encode(row['value'])
                and all(a[k] == u[k] == row[k] for k in ('model', 'prompt', 'completion', 'finish')), 'trace_ticket')
    summary = trace['events'][-1]
    require(summary['stage'] == 'fast_summary' and summary['attempts'] == len(calls)
            and not summary['incomplete'] and not summary['usage_unknown'] and all(
                summary['metered_' + k] == sum(r[k] for r in calls) for k in ('prompt', 'completion')), 'trace_usage')


def control(module, trace, calls, line, *, writer='original'):
    """Internal control only. Historical suffix replies never enter a candidate Prefix."""
    h = RecordedRetrieval(trace, writer=writer)
    used = 0

    def historical(stage, raw):
        nonlocal used
        require(used < len(calls) and calls[used]['tag'] == 'fast_' + stage and calls[used]['raw'] == raw,
                'control_wire')
        used += 1
        return answer(calls[used - 1])

    s = module.run(h, trace['qid'], trace['question'], backend=historical)
    old, new = trace['events'][-1], s.events[-1]
    require(not h.error and used == len(calls) and s.plan == trace['plan'] and s.rounds == trace['rounds']
            and s.spans == trace['spans'] and s.answer == trace['answer']
            and observable(s.events) == observable(trace['events'])
            and all(old.get(k) == new.get(k) for k in ('status', 'cards', 'aliases', 'query', 'challenge',
                                                       'delivered', 'whole_rejected', 'recovered')), 'control_state')
    metadata = json.loads(line)['metadata']
    ids = metadata['team_id'], metadata['submission_id']
    if new['status'] == 'delivered':
        require(s.answer and not export.verbatim_issues(s), 'bad_delivery')
        row = export.render(s, *ids, 'record_id')
    else:
        require(new['status'] == 'unsafe_residual' and s.qid == IDS[5] and not s.answer, 'unexpected_abstention')
        row = export.empty_row(s.qid, s.question, *ids)
    require((encode(row) + '\n').encode() == line, 'export_drift')


class StopBeforeWrite(BaseException):
    """Fast translates Exception into transport failure; this is an intentional stop instead."""


def address_projection(previous):
    """Replace *only* the embedded observations array, retaining original wire bytes elsewhere."""
    body = json.loads(previous)
    require(encode(body).encode() == previous and body['model'] == QWEN
            and body['max_tokens'] == fast_core.CAP['write'], 'noncanonical_v3_wire')
    system, user = body['messages']
    require(system == dict(role='system', content=fast_core.WRITE) and user['role'] == 'user', 'wrong_system')
    payload = json.loads(user['content'])
    require(list(payload) == ['question', 'observations', 'sources'] and encode(payload) == user['content'],
            'noncanonical_payload')
    cards = payload['observations']
    require(isinstance(cards, list) and cards and isinstance(payload['sources'], dict), 'empty_input')
    projected = []
    for n, card in enumerate(cards, 1):
        require(list(card) == ['id', 'facet', 'outcome', 'comparison', 'result', 'context', 'text']
                and card['id'] == f'U{n}', 'changed_card_order_or_fields')
        require(isinstance(card['result'], list) and card['result'] and isinstance(card['context'], list),
                'invalid_address_roles')
        path = card['result'] + card['context']
        require(len(set(path)) == len(path) and all(s in payload['sources'] for s in path), 'unbound_address')
        require(isinstance(card['text'], str), 'invalid_summary')
        # The independently derived reference drops a literal final member. This
        # experiment does not remove text in sources or alter any other field.
        suffix = ',"text":' + encode(card['text']) + '}'
        original = encode(card)
        require(original.endswith(suffix), 'unexpected_text_position')
        projected.append({k: v for k, v in card.items() if k != 'text'})
        require(encode(projected[-1]) == original[:-len(suffix)] + '}', 'nonliteral_deletion')
    # Double JSON encoding: the prompt is itself one string in messages[1].
    # Verify the splice against a separately serialized complete envelope.
    old = encode(encode(cards))[1:-1].encode()
    new = encode(encode(projected))[1:-1].encode()
    require(previous.count(old) == 1, 'ambiguous_splice')
    expected = previous.replace(old, new, 1)
    user['content'] = encode(dict(payload, observations=projected))
    require(expected == encode(body).encode() and expected != previous, 'address_projection_drift')
    return expected


def projection_only(previous, current):
    require(address_projection(previous) == current, 'not_address_projection_only')
    old = json.loads(previous)['messages'][1]['content']
    new = json.loads(current)['messages'][1]['content']
    payload = json.loads(old)
    return dict(user_sha256=digest(new.encode()), previous_user_sha256=digest(old.encode()),
                system_sha256=digest(fast_core.WRITE.encode()), cards=len(payload['observations']),
                question_sha256=digest(encode(payload['question']).encode()),
                sources_sha256=digest(encode(payload['sources']).encode()),
                previous_bytes=len(previous), next_bytes=len(current))


def fork_at_write(candidate, trace, prefix, previous):
    h = RecordedRetrieval(trace)
    frozen = Prefix(prefix)
    wire = {}

    def backend(stage, raw):
        if not frozen.complete:
            return frozen(stage, raw)
        require(stage == 'write', 'branch_stage')
        wire.update(stage=stage, previous_raw=previous, next_raw=raw)
        raise StopBeforeWrite()

    try:
        candidate.run(h, trace['qid'], trace['question'], backend=backend)
    except StopBeforeWrite:
        before = [e for e in trace['events'] if e['stage'] in ('fast_frontier', 'fast_challenge', 'fast_window')]
        require(frozen.complete and not h.error and h.state.rounds == trace['rounds']
                and h.state.spans == trace['spans'] and observable(h.state.events) == observable(before), 'prefix_drift')
        return wire, projection_only(previous, wire['next_raw'])
    raise Unknown('did_not_reach_write')


@dataclass
class Bundle:
    report: dict
    forks: dict = field(repr=False)
    _replay: dict = field(repr=False)

    def frozen(self, qid):
        require(qid in self._replay, 'unknown_question')
        view, prefix, expected = self._replay[qid]
        return RecordedRetrieval(deepcopy(view)), Prefix(prefix), expected


def prepare():
    candidate, hashes = sources()
    final = json.loads(pinned(V3 / 'final.json', FINAL))
    accepted = final['result']
    pins = accepted['digests']
    require(final['execution_ok'] is False and final['first_failure']['phase'] == 'post_idle'
            and accepted['reconciled'] and accepted['new_calls'] == 9 and not accepted['unknown_usage']
            and pins['prefix.json'] == PREVIOUS and pins['combined.jsonl'] == COMBINED
            and pins['batch/batch.json'] == V3_BATCH, 'wrong_screen')
    # Fixed allowlist; never iterate paths supplied by a receipt.
    lines = pinned(V3 / 'combined.jsonl', COMBINED).splitlines(keepends=True)
    lineage = json.loads(pinned(V3 / 'lineage.json', pins['lineage.json']))
    old_plan = json.loads(pinned(V3 / 'prefix.json', PREVIOUS))
    b3 = V3 / 'batch'
    m2 = json.loads(pinned(V2 / 'batch.json', V2_BATCH))
    m3 = json.loads(pinned(b3 / 'batch.json', V3_BATCH))
    require(old_plan['batch_sha256'] == V2_BATCH and old_plan['sources']['candidate'] == BASE
            and m2['ids'] == IDS and m3['ids'] == INCREMENTAL and m2['batch'] != m3['batch']
            and all(m['public']['complete'] and m['admission'] == 'qwen' for m in (m2, m3)), 'batch_mismatch')
    old_lines = pinned(V2 / 'answers.jsonl', m2['digests']['answers.jsonl']).splitlines(keepends=True)
    fresh_lines = pinned(b3 / 'answers.jsonl', pins['batch/answers.jsonl']).splitlines(keepends=True)
    fresh = dict(zip(INCREMENTAL, fresh_lines, strict=True))
    fresh_detail = {r['qid']: r for r in accepted['new_questions']}
    require(list(fresh_detail) == INCREMENTAL, 'suffix_order')
    t2 = json.loads(pinned(V2 / 'public/index.json', m2['public']['index_sha256']))
    t2_hash = {t['qid']: t['sha256'] for t in t2['traces'] if t['state_known']}
    forks, snapshots, report, all_tickets = {}, {}, [], set()
    for qid, line, old_line, origin, decision in zip(IDS, lines, old_lines, lineage, old_plan['questions'], strict=True):
        changed = qid in INCREMENTAL
        require(origin['qid'] == qid and origin['origin'] == ('incremental' if changed else 'unchanged_v2')
                and origin['previous_sha'] == digest(old_line) and origin['line_sha'] == digest(line)
                and line == fresh.get(qid, old_line) and origin['empty'] == (qid == IDS[5]), 'lineage_mismatch')
        old = metrics.public_calls(V2, qid, batch_sha256=V2_BATCH)
        new = metrics.public_calls(b3, qid, batch_sha256=V3_BATCH) if changed else []
        calls = assemble(qid, old, new, decision, (m2['batch'], m3['batch']))
        cut = len(prefix_tags(qid))
        prefix, suffix = calls[:cut], calls[cut:]
        trace = json.loads(pinned(V2 / 'traces' / f'{qid}.json', t2_hash[qid]))
        match_trace(trace, old)
        if changed:
            detail = fresh_detail[qid]
            latest = json.loads(pinned(b3 / 'traces' / f'{qid}.json', detail['trace_sha256']))
            require(detail['line_sha256'] == digest(line) and detail['prefix'] == cut
                    and all(trace[k] == latest[k] for k in ('qid', 'question', 'rounds', 'docs')), 'changed_retrieval')
            trace = latest
        match_trace(trace, calls)
        control(fast_core, trace, calls, line)
        control(candidate, trace, calls, line)
        control(candidate, trace, calls, line, writer='full')
        wire, proof = fork_at_write(candidate, trace, prefix, suffix[0]['raw'])
        require(digest(wire['next_raw']) == EXPECTED[IDS.index(qid)], 'unexpected_projection_pin')
        require(all(digest(wire['next_raw']) != r['request_sha256'] for r in old + new), 'old_wire')
        forks[qid] = wire
        snapshots[qid] = retrieval_view(trace), prefix, wire['next_raw']
        all_tickets.update(r['ticket'] for r in calls)
        report.append(dict(qid=qid, baseline_status=trace['events'][-1]['status'], origin=origin['origin'],
                           v3_export_line_sha256=digest(line), v3_calls=[reference(r) for r in calls],
                           prefix=[reference(r) for r in prefix], invalidated=[r['ticket'] for r in suffix],
                           branch=dict(stage='write', previous_sha256=digest(wire['previous_raw']),
                                       next_sha256=digest(wire['next_raw']), **proof,
                                       only_change='messages[1].content.observations', removed_field='text',
                                       retained_fields=['id', 'facet', 'outcome', 'comparison', 'result', 'context'],
                                       conditional_after=['local', 'whole'])))
    require(len(all_tickets) == 37 and sum(len(q['prefix']) for q in report) == 19, 'incomplete_lineage')
    require(len(set(EXPECTED)) == len(IDS) and not set(EXPECTED).intersection(
        r['request_sha256'] for q in report for r in q['v3_calls']), 'historical_or_duplicate_write')
    manifest = dict(scope='offline_projection_only', candidate_verified=candidate is not None,
                    launch_authorized=False, cold_screen=None, quality=None, fresh_inference_calls=0,
                    v3_execution_ok=False, v3_failure='post_idle', v3_reconciled=True,
                    v2_batch_sha256=V2_BATCH, v3_batch_sha256=V3_BATCH, v3_final_sha256=FINAL,
                    combined_sha256=COMBINED, lineage_sha256=pins['lineage.json'], prior_prefix_sha256=PREVIOUS,
                    sources=hashes, reused=19, invalidated=18, changed=6, conditional_new_calls=[6, 18], questions=report)
    return Bundle(manifest, forks, snapshots)


def reconstruct():
    bundle = prepare()
    return bundle.report, bundle.forks


def frozen(qid):
    return prepare().frozen(qid)


if __name__ == '__main__':
    try:
        print(encode(prepare().report))
    except Exception as exc:
        print(encode(dict(scope='offline_projection_only', unknown=True, launch_authorized=False,
                          reason=str(exc) if isinstance(exc, Unknown) else type(exc).__name__)))
        raise SystemExit(2)
