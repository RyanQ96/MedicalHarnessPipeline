"""B1 paired statistics. Retain raw counts, withhold release claims without all panels and audits."""
from collections import Counter
from itertools import combinations
from pathlib import Path
from random import Random
from statistics import mean
from argparse import ArgumentParser
import os

from scripts.b1_blind_admin import verify, TAG, METRICS_SHA
from scripts.b1_intake import B1, LOCK, load
from scripts.benchmark_registry import check, index, unpack, file_hash
from medharness import benchmark_metrics as bm


def interval(changes, draws=20000):
    vals=[changes[q] for q in sorted(changes)]
    rng=Random(20261220)
    n=len(vals)
    samples=sorted(sum(vals[rng.randrange(n)] for _ in range(n))/n for _ in range(draws))
    return [samples[draws//40-1],samples[draws*39//40-1]]


def ratio(n,d):
    return n/d if d else 0.


def arithmetic(row):
    c=row['counts']
    check(all(type(v) is int and v>=0 for v in c.values()), 'invalid counts')
    check(c['reference']>0 and c['matched']<=c['output'] and c['output']+c['neutralized']==c['raw_output']
          and len(row['covered_by'])==c['covered']<=c['reference'] and len(row['conflicts_by'])==c['tp'], 'count mismatch')
    check(c['matched']==len({i for ids in row['covered_by'].values() for i in ids}),'duplicate credit')
    result={}
    for prefix in ('','raw_'):
        p,r=ratio(c['matched'],c[prefix+'output']),ratio(c['covered'],c['reference'])
        result.update({prefix+'gnp':p,'gnr':r,prefix+'gnf1':ratio(2*p*r,p+r)})
    check(all(abs(x-row['metrics'][k])<1e-12 for k,x in result.items()),'harmonic mean drift')
    return result


def aggregate(rows, catalog, role):
    by_id=index(rows,'qid')
    check(set(by_id)=={q for q,r in catalog.items() if r['role']==role},'incomplete cohort')
    counts=Counter()
    metrics=[]
    events=Counter()
    use=[]
    affected=0
    for q,row in by_id.items():
        entry=catalog[q]
        check(row['status']!='missing','unrun row')
        check(len(entry['sourced'])==row['counts']['reference'] and set(row['covered_by'])<=set(entry['sourced']), 'invalid labels')
        m=arithmetic(row)
        metrics.append(m)
        c=row['counts']
        counts.update(c)
        check(c['tp']+c['fn']==entry['event_count'],'conflict denominator')
        if entry['cca'] in ('positive','negative'):
            events[entry['cca']]+=1
            use.append(m['gnf1'])
            for k in ('tp','fp','fn'):
                events[k]+=c[k]
            if entry['cca']=='negative':
                check(c['tp']+c['fn']==0,'invalid negative')
                events['false_alarms']+=c['fp']
                affected+=int(c['fp']>0)
    pooled={}
    for prefix in ('','raw_'):
        p,r=ratio(counts['matched'],counts[prefix+'output']),ratio(counts['covered'],counts['reference'])
        pooled.update({prefix+'gnp':p,'gnr':r,prefix+'gnf1':ratio(2*p*r,p+r)})
    macro={k:mean(m[k]for m in metrics) for k in metrics[0]}
    gn={k:counts[k]for k in counts if k not in ('tp','fp','fn')}
    cca=None
    if use:
        tp,fp,fn=events['tp'],events['fp'],events['fn']
        value=ratio(2*tp,2*tp+fp+fn)
        cca=dict(events=events, labelled=len(use), unlabelled=len(rows)-len(use),
                 negatives_with_alarm=affected, precision=ratio(tp,tp+fp), recall=ratio(tp,tp+fn),f1=value,
                 macro_gnf1_on_labelled=mean(use),
                 sensitivity_not_official={str(w):w*mean(use)+(1-w)*value for w in [0,.25,.5,.75,1]})
    return dict(n=len(rows),counts=gn,macro=macro,pooled=pooled,cca=cca,
                empty=sum(x['status']=='empty' for x in rows),fallback=sum(x['fallback'] for x in rows))


def pair(arms, reports, key, other):
    a,b=arms[key],arms[other]
    x,y=reports[key],reports[other]
    check(a.keys()==b.keys(), 'not paired')
    ds={}
    totals=Counter()
    for q in sorted(a):
        left,right=a[q],b[q]
        hi=set(left['covered_by'])
        lo=set(right['covered_by'])
        delta=left['metrics']['gnf1']-right['metrics']['gnf1']
        totals['f1_higher' if delta>1e-12 else 'f1_lower' if delta< -1e-12 else 'f1_equal']+=1
        ds[q]=dict(delta=delta, gained=sorted(hi-lo), lost=sorted(lo-hi), retained=sorted(hi&lo),
                   neither=left['counts']['reference']-len(hi|lo))
        for label in ('gained','lost','retained'):
            totals[label]+=len(ds[q][label])
        totals['neither']+=ds[q]['neither']
    check(totals['gained']-totals['lost']==x['counts']['covered']-y['counts']['covered'],'drift mismatch')
    return dict(candidate=key,baseline=other,delta={k:x['macro'][k]-y['macro'][k] for k in x['macro']},
                ci95=interval({q:v['delta'] for q,v in ds.items()}),totals=totals,questions=ds)


def report(folder,role):
    manifest=load(B1/'manifest.json',LOCK)
    groups=verify(folder)
    check(file_hash(B1/'catalog.jsonl')==manifest['files']['catalog.jsonl'],'registry drift')
    catalog=index(unpack((B1/'catalog.jsonl').read_bytes()),'qid')
    data={}
    reports={}
    for arm in groups:
        (code,tag,gold,order),result=bm._verified(folder/arm)
        check((code,tag,gold)==(METRICS_SHA,TAG,manifest['batches'][role]['gold_sha256']),'wrong study')
        rows=result['per_question']
        data[arm]=index(rows,'qid')
        reports[arm]=aggregate(rows,catalog,role)
        check(reports[arm]['macro']=={k:result['macro'][k]for k in reports[arm]['macro']},'macro tally mismatch')
    pairs=[pair(data,reports,a,b)for a,b in combinations([k for k in ('P','B2','B0','O')if k in data],2)]
    return dict(version=LOCK,role=role,protocol=TAG,scores=groups,arms=reports,pairs=pairs)


if __name__=='__main__':
    os.umask(0o077)
    parser=ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('role',choices=('devA','devB','confirm','sample'))
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    result=report(args.folder,args.role)
    target=args.folder/'paired.json'
    if args.check:
        saved=bm._read_lock(target)
        saved.pop('sha256')
        check(saved==result,'pair report mismatch')
    else:
        bm._seal(target,result)
    print(file_hash(target))
    for k,d in result['arms'].items():
        print(k,d['counts'],d['macro'],d['cca'] and d['cca']['events'])
    for row in result['pairs']:
        print(row['candidate'],row['baseline'],row['delta']['gnf1'],row['ci95'],row['totals'])
