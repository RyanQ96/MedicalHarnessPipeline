"""ES10: pack and verify isolated reading cards. No votes, inference, answers or reference joins."""
import argparse
import base64
from collections import Counter
from copy import deepcopy
import hmac
import json
from pathlib import Path
import re
import secrets
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from research.opportunity_census import prior
from research.marginal_terminal import prepare as w

CROSSED = ('04','21','22')
FOUR = (*CROSSED,'23')
SIDES = ('indigo','ochre')
READER = '2970d7fd7ba7f3a115350db1eda58cf6340644fb6ed77662c54bc1db071e3806'
PROTOCOL = '43145c028740152dc2df882a6b784ac6a9398caea199d280dc857322e93739a3'


def original():
    """Rebuild only the four selected initial windows using the pre-reference ES8 loader."""
    w.checked(Path(prior.__file__).read_bytes(),'82b1ede0bd96e81f4c5237cc0b6191137b65ff7782264329526ab336b6b9dc12')
    ledger=json.loads(w.checked((HERE.parent/'opportunity_census/locked.json').read_bytes(),
        '8d1652bed04059b46dda34756aeff7130c1aec3a072e6810f0dde1c94672b560'))
    saved=prior.WINDOWS
    try:
        prior.WINDOWS=list(FOUR)  # process-local allowlist; no file edits
        states=prior.initial()
    finally:
        prior.WINDOWS=saved
    count,tool=w.tokenizer()
    assert tool==ledger['tokenizer']
    cfg=w.validate(prior.ARCHIVE)
    bodies={}
    for q,s in states.items():
        locked=ledger['windows'][q]
        assert s['trace']==locked['trace'] and s['map']==locked['emap'] and len(s['map'])==36
        assert w.digest(w.canonical(s['body']))==locked['stop_digest']
        assert count(s['body'])==locked['stop_tokens']
        assert set(locked['actions'])==({'A','B'} if q in CROSSED else set())
        assert locked['comparable']==(q in ('04','21'))
        for arm,metric in [('STOP',None),*locked['actions'].items()]:
            spans=deepcopy(s['spans'])
            extra=None
            if metric:
                sid,=metric['ids']
                k,index=sid.split('#a')
                i=int(index)
                assert k in s['docs'] and sid not in spans
                doc=s['docs'][k]
                line=prior.catalog(s,k)[i]
                assert line==locked['catalog'][index] and line['status']=='available'
                text=doc['abstract'][line['start']:line['end']]
                assert w.digest(text.encode())==line['sha256']
                assert prior.exposure(s,k,[i],count,locked['stop_tokens'])==metric
                extra=dict(sid=sid,paper=k,text=text)
                spans[sid]=dict(id=sid,key=k,text=text,view='abstract',section='Abstract')
            body,emap=w.render(s,cfg,extra)
            assert list(emap.values())==list(spans)
            assert count(body)==locked['stop_tokens']+(metric['delta_tokens'] if metric else 0)
            assert len(body['messages'][1]['content'])-len(s['body']['messages'][1]['content']) == (
                metric['message_chars'] if metric else 0)
            if extra:
                restored=deepcopy(body)
                marker='\n'+w.header(s['docs'][k])+'\n  [E37] '+text
                content=restored['messages'][1]['content']
                assert content.count(marker)==1
                restored['messages'][1]['content']=content.replace(marker,'')
                seq=restored['response_format']['json_schema']['schema']['properties']['sentences']
                assert seq['items']['properties']['evidence']['items']['enum'].pop()=='E37'
                assert restored==s['body']
            assert all(z['view'] in ('abstract','fulltext') for z in spans.values())
            bodies[(q,arm)]=dict(body=body,emap=emap,trace=s['trace'],spans=spans,
                stop_tokens=locked['stop_tokens'],delta=metric,sha256=w.digest(w.canonical(body)))
    assert len(bodies)==10 and len({v['sha256'] for v in bodies.values()})==10
    return states,bodies


def opaque(seed,*parts,n=12):
    raw=hmac.digest(bytes.fromhex(seed),w.canonical(parts),'sha256')
    return base64.b32encode(raw).decode('ascii').lower()[:n]


def permute(seed,domain,items):
    return sorted(items,key=lambda i:opaque(seed,domain,i,n=32))


def assignment(seed):
    # Each side uses independent entropy. Crossed questions, conditions and rows all permute.
    questions=permute(seed,'questions',CROSSED)
    arms=permute(seed,'conditions',['STOP','A','B'])
    rows=permute(seed,'batches',range(3))
    batches={opaque(seed,'lot',r):[(q,arms[(r+j)%3]) for j,q in enumerate(questions)] for r in rows}
    next(iter(batches.values())).append(('23','STOP'))
    assert sorted(map(len,batches.values()))==[3,3,4]
    for batch in batches.values():
        assert len(set(q for q,a in batch))==len(batch)
        assert sorted(a for q,a in batch if q in CROSSED)==['A','B','STOP']
    return batches


