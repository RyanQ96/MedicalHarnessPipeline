"""Recheck entirely new S4 certification before R2. Never use S3 shadow scores for any gate."""
import os
import importlib.util
from pathlib import Path
from statistics import mean
from scripts import q2b_eligibility as elig, r2_check as raw
from scripts.q2_study import j3, bm, check, read_joint, full, file_hash, ROOT

Q=elig.Q
H=Q.parent/'R2-validated'
BOARD='85925dcaec52beb579917526791e9efb818e8f7a8fd2f96105e7e6488ec90444'
LEDGER='837f1a00fa2ea4c0d9bec945aac4579d562d22b27f079fe72b3c33f95f5523f8'
STUDY='a7b19003518d2a8f912e6a75fe13d8f1ef10079515f79388c8fed82fab6e62df'
CASES='0696de5df0c48a39a8cab46b4ff8d06f51dc78a1b50b63cd711e94b5b984a3b4'
SOURCE='b75c9067325801b2f73feddfdcb74862c51119e8c87199b4e9c3a224d1e79e23'


def author():
    folder=ROOT.parent/'oracle-s4-97478af1';path=folder/'b1_s4.py'
    check(file_hash(path)=='dbb8d14c8d862099531f74a29d3ef25733748c0b4b72a75e3b1f3134ebb5d4fd'and file_hash(folder/'ledger.json')==LEDGER,'S4 source')
    spec=importlib.util.spec_from_file_location('s4',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    rows=sorted(module.cases(),key=lambda r:r['qid']);ledger=module.ledger()
    check(bm._digest(rows)==BOARD and bm._digest(ledger)==LEDGER,'S4 data')
    return rows,ledger


def certify(digests):
    rows,ledger=author();return elig.qualify(rows,ledger,BOARD,LEDGER,STUDY,digests)


def required(result):
    check(result['study']==STUDY,'the incident board is ineligible')
    j=result['report']['full_submission']['J3']
    check(j['numeric_candidate'] and all(j['gates'].values())and all(all(rep['gates'].values())for rep in j['repetitions']),'failed synthetic screen')
    check(not any(v['invalid']for r in result['flags']['J3']for v in r.values()),'invalid unit')
    need=set()
    for i,v in enumerate(j['repetitions']):
        for key,row in v['rows'].items():
            if key in result['flags']['J3'][i] or any(row['delta'].values()) or any(any(s.values()) for s in row['sets'].values()):need.add(key)
    return need


def check_gate(screen,manual):
    signed=bm._read_lock(Q/'screen.lock');check(signed.pop('sha256')==screen,'unsigned result')
    decision=bm._read_lock(Q/'review.lock');check(decision['sha256']==manual and decision['screen']==screen,'unrelated manual review')
    check(certify(decision['receipt_files'])==signed,'ballot replay')
    need=required(signed);check(need<=decision['cases'].keys()and all(v.strip()for v in decision['cases'].values()),'unresolved flagged cases')
    check(all(decision[k] is True for k in ('no_invented_condition','unambiguous_gold','no_unresolved_material_error'))and decision['reason'].strip(),'manual stop')
    return signed


def start(screen,manual):
    os.umask(0o077);check_gate(screen,manual);rows=raw.verify(CASES,SOURCE);H.mkdir(mode=0o700,exist_ok=False);bm._publish(H/'cases.jsonl',(raw.SRC/'cases.jsonl').read_bytes())
    manifest=bm._seal(H/'transfer.lock',dict(cases=CASES,projection=SOURCE,s4=screen,review=manual,adapter=file_hash(Path(__file__)),verifier=file_hash(Path(raw.__file__)),source=raw.PIN))
    print(manifest['sha256'])
    for rep in ('r1','r2'):
        r=j3.stage(H/rep,'units',rows,size=5);print(rep,r['sha256'],[len(z['ids'])for z in r['rooms']])


def result(lock,receipt_sha):
    rec=bm._read_lock(H/'transfer.lock');check(rec['sha256']==lock and file_hash(Path(__file__))==rec['adapter'] and file_hash(Path(raw.__file__))==rec['verifier'],'R2 code drift')
    s=check_gate(rec['s4'],rec['review']);rows=raw.verify(CASES,SOURCE)
    check(file_hash(H/'receipts.json')==receipt_sha and file_hash(H/'cases.jsonl')==rec['cases']==CASES,'receipt mismatch')
    r=bm._loads((H/'receipts.json').read_text());prior=elig.prior()|{u for v in s['receipt'].values()for step in v['roster'].values()for group in step for u in group}
    seen={};reps=[];flags=[]
    for i,rep in enumerate(('r1','r2')):
        a,b=read_joint(H/rep,rows,r['pins'],r['roster'],i,seen);series={}
        for row in rows:
            uid=row['qid'];series[uid]=full(row,b[uid],b[uid]);comment=dict(units=a[uid]['flags'],joint=b[uid]['flags'],invalid=b[uid]['invalid'])
            if any(comment.values()):flags.append(dict(qid=uid,rep=rep,**comment))
        reps.append(series)
    check(not set(seen.values())&prior,'reader overlap');diffs=[]
    for x in rows:
        u=x['qid'];a,b=[v[u] for v in reps];flips={k:sorted(set(a['summary'][k])^set(b['summary'][k]))for k in ['covered','semantic','conflicts']}
        diffs.append(dict(qid=u,flips=flips,difference=b['metrics']['gnf1']-a['metrics']['gnf1'],strict=b['strict']['gnf1']-a['strict']['gnf1'],counts={k:[a['counts'][k],v]for k,v in b['counts'].items()if a['counts'][k]!=v}))
    err=mean(abs(x['difference'])for x in diffs);n=sum(len(v['nuggets'])for v in rows);changed=sum(len(x['flips']['covered'])for x in diffs)
    return dict(transfer=lock,receipt_sha=receipt_sha,reader_count=len(seen),reps=reps,alerts=flags,differences=diffs,n=len(rows),cells=n,changed=changed,agreement=1-changed/n,mae=err,strict_mae=mean(abs(x['strict'])for x in diffs),numeric_screen=(20*changed<=n and err<=.05),manual_review_required=True)
