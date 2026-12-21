"""Private retrospective record. S3 is not an admission test after unmasking."""
from scripts.q1_report import CSS,END,QA,esc,detail,table,pretty,pct,ballot_table
from scripts.q2_oracle_audit import SCREEN,Q,load,diagnose,bm,file_hash,check
from scripts.q2_study import j3,ROOT,qualify

FORENSIC='3bd9e3aa524fdf3d57f522af6be86e2785da9c4235a1864d65a01b4cab242956'


def render():
    s=bm._read_lock(Q/'screen.lock');a=bm._read_lock(Q/'forensic.lock');rows,masks=load()
    check(s.pop('sha256')==SCREEN and a.pop('sha256')==FORENSIC and bm._digest(diagnose())==FORENSIC,'incident drift')
    source=sorted(rows.values(),key=lambda x:x['qid']);check(s==qualify(source,bm._digest(source),s['study'],s['receipt']),'unreproducible')
    out=[CSS,'''<header><small>MEDHARNESS • Q2 • S3 / AUDIT INCIDENT</small><h1>The precision key counted the wrong claims</h1><p>All four readings agreed on every one of the 84 fact decisions. All four also failed the locked F1 test. The contradiction led to an error in the test instrument. S3 is quarantined, not rescored for admission.</p><nav><a href="#table">Comparison</a><a href="#reverse">One reversal</a><a href="#records">Evidence &amp; ballots</a><a href="#checks">Controls</a></nav></header>
<h2>Context</h2><p>After <a href="https://artifacts.internalmeta.com/a/2283661223031347">the real-text transfer</a>, we froze one repair: J3 forms units without evidence or targets, then a new reader checks each proposition against the original text, evidence and reference facts together. The submission is never regenerated. J1 is the direct, reference-aware control. Six fictional families supplied 24 submissions. Each independent reading used a different context. This is a measurement audit, not a system score.</p>
<h2>Q&amp;A &amp; References</h2><h3>What went wrong?</h3><p>We verified the masks and totals but did not independently check that the key implemented the requested definition before releasing the board. The author’s code formed a set of distinct supported assertions and used its size as the precision numerator. That includes true background, supported partial facts and explicit conflicts, even when none belongs to a complete fact match.</p><aside><b>109 claim occurrences → 77 distinct supported units → 53 units in complete matched facts.</b> The other 24 were 18 background or incomplete units and six supported conflict assertions not listed as fact targets. The numerator changed in 17 of 24 answers. No target or reader record changed. This defect belongs to the S3 oracle; it does not retroactively explain the earlier J0 failures.</aside>
<p>Our B1 proxy first picks a minimal fully supported claim group for each complete reference fact, then counts the union of their canonical IDs. Two claims can be necessary for one target; equality of credited claims and targets on the author’s S3 unitization is incidental. A count-only rule is not a general fix. The pre-draft four arithmetic errata are separate from this later definition error. The original files and signed judgments have not been changed.</p>
<h3 id="table">How large was the effect?</h3>''']
    stats=[];raw={}
    for j,observations in a['arithmetic'].items():
        for i,x in enumerate(observations):
            stats.append([j+' · '+str(i+1),str(x['targets'])+'/'+str(x['cells']),x['output'],x['matched'],x['unsupported'],pct(x['mae']),pct(x['shadow_mae']),' / '.join(map(str,x['original_order']))])
            task='direct'if j=='J1'else 'joint';h=Q/j/f'r{i+1}'
            r=bm._read_lock(h/(task+'.lock'));v=bm._read_lock(h/(task+'.votes'));raw[j,i]={k:v['by_id'][a]for k,a in r['cross'].items()}
    out.append(table(['Read','Target accuracy','Claims','Credited','Unsupported','Locked F1 MAE','Diagnostic MAE','Right / tie / reversal'],stats))
    out.append('''<p>Each read recognized 53 positives and rejected 31 negatives. “Diagnostic MAE” reprojects the original unit masks onto the B1 fact-only numerator, after unmasking, strictly to identify the failure. Different unit splits leave a small residual. Only 34 pairs are strictly ordered under that projection (versus 36 originally). All four readings match their direction. This is not a passed retest, a new truth set, a new judge score or permission to run R2.</p>
<h3>Can a scientifically useful detail lower fact F1?</h3><p>Yes. In <a href="#q12">1.2</a> the answer contains a true but incomplete ratio without its comparator, a true background statement and a complete effect from another study. All three are supported. Only the last belongs to a fully matched fact. With 1/3 recall, the old key gave 100% precision and 50% F1, versus 33.33% precision and F1 under B1.</p>
<h3 id="reverse">Why did all four measurements reverse the same pair?</h3><p>Both <a href="#q31">3.1</a> and <a href="#q32">3.2</a> give all three quantitative results. The first also correctly cites both conflicts. The second names just one conflict and cites an unrelated paper for that contrast. The key credited the first answer's two supported contrasts as fact matches, despite no corresponding fact targets. B1 puts the two contrasts in the claim denominator but not its fact numerator.</p>''')
    out.append(table(['Case','Fact P','Fact R','Fact F1','Conflict ID F1','Unsupported contrast'],[['3.1','3/5','3/3','75.00%','100.00%','0'],['3.2','3/4','3/3','85.71%','66.67%','1']]))
    out.append('''<p>This is a separate limitation of fact F1 as a decision rule. A score that rewards omission of a requested synthesis is unsafe as the sole optimization target. Conflict identification is distinct from evidence support. For this illustrative per-answer pair only, a mixture of fact and conflict F1 would tie at a fact weight of 28/37 (75.68%); below that weight 3.1 wins. The official weight and matching procedure are unknown. A citation-safety check must still catch the second answer’s misattribution regardless of the mixture. Do not delete conflicts to optimize this proxy.</p>
<h3 id="checks">What stops this happening again?</h3><p>Before any subsequent qualification, every sample needs a frozen inventory, sentence references, canonical IDs, support masks, event links and explicit minimal groups per reference. Reconstruct each numerator twice, independently and with the established scorer. Refuse any mismatch before readers see the board. Use a fresh independently authored board, identical judges and unchanged gates. No new prompt edits or output-by-output choices.</p>''')
    out.append(detail('Frozen J1 reader',pretty(j3.q.instructions('direct').decode())))
    out.append(detail('Frozen J3 reader views',pretty(j3.b.UNITS+'\n\n'+j3.b.JOINT)))
    for name in ('Q2-measurement.md','Q2-register.md','Q2b-oracle-integrity.md'):out.append(detail(name,pretty((ROOT/'docs/benchmark'/name).read_text())))
    out.append('<h3 id="records">All 24 fictional cases and 96 signed readings</h3><p>Uppercase A–D are fact targets; X and Y are named disagreements. Lowercase labels are other claims. A leading ! marks unsupported, ~ denotes arithmetic, and n&gt; identifies a sentence antecedent. The strict key excludes some arithmetic that a metadata suppression cannot remove; that comparison is not an accuracy test.</p>')
    for label,r in rows.items():
        k,d=j3.q.views(r);uid=r['qid'];p=a['rows'][label];parts=['<p>'+esc(r['question'])+'</p>',pretty(r['answer']['response_str']),detail('Citations and reference facts',pretty({**d,'facts':k['facts'],'conflicts':k['conflicts']})),detail('Original key and isolated discrepancy',pretty(dict(author=r['truth'],mask=masks[label],forensic=p)))]
        for (j,i),readout in raw.items():
            x=readout[uid];result=s['report']['full_submission'][j]['repetitions'][i]['rows'][uid]
            parts.append(detail(j+' · reading '+str(i+1)+' · '+pct(result['measured']['gnf1'])+' vs locked '+pct(result['baseline']['gnf1']),pretty(dict(counts=result['counts'],flags=s['flags'][j][i].get(uid,{})))+ballot_table(k,x['first'],x['second'],x['metadata'])))
        out.append(detail(label+' · key '+str(p['key_numerator'])+' / '+str(p['n'])+' → fact-only check '+str(p['facts'])+' / '+str(p['n']),''.join(parts),'q'+label.replace('.','')))
    out.append(detail('Signed provenance',pretty(dict(screen=SCREEN,forensic=FORENSIC,study=s['study'],rooms=s['rooms'],admissible=False))))
    out.append('<footer>Q2, S3 only. Original tooling: 72996c2, 5cae523. Incident analysis: 9dc8998. Prospective check: a446fe4. No competition execution or score replacement.</footer>'+END)
    return ''.join(out)


if __name__=='__main__':
    raw=render();print(QA().check(raw));check(raw.count('vs locked ')==96,'incomplete record');target=Q/'S3-Precision-Audit.html';bm._publish(target,raw.encode());print(file_hash(target),target.stat().st_size)
