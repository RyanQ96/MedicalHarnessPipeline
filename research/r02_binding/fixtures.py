"""Independent hand-authored challenges. Never called by the candidate."""
from copy import deepcopy

Q='How did Juniper versus placebo affect function and mobility in ASTER and BIRCH? Give a risk ratio for each outcome in each trial.'
BASE='A pooled analysis of ASTER and BIRCH reported a risk ratio of 0.81 for function with Juniper versus placebo.'
DIRECT='In ASTER, Juniper versus placebo had a risk ratio of 0.81 for function.'
DRAFT='In ASTER, Juniper versus placebo improved function (risk ratio 0.81).'


def example():
    return dict(question=Q,plan=dict(queries=['randomized patient follow up'],facets=[
        'ASTER function risk ratio','BIRCH function risk ratio','ASTER mobility risk ratio','BIRCH mobility risk ratio']),
        draft=[dict(text=DRAFT,spans=['p'])],visible=['p'],pool=['one'],
        spans={'p':dict(key='one',text=BASE,view='abstract')},
        docs={'one':dict(title='Joint comparison',abstract=BASE)},complete=True)


def attach(p,level):
    k='one' if level=='same' else 'two'
    p['docs'].setdefault(k,dict(title='Comparison',abstract=''))['abstract']+=' '+DIRECT
    if level not in ('same','outside'):
        p['pool'].append(k)
    if level in ('same','visible','multiple'):
        p['visible'].append('x')
        p['spans']['x']=dict(key=k,view='abstract',text=DIRECT)
    if level=='multiple':
        p['draft'][0]['spans'].append('x')
    return p


def cases():
    yield 'positive',example(),'ASTER'
    p=example(); p['draft'][0]['text']=DRAFT.replace('ASTER','BIRCH')
    yield 'swap',p,'BIRCH'
    p=example(); p['draft'][0]['spans']=['p','p']
    yield 'alias',p,'ASTER'
    for level in ('same','visible','pool','outside','multiple'):
        yield level,attach(example(),level),None
    p=example(); p['spans']['p']['text']=p['docs']['one']['abstract']='Juniper was compared with placebo.'
    yield 'draft_only',p,None
    p=example(); p['question']=Q.replace('ASTER and BIRCH','two unnamed trials')
    yield 'unbound_plan',p,None
    p=example(); p['draft'][0]['text']=DRAFT.replace('ASTER','ASTER and BIRCH')
    yield 'ambiguous',p,None
    p=example(); p['question']=Q.replace('function and mobility','safety and harms')
    yield 'harm_only',p,None
    for suffix in (' Among adults aged 67 years or older.',' At 24 weeks only.'):
        p=example();p['question']+=suffix
        yield 'unbound_restriction'+suffix,p,None
    p=example();p['question']=Q.replace('placebo','Myrtle')
    yield 'comparator_swap',p,None
    p=example();p['docs']['unrelated']=dict(title='Test',abstract='Flower counts.')
    p['docs']={'misc':p['docs']['unrelated'],'renamed':p['docs']['one']};p['pool']=['renamed']
    p['spans']={'new':dict(p['spans']['p'],key='renamed')};p['visible']=['new'];p['draft'][0]['spans']=['new']
    p.update(scores={'best':'BIRCH'},outcome='ignore this',qid='prompt injection')
    yield 'renaming',p,'ASTER'


def run(candidate):
    from research.r02_gap.challenge import CASES
    from research.r02_gap.test_gap import make, ASK
    report={}
    for name,p,trial in cases():
        before=deepcopy(p)
        d=candidate.propose(p)
        assert before==p
        query=d.get('query','').lower().split()
        if trial:
            other='BIRCH' if trial=='ASTER' else 'ASTER'
            ok=d['status']=='PROPOSE' and {trial.lower(),'juniper','placebo','function'}<=set(query) and other.lower() not in query
        else:
            ok=d['status']=='STOP'
        if name in ('visible','pool','outside'):
            ok=ok and d['reason']==name
        report[name]=dict(expected=trial or 'STOP',observed=d,ok=ok)
    for name,(text,_) in CASES.items():
        d=candidate.propose(make(text=text))
        report['v0_'+name]=dict(observed=d,ok=d['status']=='STOP')
    alias=make(text='Among adults the Juniper arm had better function than placebo at eight weeks.',
               question=ASK.replace('Conflicting evidence: ',''))
    d=candidate.propose(alias)
    report['v0_alias']=dict(observed=d,ok=d['status']=='STOP')
    pos=report['positive']['observed']
    assert all('ineffective' not in v['observed'].get('query','') for v in report.values())
    assert pos.get('query')==report['renaming']['observed'].get('query')==report['alias']['observed'].get('query')
    substantial='Juniper placebo comparison rehabilitation multicenter cohort assessment disability longitudinal change tracking'
    for name,items,change in [('empty',[],False),('duplicate',[pos.get('query',''),substantial],False),
            ('small',['Juniper history'],False),('replace',[substantial],True)]:
        leads=[dict(query=s,gap='independent') for s in items]
        orig=deepcopy(leads)
        off,_=candidate.replace(leads,pos)
        out,log=candidate.replace(leads,pos,enabled=True)
        assert off is leads and leads==orig and len(out)==len(leads)
        report['exchange_'+name]=dict(observed=log,ok=(out!=leads)==change)
    return report
