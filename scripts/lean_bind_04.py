"""Pair-Bind four-slot Writer proof, not a runner. Reconstruct the sealed Pair
comparison from the R2 control in memory. Never load a Pair run or any Writer reply.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tomllib
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
PAIR_ROOT = ROOT.parent / 'lean-cut-pair-04'
PAIR_SCRIPT = '6c1f437763e09d5a1d161e6d6dc66aab1ea7966c7ed904ebc4a74ca81652f89c'
PAIR_REPORT = 'b0f87062db6dabc885d2be1a8592802546ad847e9180af26788540d40f0cc792'
CANDIDATE = '0ea9362ae7d1164a21485429fe464b0a8f5f696f'
PIN = ROOT / 'data/local/timing/bind-pin' / CANDIDATE
BLOBS = {'medharness/fast_core.py': '5b0be2e8bef6127150a669c864e34460c448d17a45dc28cfdebcccb8a6b41be0',
         'configs/fast_pair_bind.toml': '640f34034caca5b2dd688abc527e00800da8fcd286209541830c2e5ec239b02c',
         'docs/fast_pair_bind/SHA256SUMS': '10ab677758029c01b482958b39d1341a9dc5a03bd182f31840878fcd7b6b2604'}
SYSTEM = 'ab1a0250cd7bc9438f10a752db2138829ae3940e9e204cc393868c0996758022'
source = PAIR_ROOT / 'scripts/lean_pair_04.py'
if source.resolve() != source or hashlib.sha256(source.read_bytes()).hexdigest() != PAIR_SCRIPT:
    raise ValueError('pair_script')
sys.path.insert(0, str(PAIR_ROOT))
try:
    from scripts import lean_pair_04 as pair
finally:
    sys.path.pop(0)
base, r, IDS = pair.base, pair.r, pair.IDS
check, wire, sha, pin = pair.check, pair.wire, pair.sha, pair.pin
check(Path(pair.__file__).resolve() == source and pair.SYSTEM == SYSTEM, 'pair_import')
OnlyInitial, events_equal, Boundary = pair.OnlyInitial, pair.events_equal, pair.Boundary
pipeline, export = pair.pipeline, pair.export
replay_prefix, check_before_write = pair.replay_prefix, pair.check_before_write


def _load():
    blobs = {k:base.locked(PIN / k, v) for k,v in BLOBS.items()}
    entries = [line.split() for line in blobs['docs/fast_pair_bind/SHA256SUMS'].decode().splitlines()]
    check(len(entries) == 6 and all([v,k] in entries for k,v in list(BLOBS.items())[:2]), 'manifest')
    mod = ModuleType('medharness._clinical_bind_04')
    mod.__package__ = 'medharness'
    mod.__file__ = str(PIN / 'medharness/fast_core.py')
    exec(compile(blobs['medharness/fast_core.py'], mod.__file__, 'exec'), vars(mod))
    check(mod.State is pipeline.State and mod.evidence is pair.compact.evidence and mod.CAP == pair.compact.CAP
          and mod.WRITE_PAIR == pair.compact.WRITE_PAIR and sha(mod.WRITE_PAIR.encode()) == SYSTEM, 'bind_import')
    cfg = tomllib.loads(blobs['configs/fast_pair_bind.toml'].decode())
    check(cfg == dict(extends='fast_r2_pair.toml', name='competition-fast-pair-bind', fast=dict(pair_bind=True)), 'config')
    return mod, cfg


compact, _cfg = _load()


def config():
    cfg = pair.config()
    cfg['name'] = _cfg['name']
    cfg['fast'].update(_cfg['fast'])
    return cfg


_ALLOWED = pair._ALLOWED | {Path(__file__).resolve(), *(PIN/k for k in BLOBS)}


def guard(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes)) and Path(os.fsdecode(args[0])).absolute() in _ALLOWED:
        check(not args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND), 'read_only')
        return
    pair.guard(event, args)


def differential(old, new):
    """Build the expected union independently; do not use either candidate's schema helpers."""
    expected = json.loads(old)
    system, user = expected['messages']
    check(wire(expected) == old and sha(system['content'].encode()) == SYSTEM and system['role'] == 'system'
          and user['role'] == 'user' and expected['max_tokens'] == 832, 'pair_messages')
    payload = json.loads(user['content'])
    groups, units = {}, []
    for i, card in enumerate(payload['observations'], 1):
        u = card['id']
        check(u == f'U{i}' and card['result'], 'unit_order')
        sources = [payload['sources'][k]['record_id'] for k in card['result'] + card['context']]
        check(sources[0] and len(set(sources)) == 1, 'unit_source')
        groups.setdefault(sources[0], []).append(u)
        units.append(u)
    schema = expected['response_format']['json_schema']['schema']
    sentences = schema['properties']['sentences']
    prior = sentences['items']
    def array(ids):
        return dict(type='array', items=dict(type='string', enum=ids), minItems=1, maxItems=min(4, len(ids)))
    check(prior['properties']['uses'] == array(units) and prior['required'] == ['role','uses','text']
          and prior['properties']['role']['enum'] == ['result','relation'], 'pair_schema')
    if len(groups) == 1:
        check(old == new, 'unexpected_single_report_change')
        raise r.Blocked('single_report_no_writer_divergence')
    def branch(role, uses):
        return dict(type='object', properties=dict(role=dict(type='string', enum=[role]), uses=uses,
                    text=dict(type='string')), required=['role','uses','text'], additionalProperties=False)
    paths = [array(ids) for ids in groups.values()]
    sentences['items'] = dict(anyOf=[branch('result', dict(anyOf=paths)), branch('relation', array(units))])
    check(new != old and wire(expected) == new, 'not_exact_bind')
    return dict(pair_writer_sha256=sha(old), pair_wire_bytes=len(old), wire_new=len(new),
                payload_sha256=sha(user['content'].encode()), schema_sha256=pin(expected['response_format']),
                unit_order_sha256=pin(units), grouped_units_sha256=pin(list(groups.items())),
                groups=len(groups), units=len(units))


