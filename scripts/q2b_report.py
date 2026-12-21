"""Render the frozen S4 qualification and the independent scientific check. No scorer edits."""
from scripts.q1_report import CSS, END, QA, ballot_table, detail, esc, pct, pretty, table
from scripts.q2b_close import AUDIT, DIGESTS, Q, SCREEN, bm, check, j3, records, verify_stop
from scripts.q2b_transfer import ROOT, file_hash

STOP = '8d590bcb652db6b7c51df649df12fbdcd0d0d38d8cd013ee32dc57652b8a96c0'


def render():
    stop = verify_stop(STOP)
    s,a,rows,ledger,review = records()
    check(review == stop, 'audit changed')
    graph = review['mechanical_only']
    rows.sort(key=lambda r:(r['family'],r['variant']))
    label = {r['qid']:r['family']+' · '+r['variant'] for r in rows}
    out = [CSS, '''<header><small>MEDHARNESS / EVALUATION • Q2b / S4 • DECISION RECORD</small>
<h1>Every reading passed the numbers. The answer key failed the text check.</h1>
<p><b>Decision: stop.</b> No scoring setup is qualified to select a Writer. Do not start the real transfer, open the reserved comparisons or change the competition pipeline.</p>
<nav><a href="#result">Results</a><a href="#endpoint">Missing endpoint</a><a href="#order">Order test</a><a href="#scope">Citation scope</a><a href="#cases">All 24 submissions</a><a href="#methods">Methods</a></nav></header>
<h2>Context</h2><p>We need to distinguish a better answer from a more favorable reading of exactly the same answer. The <a href="https://artifacts.internalmeta.com/a/1715822500168533">original serial judge</a> repeated its mistakes, and <a href="https://artifacts.internalmeta.com/a/2283661223031347">real submissions</a> exposed ambiguous time windows and unstable claim boundaries. J1, the direct reader, had the best demonstrated real-text repeatability of the setups tested there. It sees targets while splitting claims, so it is a diagnostic, not a release judge. J3 freezes claims from answer text alone; a fresh reader checks each against the original answer, targets and linked evidence.</p>
<p>The previous <a href="https://artifacts.internalmeta.com/a/1954737299022045">S3 key</a> counted 24 supported but unmatched units as precision credit. S4 was the sole replacement board. Before grading, a separate set calculation and the frozen B1 counter reproduced every claim, support mask, minimal group and credited ID in its ledger. That verified the arithmetic conditional on the supplied labels, not whether the labels were faithful to the answer. My first reading also missed the error.</p>
<h2 id="result">Q&amp;A &amp; References</h2><h3>Did either judge win?</h3><p>No. Six fictional families, four submissions each. The following is agreement with a <strong>disqualified</strong> answer key: 55 positive and 25 negative fact cells. This is neither clinical accuracy nor a pipeline score. In particular the apparent miss below is not evidence that a judge should have awarded another point.</p>''']
    stats=[];cost=[];measured=[];originals={};orders=[]
    for j,model in s['report']['full_submission'].items():
        for i,rep in enumerate(model['repetitions']):
            name=f'{j} · {i+1}'; c=rep['task']['counts'];g=rep['grounded'];e=rep['errors']['gnf1'];p=rep['pairs']
            strict=s['report']['strict_excerpt'][j]['repetitions'][i]
            check((g['tp'],g['tn'],g['fp'],g['fn'],p['correct'],p['tie'],p['reversal'])==(54,25,0,1,31,1,0),'readout drift')
            stats.append([name,f"{g['agree']}/{g['cells']}",pct(g['precision']),pct(g['recall']),g['fp'],g['fn'],f"{100*e['mae']:.2f}",f"{100*e['max_abs']:.2f}",f"{p['correct']} / {p['tie']} / {p['reversal']}"])
            cost.append([name,4 if j=='J1' else 8,'24' if j=='J1' else '24 + 24',c['claims'],c['matched'],c['unsupported'],strict['task']['counts']['unsupported'],c['false_events']])
            measured.append([name,*[pct(rep['task']['macro'][t]) for t in ('gnp','gnr','gnf1')],pct(rep['task']['pooled']['gnp']),pct(strict['task']['macro']['gnf1']),pct(e['signed_mean'])])
            orders.append(detail(name+' · 32 within-family comparisons',table(['Higher key','Lower key','Expected gap','Measured gap','Direction'],[[label[x['better']],label[x['worse']],pct(x['baseline_gap']),pct(x['gap']),x['order']] for x in p['rows']])))
            home=Q/j/f'r{i+1}';task='direct' if j=='J1' else 'joint'
            route=bm._read_lock(home/(task+'.lock'));votes=bm._read_lock(home/(task+'.votes'))
            originals[j,i]={u:votes['by_id'][v] for u,v in route['cross'].items()}
    out.append(table(['Read','Cells','P','R','FP','FN','F1 MAE (pt)','Max (pt)','Right / tie / reverse'],stats))
    out.append('''<p>Each setup repeated 80/80 target decisions with zero per-answer F1 difference. The same discrepancy accounted for the full 1.19-point mean absolute error, a 28.57-point difference in one answer and the same tied pair. The two setups did not produce two different scientific conclusions. Forty-eight readings per setup are repeated measurements of 24 answers, not independent clinical samples.</p>''')
    out.append(detail('Claims, support, events and work',table(['Read','Rooms','Tasks','Claims','Matched','Unsupported','Strict unsupported','False events'],cost)+'''<p>Each setup identified the same explicit conflicts as the key: the submissions have two correct event identifications, two false alarms and two omissions. Identification is not citation support. The strict view removes support that depends on report metadata without changing any vote. All four readings then label 51/52 key positives and 28/28 key negatives correctly. The single extra J1 strict rejection concerned the name “trial register”, not a target hit. Rooms measure context use, not time or cost in dollars.</p>'''+table(['Read','Macro P','Macro R','Macro F1','Pooled P','Strict F1','Signed F1 gap'],measured)+'<p>These scores describe the deliberately defective fictional submissions. They must not be compared with any competition run. Pooled P differs because one paired sentence was split differently, even though macro F1 agrees.</p>'))
    out.append(detail('Every registered comparison • no filtering',''.join(orders)))
    out.append('''<h3 id="endpoint">Where did the missing condition come from?</h3><p><a href="#q6934dc1">Ilex, v3</a> says:</p><aside>“At Ilex the median spread after ten turns was 8 lines on gray thread and 5 on ivory.”</aside>
<p>The target requires <b>ink</b> spread. The question and the source say “ink”; no submitted sentence or reference label does. The key’s paraphrase inserted it. The linked excerpt can support the narrower statement about spread. It cannot make an absent endpoint qualifier part of the submitted answer under our explicitly answer-only contract. This is not a general claim about how a scientist reading the question together with the answer would resolve shorthand.</p>
<p>All four original readings rejected this match. Both subsequent reviewers, blind to the question, labels and earlier verdicts, found the missing qualifier independently. The locked key gives P = 2/4, R = 2/3, F1 = 57.14%. The readings give P = 1/4, R = 1/3, F1 = 28.57%. That ties <a href="#qf7e032b">Ilex, v2</a> rather than outranking it. We preserve both numbers. The numerical screen already passed; removing this discrepancy would not rescue the invalid qualification design.</p>
<p><b>Counterexample:</b> in <a href="#q75c84e2">Rill, v3</a>, the first sentence says “median skids” and the next reports “a median of 21 ticks” under a parallel condition. The endpoint has an explicit antecedent in the answer. Both initial setups and both subsequent reviews accept this. Requiring keyword repetition would give the wrong result here.</p>
<h3 id="order">Can the scorer move even if judges, meaning and evidence do not?</h3><p>Yes. <a href="#qbcd680e">Wake, v2</a> has five supported claim units and three targets. The noon result can use a setting stated for the whole survey or only for noon. The dusk result requires the survey-wide statement. B1 chooses one shortest group independently for each target, breaking a tie by the smallest IDs. It credits the union of the groups.</p>''')
    out.append(table(['First setting in ID order','Noon uses','Dusk uses','Precision','Recall','F1'],[['Survey-wide','Survey-wide + noon','Survey-wide + dusk','4/5','3/3','88.89%'],['Noon-only','Noon-only + noon','Survey-wide + dusk','5/5','3/3','100%']]))
    out.append('''<p>All four actual readings gave 88.89%. This is an arithmetic intervention, not an observed disagreement: preserve the claim graph and permute its identifiers. Of 120 permutations of this graph, 60 give each value. Across all 24 ledger graphs, 1,116 identifier permutations per view, only this graph varied. Every permutation preserved all covered targets. A deterministic tie-break guarantees repeated computations on fixed IDs, not invariance to how equivalent findings are enumerated.</p>
<p>Withholding support from one supported occurrence at a time while keeping the text and claim inventory fixed reduced full-view F1 59 times, tied 19 times and never increased it (strict: 56, 18, 0). This checks the counter on these graphs only; it is not a reread of changed prose. An abstract unit test also proves why general monotonicity is not guaranteed: let targets A and B each accept shared unit 1, or separately units 2 and 3. With all supported, the tie-break credits only 1 (P 1/3, R 2/2, F1 50%). With support for 1 withdrawn, it credits 2 and 3 (P 2/3, R 2/2, F1 80%). This counterexample is not an observed frequency or a new qualification board.</p>
<h3 id="scope">Why do two source reviews disagree with B1 on another result?</h3>
<p>Both checks agreed on 22/22 paired expression-and-support judgments across seven submissions. They differed from the key in two places, not for the same reason. The first is the invalid Ilex endpoint. In <a href="#qdb4d07a">Wake, v4</a>, the survey-wide setting is written but its own citation covers only noon. An adjacent sentence cites a register covering both runs. The reviewers were asked if the linked excerpts <em>together</em> support the result, and both said yes while flagging the bad local citation. B1 requires each contributing assertion to have its own supporting citation. B1 correctly withholds this target. No vote was changed.</p>
<p>In <a href="#q5f3d91b">Stencil, v3</a>, J3 kept two lot results as one paired claim while J1 and the key used two. Both were supported: 3/3 versus 4/4 credited, four targets for both. This has no per-answer effect here but matters for pooled precision and could move partially supported answers. The audit separates claim identity, complete meaning, sentence-local support and counting.</p>
<h3>What can guide the project now?</h3><p>Use J1 only to flag examples in development, not as a release ranking. The previous real-text audit demonstrated higher repeatability for J1 than J2, not that J1 is an official scorer. J3 has no valid real-text transfer result. R2’s 18 diagnostic questions were prepared, not graded. The P1 comparison and confirmation restart remain closed. No model, answer, prompt, evidence, denominator or historical score changed in this investigation.</p>
<p>Before reopening: agree which information may come from the question, independently verify each required concept against submitted wording before grading, predefine the scope of citation support and demonstrate counting invariance. These are prospective requirements, not a new scoring rule. Require a new version and independent real-text validation. Preserve fact P/R/F1 alongside grounded coverage, conflict identification, citation safety and whole-answer quality.</p>
<p>Iteration contract: six frozen development questions, all twelve after at most two changes, separate 110-question confirmation and six samples with 27 sourced targets before promotion. The original twelve-query request-span lower bounds had median 373.76 s, p90 394.86 s, range 363.47–402.93 s. These are not judge time, cache latency or batch throughput. <a href="https://artifacts.internalmeta.com/a/2369691390498080">Timing detail</a> · <a href="https://artifacts.internalmeta.com/a/1221364123912937">Decision register</a></p>
<h3 id="cases">All 24 fictional submissions, 96 original readings, 14 source checks</h3><p>Each record includes the original answer and linked excerpts, private key, evidence for credited IDs, repeat decisions and rule-specific diagnostics. Independent source checks cover all six flagged or discrepant J3 submissions plus the complete alternate-group control. They are not extra votes. All names refer to fictional objects.</p>''')
    for row in rows:
        uid=row['qid'];k,data=j3.q.views(row)
        parts=['<p><b>Question</b> · '+esc(row['question'])+'</p>',pretty(row['answer']['response_str']),detail('Evidence, exact links and anonymous target order',pretty(dict(data,targets=k))),detail('Unchanged author key and claim graph',pretty(dict(truth=row['truth'],ledger=ledger[uid])))]
        if uid in review['cases']:
            parts.append('<aside>'+esc(review['cases'][uid])+'</aside>')
        for (j,i),raw in originals.items():
            x=raw[uid];r=s['report']['full_submission'][j]['repetitions'][i]['rows'][uid]
            parts.append(detail(f'{j} · reading {i+1} · F1 '+pct(r['measured']['gnf1'])+' vs locked '+pct(r['baseline']['gnf1']),ballot_table(k,x['first'],x['second'],x['metadata'])+detail('Flags and counts',pretty(dict(flags=s['flags'][j][i].get(uid,{}),counts=r)))))
        if uid in a['classification']:
            for i,v in enumerate(a['readings']):
                parts.append(detail('Independent source check '+str(i+1),pretty(v[uid])))
        parts.append(detail('Arithmetic checks only • order and support suppression',pretty(graph[uid])))
        out.append(detail(label[uid]+' · '+row['truth']['reason'],''.join(parts),'q'+uid[:7]))
    out.append('<h3 id="methods">Methods &amp; frozen receipts</h3>')
    for title,body in [('J1 • direct',j3.q.instructions('direct').decode()),('J3 • inventory',j3.b.UNITS),('J3 • joint review',j3.b.JOINT),('Source check',(ROOT.parent/'source-check-5eb5e5bb557e84d3'/'instructions.md').read_text())]:
        out.append(detail(title,pretty(body)))
    for name in ('Q1-qualification.md','Q2-measurement.md','Q2b-oracle-integrity.md','Q2b-dispute-review.md','R1-transfer.md'):
        out.append(detail(name,pretty((ROOT/'docs/benchmark'/name).read_text())))
    out.append(detail('Receipt chain, no reader identities',pretty(dict(study=s['study'],screen=SCREEN,receipts=DIGESTS,audit=AUDIT,review=STOP,decision=review['reason']))))
    out.append('<footer>Independent AI contexts, not clinical expert review. Frozen scorer unchanged. Audit code: 050eae7 / 703ba51. No official score or deployment.</footer>'+END)
    return ''.join(out)


def validate(raw):
    tags=QA().check(raw)
    check(raw.count('vs locked ')==96 and raw.count('Independent source check ')==14 and raw.count('Arithmetic checks only •')==24,'partial matrix')
    check('file://' not in raw and '/home/' not in raw,'local dependency')
    return tags


if __name__ == '__main__':
    html=render();print(validate(html));dest=Q/'S4-Qualification-Audit.html'
    bm._publish(dest,html.encode());print(file_hash(dest),dest.stat().st_size)
