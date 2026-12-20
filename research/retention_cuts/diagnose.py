"""ES9 privileged join and observability check. Never compose or retokenize a new window."""
import argparse
import ast
from collections import Counter
from itertools import combinations
import json
import math
import re
from types import SimpleNamespace

from replay import HERE, ROOT, WINDOWS, config, historical, inputs, rank, reconstruct, record, w


def functions():
    # Compile only the pinned lexical primitives and pure historical sentence priority function.
    index = historical('index','fc628914c7b9696edb4056da28fd105940e66b5310376869b5c305a3a1f2f082')
    selection = historical('selection','2ba3ed900dd9d8ae3f2d50ffe008327844c0250096d5c3d1046379623f4e403f')
    pipeline = historical('pipeline','bee78b5ae24324a3a161ad5e2b49f328824b3ba61738b1493456c2b7e9900b19')
    env = dict(re=re)
    for source,names in [(index,['STOP','_WORD','terms']), (selection,['_SYNTHESIS','context_spans']),
                         (pipeline,['stem','stems'])]:
        nodes = [n for n in ast.parse(source).body if (isinstance(n,ast.FunctionDef) and n.name in names)
                 or (isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None) in names)]
        assert len(nodes)==len(names)
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'<W11 lexical helpers>','exec'),env)
        if source==index:
            env['index']=SimpleNamespace(terms=env['terms'])
    return env


def document_lines(k,d):
    if len(d['title'])>=30:
        yield dict(id=k+'#t',key=k,text=d['title'],view='title')
    for i,text in enumerate(w.corpus.sentences(d.get('abstract') or '')):
        if len(text)>=30:
            yield dict(id=f'{k}#a{i}',key=k,text=text,view='abstract')


def replay_exact(s, groups, cfg, env):
    # Called only when the immutable PID/add-only archive has zero excess eligible candidates.
    candidates=[]
    for k in s['pool']:
        candidates.extend(groups[k])
        for pid,p in s['passages'][k].items():
            for i,line in enumerate(w.corpus.sentences(p['text'])):
                if len(line)>=30:
                    candidates.append(dict(id=f'{pid}.s{i}',key=k,view='fulltext',text=line))
    assert len(candidates)==s['candidate_count']
    order={sp['id']:i for i,sp in enumerate(candidates)}
    assert len(order)==len(candidates)
    stems=env['stems']
    weights={}
    for text in [*s['plan']['facets'],*s['plan']['queries']]:
        weights.update(dict.fromkeys(stems(text),1.0))
    weights.update(dict.fromkeys(stems(s['question']),2.0))
    toks={x['id']:set(stems(x['text'])) for x in candidates}
    df=Counter(t for ts in toks.values() for t in ts)
    n=len(candidates)
    avg=sum(map(len,toks.values()))/n
    best=max(s['scores'].values())
    def score(sp):
        ts=toks[sp['id']]
        raw=sum(weights[t]*math.log(1+n/df[t]) for t in ts if t in weights)
        prior=s['scores'][sp['key']]/best
        return raw/(0.5+0.5*len(ts)/avg)*(1+cfg['doc_prior']*prior)
    ranked=env['context_spans']([s['docs'][k] for k in s['pool']],candidates,score,cfg)
    selected=[]
    articles=Counter()
    for sp in ranked:
        if articles[sp['key']]<cfg['max_per_doc']:
            selected.append(sp)
            articles[sp['key']]+=1
        if len(selected)==cfg['spans']:
            break
    selected.sort(key=lambda sp:order[sp['id']])
    return ([x['id'] for x in selected]==s['chosen'] and all(
        s['visible'][x['id']][f]==x[f] for x in selected for f in ('key','text','view')))


