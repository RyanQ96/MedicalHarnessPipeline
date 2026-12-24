"""Four clinical R2 -> Warrant first-Reader wire proofs. No Reader reply, index or client.

The only expansion path is an out-of-band batch stop. The coordinator must
propagate that stop across all workers; it is not a per-question abstention.
"""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sys
import tomllib
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
PARENT_ROOT = ROOT.parent / 'lean-cut-04-1224/r2'
BASE_SCRIPT = '4a6b7601cbfa5918bdefd6398adbc4cef4e87d8b85df4e20fee91b642060bdc9'
BASE_REPORT = '9cffb711844ad7b88fa6087e0a77b5f183395a67d0861615753e0d39753019b1'
PARENT = 'c871718349dbe4b77feac127f8a0a83be2fcbf5d'
CANDIDATE = 'f8d86db5ec9039088235b4dde43467db7bc26d30'
PIN = ROOT / 'data/local/timing/warrant-pin' / CANDIDATE
BLOBS = {'medharness/fast_core.py': 'bb4f222f26dce672378d3a783cfb816cef7172036dc78734687fbc83bab35615',
         'configs/fast_reader_warrant.toml': 'bcd15a4548a600d182d41f449f813a3a060f6174bbfb0fa5dbe03d31c1cab864',
         'docs/fast_reader_warrant/SHA256SUMS': '594b0da53d78a2632ed4af78d890537b15d97ae864ff80f894c0a7f8b653be61'}
SYSTEM = '6323316fb907f854a1ffb9ff709bba7283e90b2e51d2ede631a9d9d6de3ddb41'
GAP = '1002c7f5d59717d476fd4ba8a4ef438d0be334dc2b7d8002b857e508e6aae25c'
source = PARENT_ROOT / 'scripts/lean_cut_04.py'
if source.resolve() != source or hashlib.sha256(source.read_bytes()).hexdigest() != BASE_SCRIPT:
    raise ValueError('control_source')
sys.path.insert(0, str(PARENT_ROOT))
try:
    from scripts import lean_cut_04 as base
finally:
    sys.path.pop(0)
check, wire, sha, pin, IDS, r = base.check, base.wire, base.sha, base.pin, base.IDS, base.r
check(Path(base.__file__).resolve() == source and base.R2 == PARENT, 'control_import')
pipeline, export, Boundary = base.pipeline, r.export, base.Boundary
STAGES = ['fast_plan', 'retrieve', 'fast_frontier', 'fast_screen', 'fast_window']


def _load():
    files = {k:base.locked(PIN/k,v) for k,v in BLOBS.items()}
    entries = [line.split() for line in files['docs/fast_reader_warrant/SHA256SUMS'].decode().splitlines()]
    check(len(entries) == 5 and all([v,k] in entries for k,v in list(BLOBS.items())[:2]), 'manifest')
    mod = ModuleType('medharness._clinical_warrant_04')
    mod.__package__ = 'medharness'
    mod.__file__ = str(PIN / 'medharness/fast_core.py')
    exec(compile(files['medharness/fast_core.py'], mod.__file__, 'exec'), vars(mod))
    check(mod.State is pipeline.State and mod.evidence is base.compact.evidence and mod.CAP == base.compact.CAP
          and mod.READ_POINTERS == base.compact.READ_POINTERS and mod.READ_WARRANT.startswith(mod.READ_POINTERS)
          and sha(mod.READ_WARRANT.encode()) == SYSTEM and mod.GAP == base.compact.GAP and sha(mod.GAP.encode()) == GAP,
          'warrant_import')
    cfg = tomllib.loads(files['configs/fast_reader_warrant.toml'].decode())
    check(cfg == dict(extends='fast_r2.toml', name='competition-fast-reader-warrant', fast=dict(reader_warrant=True)), 'config')
    return mod, cfg


compact, _cfg = _load()


def config():
    cfg = base.cli.load_config(PARENT_ROOT / 'configs/fast_r2.toml')
    cfg['name'] = _cfg['name']
    cfg['fast'].update(_cfg['fast'])
    return cfg


_ALLOWED = {Path(__file__).resolve(), source, base.ORACLE/'data/local/timing/r1-cut-04.json',
            r.V2/'batch.json', r.V2/'public/index.json', r.V2/'requests.jsonl', *(PIN/p for p in BLOBS)}
