"""Read receipts only. Inventory physical cost, logical deployment cost and missing gates. No grader access."""
from collections import defaultdict
from statistics import median
from pathlib import Path
from scripts.b1_intake import ROOT, check, file_hash, load, intake, unpack, sha, bm

M=ROOT.parent/'wt-preserve-writer-127b17f6/data'
P=ROOT.parent/'wt-preserve-p1-127b17f6/data/p1_writer'
R=ROOT.parent/'recovery-127b17f6/data'
SOURCE={
    'devA':'dd663d10108e0baa5ce05bab61cd22fcd222a7afd299a271453c593d37662c4e',
    'devB':'1b3d64f1f36a93e189ac4441a8f9ba1a31a8bbd9f3f29aabb1e7161ef4b81b91',
    'part1':'3013e1fe4126a709e69df5ff1da5e39806790631ee33d25a645fa720379b189f'}
WRITERS={
    'A:P':('devA',M/'preserve_writer/devA','913c7d44f3fe9850bf5315e07285cf69418d9d85ead952f0de88f77891b909af','d11cd875b9a8c8767687d4438368e4de9485e789119ec6fc66f1c7d24dc6c834'),
    'A:P1':('devA',P/'devA','5df0fc63e33629daf979d0092d0d6c453afd65f426f5e103fe68f6ceab055694','8fcae5b5c9bf0c02f7e3409813d52c9e8d8e435b473f5e26d721af87fb93800d'),
    'B:P1':('devB',P/'devB','fed1bda3ce40615b3816cfef48d302e9065a511d74bf8760818a87acc86384d8','878f4cb2c6998e26bd7a5db71465d9a77ba4db1df7ed09190f6ab4b1129b2eda')}


def cost(calls):
    return dict(attempts=len(calls),prompt=sum(v['prompt'] for v in calls),completion=sum(v['completion'] for v in calls),
                tokens=sum(v['prompt']+v['completion'] for v in calls),length=sum(v['finish']=='length' for v in calls))


def upstream(batch):
    path=M/'preserve'/batch;ledger=load(path/'original.lock',SOURCE[batch]);live=path/'original'
    check(all(not Path(name).is_absolute() and '..' not in Path(name).parts and not (live/name).is_symlink() and file_hash(live/name)==pin for name,pin in ledger.items()),'raw membership')
    qids=[row['info_need_id'] for row in unpack((path/'questions.jsonl').read_bytes())]
    keys={k.split('/')[-1].split('.')[0] for k in ledger if k.startswith('attempts/starts/')}
    check(len(qids)==len(set(qids)) and keys=={f'{i:05d}' for i in range(1,len(keys)+1)},'unexpected identifiers')
    expected={f'attempts/{sub}{k}.{ext}' for k in keys for sub,ext in [('starts/','json'),('requests/','request'),('receipts/','json'),('','json')]}
    check(expected=={n for n in ledger if n.startswith('attempts/') and n!='attempts/fatal.json'},'attempt gap')
    calls=[];by=defaultdict(list)
    for k in sorted(keys):
        folder=live/'attempts';start=load(folder/'starts'/(k+'.json'));v=load(folder/(k+'.json'));receipt=load(folder/'receipts'/(k+'.json'))
        check(all(v[i]==x for i,x in start.items()) and all(v[i]==x for i,x in receipt.items() if i!='content') and v['request']==file_hash(folder/'requests'/(k+'.request')),'ticket drift')
        check(v['qid'] in qids and v['index']==int(k) and v['status']==200 and v['error'] is None and v['finish'] in ('stop','length'),'unknown cost')
        by[v['qid']].append(v);calls.append(v)
    per_query=[]
    for i,q in enumerate(qids,1):
        series=by[q];check([x['ordinal'] for x in series]==list(range(1,len(series)+1)) and len(series)<=200,'allocation')
        span=max(x['start']+x['elapsed'] for x in series)-min(x['start'] for x in series) if series else None
        per_query.append(dict(slot=i,**cost(series),first_to_last_s=span))
    elapsed=load(live/'closed.json')['elapsed']
    if batch=='part1':
        check('attempts/fatal.json'in ledger and 'failure.json'in ledger and not any((live/'run'/f).exists() for f in ['answers.jsonl','manifest.json']),'wrong incident')
        check([x['attempts'] for x in per_query[28:]]==[109,116,35,17,12,3,0,0] and sum(x['attempts'] for x in per_query[:28])==3062,'paid boundary')
    else:
        check(len(per_query)==6 and not any(x['length'] for x in per_query),'dev completion drift')
    return dict(**cost(calls),elapsed_s=elapsed,per_query=per_query,lock=SOURCE[batch])


