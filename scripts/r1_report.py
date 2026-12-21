"""R1 offline evidence & repeatability audit. Results are not rejudged contest scores."""
from statistics import mean
from collections import Counter
from scripts.q1_report import CSS, END, QA, detail, table, pct, pretty, ballot_table, esc
from scripts.r1_audit import H, bm, audit, records, check, q, file_hash

REPEAT='c5e9d1ae8129848a0bdaec8fe7d8a6f9a88603c19b0fcdd30399636aad8ecdbb'
SOURCE='29a628a246c3892db241852f609b707e8f79321acb8dd2c921a3248a7244f74c'


def data():
    s=bm._read_lock(H/'repeat.lock');a=bm._read_lock(H/'disputes.votes');d=bm._read_lock(H/'disputes.lock')
    check(s.pop('sha256')==REPEAT and a['sha256']==SOURCE and d['sha256']==a['roster']and d['parent']==REPEAT,'different transfer')
    check(s==audit(s['pins'],s['roster']),'recomputation mismatch')
    rows,info=records();return s,{r['qid']:r for r in rows},info['mapping'],a['votes']


def render():
    s,rows,m,a=data();res=s['results'];bykey={};text=[CSS,'''<header><small>MEDHARNESS • R1 / MEASUREMENT TRANSFER • PRIVATE</small><h1>Real answers broke the synthetic tie</h1><p>The direct reader was more consistent on real text. The two-view reader lost the identity of some individual observations. Neither design alone clears the existing release rules.</p><nav><a href="#repeat">Repeatability</a><a href="#error">Failures</a><a href="#scores">Score sensitivity</a><a href="#archive">All 20 texts</a><a href="#protocol">Audit trail</a></nav></header>
<h2>Context</h2><p><a href="https://artifacts.internalmeta.com/a/1715822500168533">Q1: known-truth qualification</a> found no errors in either alternative on five fictional families. R1 sought to falsify those results on 24 actual exports from six known development questions. The answers predate this review. We verified the rendered body and all 55 reference entries against their linked records; this does not certify the science. No generation took place and no original judgment was replaced.</p>
<p>There were 20 distinct submissions, 80 reference decisions per repetition and 24 new AI reading contexts. Each setup was run independently twice. Identical full requests inside a repetition shared one vote. All arms and both readings are displayed. This panel cannot measure clinical accuracy, select a higher-scoring system or estimate a national competition score.</p>
<h2>Q&amp;A &amp; References</h2><h3 id="repeat">Which setup held up?</h3>''']
    stats=[]
    for j,v in res.items():
        for scope in ('unique','all'):
            x=v[scope];stats.append([j,scope,x['answers'],f"{x['cells']-x['flips']}/{x['cells']}",pct(x['agreement']),pct(x['mae']),pct(x['strict_mae']),x['changed_f1'],x['changed_counts']])
    text.append(table(['Judge','Set','n','Same targets','Agreement','F1 MAE','Strict MAE','F1 changed','Count changed'],stats))
    text.append('''<p>Use the unique rows for the gate. MAE measures differences between readings, <b>not error against ground truth</b>. A second goal was to catch shared errors even where the two readings agreed. J1 passed both repeatability limits (≥95% agreement, ≤5 percentage points of mean absolute F1 change); J2 failed both. J1 sees targets while deciding what counts as an answer claim, which is incompatible with the blind extraction requirement for release. Use J1 for provisional double-read diagnostics, with no best-of selection.</p>
<aside><b>The old placebo issue did not recur.</b> For W16_EXT_03 the two shared answer sentences and citations were unchanged between B0 and P. Both new setups, on both reads, found no explicit placebo arm in the submission and awarded neither version the missing comparisons. The same guard worked on W17_EXT_07. That does not mean the hazard ratios were wrong, or that a clinical reader would necessarily need the comparator repeated. It is an explicit-answer policy, not a prediction of official scoring.</aside>
<h3 id="error">Where did the readings first diverge?</h3>
<ol><li><a href="#v47f33">Safety vs mortality</a>. Both J1 flips came from one answer. Both readings agreed on the semantic groups and on the quoted safety counts. They disagreed on whether a combined trial summary extended a 9- or 12-month mortality window to an adverse-event observation. Those periods are not explicit for safety. The F1 change on this one answer was 22.22% → 66.67%. A source reviewer found both narrower safety targets supported, while flagging the extra timing. A supported target is not the same as a fully supported larger assertion.</li>
<li><a href="#v47f33">A different J2 defect on that same answer</a>. Both evidence readers rejected the broad safety summary. One matcher used IDs for the mortality assertions to recover trial identity for safety; the other used the rejected safety assertions. Same scientific support decisions, two changed target credits. A text span locates words, not necessarily the exact claim that was checked.</li>
<li><a href="#v3d1ba">Eligibility vs assigned treatment</a> and <a href="#v9c49e">design vs result</a>. An overlapping locator made an allocation claim appear to supply a population qualifier. Elsewhere a disputed method ID entered the group instead of the separately supported count. These two changes account for two more J2 flips. In <a href="#vbb23d">a paired finding</a>, a wider pointer hid the need for two units, changing precision even when the target was unchanged.</li>
<li><a href="#v00247">Rate vs estimator</a>. Two J2 target flips arose when readers differed on whether reported monthly rates established an explicitly stated mean. The reciprocal problem is visible in <a href="#v2a7f5">the shared revision</a>: a target may specify a mean where the prose only states a monthly value. An excerpt can ground an expressed fact, not add it to the answer.</li></ol>
<h3>Could both judges be wrong together?</h3>''')
    status=Counter();details=[]
    for uid,review in a.items():
        source=q.views(rows[uid])[0];reads=[rep[uid]for v in res.values()for rep in v['readings']]
        for t,r in zip(source['facts'],review['targets'],strict=True):
            n=sum(t['id']in w['covered_by']for w in reads);state='unclear'if 'ambiguous'in (r['expressed'],r['supported'])else ('yes'if r['expressed']==r['supported']=='yes'else 'no');status[n,state]+=1
    check(sum(status.values())==40 and status[0,'yes']==7 and status[0,'unclear']==4,'dispute ledger')
    text.append(table(['Positive decisions / 4','Source view: yes','No','Unclear'],[[i,*[status[i,k]for k in ('yes','no','unclear')]]for i in range(5)]))
    text.append('''<p>Three fresh readers reviewed ten flagged submissions, one per item, without arm, prior votes or system scores. This is a selected diagnostic sample, not independent clinical gold. Of the 40 targets reviewed, seven were rejected by all four readings but endorsed by the narrower source review. Three relate to a publication year absent from the prose, two to inferring a mean from group rates, and two to rejecting an extra mean qualifier when only a rate was requested. Another four were ambiguous. We retained all original scores. No transfer decision is based on a third vote or a majority.</p>
<h3 id="scores">How much did the measurement choice matter?</h3><p>These six-question macro values are sensitivity diagnostics only. “Strict” suppresses declared dependence on title/year in a support decision; it is not a blinded rerun. Remaining differences from J0 must not be attributed solely to the presence of a bibliography.</p>''')
    matrix=[];alternates={}
    for j,v in res.items():
        for i,reading in enumerate(v['readings'],1):
            for arm in ['O','B0','B2','P']:
                ids=[key for key,info in m.items() if info['arm']==arm];check(len(ids)==6,'arm sample')
                matrix.append([j+' · '+str(i),arm,sum(reading[k]['counts']['output']for k in ids),str(sum(reading[k]['counts']['covered']for k in ids))+'/24',*[pct(mean(reading[k]['metrics'][name]for k in ids))for name in ('gnp','gnr','gnf1')],pct(mean(reading[k]['strict']['gnf1']for k in ids))])
    text.append(table(['Read','Arm','Claims','Hits','GNP','GNR','GNF1','Strict F1'],matrix));text.append('''<p>O is the original, B0 the shared draft with admission but no revision, B2 the earlier revision, and P the first preservation revision. B0 and P both have 4/24 hits and 19.41% F1 in all four measurements, and 0% F1 after removing metadata-dependent support. Neither new setup restores the three old placebo credits. The result does not establish a benefit of P over its own draft, and no results for the later P1 proposal are used here.</p>
<h3>Decision</h3><p>Do not release these scores as a system-improvement gate. Preserve the faster direct audit as a diagnostic. Test one bounded repair: freeze claim units from answer text alone with disjoint predicate pointers; then let a fresh reader test the original wording, individual evidence and target relationship together without being able to change the inventory. Check against new independent cases and a separate set of real diagnostic texts. No changing thresholds, selecting the more flattering reader or tuning on confirmation.</p>
<h3 id="archive">Inspect every distinct real submission</h3><p>Each record contains original text, exact supplied article excerpts and labels, targets, all four assessments and the independent source review when assigned. The new judgments are independent of the historical scores; not all scientific ambiguities have been resolved.</p>''')
    for key,info in m.items():alternates.setdefault(q.host(rows[key],'direct',{})['request_id'],[]).append(info['arm'])
    for key in s['unique']:
        info=m[key];row=rows[key];source,x=q.views(row);labels=alternates[q.host(row,'direct',{})['request_id']];pieces=['<p>'+esc(row['question'])+'</p>']
        pieces.append(detail('Original answer and printed bibliography',pretty(row['answer']['response_str'])))
        pieces.append(detail('Sentence-to-article links, verbatim excerpts and targets',pretty(dict(x,facts=source['facts'],conflicts=source['conflicts']))))
        vals=[]
        for j,v in res.items():
            for i,readout in enumerate(v['readings'],1):
                obs=readout[key];score=pct(obs['metrics']['gnf1']);vals.append(score)
                parts=pretty({k:obs[k]for k in ('summary','counts','covered_by','metrics','strict')})+ballot_table(source,obs['first'],obs['second'],obs['metadata'])
                pieces.append(detail(j+' · read '+str(i)+' · F1 '+score+' · '+str(obs['counts']['output'])+' claims',parts))
        if key in a:
            review=a[key];items=[]
            for t,rec in zip(source['facts'],review['targets'],strict=True):items.append('<p><b>'+esc(t['id']+' · expressed '+rec['expressed']+' / supported '+rec['supported'])+'</b> — '+esc(rec['reason'])+'</p>')
            pieces.append(detail('Independent source audit • not a score',''.join(items)+pretty(dict(units=review['units'],safety=review['safety']))))
        text.append(detail(info['qid']+' · '+', '.join(sorted(labels))+' · J1 '+vals[0]+' / '+vals[1]+' · J2 '+vals[2]+' / '+vals[3],''.join(pieces),'v'+key[:5]))
    text.append('''<h3 id="protocol">Audit trail</h3><nav><a href="https://artifacts.internalmeta.com/a/2372811143512393">Unchanged J0 and whole-answer audit</a><a href="https://artifacts.internalmeta.com/a/1715822500168533">Judge prompts and qualification</a><a href="https://artifacts.internalmeta.com/a/2369691390498080">Per-query timing</a><a href="https://artifacts.internalmeta.com/a/1221364123912937">Decision register</a></nav><p>Original generator lower-bound query spans: 12 questions, median 373.76 s; p90 394.86 s. No new generation, no claim that cached scoring time is end-to-end inference time.</p>''')
    text.append(detail('R1 protocol locked before opening synthetic scores',pretty((q.ROOT/'docs/benchmark/R1-transfer.md').read_text())))
    text.append(detail('Independent source-review instructions',pretty((__import__('scripts.r1_disputes',fromlist=['GUIDE'])).GUIDE)))
    text.append(detail('Input, ballot and audit digests',pretty(dict(source=s['source'],protocol=s['protocol'],ballots=s['pins'],transfer=REPEAT,disputes=SOURCE))))
    text.append('<footer>R1 • d72eac0, be83331, 6cb551a, 821dbae. This is a technical measurement study, not medical advice, an official contest result or a clinical gold standard.</footer>'+END)
    return ''.join(text)


if __name__=='__main__':
    raw=render();print(QA().check(raw));check(raw.count('Independent source audit • not a score')==10 and raw.count('· read ')==80 and raw.count('Original answer and printed bibliography')==20,'missing readings')
    target=H/'R1-Real-Text-Audit.html';bm._publish(target,raw.encode());print(file_hash(target),target.stat().st_size)