_ALLOWED.update(r.V2/'traces'/(qid+'.json') for qid in IDS)
_ALLOWED.update(r.V2/'public'/f'{n:05d}.{ext}' for n in (1,2,3,4,7,8,10,12) for ext in ('request','json'))
_ALLOWED.update(r.V2/'public'/f'{n:05d}.request' for n in (11,9,15,13))  # only historical V3 comparison bytes
_ALLOWED.update(PARENT_ROOT/'medharness'/(n+'.py') for n in
                'pipeline fast_evidence fast_whole export full_writer _writer_contract primary relevance registry index prompts corpus cli'.split())
_ALLOWED.update(PARENT_ROOT/'configs'/(n+'.toml') for n in
                'fast_r2 fast_v3 fast_v2 fast_v1 s0_q35_rank s0_q35_deep s0_q35 s0'.split())


def guard(event, args):
    if event == 'open' and isinstance(args[0], (str,bytes)):
        path = Path(os.fsdecode(args[0])).absolute()
        check(not args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND), 'read_only')
        if path.is_relative_to(r.D):
            check(path in _ALLOWED, 'outside_cut')
        return
    check(not event.startswith(('subprocess.', 'os.listdir', 'os.scandir')), 'no_process_or_scan')
    r.guard(event, args)


class ExpansionRequired(BaseException):
    """Terminal for the entire batch; never caught by the scientific core's Exception handlers."""
    def __init__(self, state, tag, rrf_k, queries):
        super().__init__('expansion_required_stop_batch')
        self.state, self.tag, self.rrf_k, self.queries = state, tag, rrf_k, list(queries)
        self.request_sha256 = pin(dict(qid=state.qid, tag=tag, rrf_k=rrf_k, queries=self.queries))


class OnlyInitial(base.OnlyInitial):
    def retrieve(self, s, queries, tag, rrf_k=60):
        if tag == 'initial' and self.live is None:
            return super().retrieve(s, queries, tag, rrf_k)
        if not (tag == 'SEARCH_EXPANDED' and rrf_k == 20 and s is self.live and len(s.rounds) == 1
                and len(queries) == 1 and isinstance(queries[0], str) and queries[0].strip()
                and [e['stage'] for e in s.events] == STAGES + ['fast_read','fast_bind']
                and not s.events[-1]['supplement'] and s.events[-2]['attempt']['outcome'] == 'ok'):
            raise InvalidRetrieval('unrecognized_retrieval_stop_batch')
        raise ExpansionRequired(s, tag, rrf_k, queries)


class InvalidRetrieval(BaseException):
    pass


def replay_prefix(cut):
    calls = [json.loads(p) for p in cut.prefix]
    check([x['stage'] for x in calls] == ['plan','screen'] and len({x['ticket'] for x in calls}) == 2 and
          [sha(p) for p in cut.prefix] == cut.receipt['prefix_sha256'], 'prefix_binding')
    def replay(tag, raw):
        check(bool(calls), 'prefix_spent')
        x = calls.pop(0)
        if x['stage'] != tag or sha(raw) != x['request_sha256']:
            calls.clear()
            raise r.Blocked('prefix_wire')
        return x['response']
    return replay


def events_equal(actual, expected, calls):
    check(len(calls) == 2 and [e['stage'] for e in actual] == [e['stage'] for e in expected] == STAGES, 'event_order')
    for i, row in zip((0,3), calls, strict=True):
        e = actual[i]
        check(e['usage'].get('ticket', row['ticket']) == row['ticket'] and wire(e['result']) == wire(row['response']['value'])
              and all(e['usage'][k] == row['response'][k] for k in ('prompt','completion','finish')), 'prefix_receipt')
    r.events_equal(actual, expected, calls)
    return True


def check_before_read(cut, live):
    check(sha(cut.before_read) == cut.receipt['before_read_sha256'], 'state_pin')
    events = json.loads(cut.before_read)['events']
    events_equal(live.events, events, [json.loads(p) for p in cut.prefix])
    check(wire(dict(vars(live), events=events)) == cut.before_read, 'before_read_drift')
    return True


