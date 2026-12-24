"""Clinical Bind reference through Static only. Never open Local/Whole responses.

For an unchanged slot pass only a receipt out; there is no empty or resumable
placeholder for it. The historical failure is retained, not reinterpreted.
"""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
D = ROOT.parent
PARENT_ROOT = D / 'lean-cut-bind-04'
BIND_SOURCE = '7e671ecd8e2d61ab5c31873402cc9cece4fa4de2bec0e245cab1acf8bc2de321'
BIND_REPORT = '8642a7b2dfc806551029f46803472629aa864477f3cd0bee0f406661fdd85742'
ARCH = D / 'fast-bind-06/once-bind-clinical-4'
FINAL = '6574a3bbd13d453fcb6ffcd57ed61a58a2c08c48486679d10a63d5cda7fe5bce'
INDEX = '39ed9d4fe3526417638f3a12e5b688c70de13d35f8af94fa52138692fd41b263'
LEDGER = 'e28656ebdc7c3d81f862161ae93da385b7cb5f3bac03250a42cc67252e193320'
COMBINED = '8367e7c0de4816eaabb33885ec47d60311d1af5e569c2c648c91fad5fe271f3a'
path = PARENT_ROOT / 'scripts/lean_bind_04.py'
if path.resolve() != path or hashlib.sha256(path.read_bytes()).hexdigest() != BIND_SOURCE:
    raise ValueError('bind_source')
sys.path.insert(0, str(PARENT_ROOT))
try:
    from scripts import lean_bind_04 as bind
finally:
    sys.path.pop(0)
check, wire, sha, pin, IDS = bind.check, bind.wire, bind.sha, bind.pin, bind.IDS
check(Path(bind.__file__).resolve() == path, 'bind_import')
r, pipeline, export, OnlyInitial = bind.r, bind.pipeline, bind.export, bind.OnlyInitial
# Static checks lazily import grounding. Load only the original, hash-pinned
# source before entering the archive-only guard; no archive allowlist widening.
GROUNDING = '508830eab1c109bdb1ff5fe545a0255010457b722edf14f7f01e8b5c75047127'
ground_path = bind.PAIR_ROOT / 'medharness/grounding.py'
bind.base.locked(ground_path, GROUNDING)
from medharness import grounding
check(Path(grounding.__file__).resolve() == ground_path, 'grounding_import')
STAGES = [*bind.base.r_stages, 'fast_write', 'fast_static']
ACTIVE = (1, 3, 4)
_ALLOWED = bind._ALLOWED | {Path(__file__).resolve(), ARCH/'final.json', ARCH/'combined.jsonl',
                            ARCH/'batch/public/index.json', ARCH/'batch/requests.jsonl'}
_ALLOWED.update(ARCH/f'batch/public/{n:05d}.{ext}' for n in (1,4,7,10) for ext in ('request','json'))
_ALLOWED.update(ARCH/f'batch/public/{n:05d}.request' for n in (2,5,8,11))


def guard(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes)) and Path(os.fsdecode(args[0])).absolute() in _ALLOWED:
        check(not args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND), 'read_only')
        return
    bind.guard(event, args)


def locked(name, digest):
    path = ARCH / name
    check(path in _ALLOWED and path.is_relative_to(ARCH), 'outside_bind')
    return bind.base.locked(path, digest)


