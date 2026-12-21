"""Real-text transfer: reconstruct all signed votes and report repeatability, never choose an arm."""
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean
from pathlib import Path
from uuid import UUID
from scripts.r1_transfer import q, H, PROTOCOL, S2, check, records, bm, encode, file_hash
from scripts.b1_same_witness import local, compare

ROOT_PIN='94490e391230fcaf1fa2c4aef700e526ab85a826a26265b62ac3a3e38f4725cf'
STEPS={'J1':('direct',),'J2':('inventory','match')}
REPS=['r1','r2']


def read(home,step,rows,pin,prev,reader_ids,rooms):
    lock=bm._read_lock(home/(step+'.lock'));v=bm._read_lock(home/(step+'.votes'))
    check(lock['task']==step and lock['previous']==prev and lock['protocol']==q.LOCK and v['sha256']==pin,'wrong ballot')
    check(lock['rubric']==bm._sha(q.instructions(step)),'rubric drift')
    final=q.verified(home,step,pin,rows); earlier=q.verified(home,'inventory',prev,rows) if prev else {}
    jobs={};family={}
    for r in rows:
        job=q.host(r,step,earlier);rid=job['request_id'];uid=r['qid']
        check(lock['cross'][uid]==rid and jobs.setdefault(rid,job)==job and family.setdefault(rid,r['family'])==r['family'],'job mismatch')
    visited=set()
    for room,digest,uid in zip(lock['rooms'],v['digests'],reader_ids,strict=True):
        p=Path(room['path']);reader=str(UUID(uid))
        check(p.name not in rooms and reader not in rooms.values() and not p.is_symlink(),'reused room/reader')
        rooms[p.name]=reader;ids=room['ids']
        check(len(ids)==len({family[key]for key in ids}) and not visited.intersection(ids),'repeated family or request')
        visited.update(ids)
        for name,h in [('requests.jsonl',room['requests']),('instructions.md',lock['rubric']),('judgments.jsonl',digest),('ballot.py',lock['impl']['q1_ballot.py']),('benchmark_ballot.py',lock['impl']['benchmark_ballot.py'])]:
            f=p/name;check(f.is_file() and not f.is_symlink() and f.stat().st_nlink==1 and file_hash(f)==h,'changed room file')
        check((p/'requests.jsonl').read_bytes()==encode([jobs[key]for key in ids]),'foreign request data')
        raw=q.ballot.bb.read(p/'my.jsonl');submitted=q.ballot.bb.read(p/'judgments.jsonl');check(raw.keys()==submitted.keys()==set(ids),'room gap')
        for key in ids:
            check(q.ballot.convert(jobs[key],raw[key])==submitted[key] and submitted[key]['judgment']==v['by_id'][key],'signed ballot mismatch')
    check(visited==jobs.keys(),'incomplete transfer')
    return final


def full(row,a,b):
    k,data=q.views(row);first=a['first'];second=b['second'];meta=a['metadata'];bm._check_first(data,first)
    bm._validate(first,bm.SCHEMA1);bm._validate(second,bm.SCHEMA2)
    counts=bm._count(k,first,second);summary=q.summary(k,first,second,meta);strict=dict(counts['counts'])
    for key,val in summary['strict_excerpt'].items():strict[key]=len(val)if key=='covered'else val
    check(bm._metrics(strict)['gnf1']<=bm._metrics(counts['counts'])['gnf1'],'strict increases credit')
    return dict(first=first,second=second,metadata=meta,metrics=bm._metrics(counts['counts']),strict=bm._metrics(strict),summary=summary,**counts)


