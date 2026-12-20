"""Replay the full B2 first attempts. Allow only the two independently precomputed verification bodies."""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from time import time
import os

from medharness import full_writer, export
from medharness.pipeline import State
from scripts import writer_delivery_run as run, writer_admission_continuation as ports
from scripts.p5_blind import load, signature, seal, require

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT.parent/'wt-atomic-delivery-97478af1/data/atomic_delivery'
DATA = ROOT/'data/rebind_delivery'
PAPER = ROOT/'docs/results/rebind_delivery'
SOURCE = 'd16ae8d775d7dd134fe61dbd6928477a439d5b77107d03d9adb9f1dfa84dd384'
ORIGINAL = 'c5a593912ae34c81dc518d35b41720ee0caee4a67a759866578b05a3e3a3d759'
EXPECTED = '8252fd7fa36184b5c3f485cce7b61811e30dc143f123ee0e83749cae12b019c2'
PORT = 31652


def inputs(code):
    require(run.digest(PAPER/'delivery.sha256')==code,'code lock')
    for entry in (PAPER/'delivery.sha256').read_text().splitlines():
        want,name=entry.split()
        require(run.digest(ROOT/name)==want,name)
    require(run.digest(OLD/'inputs.lock')==SOURCE and run.digest(OLD/'results.lock')==ORIGINAL and
            run.digest(PAPER/'expected.json')==EXPECTED,'prior run')
    expected=load(PAPER/'expected.json')
    require(expected['prior']==ORIGINAL and expected['source']==SOURCE and
            run.digest(PAPER/'protocol.md')==expected['protocol'] and
            run.digest(PAPER/'witness.json')==expected['witness'],'witness changed')
    done=load(OLD/'results.lock')
    for record in (done,load(OLD/'inputs.lock')):
        for name,value in record['files'].items():
            require((OLD/name).resolve().is_relative_to(OLD) and run.digest(OLD/name)==value,'input drift')
    items=[]
    for i in range(1,7):
        data=load(OLD/f'inputs/{i}.json')
        out=load(OLD/f'outputs/{i}.json')
        b=out['candidates']['B2']
        require(signature(b['delivered'])==expected['unchanged'][i-1] and data['position']==i and
                data['original']==out['original'] and data['state']['answer']==out['bindings'] and
                not b['outcome']['fallback'],'wrong control')
        items.append((data,b))
    plan=dict(code=code,source=SOURCE,prior=ORIGINAL,expected=EXPECTED,port=PORT,
              requests=expected['requests'],old_calls=24,ceiling=2,reserved=6144)
    return items,plan,expected,done


def one(i,item,settings,previous,additional,submit):
    data,b=item
    _,plan,expected,done=settings
    state=State(**dict(data['state'],events=list(data['state']['events'])))
    off=len(state.events)
    history=[]
    errors=[]
    def backend(tag,raw):
        try:
            history.append(tag)
            if tag in ('write','complete','local','whole'):
                key=f'{i}.B2.{tag}'
                response=previous.apply(key,raw)
                require(done['calls'][key]==previous.seen[key] and response['finish']=='stop','unverified prior')
                return response
            key=f'{i}.A2.{tag.removeprefix("rebind_")}'
            require(tag in ('rebind_local','rebind_whole') and key in plan['requests'] and
                    sha256(raw).hexdigest()==plan['requests'][key],'not an authorized body')
            require(history==['write','complete','local','whole','rebind_local']+(['rebind_whole']if tag=='rebind_whole'else []),'order')
            if tag=='rebind_whole':
                require(len(additional.seen)==1,'cannot start with whole')
            else:
                require(not additional.seen,'duplicate')
            return additional.apply(key,raw,submit)
        except Exception as exc:
            errors.append(exc)
            raise
    cfg=SimpleNamespace(cfg=dict(full_writer=dict(enabled=True,order='uses_first',revision='complete_comparisons',evidence_rebind=True)))
    full_writer.deliver(cfg,state,backend=backend)
    if errors:
        raise errors[0]
    last=state.events[-1];audit=last['rebind'];before=audit['baseline'];action=audit['status']
    require(dict(before,stage='full_writer')==b['outcome'] and last['stage']=='full_writer' and not last['fallback'] and
            last['attempts']==len(history)==4+audit['attempts'],'changed B2')
    require(history[:4]==['write','complete','local','whole'] and
            [e['request_sha256'] for e in state.events[off:off+4]]==[e['request_sha256']for e in b['events']],'prior wire')
    require((i==expected['question'])==(audit['plan']['status']=='proposed')==(len(history)>4),'changed activation')
    require(audit['plan']['status'] not in ('invalid_history','plan_error'),'invalid history')
    m=data['original']['metadata'];rendered=export.render(state,m['team_id'],m['submission_id'])
    require(not export.verbatim_issues(state),'changed source')
    if action=='delivered':
        require(i==expected['question'] and len(history)==6 and signature(state.answer)==expected['bindings'] and
                signature(rendered)==expected['receipt'],'unexpected delivery')
        require([r for n,r in zip(last['final_indices'],state.answer,strict=True) if n!=expected['position']]==b['bindings'],'lost prior claim')
    else:
        require(rendered==b['delivered'] and state.answer==b['bindings'],'non-atomic rollback')
    only={k:v for k,v in last.items()if k not in ('elapsed','usage','seconds')}
    events=[{k:v for k,v in e.items()if k not in ('seconds','usage')}for e in state.events[off:-1]]
    require(len(events)==last['attempts'],'unaccounted call')
    return dict(original=data['original'],bindings=data['state']['answer'],candidates=dict(B2=b,A2=dict(
        delivered=rendered,bindings=state.answer,events=events,outcome=only)))


