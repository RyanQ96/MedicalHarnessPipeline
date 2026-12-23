"""Pre-join mechanical seal of private manual dispositions. No policy or search-lead access."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from medharness.corpus import sentences

BASE=Path('/home/qiurui96/MedicalHarnessReports/r02-intake-97478af1')
DRAFT='cc0cc97866396fb0cddb4d45ca47508e4de410493bbec448de717f3ce8bd627e'
POOL='40fde016ba48995ed066a2c5d6bce4cfe5dd701791297ab5427df9787cb0fa3e'


def digest(b):
    return sha256(b).hexdigest()


def read(path,sha):
    raw=path.read_bytes()
    assert digest(raw)==sha
    rows=list(map(json.loads,raw.splitlines()))
    assert len(rows)==len({r['qid'] for r in rows})==6
    return {r['qid']:r for r in rows}


def evidence():
    assert digest((HERE.parents[1]/'medharness/corpus.py').read_bytes())=='f16da77b290d88b79dac3e67f594a36f9a376d6a5ee7489d79b4d68e862c5da4'
    releases=read(BASE/'release/early_draft.jsonl',DRAFT)
    pools=read(BASE/'supplement/pool.jsonl',POOL)
    labels=json.loads((HERE/'ledger.json').read_text())['cases']
    assert releases.keys()==pools.keys()==labels.keys()
    sealed={}
    for q,rows in labels.items():
        r=releases[q]; pool=pools[q]['pool']
        reports={d['key']:d for d in r['reports']}
        visible={sp['id']:sp for sp in r['visible']}
        assert len(visible)==36 and len(set(pool))==len(pool)==30
        mapped={f'E{i}':sp for i,sp in enumerate(r['visible'],1)}
        rev={sp['id']:i for i,sp in mapped.items()}
        assert {x[0] for x in rows if x[0]}==set(range(1,1+len(r['answer'])))
        witnesses={}
        for n,claim,route,refs,extra,note in rows:
            assert route in {'N','I','L','X','U'} and claim and note
            assert n>0 or not refs
            for i in refs:
                assert mapped[f'E{i}']['id'] in r['answer'][n-1]['spans']
            for name in [*(f'E{i}' for i in refs),*extra]:
                if name in mapped:
                    sp=mapped[name]; k=sp['key']; sid=sp['id']; text=sp['text']
                else:
                    k,num=name.split('#a'); sid=name
                    text=sentences(reports[k]['abstract'])[int(num)]
                d=reports[k]
                loc='visible' if sid in rev else ('pool' if k in pool else 'retrieved')
                if sid in rev:
                    assert text==visible[sid]['text']
                witnesses[name]=dict(id=sid,report=k,year=d['year'],location=loc,
                    display=rev.get(sid),pool_position=(pool.index(k)+1 if k in pool else None),
                    sha256=digest(text.encode()))
        sealed[q]=dict(sentences=len(r['answer']),claims=dict(Counter(t[2] for t in rows if t[0])),
            omissions=dict(Counter(t[2] for t in rows if not t[0])),witnesses=witnesses)
    return dict(prefix=DRAFT,pool=POOL,cases=sealed)


if __name__=='__main__':
    assert __debug__
    data=(json.dumps(evidence(),indent=2,sort_keys=True)+'\n').encode()
    path=HERE/'evidence.json'
    if path.exists():
        assert data==path.read_bytes()
    else:
        with path.open('xb') as f:
            f.write(data)
    manifest=''.join(f'{digest((HERE/n).read_bytes())}  {n}\n' for n in ('protocol.md','ledger.json','seal.py','evidence.json'))
    lock=HERE/'first_pass.sha256'
    if lock.exists():
        assert manifest==lock.read_text()
    else:
        with lock.open('x') as f:
            f.write(manifest)
    print('Private manual seal:',digest(manifest.encode()))