def compare_reads(rows,byid,readings):
    changes=[];sentinels=[];groups=defaultdict(list);den=0
    for key in byid:
        row=rows[key];raw=byid[key];x,y=[r[key]for r in readings];qname=raw['qid'];arm=raw['arm']
        flips={k:sorted(set(x['summary'][k])^set(y['summary'][k]))for k in ('covered','semantic','conflicts')}
        n=len(row['nuggets']);den+=n
        assert n==x['counts']['reference']==y['counts']['reference']
        change={k:[x['counts'][k],y['counts'][k]]for k in ('output','matched','unsupported','duplicates','tp','fp','fn')if x['counts'][k]!=y['counts'][k]}
        diff={k:y['metrics'][k]-x['metrics'][k]for k in ('gnf1','gnp','gnr')};diff['strict']=y['strict']['gnf1']-x['strict']['gnf1']
        changes.append(dict(key=key,flips=flips,counts=change,difference=diff))
        groups[qname].append(key)
        if arm not in ('B0','P'):continue
        for rep,v in enumerate((x,y),1):
            excluded={'W12_EXT_01':['n1'],'W16_EXT_03':['n1','n2','n3','n4'],'W17_EXT_07':['n1','n2','n3','n4'],'W17_EXT_11':['n2'],'W12_EXT_15':['n1']}.get(qname,[])
            unexpected=sorted(set(excluded)&set(v['summary']['semantic']))
            invented=[c['id']for c in v['first']['claims']if qname in ('W16_EXT_03','W17_EXT_07') and 'placebo' in c['text'].lower()]
            if unexpected or invented:sentinels.append(dict(key=key,rep=rep,semantic=unexpected,inserted=invented))
    return dict(answers=len(byid),cells=den,flips=sum(len(i['flips']['covered'])for i in changes),
                semantic_flips=sum(len(i['flips']['semantic'])for i in changes),
                agreement=1-sum(len(i['flips']['covered'])for i in changes)/den,
                mae=mean(abs(i['difference']['gnf1'])for i in changes),strict_mae=mean(abs(i['difference']['strict'])for i in changes),
                changed_f1=sum(i['difference']['gnf1']!=0 for i in changes),
                changed_counts=sum('output'in i['counts']for i in changes),sentinels=sentinels,changes=changes)


def invariants(rows,mapping,readings):
    result=[]
    for a,b in combinations(mapping,2):
        if mapping[a]['qid']!=mapping[b]['qid']:continue
        def identity(key):
            data=q.views(rows[key])[1];return bm._digest(data)
        if identity(a)==identity(b):
            check(all(r[a]==r[b] for r in readings),'identical input drift');continue
        for rep,v in enumerate(readings,1):
            x,y=[local(q.views(rows[i])[1],v[i]['first'],v[i]) for i in (a,b)]
            r=compare(x,y)
            if r['shared']:
                result.append(dict(a=a,b=b,rep=rep,**r))
    return result


def audit(pins,roster):
    prior=bm._read_lock(H.parent/'qualification/qualified.lock');check(prior['sha256']==S2,'prior lock')
    rooms=dict(prior['reader_roster']);rows,info=records();l=bm._read_lock(H/'transfer.lock')
    check(l.pop('sha256')==ROOT_PIN and info==l and (H/'cases.jsonl').read_bytes()==encode(rows),'source or execution drift')
    byid={r['qid']:r for r in rows};mapping=info['mapping'];seen={}
    for row in rows:seen.setdefault(q.host(row,'direct',{})['request_id'],row['qid'])
    unique={key:mapping[key]for key in seen.values()};check(len(unique)==20,'unexpected submission count')
    result={};check(set(pins)==set(roster)==STEPS.keys(),'incomplete setup comparison')
    for j,steps in STEPS.items():
        readouts=[];check(set(pins[j])==set(roster[j])==set(steps),'missing phase')
        for i,rep in enumerate(REPS):
            home=H/j/rep;views=[];prev=None
            for step in steps:
                check(len(pins[j][step])==len(roster[j][step])==2,'missing repetition')
                pin=pins[j][step][i];views.append(read(home,step,rows,pin,prev,roster[j][step][i],rooms));prev=pin
            readouts.append({key:full(byid[key],views[0][key],views[-1][key])for key in mapping})
        result[j]=dict(readings=readouts,unique=compare_reads(byid,unique,readouts),all=compare_reads(byid,mapping,readouts),
                       local=invariants(byid,mapping,readouts))
    cross=[]
    for key in unique:
        obs=[obs[key] for v in result.values()for obs in v['readings']]
        varying={k:sorted(set.union(*sets)-set.intersection(*sets))for k in ['covered','semantic','conflicts']if (sets:=[set(o['summary'][k])for o in obs])}
        cross.append(dict(key=key,varying=varying,values=[o['metrics']['gnf1']for o in obs],outputs=[o['counts']['output']for o in obs]))
    return dict(source=ROOT_PIN,protocol=PROTOCOL,pins=pins,roster=roster,unique=list(unique),varying=cross,results=result,
                new_readers=len(rooms)-len(prior['reader_roster']),audit=file_hash(Path(__file__)))
