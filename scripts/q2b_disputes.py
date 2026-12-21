"""Collect the two non-scoring S4 evidence checks and compare their scope judgments."""
from uuid import UUID
from scripts.q2b_transfer import Q, ROOT, elig, author, j3, bm, check, file_hash, Path, required
from scripts.benchmark_registry import unpack
from scripts.r1_disputes import GUIDE

SCREEN='da01e80aabdf56d35be2cabab7f704c4622fda39deed7c1099a11589c946b881'
PIN='439b05843e4adcbf491191ca6970afb9fb64d56ebdd61399bf491d3a16019d47'
READERS=['6887e8d5-8a20-44f6-8f39-55d0a2dc6d6b','6bbfb36c-42d2-4e4e-9489-7abe50f427f8','43906705-4aa9-464f-93bb-973a7e7e9a5e','c0210ac8-8fd0-4890-b90e-c82661e5b582']
DIGESTS={'J1':'399472422944562f00b4793629ba7dacb56a2632b6bb5082b68a3936243cbb55','J3':'8bc9d81af5a493bc2c215b929ec740199ecf3661a24142883b5877799e49e79b'}


def inspect(digests):
    s=bm._read_lock(Q/'screen.lock');m=bm._read_lock(Q/'audit-rooms.lock');check(s['sha256']==SCREEN==m['screen']and m['sha256']==PIN,'wrong screen')
    check(m['rules']==file_hash(ROOT/'docs/benchmark/Q2b-dispute-review.md'),'protocol drift')
    old=elig.prior()|{u for v in s['receipt'].values()for l in v['roster'].values()for g in l for u in g}
    check(len(set(READERS))==4 and not old.intersection(READERS),'reader reuse')
    rows={r['qid']:r for r in author()[0]};heads={};v=[{},{}];roster=[]
    for room,digest,uid in zip(m['rooms'],digests,READERS,strict=True):
        p=Path(room['path']);f=p/'review.json';check(not f.is_symlink()and f.stat().st_nlink==1 and file_hash(f)==digest,'review drift')
        check(file_hash(p/'items.jsonl')==room['sha'] and file_hash(p/'instructions.md')==m['rubric'],'wrong packet');data=unpack((p/'items.jsonl').read_bytes())
        batch=bm._loads(f.read_text());check(set(batch)==set(room['ids'])=={x['id']for x in data},'missing review')
        rep=v[room['round']-1];fam=set();roster.append(dict(reader=uid,digest=digest))
        for obj in data:
            rid=obj.pop('id');key=m['keys'][rid];row=rows[key];k,x=j3.q.views(row);x.pop('question');x.update(j3.q.targets(k))
            check(x==obj and rid==bm._digest(x)[:18] and key not in rep and row['family']not in fam,'identity error');fam.add(row['family'])
            source=batch[rid];check(source['units']and source['safety'] and len(source['targets'])==len(k['facts']),'incomplete audit')
            assessments={}
            for n,(fact,decision)in enumerate(zip(k['facts'],source['targets'],strict=True),1):
                check(decision['id']==n and decision['reason']and decision['expressed']in ('yes','no','ambiguous')and decision['supported']in ('yes','no','ambiguous','na'),'statement error')
                assessments[fact['id']]=decision
            rep[key]=dict(source,targets=assessments)
    check(v[0].keys()==v[1].keys()==set(m['keys'].values())and required(s)<=v[0].keys(),'missing audit cases')
    for key in v[0]:
        heads[key]={};t=rows[key]['truth']
        for f in v[0][key]['targets']:
            concordance=[z[key]['targets'][f]for z in v];heads[key][f]=dict(expected=[f in t['semantic'],f in t['covered']],review=[[x['expressed'],x['supported']]for x in concordance])
    return dict(screen=SCREEN,manifest=PIN,roster=roster,readings=v,classification=heads)
