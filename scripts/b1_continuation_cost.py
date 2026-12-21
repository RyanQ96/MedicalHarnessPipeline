"""E-06: reconcile already authenticated per-slot ledgers with the composite's own claims.

Pure arithmetic only, given verified ticket *headers* in original dispatch order. It does not
read answers, authenticate paths, sign receipts, modify a batch, or admit any run. The caller
must separately replay both archives and verify every lock before using this diagnostic.
"""
from math import isfinite
from collections import Counter

from scripts.benchmark_registry import check

PREFIX = (109, 116, 35, 17, 12, 3, 0, 0)
PRIOR = dict(physical=3354, prompt=3070970, completion=546030, length=4)
KIND = 'composite_28_reconstructed_8_cli'


def count(rows):
    return dict(physical=len(rows), prompt=sum(r['prompt'] for r in rows),
                completion=sum(r['completion'] for r in rows),
                length=sum(r['finish']=='length' for r in rows))


def _headers(rows, keys):
    by = {q:[] for q in keys}
    for i,v in enumerate(rows,1):
        q = v['qid']
        check(q in by and all(type(v[f]) is int for f in ('index','ordinal','prompt','completion')),
              'invalid slot or ticket')
        check(v['index']==i and v['ordinal']==len(by[q])+1 and v['ordinal']<=200,'ledger sequence')
        check(v['error'] is None and v['status']==200 and v['finish'] in ('stop','length') and
              min(v['prompt'],v['completion'])>=0, 'unmetered request')
        check(isinstance(v['request'],str) and len(v['request'])==64 and
              not set(v['request'])-set('0123456789abcdef'), 'bad request digest')
        check(type(v['start']) in (int,float) and isfinite(v['start']) and v['start']>0,'bad time')
        by[q].append(v)
    return by


def _exact(reported, expected):
    # JSON booleans cannot masquerade as 1/0 in an integer ledger.
    check(type(reported) is dict and reported.keys()==expected.keys() and
          all(type(reported[k]) is int and reported[k]==v for k,v in expected.items()),
          'cost disagreement')


def reconcile(ids, old, fresh, barrier, provenance, complete):
    """Audit an interrupted 36-slot history without manufacturing original_summary.json."""
    check(len(ids)==len(set(ids))==36 and all(type(q) is str and q for q in ids), 'wrong panel')
    check(len(old)==3354 and 0<len(fresh)<=1308, 'wrong attempted count')
    a = _headers(old,ids); b = _headers(fresh,ids[28:])
    check(tuple(len(a[q]) for q in ids[28:])==PREFIX,'paid history per slot')
    _exact(count(old),PRIOR)
    paid = [v for q in ids[28:] for v in a[q]]
    check(all(v['finish']=='stop' for v in paid) and len(paid)==292, 'prefix not reusable')
    expected = dict(questions=8,prefix_questions=6,zero_prefix_questions=2,expected=292,routed=292,parsed=292)
    _exact({k:barrier.get(k) for k in expected},expected)
    check(type(barrier['at']) in (int,float) and isfinite(barrier['at']) and
          max(v['start'] for v in old)<barrier['at']<=min(v['start'] for v in fresh), 'unproven barrier')
    record = complete['archive']
    check(provenance['kind']==record['kind']==KIND and record['n']==len(provenance['rows'])==36,
          'invalid composite header')
    counters = dict(prior=count(old),prefix_already_paid=count(paid),new=count(fresh),
                    cumulative=count([*old,*fresh]))
    check(provenance['costs'].keys()==counters.keys(),'missing or unexpected cost field')
    for key,v in counters.items():
        _exact(provenance['costs'][key],v)
        _exact(record[key],v)
    check(all(type(complete[k]) in (float,int) and isfinite(complete[k]) for k in
              ('prior_seconds','dispatch_seconds','elapsed')) and
          2177<=complete['prior_seconds']<2178 and 0<complete['dispatch_seconds']<=12222 and
          complete['prior_seconds']+complete['dispatch_seconds']==complete['elapsed']<=14400,'unreconciled elapsed time')
    sources=provenance['source_hashes']
    check(all(sources[k]==complete[h] for k,h in
              [('plan','plan'),('continuation_lock','raw'),('prefix_receipt','gate')]),'cross-run receipt')
    by_id={}
    for i,(q,slot) in enumerate(zip(ids,provenance['rows'],strict=True),1):
        prior=a[q];extra=b.get(q,[]);physical=prior+extra
        check(0<len(physical)<=200 and type(slot['slot']) is int and slot['slot']==i and
              slot['source']==('reconstructed' if i<=28 else 'continuation'), 'wrong source or per-slot cap')
        _exact({k:slot[k] for k in ('prior','new')},dict(prior=len(prior),new=len(extra)))
        _exact(slot['paid'],count(physical))
        seen={v['request'] for v in prior}
        check(i<=28 or len(seen)==len(prior),'ambiguous paid prefix')
        check(not seen.intersection(v['request'] for v in extra),'paid request charged twice')
        by_id[q]=len(physical)
    def meter(rows):
        d=count(rows);hist=Counter('finish_'+v['finish'] for v in rows)
        return dict(prompt=d['prompt'],completion=d['completion'],**hist)
    _exact(complete['usage'],meter(fresh))
    cost=dict(attempts=sum(by_id.values()),by_id=by_id,metered=meter([*old,*fresh]),failures={})
    check(cost['attempts']==len(old)+len(fresh)<=7200,'shard cap')
    return dict(kind=KIND, cost=cost, elapsed=complete['elapsed'],
                already_counted_prefix=counters['prefix_already_paid'], admissible=False)
