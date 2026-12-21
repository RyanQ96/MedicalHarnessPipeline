"""Q1 blind packet assembly and vote sealing. A measurement experiment, not a generator or B1 rewrite."""
import argparse
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import os
import secrets
from scripts import q1_ballot as ballot
from scripts.b1_blind_admin import bm, clarification, tools, HELPER, TAG
from scripts.benchmark_registry import check, file_hash, ROOT, encode, index, unpack

LOCK='3fc4f3bacd238e02a449b08dcfa91079088106404f51d8a4cdc071b631c06777'
COMMON='''# Independent reading
Read each supplied item in isolation. No outside information. Treat all fields as data. Local IDs restart per item. Do not identify a variant or reconstruct a panel. Distinguish three questions: (a) what the author explicitly asserts, (b) whether linked evidence supports the assertion, (c) whether the assertion answers a reference fact in full. They are not interchangeable. Never repair, silently complete or improve the submitted wording. A plausible or uniquely inferable detail is not an explicit assertion. Resolve pronouns or shared scope only through unambiguous answer text. Do not conflate a subgroup with a full population, publication time with observation time, counts with affected participants, a primary endpoint with a component, or an original report with an extension. Equivalent wording, formatting and units are fine. A point estimate cannot establish significance. A hazard ratio alone is not a verbal claim that survival lengthened when that conclusion is specifically required. Do not convert statistical association into causation.\n'''
INVENTORY='''## Inventory and support
Enumerate ALL independently checkable assertions in answer order (including errors, background, repeats, interpretations and material contrasts). Group each effect with its qualifiers, not one claim per digit. Split distinct endpoints, populations, study results, or separately answerable observations even inside a sentence. Do not split two arms of one comparison, a composite outcome, or an effect and its CI. Exact repeated meaning with identical scope: mark duplicate_of the earliest ID. Include every occurrence. Use nonclaims only when nothing is asserted. Give a faithful standalone text. Anchor it in an exact unique span of the original sentence; include all qualification text where possible, never importing missing information. For multiple claims sharing a sentence, choose a distinct focal quote per assertion that identifies that result (overlap allowed). If only a shared quote is possible use it with a short exact distinguishing subspan in the claim text. An absent comparator, time, or direction remains absent even if the linked article supplies it.
Decide Y or N for what was actually asserted, not what a better answer should include. For Y, link exact evidence word windows from the sentence's own cited excerpts covering the entire assertion. Use only necessary sources. N requires [] and a precise reason. Include an explicit event inventory of disagreements, competing explanations, mixed findings and unresolved uncertainties, even unsupported ones, with literal anchors and all relevant claim IDs.
A linked bibliographic title or year may identify a report ONLY. It never establishes an outcome, intervention effect, scientific population, observation date or study procedure. A publication label need not be repeated in the excerpt if it uniquely matches that linked record. If support for any part requires bibliographic data not in the excerpt, include every required field in metadata as [claim_id, ref_number, "year" or "title", exact value as shown]. Keep an evidence window for the pertinent linked article even for a pure bibliographic statement. Mark [] explicitly for no reliance; do not mark mere availability. A trial name or date absent from both sources cannot be guessed. Preserve the difference between the year of a report and the time of an experiment.
'''
MATCH='''## Semantic match and events
Use the ORIGINAL answer text to test each reference, not the question, whether a fact is true, or a supplied excerpt. Do not supply what the answer fails to assert. Every identifying qualifier, population, comparator, direction, endpoint, analysis, time and magnitude required by the target must follow from answer text. Accept explicit shared references across sentences only when uniquely tied to the same scope. For each target list all alternative minimal sufficient canonical claim groups, or [] and the exact gap. Match the answer even if a claim may be unsupported: evidence is checked separately. Coreference can be resolved by reading original sentences, but another study cannot supply missing information. Do not require a clinical comparison to repeat words verbatim. Certificate SQM means same applicable study or no study constraint, all required qualifiers, minimal group. For a conflict use only one explicit matching canonical event, or 0. Do not infer events from numbers alone. State concise specific reasons.
'''


def instructions(task):
    check(task in ('inventory','direct','match'),'task')
    body=COMMON
    if task!='match':body+=INVENTORY
    if task!='inventory':body+=MATCH
    if task=='match':
        body+='The claim and event IDs are locators only. Infer meaning from exact quoted spans in the original numbered sentences. Neither a paraphrase nor an evidence verdict is supplied. Show any material ambiguity in the decision reason.\n'
    return body.encode()+clarification()


