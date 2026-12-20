"""One fixed comparison-completion repair on previously frozen first drafts, never first-draft inference."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
from time import time
from types import SimpleNamespace
from unittest.mock import patch

from medharness import comparison_completion as cmp, full_writer as writer, export
from medharness.pipeline import State
from scripts import writer_delivery_run as run, writer_admission_continuation as ports
from scripts.p5_blind import require, load, seal, signature

ROOT = run.ROOT
OUT = ROOT/'data/comparison_delivery'
PRIOR = ROOT.parent/'wt-writer-delivery-97478af1/data/writer_delivery'
SOURCE = ROOT.parent/'wt-hybrid-selection-97478af1/data/full_writer'
UP = '6fb7038ba9013312fa1f0189dc07021a0dfbe3405d2277784f1684be29169a03'
SIX = '723021a5f388ecfe2837050ec8d179ce5c8008707a89d22183e74b54e2a145a9'
RESULT = 'f936eb4a163c442208ef8dabfd1e1931624efe00787d96f01c65a358dffeaf70'
MANIFEST = run.PAPER/'comparison.sha256'
PORTS = {run.QWEN:31331,run.GPT:31332}
OPTION = dict(enabled=True,order='uses_first',revision='complete_comparisons')


def check_ports():
    for port in PORTS.values():
        with patch.object(ports,'PORT',port):
            ports.empty_ports()


def inputs(code):
    require(code==run.digest(MANIFEST), 'Wrong code lock')
    for entry in MANIFEST.read_text().splitlines():
        expected, name=entry.split()
        require(run.digest(ROOT/name)==expected, 'Source drift: '+name)
    require(run.digest(PRIOR/'results.lock')==RESULT and run.digest(PRIOR/'plan.json')==SIX,
            'Wrong original run')
    items,cfg=run.fixed_inputs(SOURCE,UP)
    require(run.stamp(UP,items)==load(PRIOR/'plan.json'), 'Changed first generation')
    # Rehydrate the earlier six states, reconstruct every byte and all original deliveries.
    with patch.object(run,'OUT',PRIOR):
        run.execute(items,cfg,False)
    frozen=load(PRIOR/'results.lock')
    answers=[]
    for i,(state,base) in enumerate(items,1):
        require(state is not None,'This matched panel contains no upstream failures')
        row=load(PRIOR/f'outputs/{i}.json')
        tag=f'{i}.B0.write'
        raw=run.writers(state)['B0']
        reply=run.Calls(PRIOR/'calls',load(PRIOR/'plan.json')).apply(tag,raw)
        require(reply['finish']=='stop' and frozen['calls'][tag]['request']==sha256(raw).hexdigest(),
                'Missing frozen draft')
        answers.append((state,base,row['candidates']['B0'],raw,reply))
    return answers,cfg


def body(item):
    state,base,b0,first,reply=item
    payload,aliases,_=writer.project(state)
    draft=writer.expand(payload,reply['value'])
    require(b0['outcome']['candidate']==[dict(text=r['text'],spans=[aliases[z] for z in r['source_ids']])
                                           for r in draft], 'Altered original draft')
    require(run.writers(state)['B0']==first,'Original input drift')
    return run.P.wire('write',*cmp.request(state.question,payload['sources'],draft))


def plan(items,code,create=False):
    requests={f'{i}.B2.complete':sha256(body(x)).hexdigest() for i,x in enumerate(items,1)}
    require(len(items)==len(requests)==6,'Six positions')
    data=dict(original=UP,prior=RESULT,prior_plan=SIX,answers=[signature(x[1])for x in items],
              requests=requests,code=code,ceiling=18,completion=49152,revision=OPTION['revision'])
    seal(OUT/'plan.json',data,not create)
    return data


class Additional(run.Calls):
    def apply(self,label,raw,submit=None):
        i,key,tag=label.split('.')
        require(i in '123456' and len(i)==1 and key=='B2' and tag in ('complete','local','whole'),
                'No new first draft or probe')
        limit=run.P.CAP['write' if tag=='complete' else tag]
        require(len(self.seen)<18 and self.cap+limit<=49152,'Marginal budget')
        return super().apply(label,raw,submit)


def revise(items,cfg,ledger,submit=None):
    outputs=[]
    for i,(initial,base,b0,first,stored) in enumerate(items,1):
        require(run.render(initial,cfg)==base and signature(base)==ledger.locked['answers'][i-1], 'Base changed')
        state=State(qid=initial.qid,question=initial.question,docs=initial.docs,spans=initial.spans,
                    evidence=list(initial.evidence),answer=list(initial.answer))
        failure=[]
        tags=[]
        def backend(tag,raw):
            try:
                if tag=='write':
                    require(not tags and raw==first,'First draft must be a byte-identical replay')
                    tags.append(tag)
                    return stored
                require(tags and tag in ('complete','local','whole'), 'Bad operation')
                tags.append(tag)
                return ledger.apply(f'{i}.B2.{tag}',raw,None if tag=='complete' else submit)
            except Exception as exc:
                failure.append(exc)
                raise
        writer.deliver(SimpleNamespace(cfg=dict(cfg,full_writer=OPTION)),state,backend=backend)
        if failure:
            raise failure[0]
        summary=state.events[-1]
        require(tags==['write','complete','local','whole'][:len(tags)] and 2<=len(tags)<=4 and
                summary['attempts']==len(tags)==len(state.events)-1,'Incorrect stages')
        require(summary['first_draft']==b0['outcome']['candidate'] and summary['original']==initial.answer
                and summary['prior_evidence']==initial.evidence,'Changed controls')
        if summary['candidate']:
            require([r['spans']for r in summary['candidate']]==[r['spans']for r in summary['first_draft']],
                    'Citations drifted')
        delivered=run.render(state,cfg)
        if summary['fallback']:
            require(delivered==base and initial.evidence==state.evidence,'Not original fallback')
        else:
            require(state.answer==summary['admitted'] and not export.verbatim_issues(state),'Invalid delivery')
        events=[{k:v for k,v in e.items()if k not in ('seconds','usage')} for e in state.events[:-1]]
        events[0]['replayed']=True
        b2=dict(delivered=delivered,bindings=state.answer,events=events,
                outcome={k:v for k,v in summary.items()if k not in ('seconds','elapsed','usage')})
        outputs.append(dict(original=base,bindings=initial.answer,candidates=dict(B0=b0,B2=b2)))
    return outputs


def complete(items,locked,submit=None):
    ledger=Additional(OUT/'calls',locked)
    for n,item in enumerate(items,1):
        ledger.apply(f'{n}.B2.complete',body(item),submit)
    return ledger.seen


def execute(items,cfg,locked,live=False):
    if live:
        require({x.name for x in OUT.iterdir()}=={'plan.json'},'Not a fresh attempt')
        check_ports()
        seal(OUT/'start.lock',dict(start=time(),plan=run.digest(OUT/'plan.json')))
        with patch.object(run,'OUT',OUT),patch.object(run,'PORTS',PORTS):
            first=run.serve(run.QWEN,1,lambda submit:complete(items,locked,submit))
        seal(OUT/'completion.lock',first)
    require(load(OUT/'start.lock')['plan']==run.digest(OUT/'plan.json'),'Plan mismatch')
    sealed=complete(items,locked)
    seal(OUT/'completion.lock',sealed,True)
    if live:
        with patch.object(ports,'PORT',PORTS[run.GPT]):
            ports.empty_ports()
        with patch.object(run,'OUT',OUT),patch.object(run,'PORTS',PORTS):
            actual=run.serve(run.GPT,2,lambda submit:revise(items,cfg,Additional(OUT/'calls',locked),submit))
        seal(OUT/'closed.json',dict(end=time()))
    ledger=Additional(OUT/'calls',locked)
    rows=revise(items,cfg,ledger)
    if live:
        require(rows==actual,'Offline replay mismatch')
    order=list(sealed)+[key for key in ledger.seen if not key.endswith('.complete')]
    require(set(order)==set(ledger.seen) and len(order)==len(ledger.seen)<=18,'Unexpected operations')
    all_files={name+'.'+ext for name in order for ext in ('start','request','json')}
    require({x.name for x in (OUT/'calls').iterdir()}==all_files,'Unexpected call files')
    times=[load(OUT/'calls'/(key+'.start'))['start']for key in order]
    require(times==sorted(times),'Out of order')
    for i,row in enumerate(rows,1):
        seal(OUT/f'outputs/{i}.json',row,not live)
    files=['start.lock','plan.json','completion.lock','closed.json']+[f'outputs/{i}.json'for i in range(1,7)]
    seal(OUT/'results.lock',dict(calls=ledger.seen,order=order,reserved=ledger.cap,
         files={name:run.digest(OUT/name) for name in files}),not live)
    print('New attempts:',len(order),'Results:',run.digest(OUT/'results.lock'))


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('prepare','check','dispatch','replay'))
    parser.add_argument('--code-sha',required=True)
    parser.add_argument('--plan-sha')
    args=parser.parse_args()
    items,cfg=inputs(args.code_sha)
    locked=plan(items,args.code_sha,args.mode=='prepare')
    digest=run.digest(OUT/'plan.json')
    print('B2 pinned inputs:',digest)
    if args.mode!='prepare':
        require(digest==args.plan_sha, 'Explicit plan lock required')
    if args.mode=='check':
        check_ports()
    if args.mode in ('dispatch','replay'):
        execute(items,cfg,locked,args.mode=='dispatch')


if __name__=='__main__':
    main()
