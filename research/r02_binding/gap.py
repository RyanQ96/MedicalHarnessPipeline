"""R-02 v1: neutral, analysis-specific probe only on a cross-study citation collision."""
from collections import defaultdict
import re

from ..r02_gap.gap import _validate, key, terms, split, unsafe, SAFETY, EXCLUDE

NAME=re.compile(r'\b[A-Z][A-Z0-9-]{2,}\b')
PAIR=re.compile(r'\b([A-Za-z][A-Za-z-]+)\s+(?:versus|vs\.?)\s+([A-Za-z][A-Za-z-]+)\b',re.I)
ESTIMATE=re.compile(r'(?<![\w.])(?:\d+\.\d+|\d+%)(?![\w.])')
JOINT=re.compile(r'\b(?:pooled|meta[- ]analysis|combined analysis)\b',re.I)


def normalize(text):
    # Compare morphological variants, never add synonyms to an input question.
    return {v[:-1] if len(v)>4 and v.endswith('s') else v for v in terms(text)}


def named(text,names):
    return {n for n in names if re.search(r'(?<![\w-])'+re.escape(n)+r'(?![\w-])',text,re.I)}


def matrix(p):
    q=p['question']
    pairs=PAIR.findall(q)
    # No guessed attachment of a dose, population stratum or follow-up time to either study.
    if (len(pairs)!=1 or unsafe(q) or SAFETY.search(q) or EXCLUDE.search(q)
            or re.search(r'\d|[><≤≥]',re.sub(r'\b95\s*%', '',q))):
        return None
    pair=tuple(t.lower() for t in pairs[0])
    if len(set(pair))!=2 or any(not key(t) for t in pair):
        return None
    names=set(NAME.findall(q))
    by_name=defaultdict(set)
    for facet in p['plan']['facets']:
        fields=facet.split(maxsplit=1)
        if len(fields)!=2 or fields[0] not in names:
            continue
        name,suffix=fields
        if named(suffix,names) or unsafe(suffix):
            continue
        by_name[name].add(tuple(terms(suffix)))
    if len(by_name)!=2:
        return None
    a,b=sorted(by_name)
    common=by_name[a]&by_name[b]
    if len(common)<2:
        return None
    # Require a repeated measure and an explicit endpoint, not just a trial acronym.
    endpoints=[]
    for suffix in sorted(common):
        endpoint=normalize(' '.join(suffix)) - {'outcome','trial'}
        if len(endpoint)>=3 and 'ratio' in endpoint and endpoint<=normalize(q):
            endpoints.append(tuple(x for x in suffix if x not in ('outcome','outcomes','trial')))
    if not endpoints:
        return None
    return (a,b),pair,endpoints


def locate(p,names,trial,pair,endpoint,source):
    # Accept possible near witnesses as reasons to conserve a slot. A title cannot prove a result.
    required=normalize(' '.join((*pair,*endpoint)))
    visible=defaultdict(list)
    for sid in p['visible']:
        sp=p['spans'][sid]
        if sp['view']!='title':
            visible[sp['key']].append(sp['text'])
    def specific(text):
        return (named(text,names)=={trial} and required<=normalize(text) and ESTIMATE.search(text)
                and not JOINT.search(text))
    for line in visible[source]:
        if any(specific(s) for s in split(line)):
            return 'same',source
    seen=set(visible)
    pool=set(p['pool'])
    for k,lines in visible.items():
        if k!=source and specific(' '.join(lines)):
            return 'visible',k
    candidates=[]
    for k,d in p['docs'].items():
        body=d['abstract']
        if not named(d['title']+' '+body,[trial]):
            continue
        if k==source:
            if any(specific(s) for s in split(body)):
                return 'same',k
            continue
        # Bibliography is a conservative veto, not a factual witness. No cross-paper stitching.
        if specific(d['title']+' '+body):
            candidates.append((0 if k in pool or k in seen else 1,k))
    if candidates:
        level,k=min(candidates)
        return ('pool' if level==0 else 'outside'),k
    return 'unlocated',None