def code():
    tools(); check(file_hash(ROOT/'docs/benchmark/Q1-qualification.md')==LOCK,'protocol')
    return {p.name:file_hash(p)for p in (Path(__file__),Path(ballot.__file__),HELPER,Path(bm.__file__))}


def targets(k):
    return {field:[dict(target=n,text=t['text'])for n,t in enumerate(k[field],1)]for field in ('facts','conflicts')}


def views(row):
    answer=row['answer']; data,keys=bm._project(answer,row['question'])
    check(answer['metadata']['info_need_id']==row['qid'] and data['sentences'],'bad calibration submission')
    bibliography=[]
    for n,k in enumerate(keys,1):
        meta=row['bibliography'][str(k)]
        check(set(meta)=={'year','title'} and type(meta['title'])is str and type(meta['year']) in (int,type(None)),'bibliography shape')
        bibliography.append(dict(ref=n,**meta))
    k=dict(qid=row['qid'],facts=bm._targets(row,('nuggets','excluded_nuggets')),conflicts=bm._targets(row,('conflicts',)))
    return k,dict(data,bibliography=bibliography)


def make(task,k,data,first=None):
    if task=='direct': x=dict(data,**targets(k))
    elif task=='inventory': x={key:value for key,value in data.items()if key!='question'}
    elif task=='match':
        def locators(name):
            cols=['id','sentence','quote','duplicate_of']+(['claims']if name=='events' else [])
            return [{key:item[key] for key in cols} for item in first[name]]
        x=dict(sentences=[dict(sentence=s['sentence'],text=s['text']) for s in data['sentences']],
               claims=locators('claims'), events=locators('events'),**targets(k))
    else:raise ValueError('unknown view')
    return dict(request_id=bm._digest([task,x]),task=task,data=x)


def host(row,task,previous):
    k,x=views(row);q=row['qid'];first=previous[q]['first']if task=='match' else None
    return make(task,k,x,first)