def _manifest():
    text = locked('final.json', FINAL).decode()
    def field(k):
        marker = '"' + k + '":'
        return json.JSONDecoder().raw_decode(text, text.index(marker) + len(marker))[0]
    result = field('result')
    check(field('execution_ok') is False and field('first_failure')['phase'] == 'post_idle_0'
          and result['complete'] and result['reconciled'] and not result['needs_expansion']
          and result['replayed'] == result['new_calls'] == 12 and result['unknown_usage'] == 0, 'history')
    # Digest opaque rows with LF. No JSON decoder is called on combined.
    lines = locked('combined.jsonl', COMBINED).splitlines(keepends=True)
    index = json.loads(locked('batch/public/index.json', INDEX))
    events = [json.loads(l) for l in locked('batch/requests.jsonl', LEDGER).splitlines()]
    check(len(lines) == len(result['slots']) == 4 and len(events) == 36 and len(index['tickets']) == 12,
          'inventory')
    groups = {}
    for slot, (qid, meta, line) in enumerate(zip(IDS, result['slots'], lines, strict=True), 1):
        check(meta['slot'] == slot and line.endswith(b'\n') and sha(line) == meta['line_sha256']
              and meta['prefix'] == meta['attempts'] == 3, 'slot_origin')
        rows = []
        for ordinal,(stage, cost) in enumerate(zip(('write','local','whole'), meta['stages'], strict=True), 1):
            n = 3*(slot-1) + ordinal
            t = index['tickets'][n-1]
            ledger = [e for e in events if e['index'] == n]
            check(t['index'] == n and t['qid'] == qid and t['ordinal'] == ordinal and t['batch'] == index['batch']
                  and t['ticket'] == f"{index['batch']}-{n}" and t['tag'] == 'fast_' + stage
                  and t['model'] == bind.compact.p.QWEN and t['request_known'] and t['usage_known']
                  and t['dispatched'] and t['replayable'] and [e['event'] for e in ledger] == ['submit','dispatch','finish']
                  and all(e[k] == t[k] for e in ledger for k in ('batch','qid','ordinal','model','tag','request_sha256')),
                  'ticket_identity')
            end = ledger[-1]
            check(cost['tag'] == stage and end['status'] == 200 and end['finish'] == 'stop' and not end['error']
                  and all(t[k] == cost[k] for k in ('request_sha256','value_sha256'))
                  and all(end[k] == cost[k] for k in ('prompt','completion')), 'receipt_metadata')
            rows.append(dict(ticket=t['ticket'], stage=stage, request_sha256=t['request_sha256'],
                             value_sha256=t['value_sha256'], prompt=end['prompt'], completion=end['completion']))
        groups[qid] = rows
    check(bind.base.usage([e for rows in groups.values() for e in rows]) == result['known_usage'], 'bind_usage')
    return result, groups


@dataclass(frozen=True)
class Boundary:
    initial: bytes
    before_read: bytes
    before_write: bytes
    before_local: bytes
    prefix: tuple
    treatment: bytes
    receipt: dict


def _prefix(rows):
    check([x['stage'] for x in rows] == ['plan','screen','read','write'] and
          len({x['ticket'] for x in rows}) == 4 and rows[2]['response']['value']['search'] == [], 'prefix')
    def replay(stage, raw):
        check(bool(rows), 'spent')
        row = rows.pop(0)
        if stage != row['stage'] or sha(raw) != row['request_sha256']:
            rows.clear()
            raise r.Blocked('not_prefix')
        return row['response']
    return replay


def replay_prefix(cut):
    check(cut.receipt['slot'] in ACTIVE and [sha(x) for x in cut.prefix] == cut.receipt['prefix_sha256'], 'prefix_pin')
    return _prefix([json.loads(x) for x in cut.prefix])


def _writer(event, row):
    e = deepcopy(event)
    usage = e['usage']
    check(e['stage'] == 'fast_write' and row['stage'] == 'write' and e['attempt']['outcome'] == 'ok'
          and e['attempt']['request_sha256'] == row['request_sha256'] and
          usage.get('ticket', row['ticket']) == row['ticket'] and wire(e['result']) == wire(row['response']['value'])
          and all(usage[k] == e['attempt'][k] == row['response'][k] for k in ('prompt','completion','finish')),
          'writer_receipt')
    if 'origin' in e:
        # A replay may mark a prefix; it must then identify the actual archived ticket.
        check(e.pop('origin') == 'prefix' and usage.get('ticket') == row['ticket'], 'writer_origin')
    usage['ticket'] = row['ticket']
    e['seconds'] = e['attempt']['seconds'] = usage['seconds'] = 0.0
    return e


