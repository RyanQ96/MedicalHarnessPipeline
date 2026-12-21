"""Offline B1 receipt verification and materialization. Do not print any unblinded answers."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
from types import SimpleNamespace
from medharness import export
from scripts.benchmark_registry import ROOT, check, file_hash, unique, unpack, sha
from scripts.b1_blind_admin import TAG, bm, stage

B1=ROOT/'data/benchmark/B1'
LOCK='8bb3ca84a0a26c2f42da311755a4a78ef589de6a577fb90a24d9d683eb79bac8'
TRANSFER='16d830011c62422130493a6168ed3202ac927edfd11c869059d5c7ea1d9917ae'


def load(file, digest=None):
    check(file.is_file() and not file.is_symlink(),'missing file or link')
    raw=file.read_bytes()
    if digest:
        check(sha(raw)==digest, 'file drift: '+file.name)
    return json.loads(raw,object_pairs_hook=unique)


def view(q,trace,bindings,answer,config):
    state=SimpleNamespace(qid=q['info_need_id'],question=q['info_need'],docs=trace['docs'],spans=trace['spans'],answer=bindings)
    check(export.render(state,config['team_id'],config['submission_id'],config['export']['citation_field'])==answer,
          'render mismatch')
    check(not export.verbatim_issues(state), 'invalid excerpts')
    sources, sentences = {}, []
    for binding in bindings:
        ids=binding['spans']
        check(ids and len(ids)==len(set(ids)), 'unbound or duplicate source')
        for sid in ids:
            span=state.spans[sid]
            check(span['id']==sid, 'source address drift')
            doc=state.docs[span['key']]
            sources[sid]=dict(text=span['text'],record_id=export.record_id(doc),title=doc.get('title') or '',year=doc.get('year'))
        sentences.append(dict(text=binding['text'],source_ids=ids))
    return dict(sentences=sentences,sources=sources)


def receipts(dir_, rec):
    check(set(rec['order'])==set(rec['calls']) and len(rec['order'])==len(rec['calls']), 'request ordering')
    cap=0
    raw={}
    for label, entry in rec['calls'].items():
        name=dir_/'calls'/label
        for ext,field in [('request','request'),('start','start'),('json','response')]:
            path=Path(str(name)+'.'+ext)
            check(not path.is_symlink() and file_hash(path)==entry[field], 'invalid '+field)
        body=load(Path(str(name)+'.request'))
        cap+=body['max_tokens']
        raw[label.split('.',1)[1]]=body
    check(cap==rec['reserved'], 'reservation')
    if 'B2.complete' in raw or ('P.complete' in raw and len(raw)>4):
        b,p=raw['B2.complete'],raw['P.complete']
        check(b['messages'][0]['role']==p['messages'][0]['role']=='system' and b['messages'][0]!=p['messages'][0], 'missing intervention')
        b['messages'][0]=p['messages'][0]
        check(json.dumps(b,ensure_ascii=False)==json.dumps(p,ensure_ascii=False),'changed order or additional completion change')
    return list(raw)


def intake(source,writer,batch,pin,upstream,plan,*,dev=True):
    manifest=load(B1/'manifest.json',LOCK)
    batch_info=manifest['batches'][batch]
    check(file_hash(B1/batch/'gold.jsonl')==batch_info['gold_sha256'], 'new gold')
    check(file_hash(source/'questions.jsonl')==file_hash(B1/batch/'questions.jsonl')==batch_info['questions_sha256'], 'cohort')
    questions=unpack((source/'questions.jsonl').read_bytes())
    return _intake_questions(source,writer,pin,upstream,plan,questions,dev=dev)


def _intake_questions(source,writer,pin,upstream,plan,questions,*,dev):
    """Caller validates the question list against the whole cohort or a locked public shard."""
    seal=load(writer/'complete.lock',pin)
    check(set(seal)=={'closed.json','plan.json','results.lock','start.lock'} and seal['plan.json']==plan, 'seal drift')
    check(all(file_hash(writer/k)==h for k,h in seal.items()) and not (writer/'failure.json').exists(),'incomplete execution')
    result=load(writer/'results.lock',seal['results.lock'])
    spec=load(writer/'plan.json',plan)
    check(result['plan']==plan and spec['original']==upstream and spec['up_plan']==file_hash(source/'plan.json'), 'upstream binding')
    ledger=load(source/'original.lock',upstream)
    run=source/'original/run'
    config=load(run/'manifest.json',ledger['run/manifest.json'])['config']
    arms=['O','B0','B2','P'] if dev else ['O','P']
    check(set(result['answers'])==set(arms) and len(questions)==len(spec['panel'])==len(result['records']), 'denominator')
    files={arm:writer/arm/'answers.jsonl' for arm in arms}
    check(all(file_hash(v)==result['answers'][k]for k,v in files.items()),'export checksum')
    check(result['answers']['O']==ledger['run/answers.jsonl']==file_hash(run/'answers.jsonl'),'control bytes')
    answers={arm:unpack(path.read_bytes())for arm,path in files.items()}
    check(all(len(a)==len(questions) for a in answers.values()),'missing export')
    failed={r['qid']for r in unpack((run/'errors.jsonl').read_bytes())}
    check(file_hash(run/'errors.jsonl')==ledger['run/errors.jsonl'],'errors drift')
    details=[]
    fallbacks={arm:[]for arm in arms}
    calls=Counter()
    logical={arm:Counter()for arm in arms}
    for i,(q,meta) in enumerate(zip(questions,spec['panel'],strict=True),1):
        qid=q['info_need_id']
        check(meta['qid']==qid and meta['index']==i,'question assignment')
        folder=writer/'items'/str(i)
        record=result['records'][str(i)]
        check(load(folder/'item.lock')==dict(plan=plan,record=record) and file_hash(folder/'generation.lock')==record['generation'],'item seal')
        item=load(folder/'output.json',record['output'])
        check(item['item']==meta and set(item['candidates'])==set(arms[1:]),'item drift')
        calls.update(receipts(folder,record))
        f=f'traces/{qid}.json'
        state=load(run/f,ledger['run/'+f]) if qid not in failed else dict(docs={},spans={},answer=[])
        check(state['answer']==item['bindings'] and item['original']==answers['O'][i-1],'wrong original')
        material={'O':view(q,state,item['bindings'],item['original'],config)}
        for arm in arms[1:]:
            obj=item['candidates'][arm]
            out=obj['outcome']
            check(obj['delivered']==answers[arm][i-1],'wrong final version')
            if out['fallback']:
                check(obj['delivered']==item['original'] and obj['bindings']==item['bindings'],'non-atomic fallback')
                fallbacks[arm].append(qid)
            else:
                check(out['admitted']==obj['bindings'] and out['admitted'] and out['reason']=='delivered','wrong admission')
            logical[arm].update(out['logical_cost'])
            material[arm]=view(q,state,obj['bindings'],obj['delivered'],config)
        details.append(dict(question=q['info_need'],arms=material))
    if spec.get('version')=='P1':
        from scripts.b1_replay_guard import verify_writer
        calls=verify_writer(writer,spec,result,load,dev=dev)
    else:
        check(not spec.get('previous'),'unsupported replay')
    check(sum(calls.values())==result['physical']['attempts'],'physical total')
    signed=dict(upstream=upstream,plan=plan,results=seal['results.lock'],complete=pin,answers=result['answers'],benchmark=LOCK)
    return dict(items=details,signed=signed),dict(fallbacks=fallbacks,logical=logical,calls=calls),files


def main():
    p=ArgumentParser()
    p.add_argument('action',choices=['check','legacy','metrics'])
    p.add_argument('--batch',required=True,choices=['devA','devB'])
    p.add_argument('--source',required=True,type=Path)
    p.add_argument('--writer',required=True,type=Path)
    p.add_argument('--upstream',required=True)
    p.add_argument('--plan',required=True)
    p.add_argument('--complete',required=True)
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    os.umask(0o077)
    packet,stats,files=intake(args.source,args.writer,args.batch,args.complete,args.upstream,args.plan)
    print('verified',len(packet['items']),len(files),sum(stats['calls'].values()))
    if args.action=='check':
        return
    folder=args.output
    check(folder.resolve().is_relative_to(ROOT/'data/assessment'),'bad workspace')
    if args.action=='legacy':
        folder.mkdir(parents=True,exist_ok=False)
        bm._seal(folder/'cost.lock',stats)
        bm._publish(folder/'legacy.json',(json.dumps(packet,ensure_ascii=False)+'\n').encode())
        print('legacy', file_hash(folder/'legacy.json'))
        return
    check(load(folder/'legacy.json')==packet,'different legacy inputs')
    from scripts.b1_transfer import OUT, verify, audit
    check(verify(OUT)['arm']==TRANSFER,'uncalibrated judge')
    audit()
    home=folder/'judge'
    home.mkdir(exist_ok=False)
    for arm,path in files.items():
        m=bm.prepare(path,B1/args.batch/'gold.jsonl',home/arm,judge=TAG,fallback_qids=stats['fallbacks'][arm])
        check(m['answers_sha256']==packet['signed']['answers'][arm], 'wrong actual exports')
    reuse=None
    if load(args.writer/'plan.json',args.plan).get('previous'):
        from scripts.b1_replay_guard import PRIOR_PAIRED
        check(args.batch=='devA','only A has a frozen earlier reading')
        reuse=PRIOR_PAIRED
    roster=stage(home,list(files),1,6,ROOT.parent,reuse=reuse)
    print('pass one',roster['sha256'],[(r['path'],len(r['ids'])) for r in roster['rooms']])


if __name__=='__main__':
    main()
