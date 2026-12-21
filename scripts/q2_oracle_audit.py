"""Forensic decomposition only: the locked S3 key counted truth instead of target relevance."""
from collections import Counter
from pathlib import Path
from importlib.util import module_from_spec,spec_from_file_location
from copy import deepcopy
import re
from scripts.q2_study import measure, Q, ROOT, check, bm, file_hash, paired

SCREEN='2adbb2ee30f25d893951f60dd0e6e8d86ad54941cc2a8cfe88c19816930f40be'
BOARD='d34d731720c7367f56c50e12f571a12e379a6c46cd6bca252cbf0d3391233eb1'


def load():
    home=ROOT.parent/'oracle-s3-97478af1'
    for name,h in [('b1_s3.py','78957678ab8c6c0c9d0555bb1fbce11d0ebbad6582691927b8666ab11b2c2289'),('expectations.lock','1e4927a65e26d9bb584599543c69c8f7fd1d53ed81f6fbc6440870169867cb44'),('README.md','1a32e5f1c28c316d08a003837e79754c4dbe555af90696a0e000ef1e355a64b1')]:check(file_hash(home/name)==h,'author drift')
    spec=spec_from_file_location('s3',home/'b1_s3.py');mod=module_from_spec(spec);spec.loader.exec_module(mod);rows=sorted(mod.cases(),key=lambda r:r['qid']);check(bm._digest(rows)==BOARD,'different S3 input')
    bylead={r['answer']['sentences'][0]['sentence1']['text']:r for r in rows}
    keys={f'{f}.{i}':bylead[entries[0].split(' ',1)[1]]for f,block in enumerate(mod._BLOCKS,1)for i,(entries,_,_)in enumerate(block[4],1)}
    masks={line.split()[0]:line.split(' | ')[0].split()[1:]for line in (home/'expectations.lock').read_text().splitlines()if re.match(r'^\d\.\d ',line)}
    check(keys.keys()==masks.keys() and len(keys)==len(bylead)==24,'ledger scope')
    return keys,masks


def project(cells,strict=False):
    occurrence=[];support=set();ancestors={};denied={'!','~'}if strict else {'!'}
    for pos,cell in enumerate(cells,1):
        _,units=cell.split(':');local=[]
        for u in units.split('+'):
            prefix,_,t=u.rpartition('>');code=t[-1];status=t[:-1];check(status in ('','!','~'),'unknown flag')
            if status not in denied:support.add(code)
            if prefix:
                # All cross-sentence links on this board have a single explicit subject unit.
                prior=ancestors[int(prefix)];check(len(prior)==1 and prior[0]in 'ABCD','unclear subject')
                check(code not in 'ABCD' or prior[0]in support,'unsupported subject')
            occurrence.append((code,status not in denied));local.append(code)
        ancestors[pos]=local
    facts=support.intersection('ABCD');events=support.intersection('XY');other=support-facts-events
    return dict(n=len(occurrence),key_numerator=len(support),covered=sorted(facts),facts=len(facts),events=len(events),other=len(other),unsupported=sum(not ok for _,ok in occurrence))


def diagnose():
    screen=bm._read_lock(Q/'screen.lock');check(screen['sha256']==SCREEN,'study result')
    rows,masks=load();shadow=deepcopy(rows);counts=Counter();facts={};uids={v['qid']:k for k,v in rows.items()}
    for name,row in rows.items():
        for strict in (False,True):
            t=row['truth']['strict_excerpt']if strict else row['truth'];p=project(masks[name],strict)
            check((p['n'],p['key_numerator'],p['unsupported'])==(t['claims'],t['matched'],t['unsupported']),'mask summary')
            expected=[v['id']for k,v in zip('ABCD',row['nuggets'])if k in p['covered']];check(set(expected)==set(t['covered']),'target drift')
            proposed=shadow[name]['truth']['strict_excerpt']if strict else shadow[name]['truth'];proposed['matched']=p['facts']
            if not strict:
                facts[name]=p;counts.update({k:v for k,v in p.items()if type(v)is int});counts['affected']+=int(p['key_numerator']!=p['facts'])
    alt=sorted(shadow.values(),key=lambda r:r['qid']);sensitivity=measure(alt,screen['readings'])['full_submission']
    results={};pairs={};locked=screen['report']['full_submission']
    for j,v in locked.items():
        results[j]=[]
        for i,a in enumerate(v['repetitions']):
            b=sensitivity[j]['repetitions'][i];d=a['task']['counts'];exact=a['grounded'];p=a['pairs']
            reverse=[(uids[x['better']],uids[x['worse']]) for x in p['rows']if x['order']=='reversal']
            results[j].append(dict(output=d['claims'],matched=d['matched'],unsupported=d['unsupported'],targets=exact['agree'],cells=exact['cells'],mae=a['errors']['gnf1']['mae'],reversal=reverse,
                original_order=[p[k]for k in ('correct','tie','reversal')],shadow_mae=b['errors']['gnf1']['mae'],shadow_order=[b['pairs'][k]for k in ('correct','tie','reversal')]))
            for better,worse in reverse:
                for key in (better,worse):
                    z=rows[key]['qid'];pairs[key]=dict(original=a['rows'][z]['baseline'],observed=a['rows'][z]['measured'],shadow=b['rows'][z]['baseline'])
    return dict(screen=SCREEN,diagnostic_only=True,eligible=False,counts=dict(counts),rows=facts,labels=uids,arithmetic=results,reversed_examples=pairs,
                original_pairs=len(paired(list(rows.values()))),shadow_pairs=len(paired(alt)))


if __name__=='__main__':
    x=diagnose();print({k:v for k,v in x.items()if k not in ('rows','labels')});print(bm._seal(Q/'forensic.lock',x)['sha256'])
