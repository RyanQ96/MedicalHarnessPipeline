"""Prospective check: every precision credit must be proved by a complete relevant fact group."""
from pathlib import Path
from collections import Counter
from scripts.q2_study import Q as S3, j3, bm, check, paired, ROOT, file_hash, encode, compact, measure, read, read_joint, full, STEPS, prior_ids
from scripts import q2_study as frozen
from scripts import q1_readers as direct
from scripts.q2_oracle_audit import SCREEN
import os

Q=S3.parent/'S4'
LOCK='f77de64b55b3d0b5e6ae1e44a94afd8e8b2f7fb6bccfee025660cb213509754b'
ORDER=('J1','J3')


def verify_labels(row,ledger):
    check(set(ledger)=={'claims','groups','events'},'ledger fields')
    claims=ledger['claims'];events=ledger['events'];groups=ledger['groups'];n=len(claims)
    case,x=direct.views(row);fact_ids={t['id']for t in case['facts']};event_ids={t['id']for t in case['conflicts']}
    check(groups.keys()==fact_ids and n>=1,'incomplete fact inventory')
    canonical=set();last=0
    for i,u in enumerate(claims,1):
        check(type(u['id'])is int and type(u['root'])is int and u['id']==i and 1<=u['root']<=i and u['text'].strip(),'unit error')
        check(type(u['sentence'])is int and 1<=u['sentence']<=len(x['sentences'])and u['sentence']>=last,'bad sentence')
        last=u['sentence'];check(type(u['supported'])is bool and type(u['strict_supported'])is bool and (u['supported'] or not u['strict_supported']),'unlicensed support')
        if u['root']==i:canonical.add(i)
        check(u['root']in canonical,'noncanonical repeated unit')
    check({c['sentence']for c in claims}==set(range(1,len(x['sentences'])+1)),'sentence without a unit')
    for options in groups.values():
        seen=[]
        for g in options:
            check(g and len(g)==len(set(g))and all(type(i)is int for i in g)and set(g)<=canonical,'invalid group')
            check(not any(a<=set(g)or a>=set(g)for a in seen),'nonminimal alternative');seen.append(set(g))
    event_map={}
    for i,e in enumerate(events,1):
        check(type(e['claim'])is int and 1<=e['claim']<=n and (e['match']is None or e['match']in event_ids and e['match']not in event_map),'event error')
        if e['match']is not None:event_map[e['match']]=i
    second=dict(facts=[dict(target=i,groups=[dict(claims=g,same_study=True,all_qualifiers=True,minimal=True)for g in groups[t['id']]])for i,t in enumerate(case['facts'],1)],
                conflicts=[dict(target=i,event=event_map.get(t['id'],0))for i,t in enumerate(case['conflicts'],1)])
    result={}
    for mode,field in [('full_submission','supported'),('strict_excerpt','strict_supported')]:
        good={u['root']for u in claims if u[field]};witness={}
        for t,options in groups.items():
            usable=sorted((sorted(g)for g in options if set(g)<=good),key=lambda g:(len(g),g))
            if usable:witness[t]=usable[0]
        credited={i for group in witness.values()for i in group};promised=row['truth']if mode=='full_submission'else row['truth']['strict_excerpt']
        expect=dict(claims=n,matched=len(credited),unsupported=sum(not u[field]for u in claims),covered=sorted(witness),semantic=sorted(k for k,g in groups.items()if g),conflicts=sorted(event_map),false_events=len(events)-len(event_map))
        check(all((sorted(promised[k])if isinstance(v,list)else promised[k])==v for k,v in expect.items()),'claim ledger is not the oracle: '+row['qid'])
        first=dict(claims=[dict(id=u['id'],duplicate_of=0 if u['root']==u['id']else u['root'],supported=u[field])for u in claims],events=[dict(id=i,duplicate_of=0)for i in range(1,len(events)+1)])
        computed=bm._count(case,first,second);c=computed['counts'];credited_by_code={claims[n-1]['root']for ids in computed['covered_by'].values()for n in ids}
        check(credited_by_code==credited and set(witness)==computed['covered_by'].keys()and computed['conflicts_by']==event_map and
              (c['matched'],c['output'],c['unsupported'],c['fp'],c['reference'])==(len(credited),n,expect['unsupported'],expect['false_events'],len(fact_ids)),'B1 counter and witness mismatch')
        result[mode]=dict(witness=witness,credited=sorted(credited),supported_nonmatching=sorted(good-credited),counts=expect)
    return result


