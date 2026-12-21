"""Export a development-only evidence crosswalk after both independent review protocols close."""
from pathlib import Path
import argparse
import os
from scripts.b1_intake import B1, LOCK, load
from scripts.b1_blind_admin import verify
from scripts.benchmark_registry import ROOT, file_hash, sha, check, index, unpack
from medharness import benchmark_metrics as bm


def make(batch, root, legacy_sha, score_sha):
    check(batch in ('devA','devB'), 'no confirmation or sealed material')
    ds=load(B1/'manifest.json',LOCK)
    config=ds['batches'][batch]
    check(file_hash(B1/batch/'gold.jsonl')==config['gold_sha256'], 'changed scoring file')
    legacy=load(root/'review/administration/metrics.json',legacy_sha)
    g=load(root/'judge/paired.json',score_sha)
    check(g['version']==LOCK and g['role']==batch and g['scores']==verify(root/'judge'), 'unmatched score set')
    check(legacy['questions']==6 and legacy['targets']==24 and set(legacy['arms'])==set(g['arms'])=={'O','B0','B2','P'}, 'not four-arm')
    inventory=index(unpack((B1/'catalog.jsonl').read_bytes()),'qid')
    check(file_hash(B1/'catalog.jsonl')==ds['files']['catalog.jsonl'],'catalog drift')
    cases=index(legacy['items'],'question_sha256')
    result=[]
    scores={arm:index(bm._verified(root/'judge'/arm)[1]['per_question'],'qid') for arm in g['arms']}
    for item in unpack((B1/batch/'gold.jsonl').read_bytes()):
        q=item['qid']
        r=inventory[q]
        check(r['role']==batch and sha(item['question'].encode())==r['question_sha256'] and r['question_sha256'] in cases, 'answer alignment')
        p=ROOT/'eval'/(r['cohort']+'_gold.jsonl')
        check(file_hash(p)==ds['inputs'][str(p.relative_to(ROOT))], 'changed annotation')
        source=next(t for t in unpack(p.read_bytes()) if t['qid']==q)
        mapped=[]
        for n,ref in zip(item['nuggets'],source['nuggets'],strict=True):
            check((n['id'],n['text'])==(ref['id'],ref['text']), 'reference order drift')
            # This is the annotated group, not a claim that it is necessary or the only proof.
            addresses=ref.get('source_span_ids',[])
            mapped.append(dict(id=n['id'],text=n['text'],paths=[addresses] if addresses else []))
        check(all(q in s and s[q]['counts']['reference']==len(mapped) for s in scores.values()), 'no grader row')
        result.append(dict(qid=q,question_sha256=r['question_sha256'],targets=mapped))
    check(len(result)==len(cases)==6,'incomplete release')
    return (bm._json(result)+'\n').encode()


if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument('batch',choices=['devA','devB'])
    p.add_argument('--legacy',required=True)
    p.add_argument('--paired',required=True)
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    root=ROOT/'data/assessment'/args.batch
    body=make(args.batch,root,args.legacy,args.paired)
    target=root/'analysis-map.json'
    if args.check:
        check(target.read_bytes()==body,'mapping mismatch')
    else:
        bm._publish(target,body)
    print(target,sha(body))
