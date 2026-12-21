"""Reproducible private Q1 report. Only posted outcomes and evidence; no reader identifiers."""
from html import escape as esc
from html.parser import HTMLParser
from collections import Counter
import json
from scripts.q1_audit import D, q, cases, bm, check, qualify, signed, index, ARMS, REPS, file_hash
from scripts.b1_s2 import _LOCK
from scripts.benchmark_registry import ROOT
from scripts.r1_transfer import S2

CSS='''<!doctype html><html lang="en" data-astryx-theme="neutral"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MedHarness • Measurement audit</title><style>
*{box-sizing:border-box}body{color:var(--color-text-primary);background:var(--color-background-body);font:16px/1.55 system-ui,sans-serif;margin:0}main{max-width:1060px;margin:auto;padding:30px 18px 80px}header{border-top:6px solid var(--color-text-accent);padding:22px 0}h1{font-size:clamp(26px,4vw,42px);letter-spacing:-.04em;line-height:1.13;margin:.35em 0}h2{margin-top:1.6em;letter-spacing:-.025em}h3{font-size:18px}p{max-width:86ch}a,summary{color:var(--color-text-accent)}a{font-weight:600}small,footer{color:var(--color-text-secondary)}details,aside{margin:12px 0;border:1px solid var(--color-border);border-radius:12px;background:var(--color-background-card);padding:12px 15px}summary{cursor:pointer;font-weight:650}details[open]>summary{margin:0 0 12px}pre,code{font:13px/1.5 ui-monospace,monospace;white-space:pre-wrap;word-break:break-word;overflow-wrap:anywhere}.scroll{overflow-x:auto}table{width:100%;text-align:left;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:14px}th,td{white-space:nowrap;border-bottom:1px solid var(--color-border);padding:8px 10px}th{font-size:13px}nav{display:flex;gap:15px;flex-wrap:wrap}section{margin-top:26px}li{margin-bottom:8px}footer{margin-top:30px;font-size:13px;overflow-wrap:anywhere}details:target{outline:2px solid var(--color-text-accent)}@media(max-width:600px){details{padding:10px}main{padding:14px 10px}body{font-size:15px}}
</style><main>'''
END='''<script>function jump(){let a=document.getElementById(location.hash.substring(1));if(!a)return;for(let e=a;e;e=e.parentElement)if(e.tagName==='DETAILS')e.open=true;a.scrollIntoView()};addEventListener('hashchange',jump);if(location.hash)jump()</script></main></html>'''


def table(labels,rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+esc(str(k))+'</th>'for k in labels)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(str(v))+'</td>'for v in row)+'</tr>'for row in rows)+'</tbody></table></div>'


def detail(label,text,ident=''):
    return '<details'+(' id="'+esc(ident)+'"'if ident else '')+'><summary>'+esc(label)+'</summary>'+text+'</details>'


def pretty(v):return '<pre>'+esc(v if isinstance(v,str)else json.dumps(v,indent=2,ensure_ascii=False))+'</pre>'


def pct(v):return f'{v*100:.2f}%'


def ballot_table(source,first,second,metadata):
    text=['<h4>Claim inventory and linked source windows</h4>']
    for c in first['claims']:
        ev=''.join('<p>R'+str(e['ref'])+' · '+esc(e['quote'])+'</p>'for e in c['evidence'])
        text.append(detail('C%d / S%d · %s%s · %s'%(c['id'],c['sentence'],'supported'if c['supported']else 'unsupported',(' · repeats C'+str(c['duplicate_of']))if c['duplicate_of']else '',c['text']),'<p>Original anchor: <q>'+esc(c['quote'])+'</q></p><p>'+esc(c['reason'])+'</p>'+ev))
    if metadata:text.append('<h4>Required bibliographic fields</h4>'+pretty(metadata))
    text.append('<h4>Reference decisions in reader order</h4>')
    for kind in ('facts','conflicts'):
        for target,judgment in zip(source[kind],second[kind],strict=True):
            groups=' or '.join(' + '.join('C'+str(c)for c in g['claims']) for g in judgment.get('groups',[]))or ('event '+str(judgment['event'])if judgment.get('event')else 'no match')
            text.append('<p><b>'+esc(target['id']+' · '+groups)+'</b> — '+esc(target['text'])+'<br>'+esc(judgment['reason'])+'</p>')
    if first['events']or first['nonclaims']:text.append(pretty(dict(events=first['events'],nonclaims=first['nonclaims'])))
    return ''.join(text)


