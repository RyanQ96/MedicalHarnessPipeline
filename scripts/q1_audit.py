"""Q1 offline score audit. Refuse a mixed, unsealed or partial comparison, retain both votes."""
from collections import Counter
from pathlib import Path
from scripts.q1_study import q, admin, bm, BOARD, D, package, cases, index, paired, file_hash, check
from scripts.judge_compare import analyze

PROTOCOL='d88277f974d8ac4747ee0177b180ec84ba243b2b78666ef64432af2c6978535c'
ARMS=('J0','J1','J2')
REPS=('r1','r2')


def truth(rows):
    out=[]
    for row in rows:
        t=dict(row['truth']);strict=t.pop('strict_excerpt')
        patch={k:v for k,v in strict.items() if (set(v)!=set(t[k]) if isinstance(v,list)else v!=t[k])}
        check(set(patch)<={'covered','matched','unsupported'},'unexpected gold resegmentation')
        out.append(dict(qid=row['qid'],family=row['family'],variant=row['variant'],truth=dict(t,strict_excerpt=patch),
                         targets=[v['id']for v in row['nuggets']],events=[v['id']for v in row['conflicts']]))
    return out


def signed():
    root=bm._read_lock(D/'protocol.lock')
    check(root['sha256']==PROTOCOL and root['board']==BOARD and q.code()==root['impl'] and
          file_hash(Path(admin.__file__))==root['admin'],'qualification context changed')
    import scripts.q1_study as study
    check(file_hash(Path(study.__file__))==root['allocation'],'allocation drift')
    for name,raw in package().items():
        check(bm._sha(raw)==root['files'][name] and (D/name).read_bytes()==raw,'tampered study')
    return q.unpack((D/'cases.jsonl').read_bytes())


def from_serial(home,rows,pin):
    check(admin.verify(home)=={'arm':pin},'serial score differs')
    arm=home/'arm';m=bm._read_lock(arm/'manifest.json');f=bm._read_lock(arm/'freeze.json');s=bm._read_lock(arm/'score.json')
    check(m['answers_sha256']==file_hash(D/'answers.jsonl')and m['gold_sha256']==file_hash(D/'gold.jsonl'),'changed serial input')
    out={}
    for a,k,res in zip(rows,m['cases'],s['per_question'],strict=True):
        qid=a['qid'];check(qid==k['qid']==res['qid'],'missing serial answer')
        first=f['judgments'][k['pass1']];second=s['judgments'][f['pass2'][qid]]
        counts=bm._count(k,first,second);check(all(res[key]==v for key,v in counts.items()),'serial arithmetic')
        out[qid]=q.summary(k,first,second,[])
    return out


def assignment_audit(setup,home,rows,seen):
    phases={'J0':['phase1','phase2'],'J1':['direct'],'J2':['inventory','match']}[setup]
    families={r['qid']:r['family']for r in rows};published=[]
    for i,stage in enumerate(phases,1):
        lock=bm._read_lock(home/(stage+'.lock'))
        votes=bm._read_lock(home/(f'votes{i}.lock' if setup=='J0' else stage+'.votes'))
        check(votes['roster']==lock['sha256'] and not lock.get('reuse'),'unrelated votes')
        if setup=='J0':
            arm=home/'arm'
            mapping=({r['qid']:r['pass1']for r in bm._read_lock(arm/'manifest.json')['cases']}if i==1 else bm._read_lock(arm/'freeze.json')['pass2'])
        else:mapping=lock['cross']
        byrequest={}
        for qid,key in mapping.items():check(byrequest.setdefault(key,families[qid])==families[qid],'shared submission across topics')
        ids=[]
        for room,digest in zip(lock['rooms'],votes.get('digests',votes.get('ballots')),strict=True):
            path=Path(room['path']);check(path not in seen and not path.is_symlink(),'room shared across replications');seen.add(path)
            check(file_hash(path/'requests.jsonl')==room['requests'] and file_hash(path/'judgments.jsonl')==digest,'room changed')
            check(len(room['ids'])==len({byrequest[v]for v in room['ids']}),'variants mixed')
            ids+=room['ids']
        check(set(ids)==byrequest.keys() and len(ids)==len(set(ids)),'partial inventory')
        published.append(dict(phase=stage,n=len(ids),roster=lock['sha256'],votes=votes['sha256']))
    return published


def qualify(pins):
    check(set(pins)==set(ARMS) and all(len(v)==2 for v in pins.values()),'all six independent signatures required')
    rows=signed(); original=cases(); specs=truth(original);readings={k:[]for k in ARMS};history={k:[]for k in ARMS};seen=set()
    for setup in ARMS:
        for rep,pin in zip(REPS,pins[setup],strict=True):
            home=D/setup/rep
            history[setup].append(assignment_audit(setup,home,rows,seen))
            if setup=='J0':result=from_serial(home,rows,pin)
            else:result=q.score(home,rows,{'J1':'direct','J2':'match'}[setup],pin)
            readings[setup].append(result)
    packet=dict(rows=specs,readings=readings,pairs=paired(original));result=analyze(packet)
    return dict(protocol=PROTOCOL,pins=pins,history=history,rooms=len(seen),packet=packet,report=result)