def excerpt(sp):
    cue=f"({sp['section']}) " if sp['view']=='fulltext' and sp['section'] else ''
    return cue+sp['text']


def source_order(spans,k):
    rows=[i for i,sp in spans.items() if sp['key']==k]
    abstract=sorted((i for i in rows if spans[i]['view']=='abstract'),key=lambda i:int(i.split('#a')[1]))
    return abstract+[i for i in rows if spans[i]['view']=='fulltext']


def masked(seed,identifier,s,item):
    cid=opaque(seed,'card',identifier,n=16)
    card=dict(card=cid,question=s['question'],articles=[])
    decode=dict(report={},excerpt={})
    for k in permute(seed,('reports',cid),s['docs']):
        report=opaque(seed,cid,'report',k,n=9)
        decode['report'][report]=k
        material=[]
        for sid in source_order(item['spans'],k):
            tag=opaque(seed,cid,'excerpt',sid,n=8)
            decode['excerpt'][tag]=sid
            material.append(f'[{tag}] '+excerpt(item['spans'][sid]))
        card['articles'].append(dict(report=report,header=w.header(s['docs'][k]),material='\n'.join(material)))
    return card,decode


def verify_view(card,decode,s,item):
    """Recover the exact visible material multiset and order per report, including any repeats."""
    assert set(card)=={'card','question','articles'} and card['question']==s['question']
    assert Counter(decode['report'].values())==Counter(s['docs'].keys())
    assert Counter(decode['excerpt'].values())==Counter(item['emap'].values())
    inverse={sid:e for e,sid in item['emap'].items()}
    original=item['body']['messages'][1]['content']
    observed=[]
    for a in card['articles']:
        assert set(a)=={'report','header','material'}
        k=decode['report'][a['report']]
        assert a['header']==w.header(s['docs'][k]) and a['header'] in original
        assert a['material'] and not re.search(r'\[E\d+\]',a['material'])
        in_article=[]
        for line in a['material'].split('\n'):
            tag,value=re.fullmatch(r'\[([a-z2-7]{8})\] (.+)',line).groups()
            sid=decode['excerpt'][tag]
            assert item['spans'][sid]['key']==k
            assert value==excerpt(item['spans'][sid])
            assert f"  [{inverse[sid]}] {value}\n" in original
            in_article.append(sid)
        assert in_article==source_order(item['spans'],k)
        observed+=in_article
    assert Counter(observed)==Counter(item['emap'].values())


def package(seeds):
    w.checked((HERE/'protocol.md').read_bytes(),PROTOCOL)
    reader=w.checked((HERE/'reader.md').read_bytes(),READER)
    states,bodies=original()
    assert set(seeds)==set(SIDES) and len(set(seeds.values()))==2
    files,links={},{}
    ids=set()
    for side in SIDES:
        seed=seeds[side]
        identities=[]
        for group,batch in assignment(seed).items():
            assert group not in ids
            ids.add(group)
            for pair in batch:
                q,arm=pair
                s,item=states[q],bodies[pair]
                card,decode=masked(seed,pair,s,item)
                cid=card['card']
                aliases={cid,*decode['report'],*decode['excerpt']}
                assert not aliases & ids
                ids.update(aliases)
                name=f'decks/{side}/{group}/{cid}.json'
                files[name]=(json.dumps(card,ensure_ascii=False,indent=2)+'\n').encode()
                verify_view(json.loads(files[name]),decode,s,item)
                links[cid]=dict(q=q,condition=arm,request_sha256=item['sha256'],path=name,**decode)
                identities.append(pair)
        assert Counter(identities)==Counter(bodies.keys())
    assert len(files)==len(links)==20
    # Only the common instructions and masked cards occur in the coordinator's public checksum list.
    names={'reader.md':reader,**files}
    files['sealed.sha256']=''.join(f'{w.digest(names[k])}  {k}\n' for k in sorted(names)).encode()
    files['private/randomness.json']=w.canonical(seeds)+b'\n'
    files['private/linkage.json']=w.canonical(links)+b'\n'
    files['private/requests.jsonl']=b''.join((json.dumps(dict(q=q,condition=arm,
        **{k:v for k,v in row.items() if k!='spans'}),ensure_ascii=False,separators=(',',':'))+'\n').encode()
        for (q,arm),row in bodies.items())
    return files


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Checks require assertions')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    seeds=(json.loads((HERE/'private/randomness.json').read_text()) if args.check
           else {side:secrets.token_hex(32) for side in SIDES})
    files=package(seeds)
    if args.check:
        actual={str(p.relative_to(HERE)) for p in (HERE/'decks').glob('*/*/*') if p.is_file()}
        assert actual=={name for name in files if name.startswith('decks/')}
    else:
        assert all(not (HERE/name).exists() for name in files)
    for name,data in sorted(files.items()):
        path=HERE/name
        if not args.check:
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('xb') as f:
                f.write(data)
        assert path.read_bytes()==data
    print('Two decks; 3 isolated batches per deck; 20 material cards; 10 sealed request records.')
    print('sealed.sha256',w.digest(files['sealed.sha256']))