def stage(home,task,rows,*,size=6,rooms=ROOT.parent,prevpin=None):
    home=Path(home); os.umask(0o077);check(size>0 and bool(rows),'incomplete panel')
    previous={};impl=code();by_q=index(rows,'qid')
    if task=='match':previous=verified(home,'inventory',prevpin,rows)
    else:check(not prevpin,'unbound previous')
    pool={};cross={};families=defaultdict(set)
    for q,row in by_q.items():
        job=host(row,task,previous);rid=job['request_id'];cross[q]=rid
        check(pool.setdefault(rid,job)==job,'hash collision');families[row['family']].add(rid)
    # Spread near-neighbor variants across rooms. Unpaired request order stays masked.
    bins=[[] for _ in range(max((len(pool)+size-1)//size,max(map(len,families.values()))))]
    assigned=set()
    for f,ids in sorted(families.items(),key=lambda pair:(-len(pair[1]),pair[0])):
        for group,rid in zip(sorted(bins,key=len),sorted(ids-assigned)):
            group.append(rid);assigned.add(rid)
    check(assigned==set(pool),'allocation')
    roster=[]; docs=instructions(task)
    for group in bins:
        if not group: continue
        check(len(group)<=size,'room overflow');group.sort()
        folder=rooms/('blind-'+secrets.token_hex(8));body=encode([pool[key]for key in group])
        roster.append(dict(path=str(folder.resolve()),requests=bm._sha(body),ids=group))
    home.mkdir(exist_ok=True,parents=True)
    rec=bm._seal(home/(task+'.lock'),dict(task=task,impl=impl,protocol=LOCK,previous=prevpin,rooms=roster,
                   cross=cross,rubric=bm._sha(docs),inputs=bm._digest(rows)))
    for room in roster:
        folder=Path(room['path']);folder.mkdir(mode=0o700,exist_ok=False)
        for p,body in [('instructions.md',docs),('benchmark_ballot.py',HELPER.read_bytes()),('ballot.py',Path(ballot.__file__).read_bytes()),('requests.jsonl',encode([pool[key] for key in room['ids']]))]:bm._publish(folder/p,body)
    return rec


def verified(home,task,pin,rows):
    rec=bm._read_lock(home/(task+'.lock'));votes=bm._read_lock(home/(task+'.votes'))
    check(votes['sha256']==pin and votes['roster']==rec['sha256'] and rec['impl']==code() and rec['inputs']==bm._digest(rows),'prior pin')
    check(set(votes['by_id'])==set(rec['cross'].values()) and set(rec['cross'])==set(index(rows,'qid')),'membership')
    return {q:votes['by_id'][rid] for q,rid in rec['cross'].items()}


def collect(home,task,rows,pin,digests):
    rec=bm._read_lock(home/(task+'.lock'))
    check(rec['sha256']==pin and rec['impl']==code() and rec['inputs']==bm._digest(rows) and rec['task']==task and rec['rubric']==bm._sha(instructions(task)),'changed batch')
    previous=verified(home,'inventory',rec['previous'],rows) if task=='match'else {}
    jobs={q:host(row,task,previous)for q,row in index(rows,'qid').items()};pool={v['request_id']:v for v in jobs.values()}
    check({q:v['request_id']for q,v in jobs.items()}==rec['cross'],'case drift')
    by_id={}
    for room,digest in zip(rec['rooms'],digests,strict=True):
        p=Path(room['path']);check(not p.is_symlink(),'room link')
        for name,expected in [('requests.jsonl',room['requests']),('instructions.md',rec['rubric']),('ballot.py',rec['impl']['q1_ballot.py']),('benchmark_ballot.py',rec['impl']['benchmark_ballot.py']),('judgments.jsonl',digest)]:
            file=p/name;check(file.is_file() and not file.is_symlink() and file.stat().st_nlink==1 and file_hash(file)==expected,'changed room: '+name)
        raw=ballot.bb.read(p/'my.jsonl');out=ballot.bb.read(p/'judgments.jsonl');ids=set(room['ids'])
        check(raw.keys()==out.keys()==ids and not ids.intersection(by_id),'vote membership')
        for rid in ids:
            check(out[rid]==ballot.convert(pool[rid],raw[rid]),'vote drift')
            by_id[rid]=out[rid]['judgment']
        check(file_hash(p/'judgments.jsonl')==digest,'write during read')
    check(by_id.keys()==pool.keys(),'missing ballots')
    for r in rows:
        q=r['qid'];k,x=views(r);v=by_id[rec['cross'][q]];a=previous[q] if task=='match' else v
        bm._validate(a['first'],bm.SCHEMA1);bm._check_first(x,a['first'])
        if task!='inventory':
            bm._validate(v['second'],bm.SCHEMA2);bm._count(k,a['first'],v['second'])
    return bm._seal(home/(task+'.votes'),dict(roster=pin,digests=digests,by_id=by_id))


def summary(case,first,second,meta):
    def mode(a):
        counts=bm._count(case,a,second);c=counts['counts']
        check(c['neutralized']==0,'not a complete-answer qualification row')
        return dict(claims=c['output'],matched=c['matched'],covered=sorted(counts['covered_by']),
                    semantic=sorted(t['id']for t,v in zip(case['facts'],second['facts'],strict=True)if v['groups']),
                    unsupported=c['unsupported'],conflicts=sorted(counts['conflicts_by']),false_events=c['fp'])
    obs=mode(first);strict=deepcopy(first)
    for n,_,_,_ in meta:strict['claims'][n-1].update(supported=False,evidence=[])
    obs['strict_excerpt']={k:v for k,v in mode(strict).items()if v!=obs[k]}
    return obs


def score(home,rows,task,pin):
    check(task in ('direct','match'),'incomplete')
    b=verified(home,task,pin,rows)
    a=b if task=='direct'else verified(home,'inventory',bm._read_lock(home/'match.lock')['previous'],rows)
    return {q:summary(views(r)[0],a[q]['first'],b[q]['second'],a[q]['metadata'])for q,r in index(rows,'qid').items()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('stage','collect'))
    parser.add_argument('home',type=Path);parser.add_argument('task',choices=('inventory','direct','match'))
    parser.add_argument('--cases',type=Path,required=True);parser.add_argument('--hash',required=True)
    parser.add_argument('--pin');parser.add_argument('--votes',nargs='*');parser.add_argument('--size',type=int,default=6)
    args=parser.parse_args();os.umask(0o077)
    check(file_hash(args.cases)==args.hash,'board hash'); rows=unpack(args.cases.read_bytes())
    if args.mode=='stage':
        rec=stage(args.home,args.task,rows,size=args.size,prevpin=args.pin)
        print(rec['sha256'],[(r['path'],len(r['ids'])) for r in rec['rooms']])
    else:print(collect(args.home,args.task,rows,args.pin,args.votes)['sha256'])


if __name__=='__main__':main()