def originals(rows):
    allvotes={}
    for setup in ARMS:
        for i,rep in enumerate(REPS):
            h=D/setup/rep;obs={}
            if setup=='J0':
                m=bm._read_lock(h/'arm/manifest.json');f=bm._read_lock(h/'arm/freeze.json');s=bm._read_lock(h/'arm/score.json')
                for c in m['cases']:
                    uid=c['qid'];obs[uid]=(f['judgments'][c['pass1']],s['judgments'][f['pass2'][uid]],[])
            else:
                def frozen(k):return q.verified(h,k,bm._read_lock(h/(k+'.votes'))['sha256'],rows)
                a=frozen('direct'if setup=='J1'else 'inventory');b=a if setup=='J1'else frozen('match')
                for r in cases():
                    uid=r['qid'];c=a[uid]['first'];v=b[uid]['second'];meta=a[uid]['metadata'];obs[uid]=(c,v,meta)
                    k,_=q.views(r);mask,groups,_,strict,_=_LOCK[r['family']][r['variant']]
                    check(mask==''.join('+'if z['supported']else '-'for z in c['claims']),'support discrepancy')
                    check(strict==''.join('-'if z['id']in [p[0]for p in meta]else mask[z['id']-1]for z in c['claims']),'attribution discrepancy')
                    check(len({(z['sentence'],z['quote'])for z in c['claims']})==len(c['claims']),'anchor collision')
                    for target,g in zip(k['facts'],v['facts'],strict=True):
                        expected=groups[int(target['id'][1:])-1];check([''.join(map(str,sorted(o['claims'])))for o in g['groups']]==([expected]if expected else []),'wrong semantic group')
            allvotes[setup,i]=obs
    return allvotes


