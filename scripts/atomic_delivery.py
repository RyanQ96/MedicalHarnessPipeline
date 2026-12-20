"""A-01.1: one identical archived state, one optional evidence menu. No live calls by default."""
import argparse
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from time import time
from types import SimpleNamespace
from unittest.mock import patch
import os

from medharness import comparison_completion as completion, evidence_menu, export, full_writer as writer
from medharness.pipeline import State
from scripts import writer_delivery_run as run, writer_admission_continuation as guard
from scripts.p5_blind import load, require, seal, signature

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/atomic_delivery'
DOC=ROOT/'docs/results/atomic_delivery'
DRAW='60a7571983e3ae091c9891fb9a159f50e59d1afb830d8508f663e20a555e9a8f'
PORTS={run.QWEN:31641,run.GPT:31642}
ARMS=('B2','A1')
NEUTRAL=6
N=6
MAX_CALLS=44
MAX_COMPLETION=112640


def config(arm):
    require(arm in ARMS,'arm')
    options=dict(enabled=True,order='uses_first',revision='complete_comparisons')
    if arm=='A1':
        options['evidence_menu']=True
    return options


def order(i):
    return (ARMS[0],) if i==NEUTRAL else ARMS if i%2 else ARMS[::-1]


def render(s,original):
    m=original['metadata']
    return export.render(s,m['team_id'],m['submission_id'])


def request(p):
    return run.P.wire('write',run.P.WRITE,p,run.P.schema(p,'B'))


def digest(raw):
    return sha256(raw).hexdigest()


def lock_inputs(code,source):
    manifest=DOC/'delivery.sha256'
    require(run.digest(manifest)==code and run.digest(DATA/'inputs.lock')==source,'input or code manifest')
    for line in manifest.read_text().splitlines():
        want,name=line.split()
        require(run.digest(ROOT/name)==want,'drift: '+name)
    files=load(DATA/'inputs.lock')
    require(files['draw']==DRAW and set(files['files'])=={f'inputs/{i}.json' for i in range(1,N+1)},'membership')
    items=[]
    for i in range(1,N+1):
        name=f'inputs/{i}.json'
        require(run.digest(DATA/name)==files['files'][name],'state digest')
        data=load(DATA/name)
        s=State(**data['state'])
        original,ref=data['original'],data['reference']
        require(data['position']==i and ref['qid']==s.qid and render(s,original)==original
                and not export.verbatim_issues(s),'original export')
        base,aliases,excluded=writer.project(s)
        variant,table,left,audit=evidence_menu.project(s)
        require(excluded==left==ref['exclude'] and table==ref['aliases'] and signature(audit)==ref['selected'],
                'wrong lineage')
        require(all(table.get(k)==v for k,v in aliases.items()) and set(table.values())-set(aliases.values())==set(ref['extra'])
                and variant['cards']==base['cards']+ref['added'] and all(variant['sources'][k]==v for k,v in base['sources'].items()),'old cards changed')
        require(digest(request(base))==ref['control'] and digest(request(variant))==ref['variant'] and
                (request(base)!=request(variant))==ref['active']==(i!=NEUTRAL),'intervention or neutral control')
        items.append((s,original,ref))
    require(len({s.question for s,_,_ in items})==N,'duplicate question')
    return items


def specification(items,code,source):
    planned={f'{i}.{a}.write':ref['control' if a=='B2' else 'variant'] for i,(_,_,ref) in enumerate(items,1) for a in order(i)}
    require(len(planned)==11,'11 unique physical writer drafts')
    return dict(code=code,source=source,draw=DRAW,requests=planned,model_ports=PORTS,neutral=NEUTRAL,
                answers=[signature(b)for _,b,_ in items],ceiling=MAX_CALLS,completion=MAX_COMPLETION)


class AdmissionBoundary(Exception):
    """The first verifier request belongs to the second service lifetime."""


def deliver(item,i,arm,generation,verification,submit=None):
    original,base,ref=item
    state=State(**dict(vars(original),events=list(original.events),answer=deepcopy(original.answer),evidence=list(original.evidence)))
    cursor=len(state.events)
    errors=[]
    tags=[]
    first=[]
    generating=verification is None
    cfg=SimpleNamespace(cfg=dict(full_writer=config(arm)))

    def backend(tag,raw):
        try:
            key=f'{i}.{arm}.{tag}'
            if generating and tag in ('local','whole'):
                require(tags==['write','complete'],'incomplete draft')
                raise AdmissionBoundary
            require(tag in ('write','complete','local','whole') and tag not in tags,'unexpected call')
            tags.append(tag)
            if tag=='write':
                reply=generation.apply(key,raw,submit if generating else None)
                first.append(reply)
                return reply
            if tag=='complete':
                # Pin the derived request to the preceding physical draft and exact controlled evidence,
                # not to a plan that guessed the draft or to the incoming bytes alone.
                payload=writer.project(original)[0] if arm=='B2' else evidence_menu.project(original)[0]
                rows=writer.expand(payload,first[0]['value'])
                expected=run.P.wire('write',*completion.request(original.question,payload['sources'],rows))
                require(tags==['write','complete'] and expected==raw,'completion changed')
                generation.locked['requests'][key]=digest(expected)
                return generation.apply(key,raw,submit if generating else None)
            require(tags[:2]==['write','complete'] and tags[2]=='local','admission order')
            return verification.apply(key,raw,submit)
        except AdmissionBoundary:
            raise
        except Exception as exc:
            errors.append(exc)
            raise

    try:
        writer.deliver(cfg,state,backend=backend)
    except AdmissionBoundary:
        require(generating and not errors,'unexpected pause')
        return None
    if errors:
        raise errors[0]
    last=state.events[-1]
    require(last['stage']=='full_writer' and last['original']==original.answer and
            last['prior_evidence']==original.evidence and tags and tags[0]=='write','unchanged baseline')
    if generating:
        require(last['fallback'] and len(tags)<=2 and render(state,base)==base,'unexpected early delivery')
        return None
    rendered=render(state,base)
    if last['fallback']:
        require(rendered==base and state.answer==original.answer and state.evidence==original.evidence,'bad fallback')
    else:
        require(last['admitted']==state.answer and not export.verbatim_issues(state),'admission drift')
    events=[{k:v for k,v in e.items() if k not in ('usage','seconds')}for e in state.events[cursor:-1]]
    require([e['stage']for e in events]==['full_writer_'+t for t in tags] and last['attempts']==len(tags)<=4,'call history')
    view={k:v for k,v in last.items() if k not in ('usage','seconds','elapsed')}
    return dict(delivered=rendered,bindings=state.answer,outcome=view,events=events)


