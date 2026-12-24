"""R1 four-slot clinical cut: offline bytes and provenance only, never a runner.

The V3 control alone sees 24 public replies. The R1 proof is a separate computation
starting with just the initial archive, Plan and Screen. It stops *before* the
first Reader reply, even if the candidate would otherwise try to recover.
Run in an isolated, offline interpreter; stdout is only a hash/count receipt.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
D = ROOT.parent
V2 = D / 'fast-launch-09b/once-devA-fast-v2/batch'
V3 = D / 'fast-suffix-06/once-v3-A125/batch'
G = D / 'throughput-00-1223'
HISTORY = D / 'fast-prefix-g1-04/data/local/timing/control-g1.json'
IDS = ('W12_EXT_01', 'W16_EXT_03', 'W14_EXT_11', 'W17_EXT_07')
TAGS = ('plan', 'screen', 'read', 'write', 'local', 'whole')
BATCH = {V2: '6481b7a9f818d8b9da325ec166a348c4dd74dfbc6d8dcf5cc90efa369fb7442a',
         V3: 'fd80ef5c375e3b76c69d3f216fbd398dab49783f84339176984dd7cd36982ca2'}
COMBINED = '61e4cce6524e5431793406152417e39b401cb0f9df6af4bcec92ddf0d97ab2ff'
CONTROLS = '7fd1fb0534503cc2a0fa21a846f75bd2559656c5d4989514d37182e70311583e'
EXTERNAL = ('ff86915ecc016bdbc0096e5c9bd743a4ecba654d2f52ca414dd117d6adb52355',
            'a07f71a75f035a18c7b082f21483a36f319a917dacb3d7988ce8de3381040e83')
BASE = '523c21f99fefdff1cc092b1761efbad7b5191bb3'
R1 = '961b74239011ce9e92a79d49a9645a5dc5b0aeef'
SOURCE = '40f8bcd69b4a49ae3f236476fd2989b5e163b48c1396b30166c631f4bea26725'
CANDIDATE = '8d3b4dc5136578d45e5c264f1436ccfdeb469affbcbda551e08b3c8c9242b472'
CONFIG = 'b0e55dc8d416a215434a6466bbd4db0f168bac442a22d60a5797f87cbf66cc99'
COMMON = '521b5cca66c7e89e8551295c35196b3c69e0ce8ec8a4e59487b300c7a5af5590'
GIT = ['git', '--no-replace-objects', 'cat-file', 'blob', BASE + ':medharness/fast_core.py']
ALLOWED = {HISTORY, G / 'r1_first00.py', G / 'r1-first00.json', V3.parent / 'combined.jsonl'}
for directory in BATCH:
    ALLOWED.update(directory / f for f in ('batch.json', 'public/index.json', 'requests.jsonl', 'answers.jsonl'))


class Blocked(ValueError):
    pass


def check(ok, code):
    if not ok:
        raise Blocked(code)


def guard(event, args):
    if event == 'subprocess.Popen':
        check(args[1] == GIT, 'only_pinned_git_blob')
    elif event.startswith(('socket.', 'os.fork', 'os.exec', 'os.system', 'fcntl.flock', 'fcntl.lockf')):
        raise Blocked('offline_only')
    elif event == 'import':
        check(args[0].split('.')[0] not in {'torch', 'transformers', 'sglang'}, 'runtime')
    elif event == 'open' and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0])).absolute()
        check(not args[2] & (os.O_APPEND | os.O_CREAT | os.O_TRUNC | os.O_RDWR | os.O_WRONLY), 'read_only')
        if path.is_relative_to(D):
            check(path in ALLOWED or any(path.is_relative_to(ROOT / x) for x in ('medharness', 'configs', 'scripts')),
                  'outside_contract')


if __name__ == '__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize and
          os.environ.get('CUDA_VISIBLE_DEVICES') == '' and os.environ.get('HF_HUB_OFFLINE') == '1'
          and os.environ.get('TRANSFORMERS_OFFLINE') == '1', 'offline_environment')
    sys.addaudithook(guard)

sys.path.insert(0, str(ROOT))
from copy import deepcopy
from dataclasses import dataclass
from medharness import cli, export, fast_core as compact, pipeline
from jsonschema import Draft202012Validator


def wire(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pin(obj):
    return sha(wire(obj))


def read(path, expected):
    check(path in ALLOWED and path.resolve() == path and path.is_file(), 'path')
    data = path.read_bytes()
    check(sha(data) == expected, 'file_hash')
    return data


def sources():
    names = 'pipeline fast_evidence fast_whole export full_writer _writer_contract primary relevance registry index prompts corpus cli'
    files = [f'medharness/{k}.py' for k in names.split()] + ['configs/fast_v3.toml']
    check(sha(json.dumps({p: sha((ROOT / p).read_bytes()) for p in files}, sort_keys=True).encode()) == COMMON,
          'shared_source')
    check(all(Path(m.__file__).resolve().parent == ROOT / 'medharness' for m in
              (cli, export, pipeline, compact, compact.evidence, compact.p)), 'foreign_import')
    check(sha(Path(compact.__file__).read_bytes()) == CANDIDATE and
          sha((ROOT / 'configs/fast_r1.toml').read_bytes()) == CONFIG, 'r1_source')
    src = subprocess.check_output(GIT, cwd=ROOT, env=dict(PATH='/usr/bin:/bin', GIT_NO_LAZY_FETCH='1',
                                                      GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0'))
    check(sha(src) == SOURCE, 'v3_source')
    original = ModuleType('medharness._clinical_v3')
    original.__package__ = 'medharness'
    exec(compile(src, BASE + ':medharness/fast_core.py', 'exec'), vars(original))
    old, new = [cli.load_config(ROOT / 'configs' / f'fast_{k}.toml') for k in ('v3', 'r1')]
    copy = deepcopy(new)
    check(copy.pop('name') == 'competition-fast-r1' and copy['fast'].pop('reader_compact') is True and
          copy == {k: v for k, v in old.items() if k != 'name'} and
          old['fast'] == dict(enabled=True, admission='qwen', whole='keyed', reader_overlap='result_first')
          and original.State is compact.State is pipeline.State and original.CAP == compact.CAP,
          'config_drift')
    return original, old, new


def controls(blob):
    # Read only the authenticated four control arrays and their line/trace hashes.
    # No eligibility keys, other rows, or previous admission decisions are inputs.
    pos = blob.index(b'"questions":[') + len(b'"questions":[')
    result = []
    for qid in IDS:
        end = blob.index(b'"control":[', pos)
        head = blob[pos:end]
        check(head.count(b'"qid":') == 1 and b'"qid":"' + qid.encode() + b'"' in head, 'control_slot')
        def field(key):
            value, = re.findall(b'"' + key + b'":"([0-9a-f]{64})"', head)
            return value.decode()
        start = end + len(b'"control":')
        pos = blob.index(b']', start) + 1
        rows = json.loads(blob[start:pos])
        check([x['stage'] for x in rows] == list(TAGS) and
              all(list(x) == ['ticket', 'stage', 'request_sha256', 'value_sha256'] for x in rows), 'control_order')
        result.append((rows, field(b'baseline_sha256'), field(b'trace_sha256')))
    check(len({r['ticket'] for rows, _, _ in result for r in rows}) == 24, 'duplicate_ticket')
    return result


class Archive:
    """Open just the externally pinned ticket IDs. Never scan the public directory."""
    def __init__(self, path, wanted, trace_ids):
        self.path = path
        meta = json.loads(read(path / 'batch.json', BATCH[path]))  # sealed batch metadata only
        self.batch = meta['batch']
        check(meta['public']['complete'] and meta['admission'] == 'qwen' and meta['ids'][:len(trace_ids)] == list(trace_ids),
              'batch_identity')
        index = read(path / 'public/index.json', meta['public']['index_sha256'])
        self.traces, self.entries = {}, {}
        for match in re.finditer(rb'\{[^{}]+\}', index):
            item = match.group()
            if any(b'"ticket":"' + ticket.encode() + b'"' in item for ticket in wanted):
                t = json.loads(item)
                check(t['ticket'] not in self.entries and t['batch'] == self.batch, 'ticket_collision')
                self.entries[t['ticket']] = t
            elif b'"state_known"' in item and any(b'"qid":"' + q.encode() + b'"' in item for q in trace_ids):
                t = json.loads(item)
                check(t['state_known'] and t['qid'] not in self.traces, 'trace_unavailable')
                self.traces[t['qid']] = t['sha256']
        check(set(self.entries) == wanted and set(self.traces) == set(trace_ids), 'index_coverage')
        self.events = {t['index']: [] for t in self.entries.values()}
        check(len(self.events) == len(wanted), 'index_collision')
        for line in read(path / 'requests.jsonl', meta['digests']['requests.jsonl']).splitlines():
            i = int(re.search(rb'"index":(\d+),', line).group(1))
            if i in self.events:
                self.events[i].append(json.loads(line))
        self.answers_hash = meta['digests']['answers.jsonl']

    def trace(self, qid):
        check(qid in self.traces and qid in IDS, 'not_clinical')
        path = self.path / 'traces' / (qid + '.json')
        ALLOWED.add(path)
        trace = json.loads(read(path, self.traces[qid]))
        check(trace['qid'] == qid, 'trace_qid')
        return trace

    def call(self, qid, rec, ordinal):
        t = self.entries[rec['ticket']]
        i = t['index']
        check(t['ticket'] == self.batch + '-' + str(i) and t['qid'] == qid and qid in IDS
              and type(i) is int and i > 0 and t['ordinal'] == ordinal and t['tag'] == 'fast_' + rec['stage']
              and t['model'] == compact.p.QWEN and all(t[k] is True for k in
                  ('dispatched', 'replayable', 'request_known', 'usage_known'))
              and t['request_sha256'] == rec['request_sha256'] and t['value_sha256'] == rec['value_sha256'],
              'ticket_binding')
        ledger = self.events[i]
        check([e['event'] for e in ledger] == ['submit', 'dispatch', 'finish'] and
              all(all(e[k] == t[k] for k in ('batch', 'index', 'qid', 'ordinal', 'tag', 'model', 'request_sha256'))
                  for e in ledger), 'ledger')
        finish = ledger[-1]
        check(finish['status'] == 200 and not finish['error'] and finish['finish'] == 'stop', 'unclean_receipt')
        req = self.path / 'public' / f'{i:05d}.request'
        val = req.with_suffix('.json')
        ALLOWED.update([req, val])
        raw = read(req, rec['request_sha256'])
        value = json.loads(read(val, rec['value_sha256']))
        return dict(**rec, raw=raw, response=dict(prompt=finish['prompt'], completion=finish['completion'],
                                                  finish='stop', value=value))


def initial(trace):
    """Prove the retrieval part of the cut. No terminal cards/answers are copied."""
    qid = trace['qid']
    events = trace['events']
    check(qid in IDS and [e['stage'] for e in events[:5]] ==
          ['fast_plan', 'retrieve', 'fast_frontier', 'fast_screen', 'fast_window'] and
          sum(e['stage'] == 'retrieve' for e in events) == len(trace['rounds']) == 1, 'not_single_round')
    r, docs = events[1], trace['docs']
    check(r['round'] == 0 and r['tag'] == 'initial' and r['new_docs'] == r['total_docs'] == len(docs) > 0
          and wire(trace['rounds']) == wire([dict(tag='initial', queries=r['queries'])]), 'initial_counts')
    seen = set()
    for k, d in docs.items():
        check(k == d['key'] and list(d) == ['key', 'pmid', 'pmcid', 'doi', 'title', 'abstract', 'year', 'journal',
                                             'authors', 'pub_types', 'rrf', 'rounds', 'passages']
              and list(d['rounds']) == ['0'] and type(d['rrf']) is float and d['rrf'] > 0 and
              d['rounds']['0'] > 0, 'late_doc_or_missing_rrf')
        for pid, part in d['passages'].items():
            check(pid and pid not in seen and list(part) == ['section', 'kind', 'text'], 'passage_identity')
            seen.add(pid)
    ranked = sorted(docs, key=lambda k: (-docs[k]['rounds']['0'], k))[:30]
    check(wire(r['top']) == wire([[k, round(docs[k]['rounds']['0'], 4)] for k in ranked]) and
          len(r['rerank']['keys']) == len(r['rerank']['logits']) and set(r['rerank']['keys']) <= docs.keys(),
          'initial_ranking')
    # Complete fields, including original insertion order, from the single actual V2 retrieval.
    return wire(vars(pipeline.State(qid, trace['question'], plan=trace['plan'], docs=docs,
                                    rounds=trace['rounds'], events=events[:2])))


def events_equal(actual, expected, calls, incremental=False):
    check(len(actual) == len(expected), 'event_count')
    i = 0
    for event, recorded in zip(actual, expected, strict=True):
        e = deepcopy(event)
        tag = recorded['stage']
        check(e['stage'] == tag, 'event_order')
        e['seconds'] = recorded['seconds']
        if 'attempt' in e:
            call = calls[i]
            check(tag == 'fast_' + call['stage'] and recorded['usage']['ticket'] == call['ticket'] and
                  e['attempt']['outcome'] == 'ok' and e['attempt']['request_sha256'] == call['request_sha256'],
                  'trace_receipt')
            for key in ('attempt', 'usage'):
                e[key]['seconds'] = recorded[key]['seconds']
            e['usage']['ticket'] = call['ticket']
            if incremental:
                e['origin'] = 'prefix' if i < 3 else 'suffix'
            i += 1
        if tag == 'fast_summary':
            e['wall_seconds'] = recorded['wall_seconds']
        if tag in ('fast_bind', 'fast_summary') and 'reader_overlap' not in recorded:
            check(not incremental and e.pop('reader_overlap') == 'result_first' and not e.pop('normalized', []),
                  'passive_diagnostic')
        check(wire(e) == wire(recorded), 'event_drift:' + tag)
    check(i == len(calls), 'receipt_count')


class OnlyInitial:
    spans_of = pipeline.Harness.spans_of

    def __init__(self, cfg, snapshot):
        self.cfg = deepcopy(cfg)
        self.snapshot = snapshot
        self.live = None

    def retrieve(self, s, queries, tag, rrf_k=60):
        data = json.loads(self.snapshot)
        check(self.live is None and not s.docs and not s.rounds and not s.spans and not s.answer and not s.done
              and not s.evidence and tag == 'initial' and rrf_k == 60 and (s.qid, s.question) == (data['qid'], data['question'])
              and wire(s.plan) == wire(data['plan']) and len(s.events) == 1 and
              wire([dict(tag=tag, queries=queries)]) == wire(data['rounds']), 'not_exact_initial')
        s.docs = data['docs']
        s.rounds = data['rounds']
        s.events.append(data['events'][1])
        self.live = s


def historical(core, cfg, snapshot, trace, calls, line, incremental):
    check(len(calls) == 6 and [r['stage'] for r in calls] == list(TAGS), 'v3_order')
    env = OnlyInitial(cfg, snapshot)
    received = []
    def replay(stage, raw):
        rec = calls[len(received)]
        check(stage == rec['stage'] and raw == rec['raw'] and sha(raw) == rec['request_sha256'], 'v3_wire')
        received.append(stage)
        return deepcopy(rec['response'])
    s = core.run(env, trace['qid'], trace['question'], backend=replay)
    check(s is env.live and received == list(TAGS), 'truncated_control')
    target = deepcopy(trace['events'])
    if incremental:
        e = target[1]
        check(e.pop('historical') is True and e.pop('original_seconds') == s.events[1]['seconds'], 'retrieval_origin')
        check(trace['rounds'] == s.rounds and list(trace['rounds'][0]) == ['queries', 'tag'], 'incremental_round')
    else:
        check(wire(s.rounds) == wire(trace['rounds']), 'original_round')
    events_equal(s.events, target, calls, incremental)
    for k, v in vars(s).items():
        if k not in ('events', 'rounds'):
            check(wire(v) == wire(trace[k]), 'history_state:' + k)
    s.events = trace['events']
    check(s.cost() == trace['cost'] and not export.verbatim_issues(s), 'historical_accounting')
    meta = json.loads(line)['metadata']
    args = meta['team_id'], meta['submission_id']
    actual = export.render(s, *args, 'record_id') if s.answer else export.empty_row(s.qid, s.question, *args)
    check(wire(actual) + b'\n' == line, 'export_bytes')


class AtReader(BaseException):
    pass


@dataclass(frozen=True)
class Boundary:
    initial: bytes                  # ordered State just after retrieval
    before_read: bytes              # ordered State after original window, no Read attempt/result
    prefix: tuple                    # two canonical private public-response envelopes, never old Reader
    treatment: bytes
    receipt: dict


def fork(cfg, snapshot, prefix, first_events):
    """No reference to the V3 suffix or to either expected Reader packet is accepted here."""
    check(len(prefix) == 2 and [r['stage'] for r in prefix] == ['plan', 'screen'] and len(first_events) == 5,
          'prefix_only')
    env = OnlyInitial(cfg, snapshot)
    seen = []
    data = json.loads(snapshot)
    def backend(stage, raw):
        if len(seen) < 2:
            rec = prefix[len(seen)]
            check(stage == rec['stage'] and raw == rec['raw'] and sha(raw) == rec['request_sha256'], 'prefix_bytes')
            seen.append(stage)
            return deepcopy(rec['response'])
        check(stage == 'read' and len(seen) == 2 and env.live is not None, 'read_barrier')
        s = env.live
        events_equal(s.events, first_events, prefix)
        check(not s.answer and not s.done and not first_events[4]['supplement'] and
              list(s.spans) == s.evidence == list(first_events[4]['visible'].values()), 'boundary_state')
        # Copy inside the callback: Budget.finally logs the aborted attempt on unwind.
        state = dict(vars(s), events=first_events)
        before = wire(state)
        check(wire(dict(state, events=first_events[:2], spans={}, evidence=[])) == snapshot, 'initial_state_drift')
        raise AtReader(raw, before)
    try:
        compact.run(env, data['qid'], data['question'], backend=backend)
    except AtReader as stop:
        return stop.args
    raise Blocked('missing_read_barrier')


def compare(old, new, before):
    obj, state = json.loads(old), json.loads(before)
    tail = '\nReturn at most eight observations. ' + compact.GAP
    check(obj['messages'][0]['content'] == compact.READ + tail, 'system_control')
    obj['messages'][0]['content'] = compact.READ_COMPACT + tail
    schema = obj['response_format']['json_schema']['schema']
    item = schema['properties']['observations']['items']
    for k in ('outcome', 'comparison'):
        check(item['properties'].pop(k) == {'type': 'string'}, 'schema_control')
        item['required'].remove(k)
    check(item['additionalProperties'] is False and item['required'] == list(item['properties']) ==
          ['facet', 'result', 'context', 'text'], 'schema_order')
    Draft202012Validator.check_schema(schema)
    check(wire(obj) == new and new != old, 'r1_scope')
    payload = obj['messages'][1]['content']
    u = json.loads(payload)
    window = state['events'][4]
    aliases = window['visible']
    check(u['question'] == state['question'] and list(aliases) == [f'S{i+1}' for i in range(len(aliases))]
          and all(item['properties'][k]['items']['enum'] == list(aliases) for k in ('result', 'context')),
          'alias_schema')
    labels = []
    for key, report in zip(window['keys'], u['reports'], strict=True):
        d = state['docs'][key]
        check(report['record_id'] == export.record_id(d) and report['title'] == d['title'] and
              report['year'] == d['year'], 'source_identity')
        points = pipeline.Harness.spans_of(None, d)
        points = {sp['id']: sp for sp in points}
        ids = []
        for label, pair in report['lines'].items():
            sid = aliases[label]
            sp = state['spans'][sid]
            check(sp['id'] == sid and sp['key'] == key and wire(points[sid]) == wire(sp)
                  and pair == [sp['section'], sp['text']], 'source_bytes')
            ids.append(sid)
            labels.append(label)
        check(ids == [sid for sid in points if sid in set(ids)], 'source_order')
    check(labels == list(aliases) and list(aliases.values()) == state['evidence'] == list(state['spans']), 'old_addresses')
    size = sum(len(m['content'].encode()) for m in obj['messages'])
    check(obj['max_tokens'] == 1088 and size + 1088 + 2048 <= 32768, 'context_cap')
    return dict(docs=len(state['docs']), reports=len(u['reports']), lines=len(aliases), messages=size,
                wire_old=len(old), wire_new=len(new), remaining=32768-size-1088-2048,
                control=sha(old), new=sha(new), payload=sha(payload.encode()))


def verify_cut(cut, expected_seal):
    """Check a private in-memory cut against an independently held per-slot receipt pin."""
    record = dict(cut.receipt)
    check(record.pop('seal') == expected_seal == pin(record), 'seal')
    check(sha(cut.initial) == record['initial_sha256'] and sha(cut.before_read) == record['before_read_sha256']
          and sha(cut.treatment) == record['new'] and record['new'] != record['control'] and
          len(cut.prefix) == 2 and [sha(p) for p in cut.prefix] == record['prefix_sha256'], 'cut_bytes')
    first, before = json.loads(cut.initial), json.loads(cut.before_read)
    check(wire(vars(pipeline.State(**first))) == cut.initial and
          wire(vars(pipeline.State(**before))) == cut.before_read and
          first['qid'] == before['qid'] == IDS[record['slot'] - 1] and len(first['rounds']) == 1 and
          not before['answer'] and not before['done'] and not first['spans'] and not first['evidence'], 'state_cut')
    check([e['stage'] for e in before['events']] == ['fast_plan', 'retrieve', 'fast_frontier', 'fast_screen', 'fast_window']
          and wire(dict(before, events=before['events'][:2], evidence=[], spans={})) == cut.initial,
          'unrelated_before_read')
    for i, raw in enumerate(cut.prefix):
        row = json.loads(raw)
        ev = before['events'][0 if i == 0 else 3]
        response = row.pop('response')
        check(row == record['v3_receipts'][i] and row['stage'] == TAGS[i] and row['ticket'] == ev['usage']['ticket']
              and row['request_sha256'] == ev['attempt']['request_sha256'] and
              wire(response['value']) == wire(ev['result']) and
              all(response[k] == ev['usage'][k] for k in ('prompt', 'completion', 'finish')), 'prefix_correspondence')
    return True


def audit():
    read(G / 'r1_first00.py', EXTERNAL[0])  # external anchor, never executed
    ext = json.loads(read(G / 'r1-first00.json', EXTERNAL[1]))
    core, cfg, treatment = sources()
    refs = controls(read(HISTORY, CONTROLS))
    # A1/A2: three original V2 tickets and three genuine incremental V3 tickets.
    # A3/A4: six original tickets each. Never open superseded V2 suffixes.
    wanted = {V2: set(), V3: set()}
    for i, (rows, _, _) in enumerate(refs):
        for j, row in enumerate(rows):
            wanted[V3 if i < 2 and j >= 3 else V2].add(row['ticket'])
    check(len(wanted[V2]) == 18 and len(wanted[V3]) == 6, 'origin_count')
    archives = {V2: Archive(V2, wanted[V2], IDS), V3: Archive(V3, wanted[V3], IDS[:2])}
    lines = read(V3.parent / 'combined.jsonl', COMBINED).splitlines(keepends=True)[:4]
    exported = read(V3 / 'answers.jsonl', archives[V3].answers_hash).splitlines(keepends=True)[:2]
    exported += read(V2 / 'answers.jsonl', archives[V2].answers_hash).splitlines(keepends=True)[2:4]
    check(lines == exported, 'merged_lines')
    cuts = {}
    for i, (qid, ref, line, outside) in enumerate(zip(IDS, refs, lines, ext['items'], strict=True)):
        rows, line_sha, trace_sha = ref
        source = archives[V3 if i < 2 else V2]
        check(line_sha == sha(line) and source.traces[qid] == trace_sha, 'lineage')
        trace = archives[V2].trace(qid)
        snapshot = initial(trace)
        final = source.trace(qid) if i < 2 else trace
        calls = []
        for j, r in enumerate(rows):
            inc = i < 2 and j >= 3
            calls.append(archives[V3 if inc else V2].call(qid, r, j - 2 if inc else j + 1))
        historical(core, cfg, snapshot, final, calls, line, i < 2)
        # The R1 cut only receives first-round state and the two actual old replies.
        new, before = fork(treatment, snapshot, deepcopy(calls[:2]), deepcopy(trace['events'][:5]))
        stats = compare(calls[2]['raw'], new, before)
        expected = dict(slot=i+1, trace=archives[V2].traces[qid], plan=rows[0]['request_sha256'],
                        screen=rows[1]['request_sha256'], **stats)
        check(expected == outside, 'independent_boundary_drift')
        state = json.loads(before)
        check(wire(state['spans']) == wire(trace['spans']) and state['evidence'] == trace['evidence'], 'window_trace')
        prefix = tuple(wire(dict(ticket=r['ticket'], stage=r['stage'], request_sha256=r['request_sha256'],
                                 value_sha256=r['value_sha256'], response=r['response'])) for r in calls[:2])
        record = dict(**expected, original_trace_sha256=trace_sha, export_lf_sha256=line_sha,
                      v3_receipts=rows, v3_receipts_sha256=pin(rows), initial_sha256=sha(snapshot),
                      before_read_sha256=sha(before), prefix_sha256=[sha(r) for r in prefix],
                      doc_order_sha256=pin(list(state['docs'])), ordered_docs_sha256=pin(state['docs']),
                      ordered_addresses_sha256=pin(list(state['events'][4]['visible'].items())),
                      source_spans_sha256=pin(state['spans']), rounds=1, first_read_reply=False,
                      increment_round_field_order_differs=i < 2, reusable=2, invalidated=4)
        cuts[qid] = Boundary(snapshot, before, prefix, new, dict(record, seal=pin(record)))
        verify_cut(cuts[qid], pin(record))
    report = dict(scope='DevA_clinical_slots_1_to_4_only', base=BASE, candidate=R1, v3_core=SOURCE, r1_core=CANDIDATE,
                  common=COMMON, config=CONFIG, script=sha(Path(__file__).read_bytes()), external=EXTERNAL,
                  v2_batch=BATCH[V2], v3_batch=BATCH[V3], controls=CONTROLS, combined=COMBINED,
                  v3_execution_ok=False, historical_controls=24, historical_exports=4, first_difference='read',
                  reusable=8, invalidated=16, candidate_read_replies=0, new_calls=0, fresh_retrievals=0,
                  future_expansion='new Reader decision and actual retrieval only; never copy a historical suffix',
                  authorized=False, quality=None, cold_wall=None, slots=[v.receipt for v in cuts.values()])
    return dict(report, epoch=pin(report)), cuts


if __name__ == '__main__':
    try:
        report, _ = audit()
        print(wire(report).decode())
    except Exception as exc:
        print(wire(dict(blocked=True, authorized=False,
                        reason=str(exc) if isinstance(exc, Blocked) else type(exc).__name__)).decode())
        raise SystemExit(2)
