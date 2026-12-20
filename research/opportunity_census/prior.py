"""ES8 phase one: D-only initial projection, no reference paths or terminal/history fields."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from research.marginal_terminal import prepare as w

WINDOWS = '01 04 05 06 07 11 14 18 21 22 23 24'.split()
ARCHIVE = Path('/home/qiurui96/MedicalHarness/data/w11')


def initial():
    assert __debug__
    w.checked(Path(w.__file__).read_bytes(),'742aeda4011169695540eb5ca317ca5172454402ad21f46e27a077e10118f170')
    needs = json.loads(w.checked((w.HERE/'targets.json').read_bytes(),
                '969f905fc50ca9b9d50298cb09172b49417522c2d10b5d663790de8b96bc7903'))
    questions = w.checked((ARCHIVE/'generation/questions.jsonl').read_bytes(),
                'de9bb378b9d704aeadd4c9e5c8487a31547e96f09c860fcd96197ae7f0766cbd')
    qs = {r['info_need_id']:r['info_need'] for r in map(json.loads,questions.splitlines())}
    rows = [x for x in (w.ROOT/'docs/results/w11/trace-digests.sha256').read_text().splitlines()
            if x.split()[1].startswith('run/D/traces/')]
    w.checked(('\n'.join(rows)+'\n').encode(),'35ca40ab983ce73b407680e84ef3eaad1df4e90b3f3defe694e0d5b662a27e95')
    names = {f'run/D/traces/W11_EXT_{n}.json' for n in WINDOWS}
    expected = {p:h for h,p in map(str.split, rows) if p in names}
    cfg = w.validate(ARCHIVE)
    states = {}
    with subprocess.Popen(['zstd','-dc',str(ARCHIVE/'run-traces.tar.zst')],stdout=subprocess.PIPE) as p:
        with tarfile.open(fileobj=p.stdout,mode='r|') as f:
            for m in f:
                if m.name not in expected:
                    continue
                h = expected.pop(m.name)
                t = json.loads(w.checked(f.extractfile(m).read(), h))
                q = Path(m.name).stem
                assert q == t['qid'] and qs[q] == t['question']
                events = t['events'][:3]
                assert [e['stage'] for e in events] == ['plan','retrieve','select']
                assert events[1]['round']==0 and events[1]['tag']=='initial'
                sel = events[2]
                spans = {i:t['spans'][i] for i in sel['spans']}
                docs = {s['key']:t['docs'][s['key']] for s in spans.values()}
                assert spans and len(spans)==len(sel['spans']) and docs.keys() <= set(sel['pool'])
                for sid,sp in spans.items():
                    w.verify_span(sid,sp,docs[sp['key']])
                s = states[q[-2:]] = dict(question=qs[q], need=needs[q]['need'], trace=h,
                    plan=events[0]['plan'], trials=bool(sel.get('trials')),
                    registered=any(e.get('trial_blocks') for e in events), docs=docs,
                    spans=spans, pool=sel['pool'])
                s['body'],s['map'] = w.render(s,cfg)
    assert not expected and set(states)==set(WINDOWS)
    return dict(sorted(states.items()))


def catalog(s,k):
    doc = s['docs'][k]
    if not doc.get('abstract') or '0' not in doc['rounds']:
        return {}
    prior = w.norm(' '.join(m['content'] for m in s['body']['messages']))
    prior_lines = [v['text'] for v in s['spans'].values()]
    lines = w.corpus.sentences(doc['abstract'])
    counts = Counter(map(w.norm,lines))
    result = {}
    for i,text in enumerate(lines):
        sid = f'{k}#a{i}'
        if sid in s['spans']:
            status = 'visible'
        elif counts[w.norm(text)]>1 or doc['abstract'].count(text)!=1 or w.norm(text) in prior:
            status = 'repeat'
        elif len(text)>500:
            status = 'long'
        else:
            status = 'available'
        at = doc['abstract'].index(text)
        result[i] = dict(sid=sid, status=status, chars=len(text), lexical=w.lex(text),
                         similar=any(w.near(text,v) for v in prior_lines), start=at, end=at+len(text),
                         sha256=w.digest(text.encode()))
    return result


def exposure(s, k, idx, count, base_tokens):
    """Tokenize the unchanged Writer template with one additional grouped block, no client."""
    doc = s['docs'][k]
    sentences = w.corpus.sentences(doc['abstract'])
    rows = [sentences[i] for i in idx]
    chars = sum(map(len,rows))
    assert 0<len(idx)<=2 and idx==sorted(set(idx))
    insert = '\n'+w.header(doc)+''.join(f'\n  [E{j}] {text}' for j,text in enumerate(rows,len(s['map'])+1))
    system,user = s['body']['messages']
    content, footer = user['content'].rsplit('\n\nWrite a concise synthesized answer',1)
    altered = content+insert+'\n\nWrite a concise synthesized answer'+footer
    tokens = count(dict(messages=[system,dict(role='user',content=altered)]))-base_tokens
    return dict(ids=[f'{k}#a{i}' for i in idx], lines=len(idx), chars=chars, lexical=sum(map(w.lex,rows)),
                message_chars=len(insert), delta_tokens=tokens, within=chars<=800 and 0<tokens<=320)


def compatible(a,b):
    return (a['within'] and b['within'] and a['lines']==b['lines']
            and not set(a['ids']).intersection(b['ids'])
            and all(4*max(a[f],b[f])<=5*min(a[f],b[f]) for f in ('chars','delta_tokens')))


def costed(s,k,count,base_tokens):
    idx = [i for i,v in catalog(s,k).items() if v['status']=='available']
    return {ix:exposure(s,k,list(ix),count,base_tokens) for n in (1,2) for ix in combinations(idx,n)}


def lock(states):
    pre = json.loads((HERE/'prior.json').read_text())
    assert set(pre)==set(states)
    count, tokenizer = w.tokenizer()
    groups = w.clusters(states)
    shared, spans = defaultdict(set),defaultdict(set)
    registrations, abstract_lines = defaultdict(set),defaultdict(set)
    for q,s in states.items():
        for k,doc in s['docs'].items():
            shared[tuple(sorted(groups[k]))].add((q,k))
            text = (doc.get('title') or '')+' '+(doc.get('abstract') or '')
            for prefix, digits in re.findall(r'\b(NCT|ISRCTN)[ -]?(\d{8})\b',text,re.I):
                registrations[prefix.upper()+digits].add((q,k))
            for i, line in enumerate(w.corpus.sentences(doc.get('abstract') or '')):
                abstract_lines[w.norm(line)].add((q,f'{k}#a{i}'))
        for sid,sp in s['spans'].items():
            spans[w.digest(w.norm(sp['text']).encode())].add((q,sid))
    def overlaps(d):
        return [sorted(v) for v in d.values() if len(v)>1]
    out = dict(tokenizer=tokenizer, repeated_or_linked=overlaps(shared), repeated_text=overlaps(spans),
               registrations={k:sorted(v) for k,v in registrations.items()},
               repeated_abstract=overlaps(abstract_lines), windows={})
    for q,s in states.items():
        row = pre[q]
        k = row['report']
        base = count(s['body'])
        info = out['windows'][q] = dict(need=s['need'], trace=s['trace'], emap=s['map'],
             visible=[w.bibliography(d) for d in s['docs'].values()], pool=s['pool'],
             stop_tokens=base, stop_digest=w.digest(w.canonical(s['body'])), prior=row,
             actions={}, comparable=False)
        if k is None:
            assert not row['actions']
            continue
        info['catalog'] = catalog(s,k)
        options = costed(s,k,count,base)
        info['options'] = {str(n):sum(a['within'] and a['lines']==n for a in options.values()) for n in (1,2)}
        info['admissible_pairs'] = sum(compatible(a,b) for a,b in combinations(options.values(),2))
        for name,idx in row['actions'].items():
            a = info['actions'][name] = options[tuple(idx)]
            assert a['within']
        if len(info['actions'])==2:
            info['comparable'] = compatible(*info['actions'].values())
    return out


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--show',nargs='+',help='question IDs, or visible paper keys for full abstract')
    p.add_argument('--check',action='store_true')
    args = p.parse_args()
    states = initial()
    if args.show:
        for q,s in states.items():
            if q in args.show or 'all' in args.show:
                print(q,s['need'])
                for k,d in s['docs'].items():
                    ei = [e for e,sid in s['map'].items() if s['spans'][sid]['key']==k]
                    print(k,d['year'],ei[0],len(ei),d['title'])
            for k,d in s['docs'].items():
                if k not in args.show:
                    continue
                print(q,k,d['title'])
                loc = {sid:e for e,sid in s['map'].items()}
                for i,x in catalog(s,k).items():
                    print(i,loc.get(x['sid'],x['status'][0]),x['chars'],d['abstract'][x['start']:x['end']])
                for sid,sp in s['spans'].items():
                    if sp['key']==k and sp['view']!='abstract':
                        print(sid,loc[sid],sp['text'])
    else:
        raw = json.dumps(lock(states),indent=2,ensure_ascii=False)+'\n'
        path = HERE/'locked.json'
        if args.check:
            assert path.read_text()==raw
        else:
            with path.open('x') as f:
                f.write(raw)
        print(w.digest(raw.encode()))
