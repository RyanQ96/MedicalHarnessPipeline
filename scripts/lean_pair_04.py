"""R2 Pair: only verify the four clinical Writer cuts. No new replies or dispatch.

PIN contains three hash-locked original Git blobs; the control is b25cee4 (R2).
No subprocess, checkout lookup, directory scan, model or index is used at runtime.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tomllib
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
BASE_SCRIPT = '3b7d7078eb0d0764306140f043b8724b408a200f45b22a2771b4c143b809bd25'
BASE_REPORT = '5e258cd5a92f01597231df8f6a88124e951d96ecbc747a2a06fba3d0c7036c09'
CANDIDATE = '5915b6bced4cb09b2713f902a8b004d1dee8a356'
PIN = ROOT / 'data/local/timing/pair-pin' / CANDIDATE
BLOBS = {'medharness/fast_core.py': '56d5d420414b5145b650c0d975981f14532000df234fd8a66ab48946b2dbf19a',
         'configs/fast_r2_pair.toml': 'f288b5c6fb5582cef05112b53a4779c4b7e0e190dc3550d2df19dbc79bcca28d',
         'docs/fast_r2_pair/SHA256SUMS': '6ea292f6ade8e02ed7ac1cb81b5fc0a877c0380b14662721006ed40a9997a610'}
SYSTEM = 'ab1a0250cd7bc9438f10a752db2138829ae3940e9e204cc393868c0996758022'
base_path = ROOT / 'scripts/lean_cut_r2w_04.py'
if base_path.resolve() != base_path or hashlib.sha256(base_path.read_bytes()).hexdigest() != BASE_SCRIPT:
    raise ValueError('control_source')
sys.path.insert(0, str(ROOT))
try:
    from scripts import lean_cut_r2w_04 as base
finally:
    sys.path.pop(0)
check, wire, sha, pin, r, IDS = base.check, base.wire, base.sha, base.pin, base.r, base.IDS
check(Path(base.__file__).resolve() == base_path and base.ROOT == ROOT, 'control_import')
OnlyInitial, events_equal, Boundary = base.OnlyInitial, base.events_equal, base.Boundary
pipeline, export = base.pipeline, base.export
replay_prefix, check_before_write = base.replay_prefix, base.check_before_write


def _load():
    data = {p:base.locked(PIN / p, h) for p,h in BLOBS.items()}
    entries = [line.split() for line in data['docs/fast_r2_pair/SHA256SUMS'].decode().splitlines()]
    check(len(entries) == 6 and all([v,k] in entries for k,v in list(BLOBS.items())[:2]), 'manifest')
    mod = ModuleType('medharness._clinical_pair_04')
    mod.__package__ = 'medharness'
    mod.__file__ = str(PIN / 'medharness/fast_core.py')
    exec(compile(data['medharness/fast_core.py'], mod.__file__, 'exec'), vars(mod))
    check(mod.State is pipeline.State and mod.evidence is base.r2.evidence and mod.CAP == base.r2.CAP
          and mod.WRITE_POINTERS == base.r2.WRITE_POINTERS and sha(mod.WRITE_PAIR.encode()) == SYSTEM,
          'candidate_import')
    cfg = tomllib.loads(data['configs/fast_r2_pair.toml'].decode())
    check(cfg == dict(extends='fast_r2.toml', name='competition-fast-r2-pair', fast=dict(writer_pair=True)), 'config')
    return mod, cfg


compact, _cfg = _load()


def config():
    cfg = base.cli.load_config(ROOT / 'configs/fast_r2.toml')
    cfg['name'] = _cfg['name']
    cfg['fast'].update(_cfg['fast'])
    check(cfg['fast'] == dict(enabled=True, admission='qwen', whole='keyed', reader_overlap='result_first',
                              reader_pointers=True, writer_pair=True), 'inherited_config')
    return cfg


# Same restricted audit window as the parent. The import does not install a hook on its caller.
_ALLOWED = {Path(__file__).resolve(), base_path, base.D/'lean-cut-04-1224/r2-cut-04.json',
            base.ARCH/'final.json', base.ARCH/'combined.jsonl', base.ARCH/'batch/public/index.json',
            base.ARCH/'batch/requests.jsonl', r.V2/'batch.json', r.V2/'public/index.json', r.V2/'requests.jsonl'}
_ALLOWED.update(r.V2/'traces'/(qid+'.json') for qid in IDS)
_ALLOWED.update(r.V2/'public'/f'{n:05d}.{ext}' for n in (1,2,3,4,7,8,10,12) for ext in ('request','json'))
_ALLOWED.update(base.ARCH/f'batch/public/{n:05d}.json' for n in (1,5,9,13))
_ALLOWED.update(base.ARCH/f'batch/public/{n:05d}.request' for n in (2,6,10,14))
_ALLOWED.update(PIN/k for k in BLOBS)
_ALLOWED.update(ROOT/'medharness'/(n+'.py') for n in
                'pipeline fast_evidence fast_whole export full_writer _writer_contract primary relevance registry index prompts corpus cli'.split())
_ALLOWED.update(ROOT/'configs'/(k+'.toml') for k in
                'fast_r2 fast_v3 fast_v2 fast_v1 s0_q35_rank s0_q35_deep s0_q35 s0'.split())


def guard(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0])).absolute()
        check(not args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND), 'read_only')
        if path.is_relative_to(base.D):
            check(path in _ALLOWED, 'outside_cut')
        return
    check(not event.startswith(('subprocess.', 'os.listdir', 'os.scandir')), 'no_process_or_scan')
    r.guard(event, args)


def differential(old, new):
    expected = json.loads(old)
    system, user = expected['messages']
    check(wire(expected) == old and system == dict(role='system', content=base.r2.WRITE_POINTERS)
          and user['role'] == 'user' and expected['max_tokens'] == compact.CAP['write'] == 832, 'old_request')
    schema = expected['response_format']['json_schema']['schema']
    item = schema['properties']['sentences']['items']
    check(item['additionalProperties'] is False and list(item['properties']) == item['required'] == ['uses','text'],
          'old_schema')
    # Independent byte projection. No use of the candidate schema builder or its observed output.
    system['content'] = compact.WRITE_PAIR
    item['properties'] = {'role': {'type': 'string', 'enum': ['result', 'relation']}, **item['properties']}
    item['required'] = ['role', 'uses', 'text']
    check(wire(expected) == new and old != new, 'not_pair_only')
    size = sum(len(m['content'].encode()) for m in expected['messages'])
    remaining = compact.CONTEXT - size - 832 - 2048
    check(remaining >= 0, 'context')
    return dict(payload_sha256=sha(user['content'].encode()), schema_sha256=pin(expected['response_format']),
                messages=size, remaining=remaining, wire_old=len(old), wire_new=len(new))


def verify_cut(cut, expected_seal):
    rec = cut.receipt
    check(rec['mode'] == 'first_writer' and rec['candidate'] == CANDIDATE and rec['control'] != rec['new']
          and rec['system'] == SYSTEM and rec['no_search'] is True, 'not_pair')
    return base.verify_cut(cut, expected_seal)


def audit():
    baseline, controls = base.control()
    check(sha(wire(baseline) + b'\n') == BASE_REPORT, 'historical_control')
    cuts = {}
    for qid, rec in zip(IDS, baseline['slots'], strict=True):
        old = controls[qid]
        base.verify_cut(old, rec['seal'])
        events = json.loads(old.before_read)['events']
        before, state, raw = base.capture(compact, config(), old.initial, events, old.prefix)
        check(before == old.before_read and state == old.before_write, 'pre_writer_drift')
        info = differential(old.treatment, raw)
        row = dict(rec)
        source_seal = row.pop('seal')
        row.update(info, mode='first_writer', candidate=CANDIDATE, new=sha(raw), system=SYSTEM,
                   control_seal=source_seal, reusable=3, invalidated=3)
        cut = Boundary(old.initial, before, state, old.prefix, raw, dict(row, seal=pin(row)))
        verify_cut(cut, pin(row))
        cuts[qid] = cut
    check(len({x.receipt[k] for x in cuts.values() for k in ('new','control')}) == 8, 'repeated_writer')
    report = dict(baseline, mode='first_writer', candidate=CANDIDATE, blobs=BLOBS, system=SYSTEM,
                  control_report=BASE_REPORT, control_epoch=baseline['epoch'], control_source=BASE_SCRIPT,
                  source=sha(Path(__file__).read_bytes()), slots=[c.receipt for c in cuts.values()],
                  reusable=12, invalidated=12, first_difference='write', authorized=False)
    report.pop('epoch')
    return dict(report, epoch=pin(report)), cuts


if __name__ == '__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and os.getenv('CUDA_VISIBLE_DEVICES') == ''
          and os.getenv('HF_HUB_OFFLINE') == os.getenv('TRANSFORMERS_OFFLINE') == '1', 'offline_environment')
    sys.addaudithook(guard)
    print(wire(audit()[0]).decode())