def block(items,plan,write_phase,submit=None):
    first=run.Calls(DATA/'calls',deepcopy(plan))
    second=None if write_phase else run.Calls(DATA/'calls',deepcopy(plan))
    out=[]
    for i,item in enumerate(items,1):
        s,b,ref=item
        require(signature(b)==plan['answers'][i-1]and b==render(s,b),'original changed')
        seq=order(i) if write_phase else order(i)[::-1]
        arms={a:deliver(item,i,a,first,second,submit) for a in seq}
        if write_phase:
            continue
        if i==NEUTRAL:
            require(ref['control']==ref['variant'] and not ref['added'],'no-op intervention drift')
            arms['A1']=deepcopy(arms['B2'])
        out.append(dict(original=b,bindings=s.answer,candidates=arms,reused={'A1':'B2'} if i==NEUTRAL else {}))
    require(len(first.seen)<=22 and first.cap<=45056,'generation ceiling')
    if write_phase:
        return first.seen
    require(len(second.seen)<=22 and second.cap<=67584 and not set(first.seen)&set(second.seen),'admission ceiling')
    return out,first.seen,second.seen,first.cap+second.cap


def online(model,stage,fn):
    with patch.object(run,'OUT',DATA),patch.object(run,'PORTS',PORTS):
        return run.serve(model,stage,fn)


def execute(items,live=False):
    plan=load(DATA/'plan.json')
    if live:
        require(not any((DATA/x).exists() for x in ('calls','service','start.lock','drafts.lock','results.lock','closed.json','outputs')),'not fresh')
        for port in PORTS.values():
            with patch.object(guard,'PORT',port):
                guard.empty_ports()
        seal(DATA/'start.lock',dict(at=time(),plan=run.digest(DATA/'plan.json')))
        first=online(run.QWEN,1,lambda send:block(items,plan,True,send))
        seal(DATA/'drafts.lock',first)
    require(load(DATA/'start.lock')['plan']==run.digest(DATA/'plan.json'),'plan changed')
    first=block(items,plan,True)
    seal(DATA/'drafts.lock',first,True)
    if live:
        with patch.object(guard,'PORT',PORTS[run.GPT]):
            guard.empty_ports()
        actual=online(run.GPT,2,lambda send:block(items,plan,False,send))
        seal(DATA/'closed.json',dict(at=time()))
    results=block(items,plan,False)
    if live:
        require(actual==results,'replay mismatch')
    outputs,replay,second,cap=results
    require(first==replay and len(outputs)==N and cap<=MAX_COMPLETION,'drafts or budget')
    for i,x in enumerate(outputs,1):
        seal(DATA/f'outputs/{i}.json',x,not live)
    sequence=list(first)+list(second)
    require(len(sequence)<=MAX_CALLS and {p.name for p in (DATA/'calls').iterdir()}=={k+'.'+ext for k in sequence for ext in ('start','request','json')},'physical inventory')
    times=[load(DATA/'calls'/f'{k}.start')['start']for k in sequence]
    require(times==sorted(times),'out-of-order call')
    names=['plan.json','inputs.lock','start.lock','drafts.lock','closed.json']+[f'outputs/{i}.json' for i in range(1,N+1)]
    seal(DATA/'results.lock',dict(files={x:run.digest(DATA/x) for x in names},calls=dict(first,**second),order=sequence,reserved=cap,reused={str(NEUTRAL):'A1=B2'}),not live)
    print('Sealed six deliveries; attempts',len(sequence),'reserved',cap,'lock',run.digest(DATA/'results.lock'))


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('prepare','check','dispatch','replay'))
    parser.add_argument('--code',required=True)
    parser.add_argument('--source',required=True)
    parser.add_argument('--plan')
    args=parser.parse_args()
    items=lock_inputs(args.code,args.source)
    seal(DATA/'plan.json',specification(items,args.code,args.source),args.mode!='prepare')
    value=run.digest(DATA/'plan.json')
    print('Verified paired plan',value,flush=True)
    if args.mode in ('dispatch','replay'):
        require(args.plan==value,'explicit plan digest required')
        execute(items,live=args.mode=='dispatch')


if __name__=='__main__':
    main()
