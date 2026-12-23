"""R-02 v0: budget-neutral lead replacement. Standard library only; no retrieval or inference."""
import re

# Same normalization as medharness.index.terms (pinned in the handoff); no index import.
STOP = set('''a an and are as at be but by can do does for from has have how in into is it its of on or
that the their these this those to was were what when where which who why will with within without
been between both during each than then there they through via whether while not no new since
humans human patients patient study studies'''.split())
WORD = re.compile(r'[A-Za-z0-9]+')
BAD = re.compile(r'https?://|www\.|\b(?:pmid|pmcid|pmc\d+|nct\s*\d+|isrctn\d+|\d{7,})\b',re.I)
CLINICAL = re.compile(r'\b(?:patients?|adults?|children|women|men|clinical|placebo|randomi[sz]\w*|trials?|treatments?|therapy|mortality|survival|hospitali[sz]ation|efficacy|risk|symptoms?|disease)\b',re.I)
COMPARE = re.compile(r'\b(?:vs|versus|compar(?:e|ed|ing|ison)|relative to|placebo|control(?:s|led)?|between|instead of|superior|inferior)\b',re.I)
EXCLUDE = re.compile(r'\b(?:subgroups?|post[- ]hoc|secondary analysis|stratified|only among|only in|animal\w*|mice|mouse|murine|in vitro|in vivo|protocol|assay|transfect\w*|mutan\w*|cell lines?)\b',re.I)
SAFETY = re.compile(r'\b(?:harms?|safety|side effects?|toxicit\w*|adverse|complications?|tolerab\w*|contraindicat\w*)\b',re.I)
CHALLENGE = re.compile(r'\b(?:conflict\w*|contradic\w*|inconsisten\w*|disagree\w*|no benefit|lack of benefit|failed to benefit|opposing|contrary|no effect|ineffective)\b',re.I)
NEG = re.compile(r'\b(?:not|no|never|lack\w*|without|neither|failed|inconclusive|uncertain\w*|similar|comparable|non[- ]?significant\w*|non[- ]?inferior\w*|equivalen\w*|ineffective|unclear|worse\w*|inferior|mixed|may|might|could)\b|\bp\s*(?:>|≥)',re.I)
FAVOR = re.compile(r'\b(?:improved|benefited|benefitted|superior|effective|beneficial)\b',re.I)
OBS = re.compile(r'\b(?:results?|observed|showed|found|reported|occurred|achieved|reduced|increased|decreased|difference|improved|worsened|higher|lower|benefited|benefitted|superior|effective|beneficial|unchanged|ineffective|significant\w*|hazard ratio|risk ratio|odds ratio)\b|\d\s*%|\b(?:HR|RR|OR|CI)\s*[=:,]?\s*\d',re.I)
DESIGN = re.compile(r'\b(?:will|would|aim\w*|planned|hypothes\w*|eligib\w*|inclusion|exclusion|objective\w*|designed to|to (?:test|assess|evaluate|determine)|methods?|background|baseline only)\b',re.I)
ANAPHOR = re.compile(r'\b(?:these|those|former|latter|such|above|its|this|their|they|it|respectively)\b',re.I)
# Remove instructions and requested direction, not numerical constraints or disease/arm terms.
NOISE = set('''give report summarize compare compared comparison comparing versus vs relative describe show
explain include including quantify evaluate evidence data findings results result effect effects efficacy
benefit benefits beneficial improve improved improvement reduce reduced increase increased decrease decreased
better worse effective superior inferior significant significantly statistical statistically differences
difference any most also available based literature lack conflicting conflict inconsistent contradictory
opposing contrary disagreement harms harm safety neutral null ineffective'''.split())


def terms(text):
    return [t for t in WORD.findall(text.lower()) if t not in STOP]


def key(text):
    return frozenset(terms(text))


def split(text):
    return [s.strip() for s in re.split(r'(?<!\bvs)(?<!\bVs)[.?!;](?:\s+|$)|\n+',text) if s.strip()]


def unsafe(text):
    return bool(BAD.search(text.lower()) or re.search(r'\b(?:AND|OR|NOT)\b',text))