def stop(reason,**fields):
    return dict(status='STOP',reason=reason,**fields)


def propose(prefix):
    try:
        if not _validate(prefix):
            return stop('incomplete_prefix')
        plan=matrix(prefix)
        if not plan:
            return stop('no_parallel_scope')
        names,pair,endpoints=plan
        spans=prefix['spans']
        for i,row in enumerate(prefix['draft']):
            draft=row['text']
            studies=named(draft,names)
            if len(studies)!=1 or JOINT.search(draft) or not key(' '.join(pair))<=key(draft):
                continue
            trial,=studies
            citations=[spans[sid] for sid in dict.fromkeys(row['spans'])]
            reports={sp['key'] for sp in citations}
            if len(reports)!=1 or any(sp['view']=='title' for sp in citations):
                continue
            doc,=reports
            cited=' '.join(sp['text'] for sp in citations)
            repeated=set(ESTIMATE.findall(draft)) & set(ESTIMATE.findall(cited))
            if not (repeated-{'95%'}) or not JOINT.search(cited) or not key(pair[0])<=key(cited):
                continue
            for endpoint in endpoints:
                if not normalize(' '.join(endpoint))<=normalize(draft):
                    continue
                reason,found=locate(prefix,names,trial,pair,endpoint,doc)
                audit=dict(draft_row=i,report=doc,scope=[trial,*pair,*endpoint],
                           draft_verified=False,comparison_direction=None)
                if reason!='unlocated':
                    return stop(reason,location_hint=found,**audit)
                query=' '.join(dict.fromkeys(terms(' '.join(audit['scope']))))
                existing=[key(q) for q in [prefix['question'],*prefix['plan']['queries']]]
                if key(query) in existing or unsafe(query) or not 2<=len(key(query))<=15:
                    return stop('duplicate_or_invalid',**audit)
                return dict(status='PROPOSE',reason='neutral_analysis_check',query=query,
                            protected=sorted(key(prefix['question'])),initial=[sorted(x) for x in existing],**audit)
        return stop('no_single_report_collision')
    except (KeyError,TypeError,AttributeError,ValueError):
        return stop('incomplete_prefix')


def replace(leads,decision,*,enabled=False,limit=6):
    def hold(reason):
        return leads,dict(status='UNCHANGED',reason=reason)
    if enabled is not True:
        return hold('disabled')
    try:
        if decision.get('status')!='PROPOSE' or decision.get('reason')!='neutral_analysis_check':
            return hold(decision.get('reason','no_proposal'))
        if not isinstance(leads,list) or not 1<=len(leads)<=min(6,limit):
            return hold('no_slot')
        query=decision['query']
        if query!=' '.join(dict.fromkeys(terms(' '.join(decision['scope'])))) or unsafe(query):
            return hold('invalid')
        add=key(query)
        sets=[key(x['query']) for x in leads]
        if not 2<=len(add)<=15 or add in sets or add in map(frozenset,decision['initial']):
            return hold('duplicate_or_invalid')
        protected=set(decision['protected'])
        valid=[]
        for i,old in enumerate(sets):
            lost=old-add.union(*(sets[:i]+sets[i+1:]))
            if not (lost & protected) and len(query)<=len(leads[i]['query']) and len(add)<=len(old):
                valid.append((len(lost),-i,sorted(lost)))
        if not valid:
            return hold('no_safe_slot')
        _,minus,lost=min(valid)
        i=-minus
        new=list(leads)
        new[i]=dict(query=query,gap='check the individual comparison')
        return new,dict(status='REPLACED',index=i,incoming=query,outgoing=leads[i]['query'],lost_terms=lost)
    except (KeyError,TypeError,AttributeError,ValueError):
        return hold('invalid')
