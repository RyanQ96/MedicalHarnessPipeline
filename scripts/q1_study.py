"""Pin the untouched S2 test matrix and review assignments. No scores in this step."""
from pathlib import Path
from collections import defaultdict
import os
from scripts import q1_readers as q, b1_blind_admin as admin
from scripts.b1_s2 import cases
from scripts.benchmark_registry import ROOT, check, encode, file_hash, index
from medharness import benchmark_metrics as bm

D=ROOT/'data/assessment/qualification'
BOARD='8e66227c9c3b3f2173e28d44da49f80f3c9aeede7a73d350f2f570ca50e36c0c'


def gold(rows):
    return [dict(qid=r['qid'],question=r['question'],nuggets=r['nuggets'],conflicts=r['conflicts'])for r in rows]


def paired(rows):
    # All strict within-family F1 orderings under the full-submission oracle. No selection from observations.
    def value(r):
        t=r['truth'];p=t['matched']/t['claims'];v=len(t['covered'])/len(r['nuggets'])
        return 2*p*v/(p+v) if p+v else 0
    return [[r['qid'],s['qid']] for r in rows for s in rows if r['family']==s['family'] and value(r)>value(s)+1e-10]


def package():
    rows=cases();check(bm._digest(rows)==BOARD and len(index(rows,'qid'))==28,'unlocked S2')
    # Never include oracle or experimental variant in any reader request.
    records=[{k:v for k,v in r.items() if k not in ('truth','variant')}for r in rows]
    return {'cases.jsonl':encode(records),'answers.jsonl':encode([r['answer']for r in rows]),
            'gold.jsonl':encode(gold(rows)),'pairs.json':(bm._json(paired(rows))+'\n').encode()}


def j0stage(home,phase):
    # B1 reader schema / semantic prompts / validation / reduction untouched. Only distribute
    # requests across rooms to guarantee one variant per family, as for J1 and J2.
    admin.tools();arms=['arm'];pool,tracks,locks=admin.request_pool(home,arms,phase)
    manifest=bm._load(home/'arm',1)[0]; families={r['qid']:r['family'] for r in cases()}
    if phase==1:rid={r['qid']:r['pass1'] for r in manifest['cases']}
    else:
        prev=bm._read_lock(home/'votes1.lock');check(prev['arms']==arms,'source');rid=bm._load(home/'arm',2)[0]['pass2']
    check(set(rid)==set(families) and set(rid.values())==set(pool),'missing job')
    f=defaultdict(set)
    for key,request in rid.items():f[families[key]].add(request)
    bins=[[]for _ in range(max(map(len,f.values())))];seen=set();rooms=[]
    for _,group in sorted(f.items(),key=lambda pair:(-len(pair[1]),pair[0])):
        for slot,k in zip(sorted(bins,key=len),sorted(group-seen)):
            slot.append(k);seen.add(k)
    check(seen==set(pool),'incomplete job allocation')
    for slot in bins:
        keys=sorted(slot);path=ROOT.parent/('blind-'+q.secrets.token_hex(8));body=encode([pool[key]for key in keys]);rooms.append(dict(path=str(path.resolve()),requests=bm._sha(body),ids=keys))
    record=bm._seal(home/f'phase{phase}.lock',dict(arms=arms,locks=locks,tracks=tracks,phase=phase,rooms=rooms,gold=manifest['gold_sha256'],helper=admin.HELPER_SHA,clarification=bm._sha(admin.clarification())))
    for r in rooms:
        room=Path(r['path']);room.mkdir(mode=0o700,exist_ok=False)
        for name,raw in [('benchmark_ballot.py',admin.HELPER.read_bytes()),('rubric.txt',admin.clarification()),('requests.jsonl',encode([pool[key]for key in r['ids']]))]:bm._publish(room/name,raw)
    return record


def prepare():
    os.umask(0o077);docs=package();D.mkdir(mode=0o700,exist_ok=False)
    for name,data in docs.items():bm._publish(D/name,data)
    parent=bm._seal(D/'protocol.lock',dict(board=BOARD,qualification=q.LOCK,impl=q.code(),
          files={k:bm._sha(v) for k,v in docs.items()},admin=file_hash(Path(admin.__file__)),allocation=file_hash(Path(__file__)),
          repeats=2,pairs=len(paired(cases())),pair_rule='Every strict within-family full-submission oracle GNF1 ordering before votes; no removal.'))
    print('study',parent['sha256'],parent['files'],parent['pairs'])
    rows=q.unpack(docs['cases.jsonl'])
    for setup,step in [('J0','first'),('J1','direct'),('J2','inventory')]:
        for rep in ('r1','r2'):
            home=D/setup/rep
            if setup=='J0':
                bm.prepare(D/'answers.jsonl',D/'gold.jsonl',home/'arm',judge=admin.TAG);r=j0stage(home,1)
            else:r=q.stage(home,step,rows)
            print(setup,rep,r['sha256'],[(Path(k['path']).name,len(k['ids']))for k in r['rooms']])


if __name__=='__main__':prepare()