def prior():
    s=bm._read_lock(S3/'screen.lock');check(s['sha256']==SCREEN,'incident archive changed')
    old=prior_ids()|{u for v in s['receipt'].values()for step in v['roster'].values()for group in step for u in group}
    check(len(old)==111,'previous reader drift');return old


def inputs(rows,ledger,board,expected):
    check(file_hash(ROOT/'docs/benchmark/Q2b-oracle-integrity.md')==LOCK and bm._digest(ledger)==expected,'prelock')
    check(len(ledger)==len(rows)==24 and {r['qid']for r in rows}==set(ledger),'incomplete submissions')
    stripped,source=frozen.bundle(rows,board);proof={r['qid']:verify_labels(r,ledger[r['qid']])for r in rows}
    check(len({x['question']for x in rows})==6 and len({x['answer']['response_str']for x in rows})==24 and all(3<=len(x['nuggets'])<=4 and 3<=len(x['answer']['sentences'])<=5 for x in rows),'unexpected board')
    for family in {r['family']for r in rows}:
        items=[r for r in rows if r['family']==family];check(len({bm._digest((r['question'],r['nuggets'],r['conflicts']))for r in items})==1,'target substitution')
    check(len(source['pairs'])>0,'no ordered pairs')
    return stripped,dict(incident=SCREEN,protocol=LOCK,source=source,independent_ledger=expected,witnesses=proof,check=file_hash(Path(__file__)))


def prepare(rows,ledger,board,expected):
    os.umask(0o077);data,doc=inputs(rows,ledger,board,expected);prior();Q.mkdir(mode=0o700,exist_ok=False)
    bm._publish(Q/'cases.jsonl',encode(data));s=bm._seal(Q/'study.lock',doc);print(s['sha256'],s['source']['cases'],len(s['source']['pairs']))
    for name in ORDER:
        for rep in ('r1','r2'):
            mod,step=(direct,'direct')if name=='J1'else(j3,'units');lock=mod.stage(Q/name/rep,step,data,size=6)
            print(name,rep,lock['sha256'],[len(z['ids'])for z in lock['rooms']])


def qualify(rows,ledger,board,expected,pin,digests):
    data,doc=inputs(rows,ledger,board,expected);lock=bm._read_lock(Q/'study.lock');check(lock.pop('sha256')==pin and lock==doc and encode(data)==(Q/'cases.jsonl').read_bytes(),'source changed')
    seen={};observed={};flags={};receipts={};check(set(digests)==set(ORDER),'all returning readers required')
    for j in ORDER:
        blob=(Q/j/'receipts.json').read_bytes();check(bm._sha(blob)==digests[j],'receipt drift');r=bm._loads(blob.decode());receipts[j]=r
        pins=r['pins'];roster=r['roster'];check(pins.keys()==roster.keys()==set(STEPS[j]) and all(len(t)==2 for t in [*pins.values(),*roster.values()]),'phase error');observed[j]=[];flags[j]=[]
        for i,rep in enumerate(('r1','r2')):
            h=Q/j/rep;alerts={}
            if j=='J1':v=read(h,'direct',data,pins['direct'][i],None,roster['direct'][i],seen)
            else:
                units,v=read_joint(h,data,pins,roster,i,seen)
                for uid,w in v.items():
                    issue=dict(inventory=units[uid]['flags'],joint=w['flags'],invalid=w['invalid'])
                    if any(issue.values()):alerts[uid]=issue
            flags[j].append(alerts);observed[j].append({x['qid']:full(x,v[x['qid']],v[x['qid']])['summary']for x in data})
    check(not prior().intersection(seen.values()),'reused reader')
    return dict(study=pin,receipt=receipts,rooms=len(seen),flags=flags,readings=observed,report=measure(rows,observed))
