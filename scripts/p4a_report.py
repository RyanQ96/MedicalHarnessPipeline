"""Offline English explorer for the frozen STOP audit and P4a failure analysis."""
from argparse import ArgumentParser
import json
from scripts.p4a_prepare import ROOT, OUT, save
from scripts.p4a_score import read, STOP

PAGE = r'''<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Where did the conditions go? · SPARK Task 2</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f5f4;color:#132c36;font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
main,header>div{max-width:1180px;margin:auto;padding:24px}header{background:#0c3040;color:white;border-bottom:5px solid #56cabd}
header p{max-width:870px;color:#d5e6ed}h1{font:500 clamp(30px,4vw,51px)/1.07 Georgia,serif;margin:10px 0}
h2{font:500 29px/1.18 Georgia,serif;margin:4px 0 14px}h3{font-size:18px;margin:8px 0}p{margin:9px 0 13px}
small,.muted{font-size:13px;color:#536d76}header small{color:#8ddbd1}small{font-weight:650;letter-spacing:.035em}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.card,details{background:white;border:1px solid #d5dfdf;border-radius:13px;padding:16px;margin-bottom:14px}
.card strong{display:block;color:#096a62;font-size:30px;line-height:1.15;margin:6px 0}summary{cursor:pointer;font-weight:650}summary:hover{color:#00695f}
.flex{display:flex;gap:8px;align-items:center;flex-wrap:wrap}button,select{max-width:100%;font:600 14px/1.4 system-ui;color:#194457;background:white;padding:9px 12px;border-radius:8px;border:1px solid #adbec5;cursor:pointer}
button:hover,button.active{color:white;background:#146b66}button.warn{color:#8f4216;background:#fff0e2}button.active.warn{background:#8e4116;color:white}
button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #c88d26;outline-offset:2px}
label{font-size:13px;font-weight:650;color:#49616d}select{display:block;margin:4px 0 9px}
section{padding-top:15px}table{width:100%;border-collapse:collapse}td,th{padding:8px 10px;text-align:right;border-bottom:1px solid #dfe7e9;font-size:14px}td:first-child,th:first-child{text-align:left}
.scroll{overflow-x:auto}.strip{display:flex;border-radius:5px;overflow:hidden;height:11px;margin:5px 0 9px}.strip i{background:#138071}.strip i+i{background:#d08e4d}.strip i+i+i{background:#9caab1}
.pill{display:inline-block;background:#edf2f5;color:#365564;font:600 13px/1.6 system-ui;border-radius:6px;padding:2px 7px;margin:2px}
.pass{background:#d8f5ea;color:#006557}.bad{background:#ffead6;color:#873d13}mark{background:#ffe195;color:#3e3112;padding:1px}
blockquote{margin:8px 0 16px;padding:10px 15px;background:#ecf5f5;border-left:4px solid #44958c;border-radius:3px}
.split{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px}hr{border:none;border-top:1px solid #d7e1e2;margin:15px 0}
details details{background:#fafcfc;margin:11px 0 3px;padding:12px}a{color:#075d64}#jump{scroll-margin:14px}#pick button{padding:7px 11px}#pick{margin-bottom:10px}
@media(max-width:730px){.grid,.split{grid-template-columns:1fr;gap:0}main,header>div{padding:15px}.card,details{padding:13px}.card strong{font-size:25px}td,th{padding:6px 4px;font-size:12px}}
</style><header><div><small>MEDICAL HARNESS &nbsp; / &nbsp; SPARK TASK 2 &nbsp; / &nbsp; PRIVATE DEVELOPMENT AUDIT</small>
<h1>Where did the conditions go?</h1>
<p>Task 2 asks for a scientific synthesis across reports. We traced 48 archived answers to their cited lines, then asked whether a simple rule could locate a missing condition before an edit. <b>Keep the current answers.</b> The rule often found a relevant sentence and picked the wrong detail.</p></div></header>
<main>
<div class="grid">
<div class="card"><small>ARCHIVED CONTROL</small><strong>88 / 192</strong>Targets with fully supported evidence groups for both readers. <div class="strip"><i style="width:45.83%"></i><i style="width:44.27%"></i><i style="width:9.9%"></i></div><span class="muted">88 grounded · 85 lacked joint credit · 19 failed support after joint credit</span></div>
<div class="card"><small>RETROSPECTIVE REVIEW</small><strong>23 targets</strong>The question directly asks for the condition missing from 22 sentences. Their citations contain the detail.<p class="muted">18 questions · One sentence accounts for two targets.</p></div>
<div class="card"><small>P4a · NO ANSWERS CHANGED</small><strong>3 / 167 flags</strong>Three flagged phrases fully locate four missing target details. At least one reader needs 38 flagged sentences for existing credit.<p class="muted">No new model calls · No new score · No promotion</p></div>
</div>
<details open><summary>Why the trigger failed</summary>
<div class="scroll"><table><thead><tr><th>Rule</th><th>Flagged sentences</th><th>Direct targets at flagged positions</th><th>Complete targets</th><th>Necessary sentences touched</th><th>Exposed targets</th></tr></thead>
<tbody><tr><td>One paper, ≥2 non-title excerpts</td><td>206/268</td><td>21/23</td><td>No phrase</td><td>51</td><td>48</td></tr>
<tr><td>P4a phrase</td><td>167/268</td><td>21/23</td><td>4/23</td><td>38</td><td>36</td></tr></tbody></table></div>
<p>On the 23 direct targets, the flags supplied four complete conditions, six partial conditions, nine wrong fields and two unsafe fragments. Two had no flag. Among all 167 flags we identified 25 with a risk of mixing analyses, arms, time windows or other scientific scopes. No flagged phrase was inserted.</p>
<p>A sentence is necessary here if at least one reader needs it in every fully supported group for a grounded target. Several individually dispensable sentences can also cover all alternatives together. Counting those joint dependencies exposes 65 targets under the broad rule and 48 under P4a. Neither measure predicts a score drop.</p>
</details>
<details><summary>Where to look for missing evidence</summary>
<p>Among the 85 targets without both votes, 35 have a missing detail in a selected result's own citations. Another three have a separate result within those citations, three need material on another sentence from the same report, ten involve evidence in other candidates, 22 need information outside the final candidate pool, and 12 remain uncertain. Thirteen of the 22 already have the relevant material in recorded reader inputs.</p>
<p>The 35 local cases cover 24 questions. For 23 the question directly requests the condition, eight have mixed expectations, and four require extra detail. Twenty have a documented earlier proposal with the relevant detail and context. Fourteen proposals by target were rejected and six passed but were absent from the final text. This does not make the whole proposal safe.</p>
<p>Of the 19 targets lost to support checks after joint credit, 11 involve a comparison, six merit an initial review of the screen, and two involve mixed risks. No decisions were rescored.</p>
</details>
<details><summary>Study design, limits and reading guide</summary>
<p>P1 uses W16 A, P2 uses W14 B2 and P3 uses W12 G. STOP means the archived control on each development panel. All questions and provisional target descriptions in this explorer were prepared for development by the team. Answers were produced by the archived harness. The excerpts come from the cited literature. There are no unreleased competition questions or official scores here.</p>
<p>Each target requires a sufficient group of fully supported sentences for each of two masked AI readers. The readers are from the same model family. Audit labels are retrospective analyst judgments. No clinical expert has reviewed these classifications. The design was informed by the same retired panels, so the numbers cannot establish generalization.</p>
<p>The trigger receives a question, a single sentence, its non-title cited lines and alternative proposals linked to the same result line in one paper. It sees no historical judgments or target labels. It locates one shared phrase containing information absent from the sentence. The + symbol marks overlap with another proposal. The exact text offsets count Unicode code points from zero, excluding the end position. Context shown around a highlight was not part of the flag.</p>
<p>The 48 original runs used 6,164,821 logical tokens. This offline check generated no prose and spent no model tokens. The primary trigger would identify 167 possible actions across 45 questions. There is no measured cost or benefit of acting on them.</p>
</details>
<section id="jump"><small>TRACE EXPLORER</small><h2>Inspect the original evidence</h2>
<div class="flex" id="shortcuts"></div>
<div class="flex"><label>Archived question<select id="qsel"></select></label><label>Sentence filter<select id="filter"><option value="all">All 268 sentences</option><option value="direct">Direct requests</option><option value="complete">Complete flags</option><option value="unsafe">Risky flags</option><option value="needed">Required and flagged</option><option value="flag">Any flag</option><option value="silent">No flag</option></select></label>
<button id="prev">← Previous</button><button id="next">Next →</button></div>
<div class="card"><small id="head"></small><p id="question"></p><div id="pick" class="flex"></div><div class="muted">Amber marks risk. A filled button indicates the current sentence.</div></div>
<div id="detail"></div><div id="targets"></div><div id="answer"></div></section>
<footer class="muted">Frozen STOP dd5e294 · Protocol d152bb1 · Output seal 2208c36 · Read only · Keep separate from blind expert review.</footer>
</main>
<script type="application/json" id="payload">DATA_GOES_HERE</script>
<script>
const {qs,rs}=JSON.parse(document.getElementById('payload').textContent);
const $=id=>document.getElementById(id), esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const pill=(s,c='')=>'<span class="pill '+c+'">'+esc(s)+'</span>', block=s=>'<blockquote>'+esc(s)+'</blockquote>';
const label=q=>'P'+q.panel+' · '+q.qid.replace('_EXT_',' Q');
const title=r=>r.qid+' / S'+r.sentence;
const names={complete:'Complete',wrong:'Wrong field',partial:'Partial',context:'Other context',uncertain:'Unresolved',unsafe:'Binding risk',redundant:'Redundant',silent:'No flag'};
const kinds={local:'Same sentence',selected:'Another selected sentence',adjacent:'Separate result',candidate:'Candidate evidence',outside:'Outside candidate pool',uncertain:'Uncertain',screen:'Failed support'};
function linked(sid){let p=sid.split('#')[0];return /^\d+$/.test(p)?'<a rel="noreferrer" target="_blank" href="https://pubmed.ncbi.nlm.nih.gov/'+p+'/">'+esc(sid)+'</a>':esc(sid)}
function highlight(t,a,b){let u=Array.from(t);return esc(u.slice(0,a).join(''))+'<mark>'+esc(u.slice(a,b).join(''))+'</mark>'+esc(u.slice(b).join(''))}
function filtered(){const f=$('filter').value;return rs.filter(r=>({all:true,flag:r.hit,direct:r.direct.length,needed:r.required.length&&r.hit}[f]||r.status===f))}
function options(items){let ids=new Set(items.map(r=>r.qid));$('qsel').innerHTML=qs.filter(q=>ids.has(q.qid)).map(q=>'<option value="'+q.qid+'">'+label(q)+'</option>').join('')}
function review(m){let e=m.example, p=e&&m.history.proposals.find(a=>a.n===e.event);
return '<p>'+esc(m.target)+'</p>'+pill(kinds[m.kind])+pill({support:'Both credited · support gap',split:'One credited',neither:'Neither credited'}[m.tier])+(m.prompt?pill(m.prompt+' request'):'')+
'<p>'+esc(m.note)+'</p>'+(m.quote?'<small>QUESTION SNIPPET</small>'+block(m.quote):'')+
'<details><summary>Evidence and reader notes</summary>'+Object.entries(m.witnesses).map(([sid,t])=>linked(sid)+block(t||'This line is absent from the recorded trace.')).join('')+
m.reader_reasons.map((t,i)=>'<p><b>Reader '+(i+1)+'</b> '+esc(t)+'</p>').join('')+
(m.failed_sentences.length?'<p>Support flags on S'+m.failed_sentences.join(', S')+'</p>':'')+'</details>'+
(p?'<details><summary>Earlier proposal #'+p.n+' · '+(p.accepted?'Accepted, unselected':'Rejected')+'</summary>'+block(p.text)+
'<p>'+esc(p.stage)+' '+p.flags.map(t=>pill(t)).join('')+'</p><p class="muted">The audit found a condition here. The complete proposal may contain unsupported details.</p></details>':'')}
function show(r){
if(!r)return;
const q=qs.find(x=>x.qid===r.qid),j=r.sentence,h=r.hit,orig=q.answer[j-1],v=q.verdicts[j-1],items=filtered();
$('qsel').value=q.qid;$('head').textContent=label(q)+' · '+q.earned.length+'/4 grounded · '+items.length+' sentence positions in filter';
$('question').textContent=q.question;
$('pick').replaceChildren();
for(const t of items.filter(x=>x.qid===q.qid)){let b=document.createElement('button');b.textContent='S'+t.sentence;b.className=(t===r?'active ':'')+(t.status==='unsafe'?'warn':'');b.onclick=()=>show(t);$('pick').append(b)}
const detail=$('detail'), m=q.misses.filter(m=>m.anchor===j);
detail.innerHTML='<div class="split"><article class="card"><small>ARCHIVED S'+j+'</small><p>'+esc(orig.text)+'</p>'+
pill('Support · '+v.support,v.support==='full'?'pass':'bad')+pill(r.broad?'Broad rule eligible':'Outside broad rule')+
(r.required.length?pill('Required for '+r.required.join(', '),'bad'):'')+
'<details><summary>Support decision and original citations</summary><p>'+esc(v.reason)+'</p>'+orig.spans.map(s=>linked(s)+block(q.excerpts[s])).join('')+'</details></article>'+
'<article class="card"><small>FROZEN FLAG</small> '+pill(names[r.status],r.status==='complete'?'pass':r.status==='unsafe'?'bad':'')+
(h?'<p>'+(h.proposal_overlap?pill('+ proposal'):'')+linked(h.sid)+' · ['+h.start+', '+h.end+')</p><blockquote>'+highlight(q.excerpts[h.sid],h.start,h.end)+'</blockquote>'+
'<p class="muted">Question match “'+esc(h.query)+'” · ['+h.question_start+', '+h.question_end+')</p><p>'+esc(r.reason)+'</p>':'<p>The rule did not select a phrase for this sentence.</p>')+
'<p class="muted">'+r.prop_count+' alternative proposals in the input. No answer text changed.</p></article></div>'+
m.map(x=>'<article class="card"><small>RETROSPECTIVE AUDIT · '+x.id+'</small>'+review(x)+'</article>').join('');
$('targets').innerHTML='<details><summary>All four development targets and their review</summary>'+Object.entries(q.targets).map(([id,t])=>{
let m=q.misses.find(m=>m.id===id);return '<hr><b>'+esc(id)+'</b> '+(m?review(m):pill('Grounded','pass')+'<p>'+esc(t)+'</p>')}).join('')+'</details>';
$('answer').innerHTML='<details><summary>Full archived answer and papers</summary>'+q.answer.map((a,i)=>'<p><b>S'+(i+1)+'</b> '+esc(a.text)+'</p><div class="muted">'+a.spans.map(linked).join(' · ')+'</div>').join('')+'<hr>'+Object.entries(q.papers).map(([id,t])=>'<p>'+linked(id)+' · '+esc(t)+'</p>').join('')+'</details>';
for(let [key,step] of [['next',1],['prev',-1]])$(key).onclick=()=>show(items[(items.indexOf(r)+step+items.length)%items.length]);
}
function go(k,n,j){$('filter').value='all';options(rs);show(rs.find(r=>r.panel===k&&Number(r.qid.slice(-2))===n&&r.sentence===j))}
for(const [k,n,j,name] of [[1,3,2,'≤40%'],[1,3,4,'Missing bound'],[1,6,2,'Wrong analysis'],[2,9,3,'Two conditions'],[2,11,4,'Wrong dose'],[3,7,4,'Surgery denominator']]){
let b=document.createElement('button');b.textContent=name;b.onclick=()=>go(k,n,j);$('shortcuts').append(b)}
$('qsel').onchange=()=>show(filtered().find(r=>r.qid===$('qsel').value));
$('filter').onchange=()=>{let f=filtered();options(f);show(f[0])};
go(1,3,2);
</script></html>'''


def main():
    ap = ArgumentParser()
    ap.add_argument("--check", action="store_true")
    opts = ap.parse_args()
    questions = read(STOP / "questions.json")
    for q in questions:
        for m in q["misses"]:
            if m.get("history"):
                ex = m.get("example")
                m["history"]["proposals"] = [p for p in m["history"]["proposals"] if ex and p["n"] == ex["event"]]
    payload = json.dumps(dict(qs=questions, rs=read(OUT / "joined.json")),
                         ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    save(ROOT / "report.html", PAGE.replace("DATA_GOES_HERE", payload).encode(), opts.check)


if __name__ == "__main__":
    main()
