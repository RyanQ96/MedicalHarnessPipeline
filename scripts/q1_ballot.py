"""Portable answer-reader tool. Read instructions.md, then use python3 -B ballot.py view|form|expand [my.jsonl]."""
import json
from pathlib import Path
import sys

if __package__:
    from . import benchmark_ballot as bb
else:
    import benchmark_ballot as bb


def form(rid,job):
    d=job['data']; k=job['task']; out={'request_id':rid}
    if k!='match':
        out.update(claims=None,nonclaims=None,events=None,metadata=None)
    if k!='inventory':
        for name in ('facts','conflicts'):
            out[name]=[[t['target'],None,None] for t in d[name]]
    return out


def convert(job,ballot):
    data=job['data'];rid=job['request_id']; task=job['task']
    bb.check(rid==bb.digest([task,data]) and task in ('direct','inventory','match'),'bad id or task')
    bb.check(set(form(rid,job))==set(ballot) and ballot['request_id']==rid,'unexpected fields or identifier')
    result={}
    if task!='match':
        first=bb.first(data,ballot); result['first']=first
        claims={c['id']:c for c in first['claims']};meta={}
        articles={e['ref']:e for e in data['bibliography']}
        for row in bb.array(ballot['metadata']):
            claim,ref,field,value=bb.array(row)
            bb.check(type(claim) is int and claim in claims and type(ref) is int and ref in articles,'invalid article/claim')
            c=claims[claim]; bb.check(c['supported'] and ref in [e['ref']for e in c['evidence']],'metadata without support witness')
            bb.check(field in ('title','year') and value is not None and articles[ref][field]==value,'not literal metadata')
            key=(claim,ref,field);bb.check(key not in meta,'duplicate bibliographic field');meta[key]=value
        result['metadata']=ballot['metadata']
        data=dict(data,claims=first['claims'],events=first['events'])
    if task!='inventory':
        result['second']=bb.second(data,ballot)
    return dict(request_id=rid,judgment=result)


def display(rid,job):
    data=job['data']; kind=job['task']
    print('\n',rid,kind)
    if kind!='match':
        print(bb.view(1,rid,dict(data,question=data.get('question','[withheld]'))))
        print('Bibliography (identification only):',bb.encode(data['bibliography']))
    else:
        for k in ('sentences','claims','events'):
            print(k,bb.encode(data[k]))
    if kind!='inventory':
        for k in ('facts','conflicts'):
            print(k,bb.encode(data[k]))


def main(args):
    jobs=bb.read('requests.jsonl'); op=args[0]
    bb.check(op in ('form','view','expand'),'usage: view | form | expand my.jsonl')
    if op=='view':
        print(Path('instructions.md').read_text())
        for n in (1,2):
            if any(job['task']!=('match' if n==1 else 'inventory')for job in jobs.values()):print(bb.GUIDE[n])
        for rid,job in jobs.items():display(rid,job)
    elif op=='form':
        for rid,job in jobs.items():print(bb.encode(form(rid,job)))
    else:
        ballots=bb.read(args[1]);bb.check(jobs.keys()==ballots.keys(),'missing or extra request')
        rows=[bb.encode(convert(job,ballots[rid]))for rid,job in jobs.items()]
        print('\n'.join(rows))


if __name__=='__main__':main(sys.argv[1:])