def events_equal(actual, expected, calls):
    check(len(calls) == 4 and [e['stage'] for e in actual] == [e['stage'] for e in expected] == STAGES, 'event_cut')
    bind.events_equal(actual[:7], expected[:7], calls[:3])
    check(wire(_writer(actual[7], calls[3])) == wire(expected[7]) and
          wire(dict(actual[8], seconds=0.0)) == wire(expected[8]), 'writer_static_drift')
    return True


def check_before_local(cut, state):
    check(sha(cut.before_local) == cut.receipt['before_local_sha256'], 'local_state_pin')
    expected = json.loads(cut.before_local)
    events_equal(state.events, expected['events'], [json.loads(p) for p in cut.prefix])
    check(wire(dict(vars(state), events=expected['events'])) == cut.before_local, 'local_state')
    return True


def verify_cut(cut, expected_seal):
    rec = dict(cut.receipt)
    check(rec.pop('seal') == expected_seal == pin(rec) and rec['slot'] in ACTIVE and
          rec['qid'] == IDS[rec['slot']-1] and rec['rounds'] == 1, 'slot_seal')
    check(all(sha(getattr(cut,k)) == rec[k + '_sha256'] for k in ('initial','before_read','before_write','before_local'))
          and sha(cut.treatment) == rec['new'], 'boundary_digest')
    replay_prefix(cut)
    s = pipeline.State(**json.loads(cut.before_local))
    check(not s.answer and not s.done and s.qid == rec['qid'] and len(s.rounds) == 1
          and wire(dict(vars(s), events=s.events[:7])) == cut.before_write
          and wire(dict(vars(s), events=s.events[:5])) == cut.before_read and
          wire(dict(vars(s), events=s.events[:2], spans={}, evidence=[])) == cut.initial, 'boundary_order')
    return check_before_local(cut, s)


def capture(core, cfg, seed, prefix):
    """seed supplies initial and before_write, never an old Local response."""
    env = OnlyInitial(cfg, seed.initial)
    start = json.loads(seed.initial)
    rows = [json.loads(p) for p in prefix]
    replay = _prefix(deepcopy(rows))
    class AtLocal(BaseException):
        pass
    def stop(stage, raw):
        if stage != 'local':
            return replay(stage, raw)
        s = env.live
        check(s is not None and [e['stage'] for e in s.events] == STAGES and not s.answer and not s.done, 'local_only')
        old = json.loads(seed.before_write)['events']
        bind.events_equal(s.events[:7], old, rows[:3])
        check(wire(dict(vars(s), events=old)) == seed.before_write, 'changed_writer_state')
        norm = [*old, _writer(s.events[7], rows[3]), dict(s.events[8], seconds=0.0)]
        events_equal(s.events, norm, rows)
        raise AtLocal(wire(dict(vars(s), events=norm)), raw)
    try:
        core.run(env, start['qid'], start['question'], backend=stop)
    except AtLocal as end:
        return end.args
    raise r.Blocked('no_local_cut')


def positions(writer_raw, local_raw, before_local):
    state = json.loads(before_local)
    writer = json.loads(json.loads(writer_raw)['messages'][1]['content'])
    cards = {x['id']:x for x in writer['observations']}
    drafts = {f'D{i}':row for i,row in enumerate(state['events'][7]['result']['sentences'],1)}
    flags = state['events'][8]['flags']
    obj = json.loads(local_raw)
    schema = obj['response_format']['json_schema']['schema']
    payload = json.loads(obj['messages'][1]['content'])
    keys = [k for k in drafts if k not in flags]
    check(flags.keys() <= drafts.keys() and list(schema['properties']) == schema['required'] == keys and
          [row['id'] for row in payload['cases']] == keys[::-1], 'D_order_or_hole')
    for row in payload['cases']:
        d = drafts[row['id']]
        check(row['text'] == d['text'] and row['links'] == bind.compact._links(cards,d['uses']), 'D_link')
    check(all(wire(src) == wire(writer['sources'][sid]) for sid, src in payload['sources'].items()), 'source_drift')
    return keys, [k for k in keys if drafts[k]['role'] == 'relation']