def render():
    s=bm._read_lock(D/'qualified.lock');check(s['sha256']==S2 and qualify(s['pins'])=={k:v for k,v in s.items()if k not in ('sha256','reader_roster')},'failed recomputation')
    s1=bm._read_lock(D.parent/'S1/diagnostic.lock');check(s1['sha256']=='62df5a3c26a70a7ab693a912a35dcb323136f5bf17ca2a536c35fe11a278b570','S1 control')
    primary=s['report']['full_submission']; votes=originals(signed());lookup={r['qid']:r['family']+'·'+r['variant']for r in cases()}
    head=[CSS,'''<header><small>MEDHARNESS / COMPETITION • Q1 • ADMINISTRATOR EDITION</small><h1>When the same score is wrong twice</h1><p>J0 agreed with itself on all 74 target decisions, yet missed six supported targets on both readings. Two alternatives passed the synthetic screen. Neither is validated for clinical use or release by this result.</p><nav><a href="#findings">Results</a><a href="#mechanism">Failure mechanism</a><a href="#methods">Rubrics</a><a href="#cases">28 submissions</a><a href="#timing">Time</a></nav></header>
<h2>Context</h2><p>Our old local Grounded Nugget F1 (GNF1) pipeline used one answer audit and one semantic match in series. Those were not two replications. In a <a href="https://artifacts.internalmeta.com/a/2372811143512393">real Dev A audit</a>, an inventory inserted a placebo comparison into one answer but not into a second answer with the same two local sentences and excerpts. The remaining sentences differed. The second reader had to match what the first wrote. No official score can be inferred.</p>
<p>Here the same fixed submissions were reviewed twice per setup, independently from the start. No competition answers were generated. S2 has five invented question families, not 28 independent clinical questions. The author locked the answer keys before writing the final fixtures. The administrator froze the scoring rules before reading the board. Different variants from the same family never shared a reader in one phase. There were 60 distinct reader contexts across all phases, not 60 independent models.</p>
<h2 id="findings">Q&amp;A &amp; References</h2><h3>Can the judge recognize the intended positives without rewarding mistakes?</h3><p>Each reading: 58 known grounded positives and 16 negatives. P and R below measure the <b>judge against known labels</b>. F1 error is the mean absolute difference from the expected score per answer, in points. It is not the competition score. Rank is Spearman across submissions; order counts cover all 42 strict within-family pairs fixed before voting.</p>''']
    rows=[];channels=[];cost=[];pairs=[]
    for key,v in primary['setups'].items():
        for i,a in enumerate(v['repetitions']):
            g=a['grounded'];p=a['pairs'];r=a['task'];e=a['errors']['gnf1'];label=key+' · '+str(i+1);strict=s['report']['strict_excerpt']['setups'][key]['repetitions'][i]
            rows.append([label,f"{g['tp']} / {g['positive']}",g['fp'],pct(g['precision']),pct(g['recall']),f"{e['mae']*100:.2f}",f"{e['p90_abs']*100:.2f}",f"{a['rank']:.3f}",f"{p['correct']} / {p['tie']} / {p['reversal']}"])
            channels.append([label,r['counts']['claims'],r['counts']['matched'],r['counts']['unsupported'],*[pct(r['macro'][k])for k in ('gnp','gnr','gnf1')],pct(strict['task']['macro']['gnf1']),pct(strict['errors']['gnf1']['mae'])])
            hist=s['history'][key][i];cost.append([label,' + '.join(str(t['n'])for t in hist),6*len(hist),pct(v['repeat']['grounded']['agreement']),pct(v['repeat']['errors']['gnf1']['mae'])])
            for t in p['rows']:
                if t['order']!='correct':pairs.append([label,lookup[t['better']],lookup[t['worse']],pct(t['baseline_gap']),pct(t['gap']),t['order']])
    head.append(table(['Reader','TP','FP','P','R','MAE (pt)','p90 (pt)','Rank','Right / tied / reversed'],rows))
    head.append('''<p><b>J1 and J2 tied on truth and stability.</b> Their claim support masks, strict masks, minimal groups and event counts also agreed with the key. J1 took fewer review requests, but saw the targets while segmenting the answer. J2 is the only passing design that keeps that step blind as B1 requires. Use both for a separate real-text falsification test, not the higher system score.</p>''')
    head.append(detail('Work and repeatability • one signed reading per unique request within a phase',table(['Setup','Requests by phase','Independent rooms','Repeat agreement','Repeat F1 MAE'],cost)+'<p>Rooms and requests are workload indicators, not tokens or dollar charges. The second view deduplicates identical requests after removing support and excerpts. The same answer never inherits a ballot across repetitions.</p>'))
    head.append('''<h3 id="mechanism">Why did the original setup fail?</h3><p><b>Evidence boundary.</b> All six misses occurred in one family, Kestrelglass. Only the linked bibliography supplied the two publication dates. J0 saw neither date there. Against the excerpt-only key, J0 correctly classified 52 positives and 22 negatives in each run. The missing six under the primary policy are not evidence of six clinical reasoning errors. S2 provided the bibliography as a separate synthetic field, not in the response string. A real measurement must first prove the title and year were actually printed in the submitted reference.</p>
<p><b>Variable precision denominator.</b> On <a href="#KQa">KQ·a</a> the second J0 reader split two publication labels into stand-alone claims. It credited one of five claims instead of one of three. Recall was 1/3 both times. That changes F1 from 33.33% to 25.00% with exactly the same covered target. The second reading therefore ranked a complete answer below several weaker answers. Publication labels are not separate effect estimates.</p>
<p><b>Not reproduced here.</b> Neither old reading invented the missing comparison in this synthetic set. The real example remains an observed failure, not a measured general error rate. Distinct prompts, evidence channels and role boundaries were changed together, so these are setup comparisons, not a one-factor model ablation.</p>''')
    head.append(detail('All ties and reversals against the full-submission order',table(['Setup','Better','Worse','Expected gap','Observed gap','Result'],pairs)))
    head.append(detail('What scores did the deliberately flawed answers deserve?',table(['Setup','Claims','Credited','Unsupported','GNP','GNR','GNF1','Strict F1','Strict MAE'],[['Key',84,60,11,'71.43%','77.98%','74.17%','67.02%','—']]+channels)+'''<p>These are macro scores of the invented answers, not pipeline performance. Evidence-supported matches covered 58 of 74 targets using 60 of 84 claim occurrences. All setups identified the same conflict events (4 TP, 2 FP and 2 FN in the answers). A correct event classification can coexist with an unsupported contrast. An event that is not a reference fact still costs claim precision, even when it is a requested conflict. Never infer the official blend from this local trade-off.</p><p>Strict removes only the support that readers explicitly attributed to linked metadata. It is not a third, blinded reread. Even a perfect strict judge ties nine pairs the full key distinguishes. The strict column is sensitivity analysis, not a way to select the higher score.</p>'''))
    head.append('''<h3>Can reference granularity alone change a score?</h3><p>Yes. On an earlier, simpler 24-submission set, both original runs correctly classified all 16 positive and 20 negative opportunities, and all 12 ordered comparisons. Yet changing only how a reference was split moved one unchanged partial answer from 0 to 50%, another from 66.67% to 50%, and a complete answer stayed at 100%. Do not tune the split to the system. Treat alternative granularity as a separately versioned sensitivity test.</p><h3 id="methods">What was held fixed?</h3><p>All setups use the same supported group counting, canonical repeats, denominator, and local F1 arithmetic. A positive is a whole target satisfied by an explicitly stated, jointly supported group. A correct number alone does not identify the comparator. Missing or malformed judgments block the panel, not count as zeros.</p>''')
    for label,v in [('Protocol and thresholds',(ROOT/'docs/benchmark/Q1-qualification.md').read_text()),('J0 · old serial inventory and frozen paraphrase',bm.P1+'\n\n'+bm.P2+'\n\n'+q.clarification().decode()),('J1 · direct joint reader',q.instructions('direct').decode()),('J2 · evidence inventory, then original-text match',q.instructions('inventory').decode()+'\n\n'+q.instructions('match').decode()),('Reader shorthand and formatting rules',q.ballot.bb.GUIDE[1]+'\n'+q.ballot.bb.GUIDE[2])]:head.append(detail(label,pretty(v)))
    head.append('<h3 id="cases">Open a submission, evidence and each of its six decisions</h3><p>All studies, interventions and dates in this section are fictitious. Each target ID is local to a family. Labels above the votes are the private prespecified expectations, never input to a reader.</p>')
    families={'KQ':'Publication vs observation year','MV':'Threshold, subgroup and timing','RX':'Two-arm binding across cohorts','ZT':'Superiority vs equivalence','JF':'Explicit disagreement vs juxtaposition'}
    for r in cases():
        f=r['family'];uid=r['qid'];k,data=q.views(r);example=[f'<p><b>Question</b> · {esc(r["question"])}</p>']
        if r['variant']=='a':head.append('<h4>'+f+' · '+families[f]+'</h4>')
        for t in data['sentences']:example.append('<p>S%d · %s [%s]</p>'%(t['sentence'],esc(t['text']),', '.join(map(str,t['refs']))))
        example.append(detail('Submitted evidence, typed metadata and reference targets',pretty(dict(excerpts=data['excerpts'],bibliography=data['bibliography'],facts=k['facts'],conflicts=k['conflicts']))));example.append('<aside>'+esc(r['truth']['reason'])+'</aside>'+detail('Known counts and masks',pretty(dict(labels=r['truth'],occurrence_key=_LOCK[f][r['variant']]))))
        for (j,i),obs in votes.items():
            a=primary['setups'][j]['repetitions'][i]['rows'][uid];label='%s · reading %d · F1 %s (expected %s) · %d claims'%(j,i+1,pct(a['measured']['gnf1']),pct(a['baseline']['gnf1']),a['counts']['claims']);example.append(detail(label,ballot_table(k,*obs[uid])+detail('Counts and differences',pretty(a))))
        head.append(detail(lookup[uid]+' · '+r['truth']['reason'],''.join(example),f+r['variant']))
    head.append('''<h3 id="timing">How long did a real question take?</h3><p>These times refer to the original generator, not the synthetic judges. In two six-worker runs the first-to-last metered request span provides a lower bound on 12 query latencies: median 373.76 s, p90 394.86 s, range 363.47–402.93 s. The corresponding whole CLI intervals were 406.7 s and 379.6 s. Amortized throughput of 67.78 and 63.27 seconds per question is not latency. Cold runs took 788.07 and 673.01 s including service management. Accumulated state time overcounts overlapping calls on every question.</p><nav><a href="https://artifacts.internalmeta.com/a/2369691390498080">Per-query bounds and clocks</a><a href="https://artifacts.internalmeta.com/a/1939371507059190">Timing tables and audit</a><a href="https://artifacts.internalmeta.com/a/1221364123912937">Direction register</a></nav>''')
    head.append(detail('Receipt chain • no reader identities',pretty(dict(protocol=s['protocol'],comparison=S2,board=q.bm._digest(cases()),s1=s1['sha256'],phases=s['history'],final=s['pins']))))
    head.append('<footer>Independent AI readings, not human clinical validation. No official SPARK score, no retraining and no default change. Version Q1 · protocol b6c0897 · reader 9265d6a · cases 9ee34be · analysis a047606.</footer>'+END)
    return ''.join(head)


class QA(HTMLParser):
    def __init__(self):super().__init__();self.ids=set();self.links=[];self.counts=Counter();self.ends=Counter()
    def handle_starttag(self,t,attrs):
        a=dict(attrs);self.counts[t]+=1
        if 'id'in a:check(a['id']not in self.ids,'duplicate html id');self.ids.add(a['id'])
        if t=='a':self.links.append(a['href'])
    def handle_endtag(self,t):self.ends[t]+=1
    def check(self,raw):
        self.feed(raw);self.close();check(all(s[1:]in self.ids for s in self.links if s.startswith('#')),'dead section link')
        check(all(self.counts[k]==self.ends[k]for k in ('details','summary','table','pre','p','a','section','main','script')),'bad markup')
        check(self.counts['summary']==self.counts['details'],'missing summary');return dict(self.counts)


if __name__=='__main__':
    html=render();print(QA().check(html));check(html.count('· reading ')==168,'incomplete matrix');dest=D/'Q1-Measurement-Audit.html';bm._publish(dest,html.encode());print(file_hash(dest),dest.stat().st_size)
