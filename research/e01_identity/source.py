"""Offline, two-file E-01 projection. Display numbers are local to each question."""
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=Path('/home/qiurui96/MedicalHarnessReports/r02-intake-97478af1')
EARLY='cc0cc97866396fb0cddb4d45ca47508e4de410493bbec448de717f3ce8bd627e'
POOL='40fde016ba48995ed066a2c5d6bce4cfe5dd701791297ab5427df9787cb0fa3e'
FREEZE='11db156308adc2cb9f4534f4b1f96e658c869942c75335125d1702e285ba3772'
QIDS='W12_EXT_01 W12_EXT_15 W14_EXT_11 W16_EXT_03 W17_EXT_07 W17_EXT_11'.split()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def checked(path,h):
    data=path.read_bytes()
    if sha(data)!=h:
        raise ValueError(f'Input changed: {path.name}')
    return data


def read():
    assert __debug__
    for row in checked(HERE/'freeze.sha256',FREEZE).decode().splitlines():
        h,f=row.split()
        checked(HERE/f,h)
    pools=[json.loads(row) for row in checked(BASE/'supplement/pool.jsonl',POOL).splitlines()]
    byid={x['qid']:x['pool'] for x in pools}
    assert len(pools)==6 and sorted(byid)==QIDS
    out={}
    for row in checked(BASE/'release/early_draft.jsonl',EARLY).splitlines():
        raw=json.loads(row)
        q=raw['qid']
        assert q in byid and q not in out
        v=raw['visible']
        visible={i:s for i,s in enumerate(v,1)}
        ids={s['id']:i for i,s in visible.items()}
        pool=byid[q]
        assert len(pool)==len(set(pool))==30 and len(ids)==len(v)==36
        # Retain only the bibliographic fields of displayed papers. No off-window material as a witness.
        keys={s['key'] for s in v}
        docs={d['key']:{k:d[k] for k in ('title','year','key','pmid','pmcid')} for d in raw['reports'] if d['key'] in keys}
        assert keys==docs.keys() and keys<=set(pool)
        rows={j:dict(text=a['text'],refs=[ids[i] for i in a['spans']]) for j,a in enumerate(raw['answer'],1)}
        out[q]=dict(question=raw['question'],sentences=rows,visible=visible,docs=docs,pool=pool)
    assert sorted(out)==QIDS
    return {q:out[q] for q in QIDS}