def control(*, unchanged_core=None, unchanged_cfg=None):
    parent, inputs = bind.audit()
    check(sha(wire(parent) + b'\n') == BIND_REPORT, 'bind_oracle')
    result, groups = _manifest()
    slots, cuts, prior, retained, invalid = [], {}, [], [], []
    for i, (qid, sealed, meta) in enumerate(zip(IDS,parent['slots'],result['slots'],strict=True),1):
        seed = inputs[qid]
        bind.verify_cut(seed, sealed['seal'])
        writer, local, whole = groups[qid]
        n = (i-1)*3 + 1
        check(locked(f'batch/public/{n:05d}.request',writer['request_sha256']) == seed.treatment, 'writer_wire')
        value = json.loads(locked(f'batch/public/{n:05d}.json',writer['value_sha256']))
        ref = {k:writer[k] for k in ('ticket','stage','request_sha256','value_sha256')}
        prefix = seed.prefix + (wire(dict(**ref,response=dict(prompt=writer['prompt'],completion=writer['completion'],
                                                            finish='stop', value=value))),)
        prior.extend(json.loads(p)['response'] for p in seed.prefix)
        before, raw = capture(bind.compact, bind.config(), seed, prefix)
        check(raw == locked(f'batch/public/{n+1:05d}.request',local['request_sha256']), 'local_control')
        keys, relations = positions(seed.treatment, raw, before)
        check(bool(relations) == (i in ACTIVE), 'unexpected_relation_slots')
        retained.append(writer)
        common = dict(slot=i,qid=qid,control=sha(raw),new=sha(raw),changed=False,line_sha256=meta['line_sha256'])
        if not relations:
            if unchanged_core is not None:
                state2, raw2 = capture(unchanged_core, unchanged_cfg, seed, prefix)
                check(before == state2 and raw == raw2, 'unexpected_inactive_change')
            retained.extend([local,whole])
            rec = dict(common, reason='no_surviving_relation', suffix_metadata=[local,whole],
                       reusable=6, invalidated=0)
            slots.append(dict(rec,seal=pin(rec)))
            continue
        invalid.extend([local,whole])
        rec = dict(common, mode='control_only',rounds=1,bind_seal=sealed['seal'],writer=ref,
                   initial_sha256=sha(seed.initial),before_read_sha256=sha(seed.before_read),
                   before_write_sha256=sha(seed.before_write),before_local_sha256=sha(before),
                   prefix_sha256=[sha(p) for p in prefix],D_order=keys,case_order=keys[::-1],relations=relations,
                   suffix_receipts_sha256=pin([local,whole]),suffix_usage=bind.base.usage([local,whole]))
        cut = Boundary(seed.initial,seed.before_read,seed.before_write,before,prefix,raw,dict(rec,seal=pin(rec)))
        verify_cut(cut,pin(rec))
        cuts[qid] = cut
        slots.append(cut.receipt)
    check(bind.base.usage(prior) == result['reused_usage'] and list(cuts) == [IDS[i-1] for i in ACTIVE], 'coverage')
    report = dict(mode='control_only', parent=bind.CANDIDATE, source=sha(Path(__file__).read_bytes()),
                  parent_report=BIND_REPORT, final=FINAL,index=INDEX,ledger=LEDGER,combined=COMBINED,
                  original_execution_ok=False,failure='post_idle_0',slots=slots,active=list(ACTIVE),
                  prefix_usage=bind.base.usage(prior+retained),old_suffix_usage=bind.base.usage(invalid),
                  local_replies=0,whole_replies=0,fresh_calls=0,authorized=False)
    return dict(report,epoch=pin(report)), cuts


if __name__ == '__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and os.getenv('CUDA_VISIBLE_DEVICES') == ''
          and os.getenv('HF_HUB_OFFLINE') == os.getenv('TRANSFORMERS_OFFLINE') == '1', 'offline_environment')
    sys.addaudithook(guard)
    print(wire(control()[0]).decode())