def block(settings,submit=None):
    items,plan,_,_=settings
    previous_plan=load(OLD/'plan.json')
    # Completion depends on the first draft, so its exact digest lives in the
    # sealed prior receipts, not in the pre-inference first-draft plan.
    for i in range(1,7):
        key=f'{i}.B2.complete'
        previous_plan['requests'][key]=settings[3]['calls'][key]['request']
    previous=run.Calls(OLD/'calls',previous_plan)
    additional=run.Calls(DATA/'calls',plan)
    out=[one(i,item,settings,previous,additional,submit)for i,item in enumerate(items,1)]
    require(len(previous.seen)==24 and 1<=len(additional.seen)<=2 and additional.cap<=6144,'physical accounting')
    return out,previous.seen,additional.seen,additional.cap


def simulate(settings,local=True,whole=True,invalid=False):
    from tempfile import TemporaryDirectory
    import socket,sys
    pos=settings[2]['position']
    def fixture(label,raw,body):
        require(body['model']==run.GPT and body['max_tokens']==3072,'not an admission')
        if invalid:
            return dict(meta=dict(model=run.GPT,ok=False,error='stub failure'),value=None)
        response=(dict(sentences=[dict(index=pos,supported=local,defect='')]) if label.endswith('.local')
                  else dict(reject=[] if whole else [1],residual_safe=True,defect=''))
        return dict(meta=dict(model=run.GPT,ok=True,finish='stop',prompt=1,completion=1),value=response)
    with TemporaryDirectory()as tmp,patch.object(socket.socket,'connect',side_effect=AssertionError('network')),patch.object(sys.modules[__name__],'DATA',Path(tmp)):
        actual=block(settings,fixture)
        require(actual==block(settings),'offline replay')
        outputs,_,calls,_=actual
        require(len(calls)==(2 if local and not invalid else 1),'unexpected call count')
        changed=[i for i,out in enumerate(outputs,1)if out['candidates']['B2']['delivered']!=out['candidates']['A2']['delivered']]
        require(changed==([settings[2]['question']]if local and whole and not invalid else []),'rollback mismatch')


def execute(settings,live):
    _,plan,_,_=settings
    if live:
        require({p.name for p in DATA.iterdir()}=={'plan.json'},'already attempted')
        with patch.object(ports,'PORT',PORT):
            ports.empty_ports()
        seal(DATA/'start.lock',dict(plan=run.digest(DATA/'plan.json'),at=time()))
        with patch.object(run,'OUT',DATA),patch.object(run,'PORTS',{run.GPT:PORT}):
            actual=run.serve(run.GPT,2,lambda submit:block(settings,submit))
        seal(DATA/'closed.json',dict(at=time()))
    require(load(DATA/'start.lock')['plan']==run.digest(DATA/'plan.json'),'wrong plan')
    results=block(settings)
    if live:
        require(actual==results,'actual vs replay')
    outputs,previous,calls,cap=results
    for i,item in enumerate(outputs,1):
        seal(DATA/f'outputs/{i}.json',item,not live)
    require({p.name for p in (DATA/'calls').iterdir()}=={k+'.'+ext for k in calls for ext in ('request','start','json')},'unlisted calls')
    files=['start.lock','plan.json','closed.json']+[f'outputs/{i}.json'for i in range(1,7)]
    seal(DATA/'results.lock',dict(files={x:run.digest(DATA/x)for x in files},calls=calls,replayed=previous,order=list(calls),reserved=cap),not live)
    print('Replayed:',len(previous),'New calls:',len(calls),'Lock:',run.digest(DATA/'results.lock'))


if __name__=='__main__':
    os.umask(0o077)
    parser=ArgumentParser()
    parser.add_argument('mode',choices=['prepare','check','dispatch','replay'])
    parser.add_argument('--code',required=True)
    parser.add_argument('--plan')
    args=parser.parse_args()
    settings=inputs(args.code)
    if args.mode in ('prepare','check'):
        for kw in ({},dict(local=False),dict(whole=False),dict(invalid=True)):
            simulate(settings,**kw)
        print('Offline: success, negative local vote, whole rejects prior, unusable local response')
    seal(DATA/'plan.json',settings[1],args.mode!='prepare')
    print('Plan:',run.digest(DATA/'plan.json'),flush=True)
    if args.mode in ('dispatch','replay'):
        require(run.digest(DATA/'plan.json')==args.plan,'explicit plan required')
        execute(settings,args.mode=='dispatch')
