"""Offline first-Local Context proof. Only changed slots get a private Boundary.
The no-relation control is checked inside the parent and never returned as a cut.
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
CANDIDATE = '1e13d1779b00a256a78c5a0d6c3643f551a374ad'
PIN = ROOT / 'data/local/timing/context-pin' / CANDIDATE
BLOBS = {'medharness/fast_core.py': '25e8fd60f07eae9a02a96b96feaea8286d03523a3e3871b2aab7b7e7f860341c',
         'configs/fast_bind_context.toml': '59dc78645455a87761a1ef41c5dfc08f8fe7f3e598f75f3622427eeb747420c5',
         'docs/fast_bind_context/SHA256SUMS': '703cc412e636505934ad5045f878b010e8393332142a5e5267dede429d2f0c4b'}
BASE_SCRIPT = '2e14f5e005aacf963ec2cea7959163c653a04aa966199ba3bc12949ff59a36be'
BASE_REPORT = '246e29feae5219388339ccc3f74909f5f6bf7b607b5df82a37f97ea71f4a7602'
path = ROOT / 'scripts/lean_context_control_04.py'
if path.resolve() != path or hashlib.sha256(path.read_bytes()).hexdigest() != BASE_SCRIPT:
    raise ValueError('control_pin')
sys.path.insert(0, str(ROOT))
try:
    from scripts import lean_context_control_04 as base
finally:
    sys.path.pop(0)
bind, r, IDS, ACTIVE = base.bind, base.r, base.IDS, base.ACTIVE
check, sha, pin, wire = base.check, base.sha, base.pin, base.wire
check(Path(base.__file__).resolve() == path, 'control_import')
OnlyInitial, events_equal, Boundary = base.OnlyInitial, base.events_equal, base.Boundary
capture, pipeline, export = base.capture, base.pipeline, base.export
replay_prefix, check_before_local = base.replay_prefix, base.check_before_local


def _load():
    blobs = {k:bind.base.locked(PIN / k, v) for k,v in BLOBS.items()}
    entries = [line.split() for line in blobs['docs/fast_bind_context/SHA256SUMS'].decode().splitlines()]
    check(len(entries) == 7 and all([v,k] in entries for k,v in list(BLOBS.items())[:2]), 'manifest')
    mod = ModuleType('medharness._clinical_context_04')
    mod.__package__ = 'medharness'
    mod.__file__ = str(PIN / 'medharness/fast_core.py')
    exec(compile(blobs['medharness/fast_core.py'], mod.__file__, 'exec'), vars(mod))
    check(mod.State is pipeline.State and mod.evidence is bind.compact.evidence and mod.CAP == bind.compact.CAP
          and mod.LOCAL == bind.compact.LOCAL and mod.LOCAL_CONTEXT.startswith(mod.LOCAL + '\n')
          and mod.WHOLE == bind.compact.WHOLE, 'candidate_import')
    cfg = tomllib.loads(blobs['configs/fast_bind_context.toml'].decode())
    check(cfg == dict(extends='fast_pair_bind.toml',name='competition-fast-bind-context',fast=dict(bind_context=True)),
          'context_config')
    return mod, cfg


compact, _cfg = _load()
SYSTEM = sha(compact.LOCAL_CONTEXT.encode())
_ALLOWED = base._ALLOWED | {Path(__file__).resolve(), *(PIN/k for k in BLOBS)}


def config():
    cfg = bind.config()
    cfg['name'] = _cfg['name']
    cfg['fast'].update(_cfg['fast'])
    return cfg


def guard(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes)) and Path(os.fsdecode(args[0])).absolute() in _ALLOWED:
        check(not args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND), 'read_only')
        return
    base.guard(event, args)


def differential(old, new, before_local):
    """Independently project from physical draft positions, preserving the old S map verbatim."""
    state, obj = json.loads(before_local), json.loads(old)
    check(wire(obj) == old and [e['stage'] for e in state['events']] == base.STAGES, 'original_cut')
    sys_msg, user = obj['messages']
    check(sys_msg == dict(role='system',content=bind.compact.LOCAL) and user['role'] == 'user'
          and obj['max_tokens'] == compact.CAP['local'] == 320, 'original_local')
    packet = json.loads(user['content'])
    check(list(packet) == ['cases','sources'] and wire(packet).decode() == user['content'], 'original_payload')
    draft = state['events'][7]['result']['sentences']
    flags = state['events'][8]['flags']
    positions = {f'D{i}': row for i,row in enumerate(draft,1)}
    check(flags.keys() <= positions.keys(), 'foreign_static_id')
    order = [k for k in positions if k not in flags]
    relations = [k for k in order if positions[k]['role'] == 'relation']
    schema = obj['response_format']['json_schema']['schema']
    cases = {c['id']:c for c in packet['cases']}
    check(order and order == list(schema['properties']) == schema['required'] and
          [c['id'] for c in packet['cases']] == order[::-1] and
          all(cases[k]['text'] == positions[k]['text'] and
              [a['unit'] for a in cases[k]['links']] == positions[k]['uses'] for k in order), 'D_binding')
    if not relations:
        check(new == old, 'no_relation_must_be_identical')
        return dict(changed=False)
    sys_msg['content'] = compact.LOCAL_CONTEXT
    # Do not call _packet here: rebuilding sources in the new D order could silently reorder S IDs.
    user['content'] = wire(dict(question=state['question'], relation_ids=relations,
                                cases=[cases[k] for k in order], sources=packet['sources'])).decode()
    check(old != new and wire(obj) == new, 'not_exact_local_context')
    size = sum(len(m['content'].encode()) for m in obj['messages'])
    remaining = compact.CONTEXT - size - compact.CAP['local'] - 2048
    check(remaining >= 0, 'context_cap')
    return dict(changed=True, D_order=order, case_order=order, control_case_order=order[::-1], relations=relations,
                sources_sha256=pin(packet['sources']), source_order_sha256=pin(list(packet['sources'])),
                case_content_sha256=pin([cases[k] for k in order]), schema_sha256=pin(obj['response_format']),
                payload_sha256=sha(user['content'].encode()), wire_old=len(old), wire_new=len(new),
                messages=size, remaining=remaining)


def verify_cut(cut, expected_seal):
    rec = cut.receipt
    check(rec['changed'] is True and rec['mode'] == 'first_local' and rec['candidate'] == CANDIDATE and
          rec['system'] == SYSTEM and rec['new'] != rec['control'] and rec['relations'] and
          rec['case_order'] == rec['D_order'] == rec['control_case_order'][::-1], 'not_active_context')
    return base.verify_cut(cut, expected_seal)


def audit():
    # Parent already compares both A2 Local packets AND ordered 9-event States
    # in its private frame, and returns only metadata for that slot.
    baseline, originals = base.control(unchanged_core=compact, unchanged_cfg=config())
    check(sha(wire(baseline) + b'\n') == BASE_REPORT and IDS[1] not in originals, 'parent_report')
    cuts, slots = {}, []
    for i,(qid, record) in enumerate(zip(IDS,baseline['slots'],strict=True),1):
        row = dict(record)
        parent_seal = row.pop('seal')
        check(row['qid'] == qid and row['slot'] == i and pin(row) == parent_seal, 'parent_slot')
        if i not in ACTIVE:
            check(i == 2 and row['reason'] == 'no_surviving_relation' and row['new'] == row['control'] and
                  not row['changed'] and row['reusable'] == 6 and row['invalidated'] == 0, 'inactive')
            row.update(mode='unchanged', candidate=CANDIDATE, control_seal=parent_seal)
            slots.append(dict(row, seal=pin(row)))
            continue
        seed = originals[qid]
        base.verify_cut(seed, parent_seal)
        before, raw = capture(compact, config(), seed, seed.prefix)
        check(before == seed.before_local, 'pre_local_drift')
        diff = differential(seed.treatment, raw, before)
        check(diff['changed'] and diff['relations'] == row['relations'] and diff['D_order'] == row['D_order']
              and diff['control_case_order'] == row['case_order'], 'dynamic_D_keys')
        row.update(diff, mode='first_local', candidate=CANDIDATE, new=sha(raw), control_seal=parent_seal,
                   system=SYSTEM, reusable=4, invalidated=2)
        cut = replace(seed, treatment=raw, receipt=dict(row,seal=pin(row)))
        verify_cut(cut,pin(row))
        slots.append(cut.receipt)
        cuts[qid] = cut
    check(list(cuts) == [IDS[i-1] for i in ACTIVE] and
          len({x['control'] for x in slots} | {x['new'] for x in slots}) == 7, 'not_unique')
    report = dict(baseline, mode='first_local', candidate=CANDIDATE, blobs=BLOBS, system=SYSTEM,
                  control_source=BASE_SCRIPT, control_report=BASE_REPORT, control_epoch=baseline['epoch'],
                  source=sha(Path(__file__).read_bytes()), slots=slots, reusable=18, invalidated=6,
                  active_prefix=12, unchanged_slots=[2], first_difference='local')
    report.pop('epoch')
    return dict(report, epoch=pin(report)), cuts


if __name__ == '__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and os.getenv('CUDA_VISIBLE_DEVICES') == ''
          and os.getenv('HF_HUB_OFFLINE') == os.getenv('TRANSFORMERS_OFFLINE') == '1', 'offline_environment')
    sys.addaudithook(guard)
    print(wire(audit()[0]).decode())
