"""Fixed clinical R2 oracle, ending at the Writer request. No backend or search fallback."""
import hashlib, json, os, sys
from copy import deepcopy
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT.parent
ARCH = D / 'fast-reader-r2-06/once-r2-clinical-4'
PARENT = 'c871718349dbe4b77feac127f8a0a83be2fcbf5d'
ORACLE = '9cffb711844ad7b88fa6087e0a77b5f183395a67d0861615753e0d39753019b1'
FINAL = 'f55edb4267a94ab50b2ffaee52745238ddd2796db5b5ba52953cbbe00865255c'
INDEX = 'c910b502300f2eb3e236fba1e9e913120f710cd0870c798c345864c0cdb36074'
COMBINED = '08a35348dcaf93984451054db8df9bb0acebdf946c2a68dfa8f67c0c7115fe0b'
LEDGER = '81a846b31b4c6015d3ef23a0dcf91b4462d0e8bcf922989329e9848c3dd10c8f'


def locked(path, expected):
    b = path.read_bytes()
    if path.resolve() != path or hashlib.sha256(b).hexdigest() != expected:
        raise ValueError('pin')
    return b


locked(ROOT / 'medharness/fast_core.py', 'e8b62be6de66b095f7e49c008e1eddbcad55efd222ad6393a0819d13fb5f8efc')
locked(ROOT / 'configs/fast_r2.toml', '01681aacef214858c1aeadacc8a23d8316c514569e098b32d9c118ca38b9bf1a')
helper = D / 'fast-reader-r1-04/scripts/fast_r1_cut_04.py'
raw_helper = locked(helper, 'e6799c5a2ae247120ea6119c5e26c091d4a7dd6365eee659ec304b6c37427a1d')
saved = sys.path[:]
try:
    sys.path.insert(0, str(ROOT))
    from medharness import cli, export, fast_core as r2, pipeline
    r = module_from_spec(spec_from_file_location('_receipt_helpers', helper))
    exec(compile(raw_helper, str(helper), 'exec'), vars(r))
finally:
    sys.path[:] = saved
check, wire, pin, sha, IDS = r.check, r.wire, r.pin, r.sha, r.IDS
OnlyInitial = r.OnlyInitial


def events_equal(actual, expected, calls):
    check(len(calls) == 3 and len(actual) == 7, 'prefix_events')
    for idx, rec in zip((0, 3, 5), calls, strict=True):
        usage = actual[idx]['usage']
        check(usage.get('ticket', rec['ticket']) == rec['ticket'] and
              all(usage[k] == rec['response'][k] for k in ('prompt', 'completion', 'finish')) and
              wire(actual[idx]['result']) == wire(rec['response']['value']), 'response_binding')
    r.events_equal(actual, expected, calls)
    return True

check(r.compact is r2 and all(Path(x.__file__).resolve().parent == ROOT / 'medharness'
      for x in (r2, cli, pipeline, export, r2.evidence, r2.p)), 'wrong_tree')


@dataclass(frozen=True)
class Boundary:
    initial: bytes
    before_read: bytes
    before_write: bytes
    prefix: tuple
    treatment: bytes
    receipt: dict


def replay_prefix(cut):
    rows = [json.loads(b) for b in cut.prefix]
    check(len(rows) == 3 and [x['stage'] for x in rows] == ['plan', 'screen', 'read'] and
          [sha(b) for b in cut.prefix] == cut.receipt['prefix_sha256'], 'prefix')
    def replay(stage, raw):
        check(bool(rows), 'prefix_spent')
        x = rows.pop(0)
        if stage != x['stage'] or sha(raw) != x['request_sha256']:
            rows.clear()
            raise r.Blocked('prefix_wire')
        return x['response']
    return replay


def check_before_write(cut, state):
    check(sha(cut.before_write) == cut.receipt['before_write_sha256'], 'writer_state_pin')
    expected = json.loads(cut.before_write)
    events_equal(state.events, expected['events'], [json.loads(p) for p in cut.prefix])
    check(wire(dict(vars(state), events=expected['events'])) == cut.before_write, 'writer_state')
    return True


def verify_cut(cut, expected_seal):
    rec = dict(cut.receipt)
    check(rec.pop('seal') == expected_seal == pin(rec), 'seal')
    check(sha(cut.initial) == rec['initial_sha256'] and sha(cut.before_read) == rec['before_read_sha256'] and
          sha(cut.treatment) == rec['new'] and rec['rounds'] == 1, 'boundary_bytes')
    replay_prefix(cut)
    s = pipeline.State(**json.loads(cut.before_write))
    check([e['stage'] for e in s.events] == r_stages and not s.answer and not s.done and len(s.rounds) == 1
          and wire(dict(vars(s), events=s.events[:5])) == cut.before_read and
          wire(dict(vars(s), events=s.events[:2], spans={}, evidence=[])) == cut.initial, 'boundary_order')
    return check_before_write(cut, s)


