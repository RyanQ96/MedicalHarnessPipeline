"""Read-only forensic reconstruction of B1-A after both reviews closed. No adjudication or rescoring."""
from collections import Counter
from html import escape
import json
import os
from scripts.b1_intake import ROOT, intake, load, check, bm, file_hash, sha
from scripts.b1_paired import report
from scripts.benchmark_registry import index

D=ROOT/'data/assessment/devA'
M=ROOT.parent/'wt-preserve-writer-127b17f6/data'
T=M/'preserve_writer/devA'
S=M/'preserve/devA'
REV='03d62829b1ac768e0787c6869a4301c8c5e5a6cb52fd8df5b2494b6203bf37b2'
MAP='224df867fccc0ea8f10c71986c2f4abe1604d0e22549d7c07f3f347ef2c73dc8'
PAIRS='05184b2137c1f8bd47c9d975fb658b64417df79e791fe7aa2c9e00823d173feb'
SHA='dd663d10108e0baa5ce05bab61cd22fcd222a7afd299a271453c593d37662c4e'
ARMS=('O','B0','B2','P')
# Manual classification of the recorded reasons, never new votes. Keyed only to this signed review.
GAP=[{'n2':'study label','n4':'study label'}, {},
     {'n1':'year and mean','n2':'year and mean','n3':'year only','n4':'year only'}, {},
     {'n3':'year only'}, {'n1':'year only','n3':'year only','n4':'year only'}]
NOTES=[
('Report selection · trial vs extension', 'The 2001 Finnish report is in the retrieved documents, but neither designated result reaches the Writer. It states 11% vs 23% at four years and a 58% trial-period reduction. P instead gives 43% from a later follow-up twice, without its time window. B2 identifies a median seven-year follow-up: safer, but still not the requested report. The second study’s 58% is not a substitute for the first. Combining them in one sentence also costs the otherwise useful comparison under the two-reader audit.'),
('Comparison completion · same text, inconsistent extraction', 'All four HRs and intervals are present. The two EF cutoffs and the direction are explicit. The first two B0 and P sentences, local bindings and submitted article excerpts match exactly. Neither sentence names placebo, although both positions have it in evidence. The first atomic reader inferred placebo in four B0 propositions but not in P. Three targets scored differently. This is not a loss of those words during revision. The first-event qualifier is also absent from both versions. B2 added comparators but expanded the prose and did not restore every qualifier.'),
('Scope and publication identity · not just a grading issue', 'The four arm comparisons are present. The opening generalization cites only the two berotralstat reports; it cannot by itself establish a class-wide result. The submitted bibliography contains the publication years. The excerpt-only grader cannot see it. Two blocked targets also call an estimate a mean without explicit wording in the supplied excerpt. Restoring bibliographic context would not certify those interpretations.'),
('Clinical comparison · labels are not optional', 'Both final sentences contain the point estimates, intervals, follow-up and safety fractions. Both lack a named comparator despite local evidence; the later result also needs the precise participant-level safety definition. The two whole-answer readers accepted arm order in context. The original explicitly compares the reports and captures two conflict events; P juxtaposes them. Different significance outcomes do not prove different treatment effects. B2 delivered only the earlier report, a counterexample to indiscriminately expanding a sentence.'),
('Two different failures · availability and inference strength', 'The 2007 report was retrieved but its specified radical and scope never reached the Writer. The later observation that tested exposures did not produce ROS is not equivalent to rejecting ROS as a universal mechanism of killing. “More likely” direct inhibition became an unqualified attribution in the first draft and survived revision. The single-cell answer also lost “during antibiotic exposure”. The year filter does not explain those defects.'),
('Local verification · distinguish deletion from false rejection', 'The draft and P revision both contained the approximately 20% offspring result. The result sentence cited a5, not the preceding a4 lineage bridge, which was bound to another sentence. The local check rejected sentence 2; the whole-answer check removed nothing else. This demonstrates a lost result and a possible need for same-report binding, not proof that accepting the sentence unconditionally would be safe.')]