def writer(tag,orig):
    batch,path,pin,plan=WRITERS[tag];packet,stats,_=intake(M/'preserve'/batch,path,batch,pin,SOURCE[batch],plan)
    archive=load(path/'results.lock',packet['signed']['results']);physical=[];arms={k:[] for k in ('B0','B2','P')};per_query=[]
    for slot,row in sorted(archive['records'].items()):
        folder=path/'items'/slot/'calls';entries={}
        for name,c in row['calls'].items():
            v=load(folder/(name+'.json'),c['response'])['meta']
            check(v['http_status']==200 and v['finish']=='stop' and v['ok'] and all(c[k]==v[k] for k in ('prompt','completion','error')),'writer usage')
            if name in row.get('fresh',row['order']):physical.append(v)
            entries[name.split('.',1)[1]]=v
        check(len(entries)==9,'unexpected development calls')
        arm_costs={}
        for arm,calls in arms.items():
            subset=[v for k,v in entries.items() if k.startswith(arm+'.') or k=='shared.write']
            calls.extend(subset);arm_costs[arm]=cost(subset)['tokens']
        per_query.append(dict(slot=int(slot),incremental_tokens=arm_costs))
    paid=cost(physical);check(all(paid[k]==archive['physical'][k] for k in ('attempts','prompt','completion')),'physical accounting')
    totals={}
    for arm,calls in arms.items():
        v=cost(calls);reported=stats['logical'][arm]
        check((v['attempts'],v['prompt'],v['completion'])==(reported['attempts'],reported['prompt_tokens'],reported['completion_tokens']) and not reported['missing_usage'],'logical accounting')
        totals[arm]=orig['tokens']+v['tokens']
    return dict(**paid,lock=pin,elapsed_s=load(path/'closed.json')['at']-load(path/'start.lock')['start'],
                per_query=per_query,standalone_including_upstream=totals,increment_over_original=totals['P']/orig['tokens']-1)


def verify():
    sources={b:upstream(b) for b in SOURCE}
    writers={tag:writer(tag,sources[v[0]]) for tag,v in WRITERS.items()}
    check(all(writers['A:P']['standalone_including_upstream'][a]==writers['A:P1']['standalone_including_upstream'][a] for a in ('B0','B2')),'control changes')
    all_cost={k:sum(v[k] for v in [*sources.values(),*writers.values()]) for k in ('attempts','tokens','prompt','completion','length')}
    dev=['devA','devB'];span=sorted(v['first_to_last_s'] for b in dev for v in sources[b]['per_query'])
    clock=dict(n=len(span),median=median(span),p90=span[10],minimum=span[0],maximum=span[-1])
    baseline=sum(sources[b]['tokens'] for b in dev)
    logical={'O':baseline,**{arm:sum(writers[t]['standalone_including_upstream'][arm] for t in ('A:P1','B:P1')) for arm in ('B0','B2','P')}}
    budget=load(R/'plan.json','90b7be08c23fcfb717925ff2ed8b5af73658ffa8ff1b5dc064a604a6138726f8')['budget']
    check({x.name for x in R.iterdir()}=={'prefixes.json','plan.json','config.toml','questions.jsonl'},'unexpected recovery')
    for k in ('part1','part2','part3','sample'):
        check(not (P/k).exists() and not (M/'preserve_writer'/k).exists() and not (M/'preserve'/k/'original_summary.json').exists(),'unexpected final matrix')
        if k!='part1':check(not (M/'preserve'/k/'original').exists(),'unexpected dispatch')
    return dict(upstream=sources,additional_runs=writers,physical=all_cost,dev_logical_tokens=logical,dev_request_span_lower_bounds_s=clock,
                continuation_budget_not_approval=budget,release_matrix_complete=False,admissible=False)


if __name__=='__main__':
    data=verify();print({k:v for k,v in data.items() if k not in ('upstream','additional_runs')})
    for t in ('upstream','additional_runs'):
        for k,v in data[t].items():print(k,{f:m for f,m in v.items() if f not in ('per_query','lock')})
    print('Digest',bm._digest(data))