def capture(core, cfg, seed):
    env = OnlyInitial(cfg, seed.initial)
    data = json.loads(seed.initial)
    replay = replay_prefix(seed)
    class AtRead(BaseException):
        pass
    def backend(tag, raw):
        if tag != 'read':
            return replay(tag, raw)
        check_before_read(seed, env.live)
        raise AtRead(wire(dict(vars(env.live), events=json.loads(seed.before_read)['events'])), raw)
    try:
        core.run(env, data['qid'], data['question'], backend=backend)
    except AtRead as stop:
        return stop.args
    raise r.Blocked('no_initial_reader')


def differential(old, new):
    expected = json.loads(old)
    system, user = expected['messages']
    tail = '\nReturn at most eight observations. ' + base.compact.GAP
    check(wire(expected) == old and system == dict(role='system',content=base.compact.READ_POINTERS + tail)
          and user['role'] == 'user' and expected['max_tokens'] == compact.CAP['read'] == 1088, 'r2_wire')
    prior = sum(len(m['content'].encode()) for m in expected['messages'])
    system['content'] = compact.READ_WARRANT + tail
    messages = sum(len(m['content'].encode()) for m in expected['messages'])
    remaining = compact.CONTEXT - messages - 1088 - 2048
    check(wire(expected) == new and messages-prior == 497 and len(new)-len(old) == 503
          and remaining >= 0 and compact.CONTEXT == 32768, 'not_system_only')
    return dict(control=sha(old), new=sha(new), wire_old=len(old), wire_new=len(new), messages=messages,
                remaining=remaining, schema_sha256=pin(expected['response_format']), payload=sha(user['content'].encode()))


def verify_cut(cut, expected_seal):
    rec = cut.receipt
    check(rec['candidate'] == CANDIDATE and rec['system'] == SYSTEM and rec['control'] != rec['new']
          and rec['wire_new'] - rec['wire_old'] == 503 and rec['remaining'] == rec['prior_remaining']-497,
          'not_warrant')
    return base.verify_cut(cut, expected_seal)


def audit():
    prior, controls = base.audit()
    check(sha(wire(prior)+b'\n') == BASE_REPORT, 'r2_control_report')
    cuts = {}
    for qid, rec in zip(IDS,prior['slots'],strict=True):
        seed = controls[qid]
        base.verify_cut(seed, rec['seal'])
        before, raw = capture(compact, config(), seed)
        delta = differential(seed.treatment, raw)
        check(before == seed.before_read and delta['control'] == rec['new'] and delta['wire_old'] == rec['wire_new']
              and delta['payload'] == rec['payload'] and delta['messages'] == rec['messages']+497
              and delta['remaining'] == rec['remaining']-497, 'control_drift')
        row = dict(rec)
        parent_seal = row.pop('seal')
        row.update(delta, candidate=CANDIDATE, system=SYSTEM, gap=GAP, control_seal=parent_seal,
                   prior_remaining=rec['remaining'], qid=qid)
        cut = replace(seed, treatment=raw, receipt=dict(row,seal=pin(row)))
        verify_cut(cut, pin(row))
        cuts[qid] = cut
    check(len({x.receipt[k] for x in cuts.values() for k in ('control','new')}) == 8, 'repeated_wire')
    report = dict(scope='four_clinical_first_reader_only', parent=PARENT, candidate=CANDIDATE, blobs=BLOBS,
                  system=SYSTEM, gap=GAP, control_source=BASE_SCRIPT, control_report=BASE_REPORT,
                  control_epoch=prior['epoch'], source=sha(Path(__file__).read_bytes()), slots=[c.receipt for c in cuts.values()],
                  first_difference='read', reusable=8, invalidated=16, message_delta=497, wire_delta=503,
                  expansion_policy='stop_entire_batch_before_retrieval', candidate_read_replies=0,
                  fresh_calls=0, fresh_retrievals=0, authorized=False)
    return dict(report,epoch=pin(report)), cuts


if __name__ == '__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and os.getenv('CUDA_VISIBLE_DEVICES') == '' and
          os.getenv('HF_HUB_OFFLINE') == os.getenv('TRANSFORMERS_OFFLINE') == '1', 'offline_environment')
    sys.addaudithook(guard)
    print(wire(audit()[0]).decode())