def build():
    legacy=load(D/'review/administration/metrics.json',REV)
    mapping=load(D/'analysis-map.json',MAP)
    paired=load(D/'judge/paired.json',PAIRS)
    paired.pop('sha256')
    check(paired==report(D/'judge','devA'),'score drift')
    packet,stats,_=intake(S,T,'devA','913c7d44f3fe9850bf5315e07285cf69418d9d85ead952f0de88f77891b909af',SHA,
                          'd11cd875b9a8c8767687d4438368e4de9485e789119ec6fc66f1c7d24dc6c834')
    check(packet==load(D/'legacy.json','3a7fa221083deb6e128e9e70b41a02f0a176a13b2a784f54c80e57e149747bd1'),'reader inputs changed')
    by_hash=index(legacy['items'],'question_sha256')
    data={}
    for arm in ARMS:
        j=D/'judge'/arm
        m,f,s=[bm._read_lock(j/(n+'.json')) for n in ('manifest','freeze','score')]
        data[arm]=(index(m['cases'],'qid'),f,s,index(s['per_question'],'qid'))
    costs=load(S/'original_summary.json','d1bfd47ea342ae6a21c36344d78a39d42a76deb15b6aecd99b5ee906f4df08d7')['cost']
    up=sum(costs['metered'][k] for k in ('prompt','completion'))
    rows=[]; status=Counter(); path=Counter(); changes=[]
    for n,(r,info,note,manual) in enumerate(zip(mapping,packet['items'],NOTES,GAP,strict=True),1):
        q=r['qid']; raw=info['question']; key=sha(raw.encode()); check(key==r['question_sha256'],'case mismatch')
        folder=T/'items'/str(n); out=load(folder/'output.json'); old=by_hash[key]; arts={}
        trace=load(S/'original/run/traces'/(q+'.json'))
        w=out['candidates']['P']['outcome']; pre=w['first_draft']; post=w['candidate']
        check(pre==out['candidates']['B0']['outcome']['candidate'] and all(x['spans']==y['spans'] for x,y in zip(pre,post,strict=True)),'shared draft')
        changes.append([i for i,(x,y) in enumerate(zip(pre,post),1) if x['text']!=y['text']])
        calls={name.split('.',1)[1]:load(name_file)['messages'] for name_file in sorted((folder/'calls').glob('*.request')) for name in [name_file.stem]}
        positions=json.loads(calls['P.complete'][1]['content'])['positions']
        for arm in ARMS:
            a=old['arms'][arm]; cases,fr,s,per=data[arm]; k=cases[q]; c=fr['judgments'][k['pass1']]; z=s['judgments'][fr['pass2'][q]]
            final=out['original'] if arm=='O' else out['candidates'][arm]['delivered']
            check([x['text'] for x in a['sentences']]==[list(x.values())[0]['text'] for x in final['sentences']], 'wrong reader view')
            facts={u['id']:(u,v) for u,v in zip(k['facts'],z['facts'],strict=True)}
            check(len(facts)==len(r['targets']) and set(facts)=={x['id']for x in r['targets']},'fact mapping')
            targets=[]
            for i,t in enumerate(r['targets'],1):
                tid=t['id']; u,v=facts[tid]; check(t['text']==u['text'],'crosswalk mismatch')
                groups=[g['claims']for g in v['groups']]; hit=tid in per[q]['covered_by']; full=f't{i}' in a['grounded']
                outcome='credited' if hit else 'support blocked' if groups else 'no complete match'
                if arm=='P':
                    have=lambda keys:any(all(addr in keys for addr in xs)for xs in t['paths'])
                    check(have({sid for xs in t['paths']for sid in xs if sid.split('#')[0] in trace['docs']}),'article not retrieved')
                    state=('not in span pool' if not have(trace['spans']) else 'not in draft' if not have({sid for x in pre for sid in x['spans']}) else 'not delivered' if not have({sid for x in w['admitted'] for sid in x['spans']}) else 'delivered')
                    path[state]+=1
                    check(bool(groups)==(tid in manual) and not hit,'reason annotation drift')
                    label=manual.get(tid,state if state!='delivered' else 'no complete match')
                    status[label]+=1
                    if full: status['dual / '+outcome]+=1
                else: label=''
                targets.append(dict(id=tid,text=t['text'],paths=t['paths'],dual=full,atomic=outcome,groups=groups,reason=v['reason'],note=label))
            scored={i for ids in per[q]['covered_by'].values() for i in ids}
            parts=[dict(x,credited=x['id'] in scored) for x in c['claims']]
            check(sum(x['credited'] for x in parts)==per[q]['counts']['matched'],'precision mismatch')
            arts[arm]=dict(targets=targets,actual=final,claims=parts,events=c['events'],conflict_matches=z['conflicts'],
                            counts=per[q],audit=a,local_sources=info['arms'][arm]['sources'])
        if n in (2,4):
            check(arts['B0']['actual']['references']==arts['P']['actual']['references'] and pre[:2]==post[:2], 'nonidentical comparison evidence')
            check(all('placebo' not in b['text'].lower() and 'placebo' in ' '.join(e['text'] for e in z['excerpts']).lower() for b,z in zip(post[:2],positions[:2])),'local comparison')
        if n==2:
            check(all('placebo'not in x['text'].lower() for a in ('B0','P')for x in arts[a]['audit']['sentences']),'comparator elsewhere')
            check([[c['id'] for c in arts[a]['claims'] if 'placebo' in c['text'].lower()]for a in ('B0','P')]==[[2,3,5,6],[]],'inconsistent extraction not reproduced')
            check(set(arts['B0']['counts']['covered_by'])=={'n1','n2','n4'},'credit mismatch')
        if n==6:
            check('17554338#a4'in post[0]['spans'] and '17554338#a4'not in post[1]['spans'] and '17554338#a5'in post[1]['spans'] and w['kept']==[1,3] and w['final_indices']==[1,3],'partial binding not reproduced')
        review={s:load(folder/'calls'/f'{n}.P.{s}.json')['value'] for s in ('local','whole')}
        missing={pm:trace['docs'][pm]['abstract']for pm in ('11333990','17803904') if pm in trace['docs'] and pm in {sid.split('#')[0] for t in r['targets'] for xs in t['paths']for sid in xs}}
        rows.append(dict(qid=q,question=raw,title=note[0],finding=note[1],arms=arts,pre=pre,post=post,kept=w['final_indices'],
                         votes=review,calls=calls,pairs=old['pairs'],missing=missing))
    check(sum(map(len,changes))==6 and sum(bool(x) for x in changes)==3 and path=={'delivered':20,'not delivered':1,'not in span pool':3},'paths')
    check(status['dual / support blocked']==status['dual / no complete match']==9,'disagreement')
    check(all([t['dual'] for t in row['arms']['P']['targets']]==[t['dual'] for t in row['arms']['B0']['targets']]for row in rows),'protection effect')
    check(all(v['counts']['output']==sum(len(x['arms'][k]['claims'])for x in rows) for k,v in paired['arms'].items()), 'missing proposition')
    return dict(rows=rows,legacy=legacy['arms'],pairs=legacy['pairs'],paired=paired,changes=changes,paths=path,status=status,
                base=up,logical={a:up+v.get('prompt_tokens',0)+v.get('completion_tokens',0)for a,v in stats['logical'].items()})


