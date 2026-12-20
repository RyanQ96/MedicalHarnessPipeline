"""Network-disabled staging, immutability, replay and failure checks on the exact pre-Writer inputs."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os

from scripts import atomic_delivery as a
from scripts.p5_blind import load,require,seal,signature


def test(items,plan,mode):
    log=[]
    def fixture(label,raw,body):
        i,arm,tag=label.split('.')
        require(tag in ('write','complete','local','whole') and label not in log,'unexpected call')
        log.append(label)
        meta=dict(model=body['model'],ok=True,prompt=4,completion=1,finish='stop')
        if mode==tag:
            return dict(meta=dict(meta,ok=False,error='fixture'),value=None)
        user=json.loads(body['messages'][1]['content'])
        if tag=='write':
            card=user['cards'][-1]
            value=dict(sentences=[dict(uses=[card['id']],text='An observed result was reported.')])
        elif tag=='complete':
            value=dict(sentence1=user['positions'][0]['draft'])
        elif tag=='local':
            value=dict(sentences=[dict(index=1,supported=True,defect='')])
        else:
            value=dict(reject=[],residual_safe=True,defect='')
        return dict(meta=meta,value=value)

    with TemporaryDirectory()as tmp,patch.object(a,'DATA',Path(tmp)),patch.object(a.guard,'empty_ports'),patch.object(a,'online',side_effect=lambda model,idx,fn:fn(fixture)):
        seal(a.DATA/'inputs.lock',dict(test=True))
        seal(a.DATA/'plan.json',plan)
        a.execute(items,True)
        before=list(log)
        a.execute(items,False)
        require(before==log and len(log)==11*({'write':1,'complete':2,'local':3,'whole':4}.get(mode,4)), 'unexpected attempts')
        for i,(_,b,ref) in enumerate(items,1):
            out=load(a.DATA/f'outputs/{i}.json')
            require(out['original']==b and (out['reused']!={})==(i==a.NEUTRAL),'no-op')
            if i==a.NEUTRAL:
                require(out['candidates']['A1']==out['candidates']['B2'] and not any(k.startswith('6.A1.')for k in log),'extra no-op calls')
            for name,candidate in out['candidates'].items():
                require(candidate['outcome']['fallback']==bool(mode),'wrong fallback')
                if mode:
                    require(candidate['delivered']==b,'partial rollback')
                elif name=='A1'and i!=a.NEUTRAL:
                    x=ref['added'][-1]
                    require(candidate['bindings'][0]['spans']==[ref['aliases'][k]for k in x['source_ids']],'extra card lost')
        try:
            a.execute(items,True)
        except ValueError:
            pass
        else:
            raise AssertionError('second live dispatch permitted')
        p=a.DATA/'calls/1.B2.write.request'
        p.write_bytes(p.read_bytes()+b' ')
        try:
            a.execute(items,False)
        except ValueError:
            pass
        else:
            raise AssertionError('tamper missed')


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True)
    parser.add_argument('--code',required=True)
    args=parser.parse_args()
    require(not os.environ['CUDA_VISIBLE_DEVICES'],'must be offline')
    with patch('socket.socket.connect',side_effect=AssertionError('network')),patch('socket.getaddrinfo',side_effect=AssertionError('network')):
        items=a.lock_inputs(args.code,args.source)
        plan=a.specification(items,args.code,args.source)
        original=[signature(vars(s))for s,_,_ in items]
        for failure in ('','write','complete','local','whole'):
            test(items,plan,failure)
            require(original==[signature(vars(s))for s,_,_ in items],'mutation')
        print('PASS: real six inputs, no network, 1 success / 4 failure branches, replay, no-op, no reuse, tamper.')


if __name__=='__main__':
    main()
