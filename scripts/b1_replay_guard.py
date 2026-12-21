"""Pre-scoring guard for P1. No gold, semantic decisions, or model calls."""
from collections import Counter
from pathlib import Path
from scripts.benchmark_registry import check, file_hash

PRIOR_COMPLETE='913c7d44f3fe9850bf5315e07285cf69418d9d85ead952f0de88f77891b909af'
PRIOR_PAIRED='05184b2137c1f8bd47c9d975fb658b64417df79e791fe7aa2c9e00823d173feb'
PRIOR_UPSTREAM='dd663d10108e0baa5ce05bab61cd22fcd222a7afd299a271453c593d37662c4e'


def subset(record,i,replay):
    calls=record['calls']
    allowed={f'{i}.shared.write'} | {f'{i}.{arm}.{tag}' for arm in ('B0','B2','P')for tag in ('local','whole')} | {f'{i}.{arm}.complete' for arm in ('P','B2')}
    check(calls.keys()<=allowed and set(record['order'])==set(calls) and len(record['order'])==len(calls),'unregistered request')
    needed={k for k in calls if not replay or k.startswith(f'{i}.P.')}
    fresh=record['fresh']
    check(len(fresh)==len(needed) and set(fresh)==needed,'fresh/reused receipt mismatch')
    check(not replay or len(fresh)<=3,'replay over budget')
    return needed


def usage(entries,cap):
    return dict(attempts=len(entries),dispatch_attempts=sum(row['error']!='context_limit'for row in entries),
                reserved=cap,prompt=sum(row['prompt'] or 0 for row in entries),
                completion=sum(row['completion'] or 0 for row in entries),
                unknown_usage=sum(row['prompt'] is None or row['completion'] is None for row in entries),
                errors=sum(row['error'] is not None for row in entries),
                context_skips=sum(row['error']=='context_limit' for row in entries))


def check_controls(i,old,new,controls):
    retained={k:v for k,v in old['calls'].items() if not k.startswith(f'{i}.P.')}
    check(retained=={k:v for k,v in new['calls'].items() if not k.startswith(f'{i}.P.')},'reused call drift')
    for field in ('request','response','start'):
        check(all(old['calls'][label][field]==new['calls'][label][field] for label in retained),'control receipt mismatch')
    check(all(controls[a][0]==controls[a][1] for a in ('B0','B2')),'new control generation')


def verify_writer(writer,spec,res,load,*,dev):
    check(spec['revision']=='preserve_explicit' and res['version']==spec['version']=='P1' and
          spec['previous']==res['previous'] and spec['mode']==('dev'if dev else 'release'),'unknown treatment')
    oldroot=spec['previous'];prior=None
    check(bool(oldroot)==(spec['original']==PRIOR_UPSTREAM),'unapproved prior')
    if oldroot:
        check(dev and oldroot['digest']==PRIOR_COMPLETE,'unverified prior')
        archive=Path(oldroot['directory'])
        priorseal=load(archive/'complete.lock',PRIOR_COMPLETE)
        oldplan=load(archive/'plan.json',priorseal['plan.json'])
        prior=load(archive/'results.lock',priorseal['results.lock'])
        check(all(oldplan[k]==spec[k]for k in ('panel','up_plan','original','mode')),'different originals')
        check(all(prior['answers'][k]==res['answers'][k]for k in ('O','B0','B2')),'different controls')
    calls=Counter(); allcost=Counter(); freshcost=Counter()
    for i in range(1,len(spec['panel'])+1):
        r=res['records'][str(i)]; folder=writer/'items'/str(i)
        item=load(folder/'output.json',r['output'])
        check(r['version']==item['version']==spec['version'] and item['item']['index']==i,'version or index mismatch')
        tags=subset(r,i,bool(prior))
        if not dev:
            check(tags<={f'{i}.shared.write',f'{i}.P.complete',f'{i}.P.local',f'{i}.P.whole'},'extra release calls')
        if prior:
            old=prior['records'][str(i)];baseline=load(archive/'items'/str(i)/'output.json',old['output'])
            check_controls(i,old,r,{a:(baseline['candidates'][a],item['candidates'][a]) for a in ('B0','B2')})
        ceilings={k:load(folder/'calls'/(k+'.request'),v['request'])['max_tokens'] for k,v in r['calls'].items()}
        spent=usage([r['calls'][k] for k in tags],sum(ceilings[k] for k in tags))
        total=usage(list(r['calls'].values()),sum(ceilings.values()))
        check(spent==r['physical']==item['physical'] and total==item['logical_with_reuse'],'item usage drift')
        freshcost.update(spent);allcost.update(total);calls.update(k.split('.',1)[1]for k in tags)
    check(dict(freshcost)==res['physical'] and dict(allcost)==res['logical_with_reuse'],'batch usage drift')
    check(all(freshcost[k]<=maximum for k,maximum in spec['budget'].items()),'budget exceeded')
    return calls