def window(s,cfg,env):
    docs=s['docs']
    pool=s['pool']
    groups={k:list(document_lines(k,docs[k])) for k in pool}
    abstracts={k:[x for x in v if x['view']=='abstract'] for k,v in groups.items()}
    keys=[k for k in pool if abstracts[k]]
    promos=[k for k in keys[:10] if env['_SYNTHESIS'].search(' '.join([docs[k]['title'],*docs[k]['pub_types']]))][:2]
    queue=list(dict.fromkeys(promos+keys))
    # Abstract tail identities are deterministic. Setup order is not. Bound capacity under every
    # possible choice of the two setup lines; do not infer scores from selected IDs.
    blocks={}
    for k in queue[:cfg['context_docs']]:
        g=abstracts[k]
        start=next((i for i,x in enumerate(g) if re.match(r'^(results?|findings|main results?)\s*:',x['text'],re.I)),None)
        tail=g[start:] if start is not None else g[-7:]
        setup=g[:-len(tail)]
        tail=tail[-(cfg['max_per_doc']-2):]
        sizes=[len({x['text'] for x in [*tail,*opt]}) for opt in combinations(setup,min(2,len(setup)))]
        blocks[k]=dict(tail=[x['id'] for x in tail],setup_slots=min(2,len(setup)),
                       unique_priority=[min(sizes),max(sizes)])
    capacity=[min(cfg['spans'],sum(v['unique_priority'][i] for v in blocks.values())) for i in (0,1)]
    selected=Counter(v['key'] for v in s['visible'].values())
    assert selected.keys()<=set(pool)
    outside=sum(n for k,n in selected.items() if k not in blocks)
    residual=[cfg['spans']-x for x in reversed(capacity)]
    assert outside<=residual[1]
    # Confirm mandatory deduplicated tail prefix, allowing truncation by the overall cap.
    remaining=cfg['spans']
    for k,v in blocks.items():
        by_text={}
        for i in v['tail']:
            by_text.setdefault(next(x['text'] for x in abstracts[k] if x['id']==i),i)
        must=list(by_text.values())[:max(remaining,0)]
        assert set(must)<=s['visible'].keys()
        remaining-=v['unique_priority'][1]
    eligible=sum(map(len,groups.values()))
    retained=sum(len(text)>=30 for ps in s['passages'].values() for p in ps.values()
                 for text in w.corpus.sentences(p['text']))
    excess=eligible+retained-s['candidate_count']
    assert excess>=0
    exact=replay_exact(s,groups,cfg,env) if excess==0 else None
    return dict(abstract_order=keys,promotions=promos,queue=queue,blocks=blocks,priority_slots=capacity,
                fill_slots=residual,selected_by_paper=dict(selected),lines_outside_blocks=outside,
                candidates=s['candidate_count'],title_abstract=eligible,excess=excess,
                ordered_replay=exact,eligible_abstracts={k:len(v) for k,v in abstracts.items()})


def audit():
    cfg=config()
    env=functions()
    pools=json.loads(w.checked((HERE/'pools.json').read_bytes(),
        '92588f77f67036fe92cfc426597421dc835d8221ba54b58228524741ddaca1d4'))
    targets=json.loads(w.checked((HERE.parent/'opportunity_census/audit.json').read_bytes(),
        '16ae28e433c3d5b3be69295119917883ad111c722e908c357123ec7f2008b871'))['windows']
    raw=w.checked((ROOT/'locked/gold.jsonl').read_bytes(),
        'ea4e64f89a532167a1164771d8a924d4f8744add65fe9c84184499e2fbeb2fe4')
    papers={r['qid'][-2:]:[d['source_pmid'] for d in r['sources']] for r in map(json.loads,raw.splitlines())
            if r['qid'] in {'W11_EXT_'+q for q in WINDOWS}}
    cases={}
    for q,s in inputs():
        p=pools[q]
        assert p['sha']==s['sha'] and p['pool']==s['pool']
        k=targets[q]['pmid']
        assert k in papers[q]
        l,n,order=reconstruct(s)
        fused=rank(order)
        win=window(s,cfg['select'],env)
        chosen=win['selected_by_paper']
        short=rank(win['abstract_order'])
        queue=rank(win['queue'])
        sources={}
        for key in papers[q]:
            score=s['scores'].get(key)
            sources[key]=dict(lexical=l.get(key),neural=n.get(key),fused=fused.get(key),
                score=score,margin_vs_30=score-s['scores'][order[29]] if score is not None else None,
                baseline=key in p['pool'],alternative=key in p['control'],
                abstract_position=short.get(key),context_position=queue.get(key),shown=chosen.get(key,0))
        assert (sources[k]['shown']>0)==(targets[q]['level']=='visible')
        cases[q]=dict(primary=k,sources=sources,window=win,
            removed_visible={i:chosen[i] for i in p['removed'] if i in chosen},
            removed_blocks=[i for i in win['blocks'] if i in p['removed']])
    assert sorted(cases)==WINDOWS
    def movement(rows):
        return dict(n=len(rows),retrieved=sum(x['lexical'] is not None for x in rows),
            scored=sum(x['neural'] is not None for x in rows),baseline=sum(x['baseline'] for x in rows),
            alternative=sum(x['alternative'] for x in rows),shown=sum(x['shown']>0 for x in rows),
            gained=sum(x['alternative'] and not x['baseline'] for x in rows),
            lost=sum(x['baseline'] and not x['alternative'] for x in rows))
    primary=movement([v['sources'][v['primary']] for v in cases.values()])
    others=movement([x for v in cases.values() for k,x in v['sources'].items() if k!=v['primary']])
    return dict(primary=primary,other_sources=others,
        keep=primary['alternative']>primary['baseline'] and primary['lost']==others['lost']==0,
        document_slots_swapped=sum(len(v['added']) for v in pools.values()),
        previous_visible_documents_removed=sum(len(v['removed_visible']) for v in cases.values()),
        previous_line_ids_excluded_by_document=sum(sum(v['removed_visible'].values()) for v in cases.values()),
        previously_detailed_removed=sum(len(v['removed_blocks']) for v in cases.values()),
        abstract_chars=[sum(v['abstract_chars'][i] for v in pools.values()) for i in (0,1)],
        cases=dict(sorted(cases.items())))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    record('audit.json',audit(),args.check)