def verify_cut(cut, expected_seal):
    rec = cut.receipt
    check(rec['mode'] == 'first_writer' and rec['candidate'] == CANDIDATE and rec['system'] == SYSTEM
          and rec['no_search'] is True and rec['groups'] > 1 and
          len({rec['control'], rec['pair_writer_sha256'], rec['new']}) == 3, 'not_bind')
    return base.verify_cut(cut, expected_seal)


def audit():
    prior, originals = pair.audit()
    check(sha(wire(prior) + b'\n') == PAIR_REPORT, 'pair_oracle')
    cuts = {}
    for qid, rec in zip(IDS, prior['slots'], strict=True):
        old = originals[qid]
        pair.verify_cut(old, rec['seal'])
        before, state, raw = base.capture(compact, config(), old.initial, json.loads(old.before_read)['events'], old.prefix)
        check(before == old.before_read and state == old.before_write, 'prefix_state')
        diff = differential(old.treatment, raw)
        check(diff['pair_writer_sha256'] == rec['new'] and diff['payload_sha256'] == rec['payload_sha256'], 'pair_pin')
        row = dict(rec)
        seal = row.pop('seal')
        row.update(diff, candidate=CANDIDATE, new=sha(raw), pair_seal=seal, pair_schema_sha256=rec['schema_sha256'])
        cut = Boundary(old.initial, before, state, old.prefix, raw, dict(row, seal=pin(row)))
        verify_cut(cut, pin(row))
        cuts[qid] = cut
    check(len({x.receipt[k] for x in cuts.values() for k in ('new','control','pair_writer_sha256')}) == 12,
          'repeated_writer')
    report = dict(prior, candidate=CANDIDATE, blobs=BLOBS, pair_candidate=pair.CANDIDATE, pair_report=PAIR_REPORT,
                  pair_source=PAIR_SCRIPT, pair_epoch=prior['epoch'], source=sha(Path(__file__).read_bytes()),
                  slots=[c.receipt for c in cuts.values()])
    report.pop('epoch')
    return dict(report, epoch=pin(report)), cuts


if __name__ == '__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and os.getenv('CUDA_VISIBLE_DEVICES') == ''
          and os.getenv('HF_HUB_OFFLINE') == os.getenv('TRANSFORMERS_OFFLINE') == '1', 'offline_environment')
    sys.addaudithook(guard)
    print(wire(audit()[0]).decode())
