"""Build a private, standalone W12 G comparison viewer after both readers finish.

Run python -m scripts.p3_report [--check] from the experiment checkout.
No inference or remote service is used by this renderer.
"""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json

from medharness import bounded_contrast as task
from scripts import p3_blind, p3_run
from scripts.hybrid_blind import READERS, comparison, measures, read
from scripts.p1_report import cost
from scripts.p2_report import component
from scripts.p3_checkpoint import evidence, render_bytes


study = p3_blind.evaluator()
RUN = study.ROOT / "run"
POLICIES = p3_run.POLICIES


def index(rows):
    rows = list(rows)
    result = {r["qid"]: r for r in rows}
    if len(result) != len(rows) or set(result) != set(study.QIDS):
        raise ValueError("Unexpected W12 question set")
    return result


def replay(path, pair):
    """Validate visible rewrites, unchanged exports and exact shared call costs."""
    before = sha256(render_bytes(path, path["answer"])).hexdigest()
    if before != pair["stop_sha"] or sorted(pair["order"]) != sorted(POLICIES):
        raise ValueError("Changed archived export or policy order")
    physical, items = {}, {}
    for arm in pair["order"]:
        record = pair["policies"][arm]
        events = iter(record["events"])

        def reply(stage, *_):
            event = next(events)
            if event["stage"] != stage or physical.setdefault(event["sha256"], event) != event:
                raise ValueError("Recorded request mismatch")
            return {} if event["error"] else event["response"]

        sides = evidence(path, arm == "E")
        outcome = task.run(path, sides, reply)
        if (next(events, None) is not None or record["sides"] != sides
                or any(record[k] != v for k, v in outcome.items())
                or record["cost"] != p3_run.cost(record["events"])):
            raise ValueError("Different comparison at deterministic replay")
        answer = record["answer"]
        visible = task.export_check(path, answer)
        digest = sha256(render_bytes(path, answer)).hexdigest()
        if digest != record["export_sha"] or visible != record["decision"]["accepted"] or visible != (digest != before):
            raise ValueError("Export, comparison or citation mismatch")
        steps = {e["stage"]: dict(response=e.get("response") or {}, error=e.get("error"),
                                  truncated=e["usage"].get("finish") == "length") for e in record["events"]}
        items[arm] = dict(record["decision"], steps=steps, cost=record["cost"], sides=sides,
                          change=answer[-1] if visible else None, digest=digest)
    extra = items["N"]["sides"] != items["E"]["sides"]
    if (pair["actual"] != p3_run.cost(physical.values()) or pair["available"] != bool(path["pair"])
            or pair["extra"] != extra or (not extra and items["N"] != items["E"])):
        raise ValueError("Different evidence availability or paired cost")
    return dict(items, order=pair["order"], stop=before, extra=extra, actual=pair["actual"])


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
        rebuilt["reference_support"], counts = p3_blind.reference_support(trace, checks)
        rebuilt["stats"].update(counts)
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
    paths = index(p3_run.paths())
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
        first_pass = replay(p, first[q])
        second_pass = replay(p, repeat[q])
        exported = task.rendered(p, p["answer"])
        if p["pair"]:
            expected = p["answer"][:-1] + [dict(p["answer"][-1], spans=sum(evidence(p, True), []))]
            if exported != task.rendered(p, expected):
                raise ValueError("Expanded spans changed the article-level export")
        sides = [dict(candidate=k, prior_check=k in p["checked"], number=1 + p["selected"].index(k)) for k in (p["pair"] or [])]
        ids = {sid for row in p["answer"] for sid in row["spans"]}
        spans = {i: {k: p["spans"][i][k] for k in ("key", "text", "view")} for i in sorted(ids)}
        docs = {k: {f: p["docs"][k].get(f) for f in ("title", "authors", "journal", "year", "pmid", "pmcid")}
                for k in sorted({s["key"] for s in spans.values()})}
        refs = exported["references"]
        links = [v[f"sentence{i}"]["supported_citations"] for i, v in enumerate(exported["sentences"], 1)]
        cases.append(dict(qid=q, question=p["question"], answer=p["answer"], endpoints=sides,
                          docs=docs, spans=spans, targets=gold[q]["targets"], base=cost(p["cost"]),
                          scores=scored(scores[q], p, traces[q], screen, payloads), refs=refs, links=links,
                          first=first_pass, repeat=second_pass))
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


PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>MedHarness · Two papers, one comparison</title>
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
<header><div class="wrap"><div class="eyebrow">MedHarness · SPARK Task 2 · Private P3 study</div>
<h1>Can a clearer comparison recover a missing fact?</h1>
<p>Two findings may be correct in isolation while the sentence connecting them leaves out a condition.
We tested whether rewriting just that final comparison improves the existing answer.</p>
<nav><a href="#context">Context</a><a href="#results">Results</a>
<a href="#explorer">Questions &amp; evidence</a><a href="#repeat">Repeatability</a><a href="#costs">Costs</a></nav>
</div></header>
<main><section id="context"><div class="eyebrow">Context · W12 G · Retired development panel</div>
<h2 id="decision"></h2><div id="notes"></div>
<p>Our team wrote all 18 questions and 72 provisional targets for development.
Each path starts from the archived W12 G answer. All questions count, including those with no eligible comparison.
These results describe this panel only. They give no official competition score.</p>
<div class="grid">
<div class="box"><b>STOP · Archived answer</b><p>Keep all original sentences, comparisons and citations.</p></div>
<div class="box"><b>N · Narrow evidence</b><p>Give the writer the question, two retained findings and the lines cited by each finding.</p></div>
<div class="box lead"><b>E · Expanded evidence</b><p>For each side, also include non-title passages from the same paper already cited by other retained findings.</p></div>
</div>
<div id="funnel"></div>
<p><b>E versus STOP</b> tests the complete rewrite policy. E versus N explores the effect of extra evidence available to both the writer and verifier.</p>
<details><summary>What stayed fixed?</summary>
<p>The writer never saw the original comparison or the rest of the answer. It could suggest one sentence connecting the two findings,
or decline. The verifier saw the evidence, focus findings, draft and relation without the question. It checked each paper’s support, preservation of both findings, clear attribution and the validity of the relation.
A failed check kept the archived answer intact.</p>
<p>Only 13 of the 18 endpoint findings exactly matched earlier accepted study or report checks. Six pairs had two matches. The exported article order, passage collections and reference numbers remain identical. E can pass more existing lines to the last sentence’s
verification. The citation screen evaluates those local lines, so its evidence may differ even though the exported reference list stays fixed.</p>
</details></section>
<section id="results"><div class="eyebrow">First pass · Paired comparison</div>
<h2>Did the answers cover more of the requested facts?</h2>
<p>Two isolated AI readers from the same model family judged newly masked answers. Each reader must identify at least one sufficient group
of fully supported sentences for a target to count as grounded. They may use different groups. A citation alone cannot supply a missing condition.
A split means that only one reader credited a target.</p>
<small>“Answers changed” below compares sentence text and ordered local citations. We count visible export changes separately.</small><div id="metrics"></div>
<h3>What did each paper contribute?</h3>
<p>The separate citation screen scores each sentence against its own excerpts. Each cited paper counts once per sentence,
regardless of how many lines it supplied. A full sentence can still have a citation that contributes nothing.</p>
<div id="contribution"></div>
<div id="movement"></div><details><summary>What would justify a replication?</summary>
<p>E must gain at least two net grounded targets over STOP and lose none. At least one gain must require the new comparison for both readers.
The original scientific message must survive manual review. Unsupported sentences, any-reader assignment flags, overreach and blanks cannot increase.
The number of fully supported multi-paper sentences with all papers contributing must at least match STOP.</p>
<p>At least 15 of 18 E exports must repeat exactly, including at least two thirds of the edited subset.
Standalone token overhead must stay within 8%. The exploratory comparisons cannot change the decision.</p></details>
</section>
<section id="explorer"><div class="eyebrow">Question explorer · W12 G</div>
<h2>Compare the final sentences</h2>
<p>Select a question to see the original answer, the two possible rewrites, and the lines available to each side.
The numbers show grounded targets out of four.</p>
<div class="runlist" id="questions"></div><div id="case" aria-live="polite"></div></section>
<section id="repeat"><div class="eyebrow">Repeatability</div><h2>Did the exact answer repeat?</h2>
<p>The second pass reversed question and policy order. Only first-pass answers counted toward quality.
The edited subset includes questions with an accepted rewrite by that policy on either pass.</p>
<div id="stability"></div></section>
<section id="costs"><div class="eyebrow">Model work</div><h2>Cost of rewriting</h2>
<p>Logical costs charge each policy for all its calls. Physical costs count each identical request once per question and pass.
The archived cost is included in standalone totals. It required no new generation.</p>
<div id="accounting"></div><p class="muted">Summed model times exclude application overhead and can reflect server prefix reuse.
The repeat, support screen and reader work are separate from first-pass generation.</p></section></main>
<script>
const data=__DATA__;
function render(){
""" + component(" const $=s=>", " const stages=") + component(" function citation(", " function displayAnswer(") + r"""

 const keys=['STOP','N','E'],policies=keys.slice(1),cases=data.cases,count=cases.length
 const scores=data.scores,stats=scores.arms,pairs=scores.pairs
 const title=r=>'Q'+Number(r.qid.slice(-2)), total=f=>cases.reduce((s,r)=>s+f(r),0)
 const n=(rows,f)=>rows.filter(f).length
 const available=cases.filter(r=>r.endpoints.length===2),expanded=available.filter(r=>r.first.extra)
 const diff=r=>r.first.N.digest!==r.first.E.digest
 const identical=(r,k)=>r.first[k].digest===r.repeat[k].digest
 const hasRewrite=(r,k)=>k!=='STOP'&&r.first[k].accepted
 const final=(r,k,p=r.first)=>k!=='STOP'&&p[k].change||r.answer.at(-1)
 const facts=(r,k)=>r.scores[k].grounded
 const groups=(r,k,j)=>Object.values(r.scores[k].readers).map(reader=>
    reader.groups[j].filter(group=>group.every(i=>r.scores[k].verdicts[i-1].support==='full')))
 const required=(r,k,j)=>hasRewrite(r,k)&&groups(r,k,j).every(gs=>gs.length&&gs.every(g=>g.includes(r.answer.length)))
 const archiving=(r,k,p=r.first)=>p[k].accepted?'Rewritten':'Kept'
 const describe=(k)=>k==='STOP'?'STOP · Archive':k==='N'?'N · Narrow':'E · Expanded'
 const headline=`E grounded ${stats.E.grounded} of ${stats.E.facts} targets, a net change of ${delta(pairs['E-STOP'].grounded.delta)} against STOP.`
 $('#decision').textContent=data.insights.decision||headline
 $('#notes').innerHTML=data.insights.notes.map(s=>`<div class="note">${escape(s)}</div>`).join('')
 $('#funnel').innerHTML=cards([...keys.map(k=>[ratio(stats[k].grounded,stats[k].facts),k+' grounded targets']),
    [ratio(n(cases,r=>r.first.E.accepted),count),'E rewrites accepted']])+
    `<p>${available.length} questions had an eligible comparison between two papers.
    ${expanded.length} had additional passages for E. When N and E had identical inputs, the same requests were run once.</p>`+
    table(['Questions','Count','N rewritten','E rewritten','Different exports · E vs N'],
       [['All',cases],['Eligible pair',available],['Extra passages',expanded]].map(([label,rows])=>
        [label,rows.length,n(rows,r=>r.first.N.accepted),n(rows,r=>r.first.E.accepted),n(rows,diff)]))

""" + component(" $('#metrics').innerHTML=", " function stability()") + r"""

 const digest=(r,k)=>k==='STOP'?r.first.stop:r.first[k].digest
 const sameFile=(r,k,b)=>digest(r,k)===digest(r,b)
 const casesLabel=rows=>rows.map(title).join(', ')||'None'
 const matchLocal=(r,k,b)=>JSON.stringify(final(r,k)?.spans)===JSON.stringify(final(r,b)?.spans)
 const isolated=cases.filter(r=>sameFile(r,'E','N')&&!matchLocal(r,'E','N'))
 const extra=total(r=>r.first.E.sides.flat().length-r.first.N.sides.flat().length)
 const numTitles=total(r=>n(r.first.N.sides.flat(),id=>r.spans[id].view==='title'))
 $('#funnel').insertAdjacentHTML('beforeend',`<p>N provided ${total(r=>r.first.N.sides.flat().length)} passages including ${numTitles} titles.
 E added ${extra} passages. ${isolated.length} cases had identical exported answers for E and N with different local excerpts${isolated.length?' ('+casesLabel(isolated)+')':''}.</p>`)
 const outside=cases.flatMap(r=>r.scores.STOP.reference_support.flatMap(v=>
    Object.keys(v.refs).length>1&&!(r.endpoints.length&&v.sentence===r.answer.length)?[title(r)+' S'+v.sentence]:[]))
 $('#contribution').innerHTML=`<p>Each path includes ${stats.STOP.multi_sentences} multi-paper sentences.
   Only ${available.length} had a pair of archived findings eligible for the rewrite.
   ${outside.length?outside.join(', ')+' stayed fixed across all three paths.':''}</p>`+
   table(['Scope · Full support with every paper contributing',...keys],[
    ['All multi-paper sentences',...keys.map(k=>ratio(stats[k].multi_all_contributing_full,stats[k].multi_sentences))],
    ['Eligible comparisons only',...keys.map(k=>ratio(n(available,r=>r.scores[k].reference_support.at(-1).all_contributing_full),available.length))]
   ])+table(['Path','Contributing paper links','Full with all papers','Multi-paper links contributing','Full with all papers · multi only'],keys.map(k=>{
   const t=stats[k]
   return [k,ratio(t.contributing_links,t.reference_links),ratio(t.all_contributing_full,t.sentences),
     ratio(t.multi_contributing_links,t.multi_reference_links),ratio(t.multi_all_contributing_full,t.multi_sentences)]
 }))
 function movements(){
   const rows=Object.entries(pairs).map(([id,result])=>{
     const [k,b]=id.split('-')
     const gains=result.grounded.by_question.flatMap(q=>q.gained.map(t=>[cases.find(r=>r.qid===q.qid),t]))
     const dependent=gains.filter(([r,t])=>required(r,k,Number(t.split('.n')[1])-1))
     const labels=list=>list.map(([,t])=>t).join(', ')||'—'
     const equal=gains.filter(([r])=>sameFile(r,k,b))
     return [id,n(cases,r=>!sameFile(r,k,b)),labels(gains),result.grounded.by_question.flatMap(q=>q.lost).join(', ')||'—',
       labels(dependent),labels(equal)]
   })
   return `<h3>Did a gain require the rewritten comparison?</h3>
     <p>A target requires the rewrite if every fully supported sufficient group from each reader uses the rewritten sentence.
     A score difference with identical exports offers no evidence of an improved submitted answer.</p>`+
     table(['Comparison','Exports changed','Gained','Lost','Require rewrite','Gained with same export'],rows)
 }
 $('#movement').innerHTML=movements()
 function repeatability(){
   const summary=policies.map(k=>{
     const edits=cases.filter(r=>r.first[k].accepted||r.repeat[k].accepted)
     const same=r=>identical(r,k)
     const sameAction=r=>r.first[k].stage===r.repeat[k].stage
     return [k,n(cases,r=>r.first[k].accepted),n(cases,r=>r.repeat[k].accepted),rate(n(cases,same),count),
       rate(n(edits,same),edits.length),rate(n(available,sameAction),available.length),casesLabel(edits.filter(r=>!same(r)))]
   })
   const stops=['first','repeat'].flatMap(pass=>policies.map(k=>{
      const countStage=stage=>n(available,r=>r[pass][k].stage===stage)
      const cut=stage=>n(available,r=>r[pass][k].steps[stage]?.truncated)
      return [pass,k,countStage('rewrite'),countStage('abstain'),countStage('rejected'),
        countStage('invalid_form')+countStage('unresolved_report_date')+countStage('unchanged_or_duplicate'),
        countStage('incomplete_write')+countStage('incomplete_check'),cut('write'),cut('check')]
   }))
   return table(['Path','First edits','Repeat edits','Exact export · all','Exact export · edited','Same decision stage · eligible','Unstable edits'],summary)+
     `<small>Exact export agreement compares complete serialized answers. A repeated stop does not test the stability of a rewrite.
     An empty subset is shown as a dash.</small>
     <h3>What happened on the ${available.length} eligible comparisons?</h3>`+
     table(['Pass','Path','Rewritten','Declined','Failed check','Other veto','Incomplete','Writer cut short','Verifier cut short'],stops)+
     `<p>Other vetoes include an invalid sentence, duplicate wording or unresolved publication date.
      Truncated calls overlap with incomplete decisions and are shown separately.</p>
      <p>One question was remasked for each reader as a separate consistency check. ${Object.values(data.stability)
       .map((v,i)=>`Reader ${i+1} changed ${v.changed} of ${v.facts} target decisions.`).join(' ')}</p>`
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
     return [row('N logical extra',logical[0]),row('E logical extra',logical[1]),row('Reuse savings',shared),row('Physical pair',physical)]
   })
   return table(['Path','Total logical calls','Total logical tokens','Token overhead'],standalone)+
     table(['Stage','Calls','Tokens','Summed model time'],[...costs,['Support screening',num(data.reviews),num(data.screen_tokens),'Unrecorded']])+
     `<small>The physical pair uses both logical extras minus reused requests. Logged times are rounded per question.</small>`
 }
 $('#accounting').innerHTML=costs()

 const statuses={no_comparison:'No eligible comparison',incomplete_write:'Incomplete draft',abstain:'Writer declined',
   invalid_form:'Invalid sentence',unchanged_or_duplicate:'Duplicate wording',unresolved_report_date:'Report date unresolved',
   incomplete_check:'Incomplete verification',rejected:'Verifier rejected',rewrite:'Rewritten'}
 const tests={left_supported:'Left supported',right_supported:'Right supported',both_findings_preserved:'Both findings preserved',
   clear_attribution:'Clear attribution',relation_valid:'Valid relation'}
 function procedure(p,k,repeat=false){
   const step=p[k],{write,check}=step.steps
   if(!write)return '<small>No model call.</small>'
   const line=write.response.text
   const tags=check?data.checks.map(test=>{
     const v=check.response[test]
     return tag(tests[test]+' · '+(v===true?'yes':v===false?'no':'unknown'),v===true?'good':'bad')
   }).join(''):'<small>No verifier call.</small>'
   return `<div class="item">${tag(statuses[step.stage],step.accepted?'good':'')}
     ${write.response.kind?tag('Draft · '+write.response.kind):''}
     ${write.truncated?tag('Writer output limit','bad'):''}${check?.truncated?tag('Verifier output limit','bad'):''}
     ${line&&(repeat||!step.accepted)?`<small>${step.accepted?'Accepted repeat':'Unused draft'}</small><blockquote>${escape(line)}</blockquote>`:''}
     <div class="sub">${tags}</div>
     <small>${step.cost.calls} logical calls · ${num(step.cost.tokens)} tokens</small></div>`
 }
 function flags(r,j,arms){
   return arms.map(k=>Object.values(r.scores[k].readers).map((reader,i)=>{
     const message=reader.flags[j+1]
     return message?`<p class="note">${k} · Reader ${i+1} assignment flag · ${escape(message)}</p>`:''
   }).join('')).join('')
 }
 function judged(r,row,j,k,shared){
   const s=r.scores[k],v=s.verdicts[j],refs=s.reference_support[j].refs
   const tags=Object.entries(refs).map(([id,ref])=>
      tag(`${id} · PMID ${r.docs[ref.key].pmid||ref.key} · ${ref.contributes?'contributes':'no contribution'}`,ref.contributes?'':'bad')).join('')
   const source=r.links[j].map(id=>'['+id+']').join(' ')
   return `<div class="sentence${!shared&&hasRewrite(r,k)?' add':''}" id="${shared?'all':k}-S${j+1}">
     ${tag('S'+(j+1))}${tag(v.support,v.support==='full'?'good':'bad')}${v.overreach?tag('Overreach','bad'):''}
     <p>${escape(row.text)} <b>${escape(source)}</b></p>${tags}
     ${flags(r,j,shared?keys:[k])}${details('Citation screen',`<p>${escape(v.reason)}</p>`,!shared&&v.support!=='full')}
     ${citation(r,row,v)}</div>`
 }
 function referenceNumber(r,id){
   const i=r.answer.findIndex(row=>row.spans.includes(id))
   const keys=[...new Set(r.answer[i].spans.map(sid=>r.spans[sid].key))]
   return r.links[i][keys.indexOf(r.spans[id].key)]
 }
 function comparisons(r){
   if(!r.endpoints.length)return `<p class="box">The archive had no eligible final comparison. N and E kept the complete STOP answer with no model calls.</p>`
   const revised=r.first.E.accepted&&r.first.extra
   const more=r.first.E.sides.flat().filter(id=>!r.first.N.sides.flat().includes(id))
   const local=revised?`<div class="box"><b>Local evidence and exported references</b>
     <p>E attached ${more.length} additional passages to the final comparison.
     The exported reference list already contained each passage. Only the wording changed in the export.</p>
     ${more.map(id=>{
       const prior=r.answer.slice(0,-1).flatMap((row,j)=>row.spans.includes(id)?['S'+(j+1)]:[])
       return `<div class="item"><code>${escape(id)}</code>
         <small>${prior.join(', ')} → pooled reference [${escape(referenceNumber(r,id))}] → E comparison S${r.answer.length}</small>
         <p>${escape(r.spans[id].text)}</p></div>`
     }).join('')}</div>`:''
   return local+`<div class="grid">`+keys.map(k=>`<article class="answer"><b>${describe(k)}</b>
     ${k==='STOP'?'':tag(archiving(r,k))}
     ${judged(r,final(r,k),r.answer.length-1,k,false)}
     ${k==='STOP'?'<small>The writer never saw this archived sentence.</small>':procedure(r.first,k)}</article>`).join('')+`</div>
     <small>Brackets show exported article numbers. The r1 and r2 labels follow the order of papers in the local citation screen.</small>`
 }
 function endpoint(r,i){
    const focus=r.endpoints[i],s=r.answer[focus.number-1]
    const original=r.first.N.sides[i],extra=r.first.E.sides[i].slice(original.length)
    const passage=id=>{
      const sp=r.spans[id],where=r.answer.slice(0,-1).flatMap((row,j)=>row.spans.includes(id)?['S'+(j+1)]:[])
      return `<div class="item"><code>${escape(id)}</code>${tag(sp.view)}<p>${escape(sp.text)}</p>
        <small>Already cited by ${where.join(', ')} · Pooled reference [${escape(referenceNumber(r,id))}]</small></div>`
    }
    const doc=r.docs[r.spans[original[0]].key]
    return `<div class="box"><h4>${i?'Right':'Left'} finding · S${focus.number} · ${escape(focus.candidate)}</h4>
       ${tag(focus.prior_check?'Exact earlier check':'No exact earlier check')}
       <blockquote>${escape(s.text)}</blockquote><small>${escape(doc.title)} · PMID ${escape(doc.pmid)}</small>
       ${details(`Lines in N and E · ${original.length}`,original.map(passage).join(''))}
       ${extra.length?details(`Additional lines in E · ${extra.length}`,extra.map(passage).join(''),true):
       '<p>No extra lines in E.</p>'}</div>`
 }
 function sources(r){
   const common=r.endpoints.length?r.answer.slice(0,-1):r.answer
   const prior=common.map((row,j)=>judged(r,row,j,'STOP',true)).join('')
   const refs=r.refs.map(ref=>`<div class="item"><b>[${escape(ref.reference_id)}] ${escape(ref.record_id)}</b>
        <p>${escape(ref.ref_excerpt)}</p></div>`).join('')
   return (r.endpoints.length?`<h3 id="evidence">What the writer received</h3>
       <p>The writer saw the original question and the two focus findings below. N used only their cited lines.
       E could also use lines already cited elsewhere in the answer for the same PMID.</p>
       <div class="pair">${endpoint(r,0)}${endpoint(r,1)}</div>`:'')+
       `<h3 id="answers">Shared answer text and references</h3>
       <p>${r.endpoints.length?'The earlier sentences below precede each final comparison.':'The complete answer is shared across all three paths.'}
       Citation judgments for identical sentence and excerpt pairs are shared. Reader flags appear under each affected sentence.</p>`+
       details(`Shared sentences · ${common.length}`,prior,!r.endpoints.length)+
       details(`Unchanged exported references · ${r.refs.length}`,
         '<p>The export pools excerpts per article in first-citation order. We checked the complete list, article numbers and inline citation order on both passes.</p>'+refs)
 }
 function repeat(r){
    if(!r.endpoints.length)return ''
    return details('Second pass · '+policies.map(k=>k+(identical(r,k)?' same export':' different export')).join(' · '),
      `<p>Policy order · ${r.repeat.order.join(' → ')}. A rejected or missing rewrite keeps the original final sentence. Repeats were unscored.</p>
       <div class="pair">${policies.map(k=>`<div class="box"><h4>${describe(k)}</h4>${procedure(r.repeat,k,true)}</div>`).join('')}</div>`)
 }
 function target(r,t,j){
   const id=r.qid+'.n'+(j+1)
   const panels=keys.map(k=>{
     const s=r.scores[k],credited=s.grounded.includes(id)
     const label=credited?'Grounded':s.credited.includes(id)?'Joint credit only':s.split.includes(id)?'Split':'No credit'
     const votes=Object.values(s.readers).map((reader,i)=>{
       const groups=reader.groups[j].map(group=>{
         const links=group.map(number=>{
           const last=r.endpoints.length&&number===r.answer.length
           const key=last?k:'all'
           return `<a href="#${key}-S${number}" class="${last&&hasRewrite(r,k)?'inserted':''}">S${number}</a>`
         }).join(' + ')
         const full=group.every(number=>s.verdicts[number-1].support==='full')
         return `<div class="group">${links} · ${full?'All full':'Below full'}</div>`
       }).join('')
       return `<small>Reader ${i+1}</small>${groups||'No sufficient group'}<p>${escape(reader.reasons[j])}</p>`
     }).join('')
     return `<div><b>${k}</b> ${tag(label,credited?'good':'')}
       ${required(r,k,j)?tag('Requires final rewrite'):''}${votes}</div>`
   }).join('')
   const variants=keys.filter(k=>facts(r,k).includes(id))
   return details(`T${j+1} · ${t}`,`<small>Grounded in · ${variants.join(', ')||'No path'}</small><div class="grid">${panels}</div>`,
     variants.length>0&&variants.length<keys.length)
 }
 function openCase(r){
   $$('[data-qid]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.qid===r.qid)))
   $('#case').innerHTML=`<h3>${escape(r.qid)} · W12 G</h3><p>${escape(r.question)}</p>
      <div class="chips">${r.endpoints.length?'<button data-open="evidence">Writer evidence</button>':''}
      <button data-open="answers">Shared answer &amp; citations</button><button data-open="references">Reference facts</button></div>
      ${comparisons(r)}
      ${r.endpoints.length?`<small>First pass · ${r.first.order.join(' → ')} · ${r.first.actual.calls} physical calls · ${num(r.first.actual.tokens)} tokens</small>`:''}
      ${sameFile(r,'N','E')&&!matchLocal(r,'N','E')?'<p class="note">N and E exported the same answer. Different excerpts accompanied the last sentence during scoring.</p>':''}
      ${repeat(r)}${sources(r)}
      <h3 id="references">Team-authored targets and both readers’ decisions</h3>
      <p>Follow sentence links to the answer. Gold links mark a rewritten comparison. Each reader’s rationale may describe several masked answers.</p>
      <div class="facts">${r.targets.map((t,i)=>target(r,t,i)).join('')}</div>`
   $$('[data-open]').forEach(b=>b.onclick=()=>$('#'+b.dataset.open).scrollIntoView())
   $$('.group a').forEach(a=>a.onclick=()=>{
      const body=$(a.getAttribute('href')).closest('details')
      if(body)body.open=true
   })
 }
 $('#questions').innerHTML=cases.map(r=>{
   const edited=policies.filter(k=>r.first[k].accepted)
   const label=edited.length?edited.join(' + ')+' rewritten':r.endpoints.length?'Kept':'No pair'
   return `<button data-qid="${r.qid}">${title(r)} · ${label}<small>${keys.map(k=>k+' '+r.scores[k].stats.grounded).join(' · ')}</small></button>`
 }).join('')
 $$('[data-qid]').forEach(b=>b.onclick=()=>openCase(cases.find(r=>r.qid===b.dataset.qid)))
 openCase(expanded.find(r=>r.qid==='W12_EXT_07')||expanded.find(r=>r.first.E.accepted&&diff(r))||available.find(r=>r.first.E.accepted)||available[0]||cases[0])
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
            raise ValueError("Stale P3 report")
    else:
        path.write_bytes(html.encode())
    print(path, sha256(html.encode()).hexdigest())
