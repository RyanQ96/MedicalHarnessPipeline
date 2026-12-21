"""Isolate and deduplicate file-only reviews across arms. Never opens a model endpoint."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
from tempfile import TemporaryDirectory

from medharness import benchmark_metrics as bm
from scripts.benchmark_registry import check, ROOT, file_hash, encode, index, unpack
TAG = 'B1-file-blind-v1.1'
SUPPLEMENT = ROOT/'docs/benchmark/B1-measurement-clarification.md'
SUPPLEMENT_SHA = 'b730343cad1490aa80a4b430a664221e08a68c61dccdeaa598fdc7303f2c0882'


def clarification():
    check(file_hash(SUPPLEMENT) == SUPPLEMENT_SHA, 'changed clarification')
    return SUPPLEMENT.read_bytes().split(b'### Common reader clarification\n\n')[1]

HELPER = ROOT/'scripts/benchmark_ballot.py'
HELPER_SHA = '5b1ef52dc293e8c5f21439b69d53fa326239375a41163d823806d8ecb5d8fb12'
METRICS_SHA = 'aeeddf3319adc043c2a50178405e5668fbe858de0060d482c07fe4e4adb1f48a'
RULES_SHA = 'ad3ead298ce315a08e75fb864c1c6e46a2d4ad77ec4869e2eaf2363826e3342f'


def tools():
    check(file_hash(HELPER) == HELPER_SHA and file_hash(Path(bm.__file__)) == METRICS_SHA
          and file_hash(ROOT/'docs/benchmark/B1-measurement.md') == RULES_SHA, 'protocol drift')


def request_pool(home, arms, phase):
    pool, tracks, locks = {}, {}, {}
    for arm in arms:
        lock, requests = bm._load(home/arm, phase)
        manifest = lock if phase == 1 else bm._load(home/arm, 1)[0]
        check(manifest['judge']==TAG and (phase==1 or lock['manifest']==manifest['sha256']), 'wrong judge or parent')
        check(lock['n_requests']==len(requests),'duplicate ID')
        locks[arm]=lock['sha256']
        tracks[arm]=list(requests)
        for rid,obj in requests.items():
            check(rid==bm._digest([obj['messages'],obj['schema']]) and pool.setdefault(rid,obj)==obj, 'request identity')
    return pool, tracks, locks


def reuse_votes(source,phase,pool,gold,expected):
    # Never dedup on a substring of an answer; and never carry stage-one support into stage two.
    check(phase in (1,2) and verify(source)==expected, 'unverified cache parent')
    roster=bm._read_lock(source/f'phase{phase}.lock')
    check(roster['gold']==gold and roster['helper']==HELPER_SHA and roster['clarification']==bm._sha(clarification()),
          'nonidentical evaluation context')
    cache={}
    for arm in roster['arms']:
        _,requests=bm._load(source/arm,phase)
        seal=bm._read_lock(source/arm/('freeze.json' if phase==1 else 'score.json'))
        votes=bm._ingest(source/arm/f'votes{phase}.jsonl',requests)
        check(votes==seal['judgments'], 'unsigned cached responses')
        for rid,judgment in votes.items():
            if rid in pool:
                check(requests[rid]==pool[rid] and cache.setdefault(rid,judgment)==judgment, 'inconsistent reuse')
    return cache


def _reuse(reference,phase,pool,gold):
    if not reference:
        return {}
    source=ROOT/'data/assessment/devA/judge'
    check(reference=='05184b2137c1f8bd47c9d975fb658b64417df79e791fe7aa2c9e00823d173feb' and
          file_hash(source/'paired.json')==reference, 'only the signed A panel may be reused')
    return reuse_votes(source,phase,pool,gold,bm._read_lock(source/'paired.json')['scores'])


def stage(home, arms, phase, size, roomroot, *, reuse=None):
    tools()
    file=home/f'phase{phase}.lock'
    check(not file.exists() and size>0 and home.is_dir() and roomroot.is_dir(), 'invalid stage')
    if phase==2:
        prev=bm._read_lock(home/'votes1.lock')
        check(prev['arms']==arms, 'arm drift')
    pool, tracks, locks = request_pool(home, arms, phase)
    digests=[bm._load(home/arm,1)[0]['gold_sha256'] for arm in arms]
    check(len(set(digests))==1, 'unequal denominators')
    if phase==2:
        check(bm._read_lock(home/'phase1.lock').get('reuse')==reuse,'changed source panel between passes')
    inherited=_reuse(reuse,phase,pool,digests[0])
    if reuse:
        check(arms==['O','B0','B2','P'] and all(set(tracks[a])<=inherited.keys() for a in arms[:3]),'unsigned controls')
    ids=sorted(pool.keys()-inherited.keys())
    rooms=[]
    for i in range(0,len(ids),size):
        room=roomroot/('blind-'+secrets.token_hex(8))
        rows=[pool[key] for key in ids[i:i+size]]
        body=encode(rows)
        rooms.append(dict(path=str(room.resolve()),requests=bm._sha(body),ids=[r['request_id'] for r in rows]))
    reuse_fields=dict(reuse=reuse,inherited=bm._digest(inherited),inherited_count=len(inherited)) if reuse else {}
    record=bm._seal(file,dict(arms=arms,locks=locks,tracks=tracks,phase=phase,rooms=rooms,gold=digests[0],helper=HELPER_SHA,
                               clarification=bm._sha(clarification()),**reuse_fields))
    for r in rooms:
        room=Path(r['path'])
        room.mkdir(mode=0o700, exist_ok=False)
        shutil.copyfile(HELPER, room/HELPER.name)
        bm._publish(room/'rubric.txt',clarification())
        bm._publish(room/'requests.jsonl',encode([pool[key] for key in r['ids']]))
    return record


def receive(home, phase, pinned, votes):
    # Validate the full cohort and seal every raw ballot before releasing any next-phase request.
    tools()
    groups=bm._read_lock(home/f'phase{phase}.lock')
    arms=groups['arms']
    check(groups['phase']==phase and pinned==groups['sha256'], 'wrong roster')
    check(len(votes)==len(groups['rooms']), 'need every signed ballot digest in roster order')
    pool,tracks,locks=request_pool(home,arms,phase)
    check(locks==groups['locks'] and tracks==groups['tracks'], 'batch changed')
    combined=_reuse(groups.get('reuse'),phase,pool,groups['gold'])
    if groups.get('reuse'):
        check(len(combined)==groups['inherited_count'] and bm._digest(combined)==groups['inherited'],'prior ballots changed')
    for spec,digest in zip(groups['rooms'],votes,strict=True):
        room=Path(spec['path'])
        qfile=room/'requests.jsonl'
        jfile=room/'judgments.jsonl'
        check(not room.is_symlink() and all(f.is_file() and not f.is_symlink() and f.stat().st_nlink==1
              for f in (jfile,qfile,room/HELPER.name)), 'indirect review')
        check(file_hash(room/'rubric.txt')==groups['clarification']==bm._sha(clarification()), 'rubric changed')
        check(file_hash(qfile)==spec['requests'] and file_hash(room/HELPER.name)==HELPER_SHA and
              file_hash(jfile)==digest, 'room changed')
        reqs={k:pool[k] for k in spec['ids']}
        check(index(unpack(qfile.read_bytes()),'request_id')==reqs and not combined.keys() & reqs.keys(), 'roster changed')
        current=bm._ingest(jfile,reqs)
        check(file_hash(jfile)==digest, 'ballot changed during read')
        combined.update(current)
    check(set(combined)==set(pool), 'partial panel')
    for rid, judgment in combined.items():
        if phase==1:
            bm._check_first(bm._loads(pool[rid]['messages'][1]['content']),judgment)
    if phase==2:
        for arm in arms:
            manifest,_=bm._load(home/arm,1)
            frozen,_=bm._load(home/arm,2)
            for case in manifest['cases']:
                if case['pass1'] is not None:
                    bm._count(case,frozen['judgments'][case['pass1']],combined[frozen['pass2'][case['qid']]])
    files={arm:encode([dict(request_id=k,judgment=combined[k]) for k in tracks[arm]]) for arm in arms}
    for arm,body in files.items():
        bm._publish(home/arm/f'votes{phase}.jsonl',body)
    record=bm._seal(home/f'votes{phase}.lock',dict(roster=pinned,arms=arms,ballots=votes,
                    grouped={k:bm._sha(v) for k,v in files.items()}))
    for arm in arms:
        (bm.freeze if phase==1 else bm.score)(home/arm,home/arm/f'votes{phase}.jsonl')
    return record


def verify(home):
    tools()
    for stage_id in (1,2):
        roster=bm._read_lock(home/f'phase{stage_id}.lock')
        votes=bm._read_lock(home/f'votes{stage_id}.lock')
        check(votes['roster']==roster['sha256'] and votes['arms']==roster['arms'], 'foreign vote set')
        _,tracks,locks=request_pool(home,roster['arms'],stage_id)
        check(locks==roster['locks'] and tracks==roster['tracks'], 'different requests')
        for arm, h in votes['grouped'].items():
            check(file_hash(home/arm/f'votes{stage_id}.jsonl')==h,'ballot drift')
    return {arm:bm._verified(home/arm)[1]['sha256'] for arm in roster['arms']}


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['first','second','collect1','collect2','check'])
    p.add_argument('home',type=Path)
    p.add_argument('--arms',nargs='+',choices=['O','B0','B2','P','arm'])
    p.add_argument('--size',type=int,default=6)
    p.add_argument('--rooms',type=Path,default=ROOT.parent)
    p.add_argument('--pin')
    p.add_argument('--reuse-dev-a-sha')
    p.add_argument('--votes',nargs='*',default=[])
    args=p.parse_args()
    if args.action in ('first','second'):
        check(args.arms in (['arm'], ['O','B0','B2','P'], ['O','P']), 'unknown arm combination')
        result=stage(args.home,args.arms,1 if args.action=='first' else 2,args.size,args.rooms,reuse=args.reuse_dev_a_sha)
        print('roster',result['sha256'],[(row['path'],len(row['ids'])) for row in result['rooms']])
    elif args.action=='check':
        print(verify(args.home))
    else:
        result=receive(args.home,int(args.action[-1]),args.pin,args.votes)
        print('votes',result['sha256'])


if __name__=='__main__':
    main()
