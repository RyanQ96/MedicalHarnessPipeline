"""Read-only regression against the two *completed* A1 observations. No live roots."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from scripts.scope_pair import advance, from_files, read, require, digest


def a1():
    source = ROOT.parent / 'e2e-24554/data/proof-b'
    trace = read(source / 'run/traces/W12_EXT_01.json',
                 'ef2e86dfcd24a4a62af990fa8ef2af75c25dcd5a97f5c68e37416758e433a937')
    cfg = read(source / 'run/manifest.json',
               '6fb2da081f9f392e987a8aaf759f44997b9cdaeb048e1c2a752fdaeaeba9f821')['config']
    cfg['scope_synthesis']['guard_challenged_fills'] = True
    # The old run predates pre-merge.json. Only this pinned fixture uses offsets.
    events = trace['events'][:153]
    evidence = events[13]['spans'] + events[13]['retained_for_verification']
    for e in events[14:]:
        if e['stage'] == 'claim_decision':
            evidence.extend((e['result'] or {}).get('spans', []))
        if e['stage'] in ('study_merge', 'report_merge'):
            evidence.extend(sid for row in e['answer'] for sid in row['spans'])
    pre = dict(answer=events[137]['answer'], evidence=list(dict.fromkeys(evidence)), done=trace['done'],
               events=len(events), pool=events[-1]['eligible'], view='G',
               nodes=list(dict.fromkeys(e['key'] for e in events if e['stage'] == 'study_map')))
    require(len(pre['evidence']) == 104, 'A1 upstream drift')
    pair = from_files(source, trace, pre, cfg, 112, recorded_on=False)
    on = read(ROOT.parent / 'scope-A1-proof-b-01/0.meter',
              'b1dbadd65182905febef6b75d35a4aada79605a073fd6a2a43d310d692fff03a')
    require([o.receipt['index'] for o in pair.common] == [108, 109, 110]
            and pair.summary()['withheld'] == ['C12', 'C2', 'C8', 'C7'], 'A1 selection drift')
    off_req, on_req = (advance(pair, guard=arm).pending for arm in (False, True))
    require(off_req.stage == on_req.stage == on['step'] == 'contrast'
            and digest(off_req.raw) == 'c6e27d5c1989d3de6df102a6edfa55808aca5c0e048ebc0b74c72c4047d0d43b'
            and digest(on_req.raw) == on['request'], 'A1 contrast mismatch')
    return pair


if __name__ == '__main__':
    print(json.dumps(a1().summary(), indent=2))
