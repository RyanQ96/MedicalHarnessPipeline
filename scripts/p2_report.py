"""Standalone W14 B2 explorer. Use python -m scripts.p2_report [--check].

Read sealed generation and finished reviews. Replay only the deterministic
insertion rules against recorded replies. No LLM, server or browser access.
"""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json

from medharness import adjacent_evidence as task
from scripts import p2_blind, p2_run
from scripts.hybrid_blind import READERS, comparison, measures, read
from scripts.p1_report import PAGE as DESIGN, cost


study = p2_blind.evaluator()
RUN = study.ROOT / "run"
POLICIES = p2_run.POLICIES


def index(rows):
    rows = list(rows)
    result = {r["qid"]: r for r in rows}
    if len(result) != len(rows) or set(result) != set(study.QIDS):
        raise ValueError("Unexpected W14 question set")
    return result


def replay(path, menus, pair):
    """Check the actual common opportunity, allowed IDs and insertion position."""
    if p2_run.digest(menus) != pair["menu_sha"] or sorted(pair["order"]) != list(POLICIES):
        raise ValueError("Unexpected menu or policies")
    physical, items = {}, {}
    for key in pair["order"]:
        result = pair["policies"][key]
        events = iter(result["events"])

        def recorded(stage, *_):
            event = next(events)
            if event["stage"] != stage or physical.setdefault(event["sha256"], event) != event:
                raise ValueError("Inconsistent paired request")
            return {} if event["error"] else event["response"]

        gap = task.nominate(path, menus, recorded)
        expected = task.decide(path, menus, gap, key, recorded)
        if (gap != pair["gap"] or next(events, None) is not None
                or any(result[k] != v for k, v in expected.items())
                or result["cost"] != p2_run.cost(result["events"])):
            raise ValueError("Insertion replay mismatch")
        steps = {e["stage"]: dict(response=e.get("response") or {}, error=e.get("error"),
                                  truncated=e["usage"].get("finish") == "length") for e in result["events"]}
        items[key] = dict(**result["decision"], cost=result["cost"], steps=steps)
    cand, source = (items[k]["allowed"] for k in POLICIES)
    extra = bool(set(source) - set(cand))
    flags = dict(menu=bool(menus), additional=any(len(v["options"]) > len(v["original"]) for v in menus.values()),
                 nominated=bool(gap), opportunity=extra, both=bool(cand and extra))
    if (cand != source[:len(cand)] or pair["flags"] != flags or pair["actual"] != p2_run.cost(physical.values())
            or items["CAND"]["steps"].get("anchor") != items["SOURCE"]["steps"].get("anchor")):
        raise ValueError("Shared decision or cost mismatch")
    return dict(items, order=pair["order"], flags=flags, gap=gap, actual=pair["actual"])


def scored(row, path, traces, screen, payloads):
    q = path["qid"]
    result = {}
    for arm in study.ARMS:
        trace, verdict = traces[arm], row["arms"][arm]
        if any(path[k][sid] != entry for k in ("spans", "docs") for sid, entry in trace[k].items()):
            raise ValueError("Cited source changed")
        votes = []
        for name in READERS:
            reader = verdict["readers"][name]
            votes.append(dict(groups=reader["groups"], reasons=reader["reasons"],
                              flags={int(i): text for i, text in reader["flags"].items()}))
        ids = screen["inputs"][arm][q]
        checks = [screen["reviews"][code]["result"] for code in ids]
        rebuilt = measures(q, [payloads[code] for code in ids], checks, votes)
        if any(rebuilt[k] != verdict[k] for k in rebuilt if k != "readers"):
            raise ValueError(f"Scored verdict mismatch for {q} {arm}")
        result[arm] = rebuilt
    return result


def notes():
    file = study.OUT / "insights.json"
    if not file.exists():
        return dict(decision="", notes=[])
    item = read(file)
    if (not isinstance(item.get("decision"), str) or not isinstance(item.get("notes"), list)
            or not all(isinstance(n, str) for n in item["notes"])):
        raise ValueError("Use an English decision and a list of plain text notes")
    return dict(decision=item["decision"], notes=item["notes"])