def frame(clause):
    # No joining across questions, invented synonyms, numeric coercion, or subject/arm guessing.
    if (not CLINICAL.search(clause) or not COMPARE.search(clause) or unsafe(clause)
            or EXCLUDE.search(clause) or SAFETY.search(clause) or ANAPHOR.search(clause)
            or re.search(r'[><≤≥]|\d\.\d|\b(?:except|excluding|without|not receiving)\b',clause,re.I)):
        return None
    anchors=list(dict.fromkeys(t for t in terms(clause) if t not in NOISE))
    if not 4<=len(anchors)<=13 or sum(len(v)>=3 and v.isalpha() for v in anchors)<2:
        return None
    return anchors


def _aligned(rows, anchors):
    return [s for s in rows if anchors<=key(s)]


def _directional(text, anchors):
    # Only an exact, same-order scope cue within one assertion. Block uncertain signs,
    # subgroup narrowing, additional time windows and numeric significance inference.
    seq=list(dict.fromkeys(t for t in terms(text) if t in anchors))
    extra=key(text)-set(anchors)
    qualifiers={'women','men','children','older','younger','adolescent','elderly','male','female',
                'pediatric','pregnant','diabetic','severe','mild','subset','subsets','restricted',
                'days','day','weeks','week','month','months','year','years','except','excluding'}
    return bool(seq==anchors and not extra.intersection(qualifiers) and
                not any(t.isdigit() for t in extra) and COMPARE.search(text) and
                FAVOR.search(text) and not (NEG.search(text) or SAFETY.search(text) or
                EXCLUDE.search(text) or DESIGN.search(text) or CHALLENGE.search(text)))


def _observed(text):
    return bool(OBS.search(text) and not (DESIGN.search(text) or EXCLUDE.search(text)))


def _inspect(prefix, clause, anchors):
    want=set(anchors)
    spans=prefix['spans']
    shown=prefix['visible']
    candidates=[]
    draft_hits=[]
    cited=[]
    favorable=[]
    evidence=[]
    for sid in shown:
        sp=spans[sid]
        if sp['view']=='title':
            continue
        for line in _aligned(split(sp['text']),want):
            candidates.append(sp['key'])
            if _observed(line):
                evidence.append((sid,line))
    for i,item in enumerate(prefix['draft']):
        linked=_aligned(split(item['text']),want)
        if not linked:
            continue
        draft_hits.append(i)
        for sid,line in evidence:
            if sid in item['spans']:
                cited.append(sid)
                if _directional(line,anchors) and any(_directional(t,anchors) for t in linked):
                    favorable.append(sid)
    matched=[]
    observations=[]
    other_signal=False
    for k,d in prefix['docs'].items():
        a=d.get('abstract') or ''
        # A title match is a location hint, never evidence of a finding.
        if not want<=key((d.get('title') or '')+' '+a):
            continue
        matched.append(k)
        for line in _aligned(split(a),want):
            if _observed(line):
                observations.append(k)
                if NEG.search(line) or CHALLENGE.search(line) or SAFETY.search(line):
                    other_signal=True
    pool=set(prefix['pool'])
    near=sorted(set(candidates+matched))
    record=dict(frame=anchors,draft_rows=draft_hits,cited_observation_ids=sorted(set(cited)),
                visible_observation_ids=sorted({sid for sid,_ in evidence}),
                report_hints=near[:6],report_count=len(near),intent=None)
    if cited:
        record['location']='CITED_CUE'
    elif evidence:
        record['location']='VISIBLE_UNCITED_CUE'
    elif observations:
        record['location']='POOL_UNSHOWN_CUE' if pool.intersection(observations) else 'RETRIEVED_OUTSIDE_POOL_CUE'
    elif near:
        record['location']='REPORT_ONLY_UNKNOWN'
    else:
        record['location']='NO_SCOPE_MATCH_IN_FIELDS'
    # This is a retrieval probe, not a claim about the sign of a medical effect.
    if (CHALLENGE.search(clause) and favorable and not other_signal and not any(
            NEG.search(line) or SAFETY.search(line) or CHALLENGE.search(line) for _,line in evidence)):
        record['intent']='CHECK_NONBENEFIT'
    elif record['location']=='NO_SCOPE_MATCH_IN_FIELDS':
        record['intent']='NEUTRAL_GAP'
    return record