r_stages = ['fast_plan', 'retrieve', 'fast_frontier', 'fast_screen', 'fast_window', 'fast_read', 'fast_bind']


def capture(core, cfg, snapshot, first_events, prefix):
    """The only responses available are the three origin-checked public receipts."""
    env = OnlyInitial(cfg, snapshot)
    data = json.loads(snapshot)
    rows = [json.loads(p) for p in prefix]
    check([x['stage'] for x in rows] == ['plan', 'screen', 'read'] and rows[2]['response']['value']['search'] == [],
          'expansion_not_in_scope')
    used = []
    class Stop(BaseException):
        pass
    def backend(stage, raw):
        if len(used) < 3:
            row = rows[len(used)]
            check(stage == row['stage'] and sha(raw) == row['request_sha256'], 'unexpected_wire')
            used.append(stage)
            return deepcopy(row['response'])
        s = env.live
        check(stage == 'write' and [e['stage'] for e in s.events] == r_stages and len(s.rounds) == 1 and
              not s.answer and not s.done, 'first_writer_only')
        r.events_equal(s.events[:5], first_events, rows[:2])
        before = wire(dict(vars(s), events=first_events))
        # No later trace is read. Only unobservable clocks are normalized, never usage or decisions.
        read, bind = deepcopy(s.events[5:])
        read['seconds'] = read['attempt']['seconds'] = read['usage']['seconds'] = bind['seconds'] = 0.0
        read['usage']['ticket'] = rows[2]['ticket']
        check(wire(read['result']) == wire(rows[2]['response']['value']) and not bind['supplement'], 'binding')
        events = [*first_events, read, bind]
        events_equal(s.events, events, rows)
        raise Stop(before, wire(dict(vars(s), events=events)), raw)
    try:
        core.run(env, data['qid'], data['question'], backend=backend)
    except Stop as stop:
        return stop.args
    raise r.Blocked('no_writer_cut')


def _account():
    f = locked(ARCH / 'final.json', FINAL).decode()
    # No auxiliary launch files. The combined output remains opaque, including all text.
    def field(name):
        marker = '"' + name + '":'
        return json.JSONDecoder().raw_decode(f, f.index(marker) + len(marker))[0]
    result = field('result')
    check(field('execution_ok') is False and field('first_failure')['phase'] == 'post_idle_0' and
          result['complete'] and result['reconciled'] and not result['needs_expansion'] and result['new_calls'] == 16
          and result['replayed'] == 8 and not result['unknown_usage'], 'final')
    lines = locked(ARCH / 'combined.jsonl', COMBINED).splitlines(keepends=True)
    index = json.loads(locked(ARCH / 'batch/public/index.json', INDEX))
    events = [json.loads(l) for l in locked(ARCH / 'batch/requests.jsonl', LEDGER).splitlines()]
    check(len(index['tickets']) == 16 and len(events) == 48 and len(lines) == 4, 'count')
    groups = {}
    for i, (qid, slot, line) in enumerate(zip(IDS, result['slots'], lines, strict=True), 1):
        check(slot['slot'] == i and slot['line_sha256'] == sha(line) and slot['prefix'] == 2, 'origin')
        rows = []
        for j, (stage, cost) in enumerate(zip(('read','write','local','whole'), slot['stages'], strict=True), 1):
            n = (i-1)*4 + j
            t = index['tickets'][n-1]
            ledger = [e for e in events if e['index'] == n]
            check(t['qid'] == qid and t['batch'] == index['batch'] and t['index'] == n and t['ordinal'] == j
                  and t['ticket'] == f"{index['batch']}-{n}" and t['tag'] == 'fast_' + stage and t['model'] == r2.p.QWEN
                  and t['replayable'] and t['dispatched'] and t['usage_known'] and t['request_known']
                  and [e['event'] for e in ledger] == ['submit','dispatch','finish'] and all(e[k] == t[k] for e in ledger
                  for k in ('batch','qid','tag','model','ordinal','request_sha256')), 'ticket')
            end = ledger[-1]
            check(cost['tag'] == stage and not end['error'] and end['finish'] == 'stop' and end['status'] == 200
                  and all(t[k] == cost[k] for k in ('request_sha256','value_sha256'))
                  and all(cost[k] == end[k] for k in ('prompt','completion')), 'usage')
            rows.append(dict(ticket=t['ticket'], stage=stage, request_sha256=t['request_sha256'],
                             value_sha256=t['value_sha256'], prompt=end['prompt'], completion=end['completion']))
        groups[qid] = rows
    return groups, result


def usage(rows):
    return {k:sum(x[k] for x in rows) for k in ('prompt','completion')}