def data():
    summary = read(study.OUT / "summary.json")
    scores = index(read(study.OUT / "readings.json"))
    paths = index(p2_run.paths())
    gold, traces, _ = study.frozen()
    audit = summary["audit"]
    screen, payloads = study.support(traces, audit["seal"], workers=None)
    if study.digest(screen) != audit["support_hash"]:
        raise ValueError("Citation screen hash mismatch")
    first, repeat = [index(map(json.loads, (RUN / f"{label}.jsonl").read_bytes().splitlines()))
                     for label in ("first", "repeat")]
    if list(first) != list(paths) or list(first) != list(reversed(repeat)):
        raise ValueError("Unexpected repeat order")
    cases = []
    for q in study.QIDS:
        p = paths[q]
        if p["question"] != gold[q]["question"] or p["answer"] != traces[q]["STOP"]["answer"]:
            raise ValueError("Archived question or answer changed")
        for arm in POLICIES:
            if traces[q][arm]["answer"] != first[q]["policies"][arm]["answer"]:
                raise ValueError("Different answer reached the judges")
        for item in study.PAIRS:
            x, y = item.split("-")
            same = traces[q][x]["answer"] == traces[q][y]["answer"]
            if same != (scores[q]["mask"][x] == scores[q]["mask"][y]):
                raise ValueError("Identical answer grouping mismatch")
        if first[q]["order"] != list(reversed(repeat[q]["order"])):
            raise ValueError("Unexpected within-pair repeat order")
        menus = task.menus(p)
        lines = p["answer"] + [row for item in menus.values() for row in item["options"].values()]
        ids = {sid for row in lines for sid in row["spans"]}
        spans = {i: {k: p["spans"][i][k] for k in ("key", "text", "view")} for i in sorted(ids)}
        docs = {k: {f: p["docs"][k].get(f) for f in ("title", "authors", "journal", "year", "pmid", "pmcid")}
                for k in sorted({s["key"] for s in spans.values()})}
        cases.append(dict(qid=q, question=p["question"], answer=p["answer"], menus=menus,
                          docs=docs, spans=spans, targets=gold[q]["targets"], base=cost(p["cost"]),
                          scores=scored(scores[q], p, traces[q], screen, payloads),
                          first=replay(p, menus, first[q]), repeat=replay(p, menus, repeat[q])))
    for arm in study.ARMS:
        counts = Counter()
        for case in cases:
            counts.update(case["scores"][arm]["stats"])
        if dict(counts) != summary["all"]["arms"][arm]:
            raise ValueError("Aggregate score mismatch")
    for pair in study.PAIRS:
        for field in ("credited", "grounded"):
            if comparison(scores.values(), pair, field) != summary["all"]["pairs"][pair][field]:
                raise ValueError("Incorrect pair summary")
    return dict(cases=cases, scores=summary["all"], stability=summary["stability"],
                checks=task.CHECKS, insights=notes(),
                reviews=audit["distinct_reviews"], screen_tokens=audit["screen_tokens"])


def component(start, end):
    """Read the P1 template only. A changed boundary fails the standalone build."""
    left = DESIGN.index(start)
    return DESIGN[left:DESIGN.index(end, left)]


PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>MedHarness · Can a result’s own citations fill a gap?</title>
""" + component("<style>", "</style>") + r"""
.anchor{border-left:3px solid #11665e;padding-left:9px;background:#edf6f4}
.sentence:target{outline:3px solid #c08034}
.sentence{scroll-margin-top:18px}
.group a{display:inline-block;padding:1px 5px;margin:1px;background:#edf6f4;border-radius:4px;color:#115753}
.group a.inserted{background:#ffdfa5;color:#73380e;font-weight:700}
.group{margin:.5rem 0}
.facts small{margin-top:.8rem}
.slot{margin:.7rem 0;padding:.65rem;border-radius:8px;background:#fff2df;color:#643813}
.grid article:last-child{border-top:1px solid #d4dfdb}
</style></head><body>
<header><div class="wrap"><div class="eyebrow">MedHarness · SPARK Task 2 · Private P2 study</div>
<h1>Can a result’s own citations fill a gap?</h1>
<p>An answer might already cite a passage that gives a missing result or condition. We tested whether letting
the system insert an exact sentence from that passage improves the answer.</p>
<nav><a href="#context">Context</a><a href="#results">Results</a>
<a href="#explorer">Questions &amp; evidence</a><a href="#repeat">Repeatability</a><a href="#costs">Costs</a></nav>
</div></header>
<main><section id="context"><div class="eyebrow">Context · W14 B2 · Retired development panel</div>
<h2 id="decision"></h2><div id="notes"></div>
<p>Our team wrote the 18 questions and 72 provisional reference facts for development.
We reconstructed the final answers from archived decisions, keeping the original multiple drafts and citations.
The results describe this panel only. They give no official competition score.</p>
<div class="grid">
<div class="box"><b>STOP · Archived answer</b><p>Keep every sentence and citation in the original order.</p></div>
<div class="box"><b>CAND · Checked findings</b><p>Insert one unused, previously checked finding
from the same report immediately after a retained result, called the anchor.</p></div>
<div class="box lead"><b>SOURCE · Additional cited lines</b><p>Keep those choices and also allow a sentence
from the anchor’s own abstract citations. Insert it verbatim with its source line.</p></div>
</div>
<div id="funnel"></div>
<details><summary>What changed in this comparison?</summary>
<p>Each anchor maps to one checked candidate ID. The same wording and ordered citations could pass review more than once.
Of 60 anchors before option screening, 57 had one acceptance, two had two, and one had three.</p>
<p>Qwen3.5-35B saw the full answer, numbered question and all possible options. It nominated an anchor, a request and a missing item.
Both policies saw the same proposal and option text. Only the permitted IDs and corresponding choice schema changed.
A shared nomination can favor a position with only source lines available.</p>
<p>GPT-OSS-20B judged the proposed insertion in context. It checked support, study identity, relevance,
new information and the meaning of the surrounding answer. All five checks had to pass. A quotation can still describe
the wrong population, experiment or time point.</p>
<p>No rewriting, additional retrieval or second choice was allowed. Each answer had a ten-sentence cap.
The historical upstream code differs from the current checkout. We used the archived terminal state and ran the new insertion checks only.</p></details></section>
<section id="results"><div class="eyebrow">First pass · Paired descriptive comparison</div>
<h2>What did both readers credit?</h2>
<p>Two isolated, equally weighted AI readers from the same model family reviewed masked answers.
A grounded target requires each reader to identify a sufficient group of sentences, all fully supported in a separate
Qwen3-30B citation screen. The two readers can use different groups. The answer must state material conditions.
A citation alone cannot supply one.</p>
<div id="metrics"></div>
<h3>Which gains required the inserted sentence?</h3><div id="dependence"></div>
<details><summary>How to interpret the comparison</summary>
<p>Targets with one reader’s credit count as splits. A wrong assignment to a study, arm or outcome is flagged separately from a missing
identity. An answer can gain a target without the insertion appearing in a reader’s sufficient group. Even when a group needs
the insertion, equivalent information elsewhere in the old answer or a change in context can affect the judgment.</p>
<p>An independent test merits discussion if SOURCE adds at least two net grounded targets over STOP and one over CAND,
including a common gain that requires an inserted source line. It must lose no STOP target, add no unsupported sentences,
overreach, any-reader assignment flags or blanks over STOP, repeat at least 17 of 18 answers and stay within 8% added logical tokens.
There is no automatic promotion.</p></details></section>
<section id="explorer"><div class="eyebrow">Question explorer · W14 B2</div>
<h2>Inspect the decision in context</h2>
<p>Choose a question to see its nomination, allowed options, verifier decisions, full answers and provisional references.
The score under each question counts grounded targets out of four.</p>
<div class="runlist" id="questions"></div><div id="case" aria-live="polite"></div></section>
<section id="repeat"><div class="eyebrow">Repeatability</div><h2>Which decisions repeated?</h2>
<p>The second pass reversed the order of questions and policies. Only the first pass counted for answer quality.
The edited subset includes any question with an insertion by that policy on either pass.</p>
<div id="stability"></div></section>
<section id="costs"><div class="eyebrow">Model work</div><h2>Logical cost and physical execution</h2>
<p>Standalone logical costs charge each policy for all its requests. The experiment executed identical requests once
per question and pass, including identical choices or verifier calls. The archived baseline includes historical cache hits.</p>
<div id="accounting"></div>
<p class="muted">Times sum logged model calls and exclude application overhead. Model servers can reuse prefixes.
The repeat, support screen and reader work are separate from first-pass generation.</p></section></main>
<script>
const data=__DATA__;
function render(){
""" + component(" const $=s=>", " const stages=") + component(" function citation(", " function displayAnswer(") + r"""

 const keys=['STOP','CAND','SOURCE'], policies=keys.slice(1),cases=data.cases,count=cases.length
 const scores=data.scores,stats=scores.arms,pairs=scores.pairs
 const title=r=>'Q'+Number(r.qid.slice(-2)), total=f=>cases.reduce((s,r)=>s+f(r),0)
 const sum=(rows,f)=>rows.filter(f).length
 const site=(r,p)=>p.gap?r.menus[p.gap.after]:null
 const insertAt=(r,k,p=r.first)=>k!=='STOP'&&p[k].accepted?site(r,p).pos+1:0
 const answer=(r,k,p=r.first)=>{
    const lines=r.answer.slice(), i=insertAt(r,k,p)
    if(i)lines.splice(i-1,0,site(r,p).options[p[k].choice])
    return lines
 }
 const signature=rows=>JSON.stringify(rows.map(x=>[x.text,x.spans]))
 const different=(r,p=r.first)=>signature(answer(r,'SOURCE',p))!==signature(answer(r,'CAND',p))
 const stable=(r,k)=>signature(answer(r,k))===signature(answer(r,k,r.repeat))
 const facts=(r,k)=>r.scores[k].grounded
 const sufficient=(r,k,j)=>Object.values(r.scores[k].readers).map(reader=>
     reader.groups[j].filter(group=>group.every(n=>r.scores[k].verdicts[n-1].support==='full')))
 const required=(r,k,j)=>Boolean(insertAt(r,k))&&sufficient(r,k,j).every(groups=>
     groups.length>0&&groups.every(group=>group.includes(insertAt(r,k))))
 const added=(r,k,b)=>facts(r,k).filter(id=>!facts(r,b).includes(id))
 const gains=(k,b)=>cases.flatMap(r=>added(r,k,b).map(id=>({id,r,uses:required(r,k,Number(id.split('.n')[1])-1)})))
 const utility=pairs['SOURCE-STOP'].grounded,increment=pairs['SOURCE-CAND'].grounded
 $('#decision').textContent=data.insights.decision||`SOURCE grounded ${stats.SOURCE.grounded} of ${stats.SOURCE.facts} targets. Net change of ${delta(utility.delta)} against STOP and ${delta(increment.delta)} against CAND.`
 $('#notes').innerHTML=data.insights.notes.map(s=>`<div class="note">${escape(s)}</div>`).join('')
 const has=(r,k)=>r.first.flags[k],opportunities=cases.filter(r=>has(r,'opportunity'))
 const both=opportunities.filter(r=>has(r,'both')), sourceOnly=opportunities.filter(r=>!has(r,'both'))
 const menu=cases.flatMap(r=>Object.values(r.menus))
 const rows=menu.reduce((n,m)=>n+Object.keys(m.options).length-m.original.length,0)
 const candidates=menu.reduce((n,m)=>n+m.original.length,0)
 const subset=(label,x)=>[label,x.length,...policies.map(k=>sum(x,r=>r.first[k].accepted)),
    sum(x,r=>r.first.SOURCE.kind==='source'),sum(x,r=>r.first.SOURCE.accepted&&r.first.SOURCE.kind==='source'),
    sum(x,r=>different(r))]
 const sourceCalls=cases.filter(r=>r.first.SOURCE.steps.choose)
 const cut=sourceCalls.filter(r=>r.first.SOURCE.steps.choose.truncated)
 const displaced=both.filter(r=>r.first.CAND.choice&&r.first.CAND.choice!==r.first.SOURCE.choice)
 $('#funnel').innerHTML=cards([...keys.map(k=>[ratio(stats[k].grounded,stats[k].facts),k+' grounded targets']),
   [ratio(opportunities.length,count),'Paired opportunities']])+
   (cut.length?`<div class="note"><b>${cut.length} of ${sourceCalls.length} SOURCE selection calls hit the output limit.</b>
    The answers stayed unchanged on those questions. The calls ended before the system could make a complete choice.
    <small>${cut.map(title).join(', ')}</small></div>`:'')+
   `<p>${menu.length} possible insertion sites on ${sum(cases,r=>has(r,'menu'))} questions offered ${candidates} checked candidate choices and ${rows} abstract lines.
   Counts include repeated passages at different sites. ${sum(cases,r=>has(r,'additional'))} questions had an extra line somewhere.
   ${sum(cases,r=>has(r,'nominated'))} questions received a valid common nomination.</p>`+
   `<p>A <b>paired opportunity</b> requires an additional authorized line at the nominated site. Of ${opportunities.length} opportunities,
   ${both.length} also offered a checked candidate and ${sourceOnly.length} offered lines alone.</p>`+
   table(['First pass','Questions','CAND inserted','SOURCE inserted','Line chosen','Line inserted','Different answers'],[
      subset('All questions',cases),subset('Paired opportunities',opportunities),subset('↳ Candidates and lines',both),subset('↳ Lines only',sourceOnly)])+
   `<small>Line counts refer to SOURCE. Answer differences compare CAND with SOURCE. On sites with both option types,
    SOURCE did not return the same choice as CAND in ${displaced.length} cases${displaced.length?' ('+displaced.map(title).join(', ')+')':''}.
    Of these, ${displaced.filter(r=>r.first.SOURCE.steps.choose?.truncated).length} ended at the SOURCE output limit.</small>`
 function dependence(){
   const rows=Object.keys(pairs).map(name=>{
     const [a,b]=name.split('-'),g=gains(a,b),needed=g.filter(x=>x.uses)
     return [name,g.length,needed.length,needed.filter(x=>x.r.first[a].kind==='source').length,
       needed.map(x=>x.id).join(', ')||'—']
   })
   const joint=gains('SOURCE','STOP').filter(x=>!facts(x.r,'CAND').includes(x.id)&&x.uses&&x.r.first.SOURCE.kind==='source')
   return `<p>A gain passes this test only if every fully supported sufficient group from each reader uses the insertion.
     ${joint.length} targets met the test for an inserted source line and gained credit against both alternatives${joint.length?' ('+joint.map(x=>x.id).join(', ')+')':''}.</p>`+
   table(['Pair','Grounded gains','Insertion required','Source line required','Targets requiring insertion'],rows)
 }
 $('#dependence').innerHTML=dependence()

""" + component(" $('#metrics').innerHTML=", " function stability()") + r"""

 function repeatability(){
   const action=(p,k)=>[p.gap?.after||'',p[k].choice||'',p[k].stage].join('/')
   const rows=policies.map(k=>{
     const subset=cases.filter(r=>r.first[k].accepted||r.repeat[k].accepted)
     const sameAction=r=>action(r.first,k)===action(r.repeat,k)
     const sameAnswer=r=>stable(r,k)
     return [k,sum(cases,r=>r.first[k].accepted),sum(cases,r=>r.repeat[k].accepted),
       rate(sum(cases,sameAction),count),rate(sum(cases,sameAnswer),count),
       ratio(sum(subset,sameAction),subset.length),ratio(sum(subset,sameAnswer),subset.length),
       subset.map(r=>title(r)+(sameAnswer(r)?'':'*')).join(', ')||'None']
   })
   const flags=pass=>[pass,...['nominated','opportunity','both'].map(k=>sum(cases,r=>r[pass].flags[k])),
     sum(cases,r=>different(r,r[pass]))]
   const stableGaps=sum(cases,r=>r.first.gap&&r.repeat.gap&&r.first.gap.id===r.repeat.gap.id)
   return table(['Path','Edits · first','Edits · repeat','Same action · all','Same answer · all',
     'Same action · edited','Same answer · edited','Edited subset · * answer differed'],rows)+
     `<small>Action agreement requires the same anchor, selected ID and final decision stage. Exact answer agreement compares ordered sentences and citations.
     A dash marks an empty subset. Repeated decisions to stop provide no evidence about successful insertion.</small>`+
     table(['Pass','Nominations','Paired opportunities','Both option types','Different answers'],[flags('first'),flags('repeat')])+
     `<p>${stableGaps} of ${count} questions had the same valid gap ID on both passes. The ID covers anchor, request and missing-item wording.
     ${utility.gained?`${sum(gains('SOURCE','STOP'),x=>!stable(x.r,'SOURCE'))} of ${utility.gained} SOURCE gains over STOP occurred on answers that differed on repeat.`:'SOURCE gained no additional grounded targets over STOP.'}</p>
     <p>One question was independently remasked for each reader. ${Object.values(data.stability)
       .map((v,i)=>`Reader ${i+1} changed ${v.changed} of ${v.facts} target decisions.`).join(' ')} These decisions were excluded from scoring.</p>`
 }
 $('#stability').innerHTML=repeatability()
 function costs(){
   const calls=total(r=>r.base.calls),tokens=total(r=>r.base.tokens)
   const standalone=[['STOP',num(calls),num(tokens),'0%'],...policies.map(k=>{
     const extra=total(r=>r.first[k].cost.tokens)
     return [k,num(calls+total(r=>r.first[k].cost.calls)),num(tokens+extra),(100*extra/tokens).toFixed(2)+'%']
   })]
   const costs=['first','repeat'].flatMap(pass=>{
     const add=f=>['calls','tokens','model_seconds'].map(field=>total(r=>f(r[pass])[field]))
     const logical=policies.map(k=>add(p=>p[k].cost)), physical=add(p=>p.actual)
     const shared=physical.map((v,i)=>logical[0][i]+logical[1][i]-v)
     const row=(name,v)=>[pass+' · '+name,num(v[0]),num(v[1]),v[2].toFixed(2)+' s']
     return [row('CAND logical extra',logical[0]),row('SOURCE logical extra',logical[1]),row('Reuse savings',shared),row('Physical pair',physical)]
   })
   return table(['Path','Total logical calls','Total logical tokens','Token overhead'],standalone)+
     table(['Stage','Calls','Tokens','Summed model time'],[...costs,['Support screening',num(data.reviews),num(data.screen_tokens),'Unrecorded']])+
     `<small>The physical pair uses both logical extras minus reused requests. Logged times are rounded per question.</small>`
 }
 $('#accounting').innerHTML=costs()
 const stages={no_anchor:'No eligible site',no_nomination:'No valid nomination',no_option:'No permitted choice',stop:'Chooser stopped',
   rejected:'Verifier rejected',incomplete_choice:'Incomplete choice',incomplete_check:'Incomplete verification',insert:'Inserted'}
 const tests={supported:'Supported',same_study:'Same study',requested:'Requested',new_information:'New information',context_preserved:'Context preserved'}
 function check(pair,k){
   const p=pair[k], {choose,check}=p.steps
   const outcome=tag(stages[p.stage]||p.stage,p.accepted?'good':'')
   const text=step=>step?`${step.truncated?tag('Output limit reached','bad'):step.error?tag('Incomplete','bad'):''}<p>${escape(step.response.reason)}</p>`:''
   const flags=check?data.checks.map(key=>{
     const v=check.response[key]
     return tag(tests[key]+' · '+(v===true?'yes':v===false?'no':'unknown'),v===true?'good':'bad')
   }).join(''):''
   return `<div class="box"><b>${k}</b> ${outcome}
     <p>Permitted IDs · ${escape(p.allowed.join(', ')||'None')}</p>
     <h4>Choice · ${escape(p.choice||choose?.response?.choice||'None')}</h4>${text(choose)}
     ${check?`<h4>Verifier</h4>${flags}${text(check)}`:'<p>No verifier call.</p>'}
     <small>${p.cost.calls} logical calls · ${num(p.cost.tokens)} tokens</small></div>`
 }
 function options(r,item,pair){
   return Object.entries(item.options).map(([id,row])=>{
     const selected=pair?policies.filter(k=>pair[k].choice===id):[]
     const label=item.original.includes(id)?'CAND and SOURCE · Checked finding':'SOURCE only · Cited line'
     const status=selected.map(k=>`${k} ${pair[k].accepted?'inserted':'selected'}`).join(' · ')
     return details(`${id} · ${label}${status?' · '+status:''}`,`<p>${escape(row.text)}</p>`+citation(r,row),Boolean(selected.length))
   }).join('')
 }
 function nomination(r,p){
   const g=p.gap, item=site(r,p), anchor=p.CAND.steps.anchor
   const head=`<div class="chips">${tag(different(r,p)?'Different answers':'CAND and SOURCE identical')}${tag('Order · '+p.order.join(' → '))}
      ${tag(p.flags.both?'Both option types':p.flags.opportunity?'Source lines only':p.flags.nominated?'No added lines':'No paired opportunity')}</div>`
   let focus=''
   if(item){
      const current=r.answer[item.pos-1],after=r.answer[item.pos]
      focus=`<h4>${escape(g.request)} · ${escape(g.request_text)}</h4>
      <p>Proposed gap · ${escape(g.missing)}</p><small>Gap ID · ${escape(g.id)}</small>
      <div class="anchor sentence">${tag('Anchor '+g.after)}${tag('Original '+item.cid)}<p>${escape(current.text)}</p>
       ${citation(r,current)}</div>
      <div class="slot">An accepted insertion becomes S${item.pos+1}, immediately after ${escape(g.after)}.</div>
      ${after?`<p><b>Original next sentence · S${item.pos+1}</b></p><p>${escape(after.text)}</p>${citation(r,after)}`:
        '<small>The anchor was the last sentence.</small>'}
      <h4>Available choices at ${escape(g.after)}</h4>${options(r,item,p)}`
   }else if(anchor){
      focus=`<p>${anchor.error||anchor.truncated?'The anchor call was incomplete.':anchor.response.after==='STOP'?'The nominator stopped.':'No valid nomination was recorded.'}</p>`
   }else focus='<p>No position had a permitted option. The nominator did not run.</p>'
   return head+focus+`<div class="pair">${policies.map(k=>check(p,k)).join('')}</div>
    <small>Physical pair · ${p.actual.calls} calls · ${num(p.actual.tokens)} tokens</small>`
 }
 function extraSites(r){
   const rows=Object.entries(r.menus).filter(([id])=>id!==r.first.gap?.after)
   if(!rows.length)return ''
   return details(`Other possible insertion sites · ${rows.length}`,rows.map(([id,item])=>
     details(`${id} · ${r.answer[item.pos-1].text}`,options(r,item,null))).join(''))
 }

 function fullAnswer(r,k){
   const s=r.scores[k], a=s.stats, insertion=insertAt(r,k)
   const html=answer(r,k).map((line,i)=>{
      const n=i+1,v=s.verdicts[i],extra=n===insertion
      const isAnchor=site(r,r.first)?.pos===n
      const original=n-(insertion&&n>insertion?1:0)
      const flags=Object.values(s.readers).map((reader,j)=>{
         const reason=reader.flags[n]
         return reason?`<p class="note">Reader ${j+1} assignment flag · ${escape(reason)}</p>`:''
      }).join('')
      return `<div id="${k}-S${n}" class="sentence${extra?' add':isAnchor?' anchor':''}">
         ${tag('S'+n)}${tag(v.support,v.support==='full'?'good':'bad')}${v.overreach?tag('Overreach','bad'):''}
         ${isAnchor?tag('Anchor'):extra?tag('Inserted '+r.first[k].choice,'bad'):original!==n?tag('STOP S'+original):''}
         <p>${escape(line.text)}</p>${flags}${details('Support judgment',`<p>${escape(v.reason)}</p>`,extra||v.support!=='full')}
         ${citation(r,line,v)}</div>`
   }).join('')
   return `<article class="answer"><b>${k}</b> ${tag(k==='STOP'?'Archive':insertion?'Inserted S'+insertion:'Identical to STOP')}
    <p>${ratio(a.grounded,a.facts)} grounded · ${ratio(a.supported,a.sentences)} full</p>${html||'<p>No answer.</p>'}</article>`
 }
 function target(r,t,j){
   const id=r.qid+'.n'+(j+1)
   const panels=keys.map(k=>{
      const s=r.scores[k],credited=s.grounded.includes(id)
      const label=credited?'Grounded':s.credited.includes(id)?'Joint credit only':s.split.includes(id)?'Split':'No credit'
      const issue=required(r,k,j)?tag('Requires insertion','bad'):''
      const votes=Object.values(s.readers).map((reader,i)=>{
         const groups=reader.groups[j].map(group=>{
           const links=group.map(n=>`<a href="#${k}-S${n}" class="${n===insertAt(r,k)?'inserted':''}">S${n}</a>`).join(' + ')
           const full=group.every(n=>s.verdicts[n-1].support==='full')
           return `<div class="group">${links} · ${full?'All full':'Below full'}</div>`
         }).join('')
         return `<small>Reader ${i+1}</small>${groups||'No sufficient group'}<p>${escape(reader.reasons[j])}</p>`
      }).join('')
      return `<div><b>${k}</b> ${tag(label,credited?'good':'')}${issue}${votes}</div>`
   }).join('')
   const variants=keys.filter(k=>facts(r,k).includes(id))
   return details(`T${j+1} · ${t}`,`<small>Grounded in · ${variants.join(', ')||'No path'}</small><div class="grid">${panels}</div>`,
     variants.length>0&&variants.length<keys.length)
 }
 function openCase(r){
   $$('[data-qid]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.qid===r.qid)))
   $('#case').innerHTML=`<h3>${escape(r.qid)} · W14 B2</h3><p>${escape(r.question)}</p>
   <div class="chips"><button data-open="nomination">Nomination</button><button data-open="answers">Full answers</button>
      <button data-open="references">Reference facts</button></div>
   <h3 id="nomination">Shared proposal and decisions</h3>${nomination(r,r.first)}${extraSites(r)}
   ${details('Repeat decisions · '+policies.map(k=>k+(stable(r,k)?' repeated':' changed')).join(' · '),nomination(r,r.repeat))}
   <h3 id="answers">Complete answers and citations</h3>
   <p class="muted">Sentence IDs follow the displayed order within each answer. Teal highlights the anchor.
   Gold marks the inserted sentence. Later IDs shift by one when an insertion occurs.</p>
   <div class="grid">${keys.map(k=>fullAnswer(r,k)).join('')}</div>
   <h3 id="references">Team-authored reference facts and reader groups</h3>
   <p>Follow sentence links to each answer. Gold links identify the insertion. Readers could cite different groups.
     Their explanations may refer to multiple variants of the same question.</p>
   <div class="facts">${r.targets.map((t,i)=>target(r,t,i)).join('')}</div>`
   $$('[data-open]').forEach(b=>b.onclick=()=>$('#'+b.dataset.open).scrollIntoView())
 }
 $('#questions').innerHTML=cases.map(r=>{
   const p=r.first
   const text=different(r)?'Answers differ':p.CAND.accepted?'Both inserted':p.gap?'No insertion':p.flags.menu?'No nomination':'No site'
   return `<button data-qid="${r.qid}">${title(r)} · ${text}<small>${keys.map(k=>k+' '+r.scores[k].stats.grounded).join(' · ')}</small></button>`
 }).join('')
 $$('[data-qid]').forEach(b=>b.onclick=()=>openCase(cases.find(r=>r.qid===b.dataset.qid)))
 openCase(cases.find(r=>r.qid==='W14_EXT_09')||cases.find(r=>different(r))||opportunities[0]||cases.find(r=>r.first.gap)||cases[0])
}
render()
</script></body></html>"""


def build():
    payload = json.dumps(data(), ensure_ascii=False, separators=(",", ":"))
    safe = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return PAGE.replace("__DATA__", safe)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = study.ROOT / "report.html"
    html = build()
    if args.check:
        if path.read_bytes() != html.encode():
            raise ValueError("Stale P2 report")
    else:
        path.write_bytes(html.encode())
    print(path, sha256(html.encode()).hexdigest())