def _validate(p):
    if p.get('complete') is not True or not p['question'].strip() or not p['draft']:
        return False
    visible=p['visible']
    spans=p['spans']
    docs=p['docs']
    if not (visible and docs and p['pool'] and len(visible)==len(set(visible)) and set(p['pool'])<=docs.keys()):
        return False
    for i in visible:
        sp=spans[i]
        if not (sp['key'] in docs and sp['text'].strip() and sp['view'] in ('title','abstract','fulltext')):
            return False
    for d in docs.values():
        if not all(isinstance(d.get(k),str) for k in ('title','abstract')):
            return False
    return all(r['text'].strip() and r['spans'] and set(r['spans'])<=set(visible) for r in p['draft'])


def propose(prefix):
    """No leads parameter. The result contains search hints, never factual verdicts or new evidence."""
    try:
        if not _validate(prefix):
            return dict(status='STOP',reason='incomplete_prefix',frames=[])
        q=prefix['question']
        plan=prefix['plan']
        old={key(s) for s in [q,*plan['queries']]}
        facets=[key(f) for f in plan['facets']]
        frames=[]
        # A cue from a different clause must never license a directional search.
        for clause in split(q):
            anchors=frame(clause)
            if not anchors:
                continue
            row=_inspect(prefix,clause,anchors)
            row['draft_status']='UNVERIFIED_MENTION' if row['draft_rows'] else 'NO_LITERAL_MENTION'
            row['facet_overlap']=max((len(set(anchors)&f) for f in facets),default=0)
            frames.append(row)
        order=sorted(range(len(frames)),key=lambda i:(frames[i]['intent']!='CHECK_NONBENEFIT',
                     not frames[i]['draft_rows'],-frames[i]['facet_overlap'],i))
        for i in order:
            row=frames[i]
            if row['intent'] is None:
                continue
            # 'no' is removed by the host index. Use a non-negating searchable synonym instead.
            suffix='ineffective' if row['intent']=='CHECK_NONBENEFIT' else 'outcomes'
            query=' '.join(dict.fromkeys([*row['frame'],suffix]))
            if key(query) not in old and 2<=len(key(query))<=15 and not unsafe(query):
                return dict(status='PROPOSE',reason=row['intent'],query=query,chosen=i,
                            protected=sorted(key(q)),initial=[sorted(x) for x in sorted(old,key=lambda v:sorted(v))],frames=frames)
        return dict(status='STOP',reason='no_eligible_gap' if frames else 'ambiguous_scope',frames=frames)
    except (KeyError,AttributeError,TypeError,ValueError):
        return dict(status='STOP',reason='incomplete_prefix',frames=[])


def replace(leads, decision, *, enabled=False, limit=6):
    """At most one existing slot. Never append, retry, mutate, consume a lead as evidence or touch dense."""
    def unchanged(reason):
        return leads,dict(status='UNCHANGED',reason=reason)
    if enabled is not True:
        return unchanged('disabled')
    if not isinstance(leads,list) or not leads:
        return unchanged('no_slot')
    if type(limit) is not int or not 1<=len(leads)<=min(6,limit):
        return unchanged('budget_or_shape')
    try:
        if decision.get('status')!='PROPOSE':
            return unchanged(decision.get('reason','no_proposal'))
        q=decision['query']
        if (not re.fullmatch(r'[a-z0-9]+(?: [a-z0-9]+)*',q) or unsafe(q) or not 2<=len(key(q))<=15):
            return unchanged('invalid_query')
        if any(set(x)!={'gap','query'} or not isinstance(x['gap'],str) or not isinstance(x['query'],str) for x in leads):
            return unchanged('budget_or_shape')
        initial={frozenset(v) for v in decision['initial']}
        sets=[key(x['query']) for x in leads]
        if key(q) in initial or key(q) in sets:
            return unchanged('duplicate')
        if len(set(sets))!=len(sets) or any(not 2<=len(v)<=15 or v in initial for v in sets):
            return unchanged('unclean_leads')
        protected=set(decision['protected'])
        choices=[]
        for i,old in enumerate(sets):
            remaining=key(q).union(*(sets[:i]+sets[i+1:]))
            lost=old-remaining
            if not lost & protected:
                choices.append((len(lost),-i,lost))
        if not choices:
            return unchanged('protected_scope')
        _,neg_i,lost=min(choices)
        i=-neg_i
        out=list(leads)
        out[i]=dict(query=q,gap='check evidence for the stated comparison')
        return out,dict(status='REPLACED',index=i,outgoing=leads[i]['query'],incoming=q,lost_terms=sorted(lost))
    except (KeyError,TypeError,AttributeError,ValueError):
        return unchanged('invalid_contract')
