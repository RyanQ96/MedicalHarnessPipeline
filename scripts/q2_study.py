"""Preregistered S3 comparison, reuses Q1's exact-fraction gates, never invents a J0 result."""
import os
from pathlib import Path
from uuid import UUID
from scripts import q2_admin as j3, judge_compare as comp
from scripts.q1_audit import truth, paired
from scripts.r1_audit import read, full
from scripts.benchmark_registry import ROOT, file_hash, check, encode, unpack, index
from medharness import benchmark_metrics as bm

Q=j3.HOME/'S3'
STEPS={'J1':['direct'],'J3':['units','joint']}


def compact(original):
    specs=truth(original);gold={};catalog={}
    for r in specs:
        uid=r['qid'];row=dict(qid=uid,family=r['family'],variant=r['variant'],targets=comp._ids(r['targets'],uid),events=comp._ids(r['events'],uid))
        check(uid and uid not in catalog and row['targets'],'invalid target row');catalog[uid]=row;gold[uid]=comp._views(r['truth'],row,'truth')
    return catalog,gold


def measure(original,observed):
    catalog,gold=compact(original);check(set(observed)==set(STEPS),'incomplete designs');out={}
    for j,arr in observed.items():
        check(len(arr)==2 and all(set(a)==catalog.keys()for a in arr),'incomplete repeats')
        v=[{u:comp._views(x,catalog[u],j)for u,x in a.items()}for a in arr]
        for view,name in enumerate(('full_submission','strict_excerpt')):
            truth_={u:t[view]for u,t in gold.items()};votes=[{u:t[view]for u,t in a.items()}for a in v]
            out.setdefault(name,{})[j]=comp._json(comp._setup(catalog,truth_,votes,paired(original)))
    return out


def bundle(original,expected):
    check(bm._digest(original)==expected and len(original)==24,'S3 board change')
    catalog,_=compact(original);check(len({x['family']for x in catalog.values()})==6 and all(sum(y['family']==x['family'] for y in catalog.values())==4 for x in catalog.values()),'family size')
    rows=[{k:r[k]for k in ('qid','family','question','answer','nuggets','conflicts','bibliography')}for r in original]
    for row in rows:
        _,data=j3.q.views(row);body,split,refs=row['answer']['response_str'].partition('\nReferences\n');check(split and all(s['text'].rstrip('.')in body for s in data['sentences']),'synthetic reference layout')
        for ref in row['answer']['references']:
            k=ref['reference_id'];m=row['bibliography'][k];lines=[l for l in refs.splitlines()if l.startswith('['+k+'] ')]
            check(len(lines)==1 and m['title'].rstrip('.') in lines[0] and str(m['year'])in lines[0] and ref['record_id']in lines[0],'unverified label')
    return rows,dict(board=expected,protocol=j3.LOCK,blind=j3.impl('units'),joint=j3.impl('joint'),cases=bm._sha(encode(rows)),
                     pairs=paired(original),labels=bm._digest(truth(original)),analyzer=file_hash(Path(comp.__file__)),study=file_hash(Path(__file__)))


def prepare(original,expected):
    os.umask(0o077);rows,info=bundle(original,expected);Q.mkdir(mode=0o700,parents=True,exist_ok=False)
    bm._publish(Q/'cases.jsonl',encode(rows));m=bm._seal(Q/'study.lock',info);print(m['sha256'],m['cases'],len(m['pairs']))
    for j in STEPS:
        for rep in ('r1','r2'):
            home=Q/j/rep
            lock=j3.stage(home,'units',rows,size=6) if j=='J3'else j3.q.stage(home,'direct',rows,size=6)
            print(j,rep,lock['sha256'],[len(spec['ids'])for spec in lock['rooms']])


def prior_ids():
    base=ROOT/'data/assessment';s=bm._read_lock(base/'qualification/qualified.lock');r=bm._read_lock(base/'R1/repeat.lock');x=bm._read_lock(base/'R1/disputes.votes')
    prev=set(s['reader_roster'].values())|set(x['readers'])|{uid for study in r['roster'].values()for step in study.values()for line in step for uid in line}
    check(len(prev)==87,'prior reader identity');return prev


def read_joint(home,rows,pins,readers,idx,seen):
    results=[]
    for step in ('units','joint'):
        lock=bm._read_lock(home/(step+'.lock'));pin=pins[step][idx]
        if step=='joint':check(lock['previous']==pins['units'][idx],'wrong parent')
        ids=readers[step][idx]
        for room,reader in zip(lock['rooms'],ids,strict=True):
            key=Path(room['path']).name;uid=str(UUID(reader));check(key not in seen and uid not in seen.values(),'duplicate reader');seen[key]=uid
        results.append(j3.verify(home,step,rows,pin))
    return results


def qualify(original,board,pin,receipts):
    rows,info=bundle(original,board);lock=bm._read_lock(Q/'study.lock')
    check(lock.pop('sha256')==pin and lock==info and encode(rows)==(Q/'cases.jsonl').read_bytes(),'study drift')
    commands=prior_ids();seen={};readings={};flags={};check(set(receipts)==set(STEPS),'missing receipts')
    for j,steps in STEPS.items():
        readings[j]=[];flags[j]=[];pins=receipts[j]['pins'];readers=receipts[j]['roster']
        check(set(steps)==pins.keys()==readers.keys()and all(len(a)==2 for a in [*pins.values(),*readers.values()]),'missing phase')
        for i,rep in enumerate(('r1','r2')):
            home=Q/j/rep;alerts={}
            if j=='J1':v=read(home,'direct',rows,pins['direct'][i],None,readers['direct'][i],seen)
            else:
                units,v=read_joint(home,rows,pins,readers,i,seen)
                for key in v:
                    f=dict(inventory=units[key]['flags'],joint=v[key]['flags'],invalid=v[key]['invalid'])
                    if any(f.values()):alerts[key]=f
            readings[j].append({r['qid']:full(r,v[r['qid']],v[r['qid']])['summary']for r in rows});flags[j].append(alerts)
    check(not commands.intersection(seen.values()),'prior reader reused');summary=measure(original,readings)
    return dict(study=pin,receipt=receipts,rooms=len(seen),flags=flags,readings=readings,report=summary)
