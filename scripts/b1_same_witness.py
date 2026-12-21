"""Post-lock diagnostic for contradictory readings of unchanged text. Never modifies scores.

A flag is a request to audit, not a verdict: previous sentences and coreference may differ.
Require a complete matching tuple of sentence text + ordered linked submitted excerpts,
including multiplicity and with no dependence on arbitrary article numbering. A conservative
flag requires *every* occurrence in the credited witness to be unchanged. Keep changed local
support and context separate. Never attach this to generation or choose a preferred reading.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import os
from medharness import benchmark_metrics as bm
from scripts.b1_paired import report
from scripts.benchmark_registry import check, index, file_hash


def local(payload, first, row):
    articles={ref['ref']:ref['text'] for ref in payload['excerpts']}
    signatures={s['sentence']:bm._digest([s['text'],[articles[r] for r in s['refs']]]) for s in payload['sentences']}
    places=defaultdict(list)
    for n,key in signatures.items():
        places[key].append(n)
    claims=first['claims']
    locations={c['id']:c['sentence'] for c in claims}
    inventory=defaultdict(list)
    credited={v for group in row['covered_by'].values()for v in group}
    totals=Counter()
    for c in claims:
        n=c['sentence']
        inventory[n].append((c['text'],c['supported'],bool(c['duplicate_of'])))
        label=('neutral' if c['id'] in row['neutral'] else 'credited' if c['id'] in credited else
               'unsupported' if not c['supported'] else 'supported_other')
        totals[label]+=1
        if c['duplicate_of']:
            totals['repeated_'+label]+=1
    check(len(claims)==row['counts']['raw_output'] and totals['credited']==row['counts']['matched']
          and totals['neutral']==row['counts']['neutralized'] and totals['unsupported']==row['counts']['unsupported'],
          'claim accounting mismatch')
    return dict(signatures=signatures,places=dict(places),inventory=inventory,totals=totals,
                witnesses={key:sorted({locations[c]for c in ids})for key,ids in row['covered_by'].items()})


def compare(left,right):
    # Count the same sentence once per occurrence, never cross-product identical duplicates.
    fixed={}
    changed=[]
    for key in sorted(left['places'].keys() & right['places'].keys()):
        for a,b in zip(left['places'][key],right['places'][key]):
            fixed[a]=b
            before=left['inventory'].get(a,[])
            after=right['inventory'].get(b,[])
            if before!=after:
                changed.append(dict(left=a,right=b,sig=key,claim_count=[len(before),len(after)],
                                    support_count=[sum(c[1] for c in seq)for seq in (before,after)]))
    def same_witness(x,y,locations):
        return {target:[(n,locations[n])for n in nodes]
                for target,nodes in x['witnesses'].items()
                if target not in y['witnesses'] and nodes and all(n in locations for n in nodes)}
    return dict(shared=len(fixed),different_inventory=changed,
                left_only_same_witness=same_witness(left,right,fixed),
                right_only_same_witness=same_witness(right,left,{b:a for a,b in fixed.items()}))


def audit(home,role):
    signed=bm._read_lock(home/'paired.json')
    signed.pop('sha256')
    check(signed==report(home,role),'wrong signed score')
    groups={}; totals={}
    for arm in signed['arms']:
        m,reqs=bm._load(home/arm,1)
        first=bm._read_lock(home/arm/'freeze.json')['judgments']
        second=bm._read_lock(home/arm/'score.json')
        scores=index(second['per_question'],'qid')
        armdata={}; counts=Counter()
        for case in m['cases']:
            q=case['qid']; rid=case['pass1']
            if rid is None:
                check(scores[q]['status']=='empty','missing row')
                payload=dict(sentences=[],excerpts=[]); vote=dict(claims=[])
            else:
                payload=bm._loads(reqs[rid]['messages'][1]['content']);vote=first[rid]
            armdata[q]=local(payload,vote,scores[q]);counts.update(armdata[q]['totals'])
        groups[arm]=armdata;totals[arm]=dict(counts)
    comparisons=[]
    for a,b in combinations([k for k in ('P','B2','B0','O')if k in groups],2):
        check(groups[a].keys()==groups[b].keys(),'different arms')
        cases={q:compare(groups[a][q],groups[b][q])for q in sorted(groups[a])}
        comparisons.append(dict(a=a,b=b,questions=cases,
            shared=sum(row['shared'] for row in cases.values()),
            different_inventory=sum(len(row['different_inventory'])for row in cases.values()),
            flagged_targets=sum(len(row[k+'_only_same_witness'])for row in cases.values()for k in ('left','right'))))
    return dict(role=role,paired=file_hash(home/'paired.json'),totals=totals,comparisons=comparisons)


if __name__=='__main__':
    os.umask(0o077)
    p=ArgumentParser(description=__doc__)
    p.add_argument('home',type=Path)
    p.add_argument('role',choices=['devA','devB','confirm','sample'])
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    result=audit(args.home,args.role)
    out=args.home/'same_witness.lock'
    if args.check:
        old=bm._read_lock(out);old.pop('sha256');check(bm._json(old)==bm._json(result),'lock drift')
    else:
        bm._seal(out,result)
    print(file_hash(out),result['totals'])
    for row in result['comparisons']:
        print(row['a'],row['b'],row['shared'],row['different_inventory'],row['flagged_targets'])
