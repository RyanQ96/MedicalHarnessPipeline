"""R2 non-scoring diagnostic: verify the fixed projection against B1 and archival sources."""
from collections import defaultdict
from pathlib import Path
from statistics import mean
from scripts.benchmark_registry import ROOT, check, file_hash, unpack, index
from scripts.q2_study import j3, bm, prior_ids, read_joint, Q, full
from scripts import q1_readers as q

SRC=ROOT.parent/'r2-independent-127b17f6'
PIN='056c8d4e04aaad9eae4f2721312151842b63920928113de09d98ea9b0b2acfed'
H=Q.parent/'R2'


def rebuild(gold,note,arm):
    uid=gold['qid'];question=gold['question'];check(note['id']==uid and question==note['question'],'question mismatch')
    source=note['arms'][arm];labels=[dict(id=t['id'],text=t['text'])for t in gold['nuggets']];ids=set(index(labels,'id'))
    conflicts=[]
    for j,e in enumerate(gold['conflicts'],1):
        if 'left'in e or 'right'in e:check({e['left'],e['right']}<=ids and e['left']!=e['right'],'invalid event')
        conflicts.append(dict(id=e.get('id',f'c{j}'),text=e['text']))
    check(ids.isdisjoint(index(conflicts,'id')),'conflicting local id')
    spans=list(dict.fromkeys(span for item in source['answer']for span in item['spans']))
    paper=lambda s:s.partition('#')[0];papers=list(dict.fromkeys(map(paper,spans)));num={k:str(i)for i,k in enumerate(papers,1)}
    bibliography={};references=[];lines=[]
    for p in papers:
        excerpts=[source['refs'][s]for s in spans if paper(s)==p];titles={entry['title']for entry in excerpts}
        check(len(titles)==1 and p.isdigit()and bool(next(iter(titles)).strip()),'unverified bibliographic identity')
        title=titles.pop();bibliography[num[p]]=dict(title=title,year=None);lines.append('['+num[p]+'] '+title)
        references.append(dict(reference_id=num[p],record_id=p,ref_excerpt=' ... '.join(z['excerpt']for z in excerpts)))
    sentences=[];body=[]
    for i,item in enumerate(source['answer'],1):
        links=list(dict.fromkeys(num[paper(s)]for s in item['spans']));text=item['text'];check(links and text.strip(),'empty citation')
        sentences.append({f'sentence{i}':dict(text=text,supported_citations=links)});body.append(text+''.join(' ['+str(n)+']'for n in links))
    answer=dict(metadata=dict(info_need_id=uid,info_need=question),response_str='\n'.join(body)+'\n\nReferences\n'+'\n'.join(lines),sentences=sentences,references=references)
    return dict(qid=uid,family=uid,question=question,nuggets=labels,conflicts=conflicts,answer=answer,bibliography=bibliography)


def projection():
    check(file_hash(SRC/'source.lock')==PIN,'projection parents changed');waves=bm._loads((SRC/'source.lock').read_text())['waves']
    check([(s['wave'],s['arm'])for s in waves]==[('w19','F'),('w19b','F'),('ef2','C')],'different waves')
    rows=[];b1=ROOT/'data/benchmark/B1';meta=bm._loads((b1/'manifest.json').read_text())
    check(file_hash(b1/'manifest.json')=='8bb3ca84a0a26c2f42da311755a4a78ef589de6a577fb90a24d9d683eb79bac8'and file_hash(b1/'catalog.jsonl')==meta['files']['catalog.jsonl'],'catalog drift')
    catalog=unpack((b1/'catalog.jsonl').read_bytes());eligible={r['qid'] for r in catalog if r['role']=='diagnostic'}
    others={str(p)for r in catalog if r['role']!='diagnostic'for p in r['pmids']}
    for w in waves:
        parent=ROOT.parent/'wt-evidence-first-97478af1'if w['wave']=='ef2'else ROOT
        src=parent/'docs/results'/w['wave'];check(all(file_hash(src/k)==h for k,h in w['files'].items()),'source drift')
        gold=unpack((src/'gold.jsonl').read_bytes());questions=bm._loads((src/'notebook.json').read_text())['questions']
        check(len(gold)==len(questions)==6,'panel size')
        rows.extend(rebuild(g,n,w['arm'])for g,n in zip(gold,questions,strict=True))
    check(index(rows,'qid').keys()==eligible and len(rows)==18 and sum(len(t['nuggets'])for t in rows)==48,'not full diagnostic cohort')
    check(others.isdisjoint({r['record_id']for x in rows for r in x['answer']['references']}),'unexpected source overlap')
    for r in rows:q.views(r)
    return rows