def e(obj):
    return escape(str(obj))


def tab(cols, rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+e(x)+'</th>'for x in cols)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(c)+'</td>'for c in row)+'</tr>'for row in rows)+'</tbody></table></div>'


def fold(name,body):
    return '<details><summary>'+e(name)+'</summary>'+body+'</details>'


def show(obj):
    return '<pre>'+e(obj if type(obj)==str else json.dumps(obj,ensure_ascii=False,indent=2))+'</pre>'


def pct(x): return f'{x:.2%}'


def render(b):
    head='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>MedHarness · B1-A delivery audit</title><style>
body{background:#f4f6f2;color:#172d30;margin:auto;max-width:1090px;padding:24px;font:16px/1.58 system-ui}h1,h2,h3{line-height:1.2}h1{font-size:clamp(30px,4vw,50px);max-width:820px}header{border-top:7px solid #12605b}small,nav{color:#14665a;font-weight:700}nav a{margin-right:15px;display:inline-block;color:inherit}details,section,aside{padding:14px 18px;margin:14px 0;background:#fff;border:1px solid #dce4df;border-radius:10px}aside{background:#fff3de;border-color:#f3c69e}summary{color:#135f56;cursor:pointer;font-weight:680;overflow-wrap:anywhere}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:8px;border-bottom:1px solid #d5e0df;text-align:left;vertical-align:top;min-width:65px}th{background:#e3f1ec;color:#174943}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.5 ui-monospace,monospace;background:#f6f9f9;padding:12px}p,td{overflow-wrap:anywhere}.prose{font:17px/1.65 Georgia,serif;white-space:pre-wrap}td:nth-child(2){min-width:120px}article{padding:12px 0;border-top:1px solid #dce4df}</style><header id="top"><small>MEDHARNESS / COMPETITION ENGINEERING · DEC 20, 2026 · B1 DEVELOPMENT A</small><h1>Better prose did not establish a better competition answer</h1></header><h2>Context</h2><p>One W15 command-line run per question, then one shared full draft per question. O = complete original. B0 = draft with admission only. B2 = existing revision. P = preservation instruction, same inputs and admission as B2. These six development questions are not the 110-question confirmation set. This report contains the actual exported responses and both signed families of AI assessments, not medical adjudication or an NIH score.</p>
<aside><b>Decision: do not promote P.</b> Two readers preferred P over O on four questions (one loss, one split). P gained six supported targets and lost three under their sentence-level test. Yet P and the unrevised B0 kept exactly the same 18 targets. P introduced no measurable coverage gain over that draft, and the excerpt-only grader gave P no fully supported target. Two of P’s 17 sentences drew overreach flags vs none of 33 in O. Both the writing and the measurement need scrutiny.</aside><h2>Q&A &amp; references</h2><h3>What changed in the delivered answers?</h3>'''
    a=[head]; add=a.append
    scores=[]; safety=[]
    for k in ARMS:
        x=b['paired']['arms'][k]; v=b['legacy'][k]; m=x['macro']; c=x['counts']; o=x['cca'];ev=o['events']
        scores.append([k,f"{v['grounded']}/24",f"{c['matched']}/{c['output']}",f"{c['covered']}/24",*(pct(m[t]) for t in ['gnp','gnr','gnf1']),pct(o['f1']),f"{ev['tp']}/{ev['fp']}/{ev['fn']}"])
        safety.append([k,f"{v['supported']}/{v['sentences']}",v['overreach_any'],v['misbound_any'],v['missing_side_any'],f"{v['irrelevant_both']}/{v['n_links']}",c['unsupported'],c['duplicates'],f"{b['logical'][k]:,}"])
    add(tab(['Arm','Dual grounded','Matched / claims','Hit / targets','GNP','GNR','GNF1','CCA F1','TP/FP/FN'],scores))
    add('<p>Precision, recall and F1 are per-question macro means. Fractions show pooled counts, not the ingredients of the macro F1. Conflict F1 is pooled over two labelled positive questions (three events) and four known negatives; no false alarms on those negatives. P − O macro GNF1: −11.99 percentage points, paired percentile 95% interval [−30.17, 0.00], diagnostic only. Only two questions move. No undisclosed competition weights assumed.</p>')
    add(tab(['Arm','Full sentences','Overreach','Misbound','Missing side','Irrelevant links','Unsubstantiated claims','Duplicates','Logical tokens'],safety))
    add('<p>Full = both readers found full support. Risk flags = either reader; irrelevant = both. Atomic support flags use only submitted excerpts, not all of the bibliography. A blocked claim need not be medically false. Each logical cost includes the original 797,778 tokens once. Physical batch: 726 upstream and 54 additional calls, 913,523 tokens, 24 nonempty exports, zero fallbacks. P adds 52,759 tokens (+6.61%).</p>')
    add('<h3>Why did 18/24 become 0/24?</h3><p>The two measures ask different questions. Of the 18 dual-reader hits, nine had no complete atomic match; nine matched but failed the independent support test. Across <b>all 24</b>, the following partition traces the designated sources and the first scoring failure. Addresses prove exposure, not sufficiency. Alternate evidence may exist.</p>')
    add(tab(['Count','Observed boundary','What could change it?'],[[3,'Retrieved paper, designated result absent from span pool','Ranking / evidence window, not a prose pass'],[1,'Present in draft but removed at local admission','Restore same-report context before rechecking'],[10,'Designated lines delivered; no complete semantic group','Eight include implicit comparison arms in two questions; two involve scope. Other simultaneous defects remain.'],[10,'Complete semantic group; support check blocked','Six year-only reasons, two year + mean, two study labels. Not ten recoverable credits.']]))
    add('<p><b>Measurement counterexample.</b> Identical first two sentences, bindings and all article excerpts in the heart-failure answers received different claim extractions. The B0 inventory supplied “versus placebo” for four effects. Neither answer said it. That difference accounts for all three B0-only atomic hits. Dropping a score is not proof of losing the words. Conversely, each position had explicit comparison evidence, so the omission itself is actionable.</p><p><b>Two distinct checks.</b> Bibliographic years appear in the submission’s rendered references, not necessarily in its verbatim article excerpts. A publication year cannot prove the observation window. We did not change any vote, add metadata to excerpts, rerun the graders, delete dates or count hypothetical points. No promotion on unresolved measurement discrepancies.</p>')
    add('<h3>What is the next controlled change?</h3><p>Keep the first draft and local bindings. For each already stated result, complete the documented comparator, event definition and strength of inference without appending unrelated design facts. Reject cross-report borrowing. Require actual gains on more than one question without new serious harm, then compare one frozen candidate with the original on the full registered cohorts. Neither full confirmation nor the six-sample comparison has a score here.</p>')
    add('<nav>'+''.join(f'<a href="#q{i}">{e(row["qid"])}</a>'for i,row in enumerate(b['rows'],1))+'</nav>')
    for i,row in enumerate(b['rows'],1):
        add(f'<section id="q{i}"><small>{i:02} · {e(row["qid"])}</small><h2>{e(row["title"])}</h2><p class="prose">{e(row["question"])}</p><p>{e(row["finding"])}</p>')
        add(tab(['Arm','Both readers grounded','Atomic hits','Claims matched','Unsupported','GNF1'],[[k,', '.join(t['id']for t in r['targets']if t['dual'])or '—',', '.join(r['counts']['covered_by'])or '—',str(r['counts']['counts']['matched'])+' / '+str(len(r['claims'])),r['counts']['counts']['unsupported'],pct(r['counts']['metrics']['gnf1'])]for k,r in row['arms'].items()]))
        add('<h3>P · Where did the comparison stop?</h3>')
        add(tab(['ID','Reference proposition','Designated source group','Dual','Atomic','Observed issue'],[[t['id'],t['text'],' | '.join(' + '.join(group) for group in t['paths']), 'hit' if t['dual'] else '—', t['atomic'],t['note']] for t in row['arms']['P']['targets']]))
        if row['missing']: add(fold('Retrieved abstracts outside the evidence window · analysis only',show(row['missing'])))
        add(fold('Shared draft → P revision → admission',tab(['S','Draft','Revision','Export'],[[n,x['text'],y['text'] if x!=y else 'unchanged','kept' if n in row['kept']else 'dropped']for n,(x,y)in enumerate(zip(row['pre'],row['post']),1)])+show(row['votes'])))
        for k in ('P','B0','B2','O'):
            art=row['arms'][k];audit=art['audit']; body='<p class="prose">'+e(art['actual']['response_str'])+'</p>'
            body+=fold('Submitted references · exact excerpts',show(art['actual']['references']))
            body+=fold('Every claim · frozen extraction, support and credit',tab(['Claim','Standalone reading','Support','Credited','Reason / evidence'],[[f"C{c['id']} · S{c['sentence']}",c['text'],'yes'if c['supported']else 'no','yes'if c['credited']else ('repeat' if c['duplicate_of']else 'no'),c['reason']+' '+' · '.join('['+str(v['ref'])+'] '+v['quote']for v in c['evidence'])]for c in art['claims']]))
            body+=fold('Every target · complete match and gap',tab(['Target','Reference','Claim groups','Decision','Frozen explanation'],[[t['id'],t['text'],t['groups'],t['atomic'],t['reason']]for t in art['targets']]))
            body+=fold('Conflict events and matches',show([art['events'],art['conflict_matches']]))
            body+=fold('Two independent readings · every sentence, source and target',show({name:audit[name]for name in ['readers','sentences','target_votes']})+show(art['local_sources']))
            body+=fold('Actual submission JSON',show(art['actual']))
            add(fold(k+' · full answer, judgments and sources',body))
        add(fold('Pairwise whole-answer evidence',show(row['pairs'])))
        add(fold('Exact Writer prompts and input messages', ''.join(fold(k,show(v[0]['content'])+show(v[1]['content']))for k,v in row['calls'].items())))
        add('<a href="#top">Return to summary ↑</a></section>')
    add(fold('Provenance · immutable assessment receipts',show(dict(original=SHA,legacy=REV,paired=PAIRS,mapping=MAP,benchmark=b['paired']['version'],judge=b['paired']['protocol'],changes=b['changes'],paths=b['paths'],review_reasons=b['status'],costs=b['logical'],paired_diagnostics=b['paired']['pairs']))))
    add('<footer>Local development only · 20 distinct answer views across 24 actual submissions · independent AI readers · exploratory diagnosis, not a medical recommendation. No model deployment, official evaluation or submission.</footer></html>')
    return ''.join(a).encode()


if __name__=='__main__':
    os.umask(0o077)
    b=build(); body=render(b); target=D/'B1-DevA-Audit.html'
    check(body.count(b'<details>')==body.count(b'</details>') and body.count(b'Actual submission JSON')==24,'incomplete report')
    if target.exists(): check(target.read_bytes()==body,'different report')
    else: bm._publish(target,body)
    print(b['paths'],b['status'],b['changes'],b['logical'],len(body),file_hash(target))
