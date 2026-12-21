"""Q2 isolated administration for immutable answer-only units and a fresh joint verifier."""
import argparse
from pathlib import Path
import os
import secrets
from collections import defaultdict
from scripts.benchmark_registry import ROOT,check,encode,unpack,index,file_hash
from scripts import q2_ballot as b,q1_readers as q
from medharness import benchmark_metrics as bm

LOCK='d57d472e07fc89f85fcfa4aa8e7acd2e1abe5a4d94760e817c4f2ff2c10b4555'
HOME=ROOT/'data/assessment/Q2'


def files(task):
    check(task in ('units','joint') and file_hash(ROOT/'docs/benchmark/Q2-measurement.md')==LOCK,'unfrozen Q2')
    return {'instructions.md':(b.UNITS if task=='units'else b.JOINT).encode(), 'ballot.py':Path(b.__file__).read_bytes(),
            'q1_ballot.py':Path(b.one.__file__).read_bytes(), 'benchmark_ballot.py':Path(b.bb.__file__).read_bytes()}


def impl(task):
    return dict(q.code(),**{k:bm._sha(v)for k,v in files(task).items()},admin=file_hash(Path(__file__)),protocol=LOCK)


def job(task,row,prior=None):
    k,x=q.views(row)
    if task=='units':d=dict(sentences=[dict(sentence=s['sentence'],text=s['text'])for s in x['sentences']])
    else:
        check(task=='joint'and prior is not None,'missing units')
        d=dict(sentences=x['sentences'],excerpts=x['excerpts'],bibliography=x['bibliography'],units=prior['units'],**q.targets(k))
    return dict(request_id=bm._digest([task,d]),task=task,data=d)


def jobs(home,task,rows,prevpin):
    if task=='units':check(prevpin is None,'unrelated parent');prior={}
    else:prior=verify(home,'units',rows,prevpin)
    keys={};pool={};groups=defaultdict(set);byid=index(rows,'qid')
    for key,row in byid.items():
        item=job(task,row,prior.get(key));rid=item['request_id'];keys[key]=rid
        check(pool.setdefault(rid,item)==item,'collision');groups[row['family']].add(rid)
    check(sum(map(len,groups.values()))==len(pool),'shared assignment across families')
    return keys,pool,groups


def stage(home,task,rows,prevpin=None,*,size=5,rooms=ROOT.parent):
    home=Path(home);os.umask(0o077);check(len(rows)>0 and size>0 and not(home/(task+'.lock')).exists(),'invalid root')
    keys,pool,groups=jobs(home,task,rows,prevpin)
    bins=[[]for _ in range(max(max(map(len,groups.values())),(len(pool)+size-1)//size))]
    for _,ids in sorted(groups.items(),key=lambda item:(-len(item[1]),item[0])):
        for r,k in zip(sorted(bins,key=len),sorted(ids)):r.append(k)
    rosters=[]
    for ids in bins:
        ids.sort();check(0<len(ids)<=size,'capacity')
        folder=rooms/('blind-'+secrets.token_hex(8));body=encode([pool[k]for k in ids]);rosters.append(dict(path=str(folder.resolve()),ids=ids,requests=bm._sha(body)))
    home.mkdir(exist_ok=True,parents=True);rec=bm._seal(home/(task+'.lock'),dict(rooms=rosters,impl=impl(task),task=task,cross=keys,inputs=bm._digest(rows),previous=prevpin))
    for room in rosters:
        path=Path(room['path']);path.mkdir(mode=0o700,exist_ok=False)
        for name,body in files(task).items():bm._publish(path/name,body)
        bm._publish(path/'requests.jsonl',encode([pool[k]for k in room['ids']]))
    return rec


def ballots(home,task,rows,pin,digests):
    rec=bm._read_lock(home/(task+'.lock'));check(rec['sha256']==pin and rec['impl']==impl(task)and rec['task']==task and rec['inputs']==bm._digest(rows),'roster drift')
    keys,pool,groups=jobs(home,task,rows,rec['previous']);check(keys==rec['cross'],'different source')
    families={rid:k for k,ids in groups.items()for rid in ids};byid={}
    for room,digest in zip(rec['rooms'],digests,strict=True):
        folder=Path(room['path']);ids=room['ids'];check(not folder.is_symlink() and len(ids)==len({families[k]for k in ids}),'invalid room')
        expected={k:bm._sha(v)for k,v in files(task).items()};expected.update({'requests.jsonl':room['requests'],'judgments.jsonl':digest})
        for name,h in expected.items():
            f=folder/name;check(f.is_file()and not f.is_symlink()and f.stat().st_nlink==1 and file_hash(f)==h,'changed room: '+name)
        check(encode([pool[k]for k in ids])==(folder/'requests.jsonl').read_bytes(),'packet drift')
        raw=b.bb.read(folder/'my.jsonl');out=b.bb.read(folder/'judgments.jsonl');check(set(ids)==raw.keys()==out.keys()and not byid.keys()&raw.keys(),'unexpected vote')
        for rid in ids:
            check(b.convert(pool[rid],raw[rid])==out[rid],'unanchored judgment');byid[rid]=out[rid]['judgment']
        check(file_hash(folder/'judgments.jsonl')==digest,'changed vote')
    check(byid.keys()==pool.keys(),'incomplete panel')
    if task=='joint':
        for row in rows:
            k,x=q.views(row);v=byid[keys[row['qid']]];bm._validate(v['first'],bm.SCHEMA1);bm._check_first(x,v['first']);bm._validate(v['second'],bm.SCHEMA2);bm._count(k,v['first'],v['second'])
    return dict(roster=pin,digests=digests,by_id=byid)


def collect(home,task,rows,pin,digests):
    return bm._seal(home/(task+'.votes'),ballots(home,task,rows,pin,digests))


def verify(home,task,rows,pin):
    rec=bm._read_lock(home/(task+'.lock'));v=bm._read_lock(home/(task+'.votes'))
    check(v.pop('sha256')==pin and ballots(home,task,rows,rec['sha256'],v['digests'])==v,'wrong signed votes')
    return {qid:v['by_id'][rid]for qid,rid in rec['cross'].items()}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['stage','collect']);p.add_argument('home',type=Path);p.add_argument('task',choices=['units','joint']);p.add_argument('--cases',type=Path,required=True);p.add_argument('--hash',required=True);p.add_argument('--pin');p.add_argument('--votes',nargs='+');p.add_argument('--size',type=int,default=5)
    a=p.parse_args();os.umask(0o077);data=a.cases.read_bytes();check(bm._sha(data)==a.hash,'input change');rows=unpack(data)
    if a.mode=='stage':
        r=stage(a.home,a.task,rows,a.pin,size=a.size);print(r['sha256'],[(i['path'],len(i['ids']))for i in r['rooms']])
    else:print(collect(a.home,a.task,rows,a.pin,a.votes)['sha256'])


if __name__=='__main__':main()