def verify(case_hash,seal_hash):
    check(file_hash(SRC/'projection.lock')==seal_hash and file_hash(SRC/'cases.jsonl')==case_hash,'not signed')
    original=projection();check(unpack((SRC/'cases.jsonl').read_bytes())==original,'altered projection');return original


def start(case_hash,seal_hash,s3_pin):
    import os
    os.umask(0o077);rows=verify(case_hash,seal_hash);s=bm._read_lock(Q/'screen.lock')
    check(s['sha256']==s3_pin and s['report']['full_submission']['J3']['numeric_candidate'],'no numerical qualification')
    check(not any(v['invalid']for r in s['flags']['J3']for v in r.values()),'unresolved invalid claim')
    H.mkdir(mode=0o700,exist_ok=False);bm._publish(H/'cases.jsonl',(SRC/'cases.jsonl').read_bytes())
    seal=bm._seal(H/'transfer.lock',dict(cases=case_hash,projection=seal_hash,s3=s3_pin,adapter=file_hash(Path(__file__)),source=PIN))
    print(seal['sha256'])
    for rep in ('r1','r2'):
        r=j3.stage(H/rep,'units',rows,size=5);print(rep,r['sha256'],[len(z['ids'])for z in r['rooms']])


def result(lock,receipt_sha):
    rec=bm._read_lock(H/'transfer.lock');check(rec['sha256']==lock and file_hash(Path(__file__))==rec['adapter'],'replay code drift')
    rows=verify(rec['cases'],rec['projection']);s3=bm._read_lock(Q/'screen.lock');check(s3['sha256']==rec['s3'],'unrelated synthetic screen')
    check(file_hash(H/'receipts.json')==receipt_sha and file_hash(H/'cases.jsonl')==rec['cases'],'receipt mismatch')
    r=bm._loads((H/'receipts.json').read_text());prior=prior_ids()|{u for v in s3['receipt'].values()for step in v['roster'].values() for group in step for u in group}
    reps=[];seen={};alerts=[]
    for i,rep in enumerate(('r1','r2')):
        a,b=read_joint(H/rep,rows,r['pins'],r['roster'],i,seen);series={}
        for row in rows:
            u=row['qid'];series[u]=full(row,b[u],b[u]);flags=dict(units=a[u]['flags'],joint=b[u]['flags'],invalid=b[u]['invalid'])
            if any(flags.values()):alerts.append(dict(qid=u,rep=rep,**flags))
        reps.append(series)
    check(not set(seen.values())&prior,'reused readers')
    diffs=[]
    for x in rows:
        u=x['qid'];a,b=[r[u]for r in reps];flips={k:sorted(set(a['summary'][k])^set(b['summary'][k]))for k in ['covered','semantic','conflicts']}
        diffs.append(dict(qid=u,flips=flips,difference=b['metrics']['gnf1']-a['metrics']['gnf1'],strict=b['strict']['gnf1']-a['strict']['gnf1'],counts={k:[a['counts'][k],v]for k,v in b['counts'].items()if a['counts'][k]!=v}))
    err=mean(abs(x['difference'])for x in diffs);n=sum(len(v['nuggets'])for v in rows);changed=sum(len(x['flips']['covered'])for x in diffs)
    return dict(transfer=lock,receipt_sha=receipt_sha,reader_count=len(seen),reps=reps,alerts=alerts,differences=diffs,n=len(rows),cells=n,changed=changed,agreement=1-changed/n,mae=err,strict_mae=mean(abs(x['strict'])for x in diffs),numeric_screen=(20*changed<=n and err<=.05))