def control():
    names = 'pipeline fast_evidence fast_whole export full_writer _writer_contract primary relevance registry index prompts corpus cli'
    paths = [f'medharness/{n}.py' for n in names.split()] + ['configs/fast_v3.toml']
    check(sha(json.dumps({p:sha((ROOT/p).read_bytes()) for p in paths}, sort_keys=True).encode()) == r.COMMON, 'source')
    cfg = cli.load_config(ROOT / 'configs/fast_r2.toml')
    slots = json.loads(locked(D / 'lean-cut-04-1224/r2-cut-04.json', ORACLE))['slots']
    archive = r.Archive(r.V2, {t['ticket'] for s in slots for t in s['v3_receipts'][:2]}, IDS)
    groups, result = _account()
    cuts, reused = {}, []
    for i,(qid,slot) in enumerate(zip(IDS,slots,strict=True),1):
        trace = r.V2/'traces'/(qid+'.json')
        check(slot['trace'] == archive.traces[qid] and slot['slot'] == i, 'trace')
        raw = locked(trace, slot['trace'])
        header = json.loads(raw.split(b',"spans":',1)[0] + b'}')
        events = json.loads(b'[' + raw.split(b',"events":[',1)[1].split(b',{"stage":"fast_read",',1)[0] + b']')
        initial = r.initial(dict(header, events=events))
        check(sha(initial) == slot['initial_sha256'] and header['qid'] == qid, 'initial')
        calls = [archive.call(qid,t,j) for j,t in enumerate(slot['v3_receipts'][:2],1)]
        prefix = tuple(wire(dict(ticket=x['ticket'],stage=x['stage'],request_sha256=x['request_sha256'],
                                 value_sha256=x['value_sha256'],response=x['response'])) for x in calls)
        check([sha(p) for p in prefix] == slot['prefix_sha256'], 'historical_prefix')
        reused.extend(x['response'] for x in calls)
        read, writer = groups[qid][:2]
        check(read['request_sha256'] == slot['new'], 'read_identity')
        n = (i-1)*4 + 1
        value = json.loads(locked(ARCH / f'batch/public/{n:05d}.json', read['value_sha256']))
        entry = {k:read[k] for k in ('ticket','stage','request_sha256','value_sha256')}
        prefix += (wire(dict(**entry, response=dict(prompt=read['prompt'],completion=read['completion'],finish='stop',value=value))),)
        before, state, old = capture(r2, cfg, initial, events, prefix)
        check(sha(before) == slot['before_read_sha256'] and old == locked(
            ARCH / f'batch/public/{n+1:05d}.request', writer['request_sha256']), 'control_drift')
        rec = dict(slot=i, rounds=1, control=sha(old), new=sha(old), initial_sha256=sha(initial),
                   before_read_sha256=sha(before), before_write_sha256=sha(state), prefix_sha256=[sha(p) for p in prefix],
                   read=read['request_sha256'], no_search=True, suffix_usage=usage(groups[qid][1:]),
                   suffix_receipt_sha256=pin(groups[qid][1:]), oracle_seal=slot['seal'], mode='control_only')
        cuts[qid] = Boundary(initial,before,state,prefix,old,dict(rec,seal=pin(rec)))
        verify_cut(cuts[qid],pin(rec))
    check(usage(reused) == result['reused_usage'] and usage([x for v in groups.values() for x in v]) == result['known_usage'],
          'totals')
    report = dict(parent=PARENT, oracle=ORACLE, final=FINAL, index=INDEX, combined=COMBINED, ledger=LEDGER,
                  source=sha(Path(__file__).read_bytes()), slots=[c.receipt for c in cuts.values()],
                  original_execution_ok=False, failure='post_idle_0', prior_usage=usage(reused),
                  read_usage=usage([v[0] for v in groups.values()]), suffix_usage=usage([x for v in groups.values() for x in v[1:]]),
                  mode='control_only', writer_replies=0, fresh_calls=0, authorized=False)
    return dict(report,epoch=pin(report)), cuts


if __name__ == '__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and os.getenv('CUDA_VISIBLE_DEVICES') == ''
          and os.getenv('HF_HUB_OFFLINE') == os.getenv('TRANSFORMERS_OFFLINE') == '1', 'offline_environment')
    permitted = {D / 'lean-cut-04-1224/r2-cut-04.json', ARCH/'final.json', ARCH/'combined.jsonl',
                 ARCH/'batch/public/index.json', ARCH/'batch/requests.jsonl'}
    permitted.update(ARCH/f'batch/public/{n:05d}.json' for n in (1,5,9,13))
    permitted.update(ARCH/f'batch/public/{n:05d}.request' for n in (2,6,10,14))
    permitted.update(r.V2/'traces'/(qid+'.json') for qid in IDS)
    def guard(event, args):
        if event == 'open' and isinstance(args[0], (str, bytes)):
            path = Path(os.fsdecode(args[0])).absolute()
            if path in permitted or path.is_relative_to(ROOT):
                check(not args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND), 'read_only')
                return
            if path.is_relative_to(D):
                check(path.is_relative_to(r.V2) and path in r.ALLOWED and path.name != 'answers.jsonl', 'outside_control')
        check(not event.startswith('subprocess.'), 'offline_only')
        r.guard(event, args)
    sys.addaudithook(guard)
    print(wire(control()[0]).decode())
