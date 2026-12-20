"""Build the private W16 P1 explorer from sealed outputs and finished reviews.

Run from the experiment checkout with python -m scripts.p1_report [--check].
The report reads existing scores only and does not contact a model or the network.
"""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json

from medharness import request_binding
from scripts import p1_blind as study
from scripts import p1_run
from scripts.hybrid_blind import READERS, comparison, measures, read


RUN = study.ROOT / "run"
POLICIES = ("P0", "P1")


def index(rows):
    rows = list(rows)
    result = {r["qid"]: r for r in rows}
    if len(result) != len(rows) or set(result) != set(study.QIDS):
        raise ValueError("Unexpected W16 question set")
    return result


def cost(record):
    return dict(calls=record["llm_calls"], tokens=record["prompt_tokens"] + record["completion_tokens"],
                seconds=record["llm_seconds"])


def clean_events(events):
    # Include recorded reasons, links and binding IDs without service metadata.
    rows = []
    for event in events:
        row = {k: v for k, v in event.items() if k not in ("usage", "seconds")}
        if (event.get("usage") or {}).get("finish") == "length":
            row["truncated"] = True
        rows.append(row)
    return rows


def outcome(path, pair):
    """Cross-check the shared prefix, frozen contribution and immutable sentences."""
    policies = pair["policies"]
    left, right = [policies[k] for k in POLICIES]
    decision = left["decision"]
    for key in ("cid", "offered", "exclusions"):
        if decision[key] != right["decision"][key]:
            raise ValueError("Mismatched proposals")
    for stage in p1_run.SHARED:
        if left["requests"].get(stage) != right["requests"].get(stage):
            raise ValueError("Different shared calls")
    options, reasons = set(decision["offered"]), set(decision["exclusions"])
    if options & reasons or options | reasons != set(path["candidates"]):
        raise ValueError("Missing candidate disposition")
    if decision["cid"] and decision["cid"] not in options:
        raise ValueError("Nomination outside the menu")
    pick = next((e for e in left["events"] if e["stage"] == "preserve_pick"), {})
    proposal = pick.get("response") or {}
    gap = right["gap"]
    if gap:
        anchor = request_binding.bind(path["question"], proposal)
        if not anchor or json.loads(json.dumps(asdict(anchor))) != gap:
            raise ValueError("Gap cannot be reconstructed")
    items = {}
    for arm in POLICIES:
        run = policies[arm]
        dec = run["decision"]
        extra = [path["candidates"][dec["cid"]]] if dec["accepted"] else []
        if run["answer"] != path["answer"] + extra or (extra and not pair["eligible"]):
            raise ValueError("Ineligible or altered answer")
        if arm == "P1":
            for ev in run["events"]:
                if ev["stage"] in ("recheck_scope", "recheck_novel", "recheck_limits"):
                    if not gap or ev["gap_id"] != gap["id"]:
                        raise ValueError("Check lost the proposed contribution")
                    if ev["stage"] != "recheck_scope" and ev["bound_request"] not in gap["requests"]:
                        raise ValueError("Out-of-range bound request")
        items[arm] = dict(stage=dec["stage"], added=dec["accepted"], checks=dec.get("checks", {}),
                          events=clean_events(run["events"]), cost=cost(run["cost"]))
    shared, actual = cost(pair["shared"]), cost(pair["actual"])
    for metric in ("calls", "tokens"):
        if sum(i["cost"][metric] for i in items.values()) != actual[metric] + shared[metric]:
            raise ValueError("Paired call accounting mismatch")
    return dict(items, cid=decision["cid"], pick=proposal, gap=gap, eligible=bool(pair["eligible"]),
                order=pair["order"], shared=shared, actual=actual)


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
    paths = index(p1_run.load_paths())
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
        d = first[q]["policies"]["P0"]["decision"]
        retry = repeat[q]["policies"]["P0"]["decision"]
        if (first[q]["order"] != list(reversed(repeat[q]["order"]))
                or any(d[key] != retry[key] for key in ("offered", "exclusions"))):
            raise ValueError("Unexpected repeat controls")
        ids = {i for line in [*p["answer"], *p["candidates"].values()] for i in line["spans"]}
        spans = {i: {k: p["spans"][i][k] for k in ("key", "text", "view")} for i in sorted(ids)}
        docs = {k: {f: p["docs"][k].get(f) for f in ("title", "authors", "journal", "year", "pmid", "pmcid")}
                for k in sorted({s["key"] for s in spans.values()})}
        case = {k: p[k] for k in ("qid", "question", "answer", "candidates", "checked",
                                  "eligible", "selected", "max_sentences", "facets")}
        cases.append(dict(case, docs=docs, spans=spans, targets=gold[q]["targets"], base=cost(p["cost"]),
                          scores=scored(scores[q], p, traces[q], screen, payloads),
                          offered=d["offered"], exclusions=d["exclusions"],
                          first=outcome(p, first[q]), repeat=outcome(p, repeat[q])))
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
                preflight=cost(read(RUN / "preflight.json")), insights=notes(),
                reviews=audit["distinct_reviews"], screen_tokens=audit["screen_tokens"])


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Can the verifier keep checking the same missing fact? · MedHarness</title>
<style>
*{box-sizing:border-box;min-width:0}body{margin:0;background:#f3f5f2;color:#173745;font:16px/1.5 system-ui,sans-serif;
overflow-wrap:anywhere;font-variant-numeric:tabular-nums}main,.wrap{margin:auto;width:min(1160px,94%)}
main{padding:18px 0 55px}header{background:#103643;color:white;padding:24px 0 31px}header p{color:#dbefee;max-width:78ch}
small,.muted{color:#4c666c;font-size:.89rem;display:block}.eyebrow{font-size:.75rem;letter-spacing:.12em;color:#05645e;
text-transform:uppercase;font-weight:750}header .eyebrow{color:#a2dfd4}
h1,h2{font:normal clamp(2.1rem,4.6vw,3.7rem)/1.09 Georgia,serif;letter-spacing:-.03em;margin:.6rem 0 1rem}
h1{max-width:780px}h2{font-size:clamp(1.7rem,3.3vw,2.2rem)}h3{font-size:1.12rem;margin:1rem 0 .5rem}
h4{margin:.5rem 0 .2rem}p{margin:.55rem 0 .9rem}header nav{display:flex;flex-wrap:wrap;gap:16px}
header a{color:white;text-underline-offset:5px}section,article{background:white;border:1px solid #d4dfdb;
border-radius:15px;padding:clamp(12px,2.4vw,24px);margin-bottom:16px}section{scroll-margin:10px}
.grid,.pair,.cards{display:grid;gap:12px;grid-template-columns:repeat(3,minmax(0,1fr))}
.cards{grid-template-columns:repeat(4,minmax(0,1fr));margin:14px 0}.pair{grid-template-columns:repeat(2,minmax(0,1fr))}
.grid article{margin:0}.grid article:last-child{border-top:4px solid #ac562b}.grid article h3{margin-top:.4rem}
.box,.cards div{background:#eef5f2;border-radius:10px;padding:13px;margin:5px 0}.cards strong{font:normal 2rem/1.3 Georgia,serif;
color:#08685d;display:block}.note{background:#fff1e0;color:#703c16;border-radius:9px;padding:12px;margin:10px 0}
.chips{display:flex;flex-wrap:wrap;gap:7px;align-items:center;margin:9px 0}
button,select{font:inherit;max-width:100%;background:white;color:#12444b;border:1px solid #8ba8a5;border-radius:8px;
padding:8px 12px;cursor:pointer}button{font-weight:600;font-size:.91rem}button:hover{background:#eef5f2}
select{width:100%}button[aria-pressed=true],.jump{background:#11665e;color:white;border-color:#11665e}
.jump:hover{background:#164e50}button:focus-visible,select:focus-visible,summary:focus-visible,a:focus-visible{
outline:3px solid #d4834d;outline-offset:2px}.scroll{overflow:auto;border:1px solid #ceded7;border-radius:10px;margin:12px 0}
table{width:100%;border-collapse:collapse;text-align:left;white-space:nowrap;font-size:.9rem}
th,td{padding:9px 12px;border-bottom:1px solid #e6ece9}th{background:#e5f1ed;color:#0d504c}tr:last-child td{border:0}
td:first-child{font-weight:650}summary{cursor:pointer;color:#11665e;font-weight:600;padding:9px 0}
details{border-top:1px solid #d5e0dc}details details{border-top-color:#d7e5df;margin:.5rem 0}
blockquote{border-left:3px solid #177366;background:#f0f6f5;margin:8px 0;padding:11px 14px}
.tag{font-size:.8rem;font-weight:650;display:inline-block;margin:1px 5px 2px 0;border-radius:6px;color:#31555e;
background:#e8f1f0;padding:4px 7px}.bad{background:#ffeadb;color:#883b18}.good{background:#dcf1e9;color:#0e6551}
.sentence{border-top:1px solid #cbdad7;padding:10px 0}.sentence p{margin:.35rem 0}
.add{padding:14px;background:#f7f6eb;border:1px solid #d6d4ba;border-radius:9px}
.facts .pair div{padding:7px 10px;background:#f4f7f5;border-radius:8px}.facts .pair small{margin-top:4px}
.heading{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px}
.picker{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;align-items:end}
.picker .chips{margin:0}.article{padding:6px 0}.source{background:#f4f7f5;padding:11px;margin:.5rem 0;border-radius:8px}
code{font:normal .9rem ui-monospace,monospace}.mini{font-size:.86rem}
@media(max-width:850px){.grid,.pair,.picker{grid-template-columns:1fr}.cards{grid-template-columns:1fr 1fr}
button{padding:8px}.cards strong{font-size:1.65rem}.cards div{padding:9px}.chips,.grid,.pair,.cards{gap:7px}}
@media(max-width:500px){body{font-size:15px}header nav{gap:11px}section,article{padding:12px}.tag{padding:3px 6px}}
mark{color:inherit;background:#ffefb6;border-radius:3px;padding:1px 0}
.runlist{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:8px}
.runlist button{text-align:left}.runlist button small{font-weight:400;margin-top:3px}
.runlist button[aria-pressed=true] small{color:#d5eee8}
.sub{margin:.45rem 0}.grid .lead{background:#e0f2ed}
.item{margin:.6rem 0;border-bottom:1px solid #d6e2dd;padding-bottom:.6rem}
.item:last-child{border:0;padding-bottom:0}
</style></head><body><header><div class="wrap">
<div class="eyebrow">MedHarness · SPARK Task 2 · P1 verification study · Private</div>
<h1>Can the verifier keep checking the same missing fact?</h1>
<p>An answer can omit a requested result even after the system has verified it. We tested whether carrying the
same question excerpt and missing item through three checks helps select one additional finding.</p>
<nav><a href="#context">Context</a><a href="#scores">Results</a><a href="#explorer">Questions &amp; evidence</a>
<a href="#repeat">Repeatability</a><a href="#costs">Costs</a></nav></div></header>
<main><section id="context"><div class="eyebrow">Context · W16 A · Retired development panel</div>
<h2 id="decision"></h2><div id="notes"></div>
<p>Our team wrote all 12 questions and 48 provisional reference facts for development. Each question uses its original
W16 A history with three early drafts. The comparison holds this history fixed. It cannot tell us whether those
drafts helped. This panel gives neither an official competition score nor an independent test of generalization.</p>
<div class="grid">
<div class="box"><b>STOP · Archived answer</b><p>Return the original wording, sentence order and citations.</p></div>
<div class="box"><b>P0 · Original checks</b><p>Nominate one existing finding. Check the source, relevance,
novelty and restrictions. Different checks can credit different parts of the question.</p></div>
<div class="box lead"><b>P1 · Locked gap</b><p>Use the same nominee and source verdict. Keep one question quote
and proposed missing item through relevance, novelty and restrictions.</p></div></div>
<div id="funnel"></div>
<p class="muted">Both policies may append one unchanged sentence. They cannot repair the original wording, retrieve
more evidence or pick another candidate. A lock fixes the inputs. A broad clause can still permit a different interpretation.</p>
<details><summary>Checkpoints and protocol</summary>
<p>Two archived negative comparisons ended earlier in the offline replay because the current rule rejected unresolved publication years.
Subsequent decisions and final answers matched the archives. We retained the original costs.</p>
<p>Selection used Qwen3.5-35B. A GPT-OSS-20B source check saw the claim and evidence without the question.
Qwen3.5-35B evaluated scope. GPT-OSS-20B evaluated novelty and restrictions. P1 altered those three checks as a group.
This paired replay cannot identify a separate effect for each prompt.</p>
<p>A shared opportunity means the nomination passed the common quote, date, source and guard checks without truncation.
A later refusal because a quote was ambiguous still counts in this denominator. All 12 questions count toward the outcome.</p>
</details></section>
<section id="scores"><div class="eyebrow">First pass · Paired descriptive comparison</div>
<h2>How much of each answer was grounded?</h2>
<p>Two isolated AI readers from the same model family evaluated newly masked answers. A grounded target requires
each reader to find a sufficient sentence group, with every sentence in that group fully supported by a separate
Qwen3-30B citation check. The readers may use different groups. A fully supported sentence alone can leave a target incomplete.</p>
<div id="metrics"></div>
<details><summary>Reading rules and thresholds for further testing</summary>
<p>Readers saw the question, provisional targets, complete answer text and excerpts. Identical answers within
one question shared a review. A citation can confirm attribution. The answer must state material conditions and cannot
rely on a confidence interval alone to assert significance. Split means only one reader gave credit. A wrong study or result
assignment is a separate sentence flag. An omitted identity alone does not count as a wrong assignment.</p>
<p>To discuss an independent test, P1 must gain at least two net grounded targets over STOP and one over P0,
lose none against STOP, and add no unsupported sentences, overreach, any-reader assignment flags or blanks compared with STOP.
It must repeat at least 11 of 12 answers exactly and cost at most 8% more than the archived generation.
No score automatically changes the competition configuration.</p></details></section>
<section id="explorer"><div class="eyebrow">Question explorer · W16 A</div>
<h2>Follow a nomination through verification</h2>
<p>Choose a question to inspect its source excerpts, the two checks of scope, all three answers and the readers’ decisions.</p>
<div class="runlist" id="questions"></div>
<div id="case" aria-live="polite"></div></section>
<section id="repeat"><div class="eyebrow">Repeatability</div><h2>Would the same sentence survive again?</h2>
<p>The second pass reversed question and policy order with fresh choices. It contributes no additional votes or scores.
The changed subset includes any question where that policy appended a sentence in either pass.</p>
<div id="stability"></div></section>
<section id="costs"><div class="eyebrow">Model work</div><h2>Logical cost and physical execution</h2>
<p>Each policy’s standalone cost includes its own copy of the shared nomination and blind source check.
The experiment executed identical shared calls once per question and pass. The archived STOP generation adds no new calls.</p>
<div id="accounting"></div><p class="muted">Times sum the logged model calls. They exclude application overhead
and can reflect reuse of server prefixes. No parallel latency comparison is implied. Reader work is separate.</p>
</section></main><script>
const data=__DATA__;
function render(){
 const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)]
 const escape=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
 const num=n=>n.toLocaleString('en-US')
 const ratio=(n,d)=>d?`${n}/${d}`:'—'
 const rate=(n,d)=>d?`${ratio(n,d)} · ${(100*n/d).toFixed(1)}%`:'—'
 const delta=n=>n>0?'+'+n:String(n)
 const table=(head,body)=>`<div class="scroll" tabindex="0"><table><thead><tr>${head.map(v=>`<th>${escape(v)}</th>`).join('')}</tr></thead>
 <tbody>${body.map(row=>`<tr>${row.map(v=>`<td>${escape(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
 const tag=(v,c='')=>`<span class="tag ${c}">${escape(v)}</span>`
 const details=(name,html,open=false)=>`<details ${open?'open':''}><summary>${escape(name)}</summary>${html}</details>`
 const cards=items=>`<div class="cards">${items.map(([v,t])=>`<div><strong>${escape(v)}</strong><small>${escape(t)}</small></div>`).join('')}</div>`
 const stages={accepted:'Added',stop:'Selector stopped',no_option:'No menu',invalid_pick:'Invalid choice',date:'Date veto',
   unlinked_question:'Question quote failed',support:'Source check failed',scope:'Scope check failed',novel:'Novelty check failed',
   restrictions:'Restrictions failed',incomplete:'Incomplete check'}
 const skip={retained:'Already retained',no_exact_check:'No exact prior check',veto_or_prior_review:'Prior veto or review',
   unsafe_attachment:'Unsafe to append',nonlocal:'No single-report result',full_answer:'No room',report_date:'Report date excluded'}
 const cases=data.cases, keys=['STOP','P0','P1'], policies=keys.slice(1), count=cases.length
 const scores=data.scores, stats=scores.arms, pairs=scores.pairs
 const gained=pairs['P1-STOP'].grounded, versus=pairs['P1-P0'].grounded
 const changed=pair=>pair.P0.added!==pair.P1.added
 const added=(pair,arm)=>pair[arm].added?pair.cid:null
 const stable=(r,k)=>added(r.first,k)===added(r.repeat,k)
 const title=r=>'Q'+Number(r.qid.slice(-2))
 const nWhere=f=>cases.filter(f).length
 const total=f=>cases.reduce((s,r)=>s+f(r),0)
 const answer=(r,k)=>k==='STOP'||!r.first[k].added?r.answer:[...r.answer,r.candidates[r.first.cid]]
 const common=nWhere(r=>r.first.eligible)
 const decision=`P1 grounded ${stats.P1.grounded} of ${stats.P1.facts} targets. The net change was ${delta(gained.delta)} against STOP and ${delta(versus.delta)} against P0.`
 $('#decision').textContent=data.insights.decision||decision
 $('#notes').innerHTML=data.insights.notes.map(t=>`<div class="note">${escape(t)}</div>`).join('')
 $('#funnel').innerHTML=cards([...keys.map(k=>[ratio(stats[k].grounded,stats[k].facts),k+' grounded targets']),[ratio(versus.changed,count),'P1 and P0 answers differed']])+
   `<p>${total(r=>Object.keys(r.offered).length)} findings were offered across ${nWhere(r=>Object.keys(r.offered).length)} questions.
   ${nWhere(r=>Boolean(r.first.cid))} questions had a nominee. ${common} passed the shared gates. ${common?`${versus.changed} of these produced different answers.`:'There was no shared opportunity.'}
   ${count-nWhere(r=>Boolean(Object.keys(r.offered).length))} questions had no candidate to offer.</p>`
 $('#metrics').innerHTML=table(['Path','Grounded','Both readers','Reader 1','Reader 2','Split','Full sentences','Full multi-paper','Blank'],keys.map(k=>{
   const a=stats[k]
   return [k,rate(a.grounded,a.facts),ratio(a.both,a.facts),ratio(a.first,a.facts),ratio(a.second,a.facts),a.split,
     rate(a.supported,a.sentences),ratio(a.multi_supported,a.multi_sentences),ratio(a.empty,a.questions)]
 }))+`<p>The two readers each reviewed ${scores.unique_answers} distinct complete answers across the panel.
 A separate screen assessed ${data.reviews} unique sentence and excerpt combinations.</p>`+
 table(['Pair','Answers changed','Grounded gains / losses','Net','Question wins / ties / losses','Both-reader gains / losses'],Object.entries(pairs).map(([k,x])=>{
   const g=x.grounded
   return [k,ratio(g.changed,count),`${g.gained} / ${g.lost}`,delta(g.delta),`${g.wins} / ${g.ties} / ${g.losses}`,`${x.credited.gained} / ${x.credited.lost}`]
 }))+`<h3>Sentence-level attribution and support</h3>`+
 table(['Path','Reader 1 flag','Reader 2 flag','Either reader','Both readers','Multi-paper · either','Multi-paper · both','Below full','Overreach'],keys.map(k=>{
   const a=stats[k]
   return [k,...['misbound_first','misbound_second','misbound_any','misbound_both'].map(f=>ratio(a[f],a.sentences)),
     ratio(a.multi_misbound_any,a.multi_sentences),ratio(a.multi_misbound_both,a.multi_sentences),
     ratio(a.unsupported,a.sentences),ratio(a.overreach,a.sentences)]
 }))+`<small>Each flag counts a sentence once per column. Multi-paper denominators include only sentences citing more than one article.
 Below full includes partial support. A dash means the denominator was zero.</small>`
 function stability(){
   const byArm=policies.map(k=>{
     const edits=cases.filter(r=>r.first[k].added||r.repeat[k].added)
     return [k,nWhere(r=>r.first[k].added),nWhere(r=>r.repeat[k].added),rate(nWhere(r=>stable(r,k)),count),
       rate(edits.filter(r=>stable(r,k)).length,edits.length),
       edits.length?edits.map(r=>title(r)+(stable(r,k)?'':'*')).join(', '):'None']
   })
   const unstable=gained.by_question.filter(i=>i.gained.length&&!stable(cases.find(r=>r.qid===i.qid),'P1'))
     .flatMap(i=>i.gained)
   const gains=gained.gained?`${unstable.length} of ${gained.gained} P1 gains over STOP occurred on answers that changed in the repeat. ${
     unstable.length?'Affected targets include '+unstable.join(', ')+'.':''}`:'P1 gained no new grounded targets over STOP.'
   return table(['Path','Added first','Added repeat','Same answer · all','Same answer · changed subset','Subset · * differs'],byArm)+
     `<p>${gains} Only the first pass received a coverage evaluation. A dash denotes an empty subset.</p>
      <p>${nWhere(r=>r.first.cid===r.repeat.cid)} of ${count} nomination IDs matched across passes, including pairs without nominations.
      On repeat, the two policies gave different answers in ${nWhere(r=>changed(r.repeat))} of ${count} cases.</p>
      <p>Each reader also received one remasked question for a separate consistency check. ${Object.values(data.stability)
       .map((v,i)=>`Reader ${i+1} changed ${v.changed} of ${v.facts} target decisions.`).join(' ')}</p>`
 }
 $('#stability').innerHTML=stability()
 function costs(){
   const sum=f=>['calls','tokens','seconds'].map(what=>total(r=>f(r)[what]))
   const base=sum(r=>r.base)
   const row=(label,entry)=>[label,num(entry[0]),num(entry[1]),entry[2].toFixed(2)+' s']
   const logical=policies.map(k=>{
     const c=sum(r=>r.first[k].cost)
     return [k,num(base[0]+c[0]),num(base[1]+c[1]),num(c[0]),num(c[1]),(100*c[1]/base[1]).toFixed(2)+'%']
   })
   const rows=['first','repeat'].flatMap(name=>[
     ...policies.map(k=>row(`${name} · ${k} logical extra`,sum(r=>r[name][k].cost))),
     row(`${name} · shared once`,sum(r=>r[name].shared)),
     row(`${name} · physical pair`,sum(r=>r[name].actual))])
   const p=data.preflight
   return table(['Path','Calls inc. archive','Tokens inc. archive','Extra calls','Extra tokens','Token overhead'],
     [['STOP',num(base[0]),num(base[1]),'0','0','0%'],...logical])+
     table(['Stage','Calls','Tokens','Summed model time'],[...rows,row('Service preflight',[p.calls,p.tokens,p.seconds]),
       ['Separate support screen',num(data.reviews),num(data.screen_tokens),'Unrecorded']])+
     `<small>Physical pair = P0 logical extra + P1 logical extra − shared once. Preflight and support checks are excluded from policy cost.</small>`
 }
 $('#accounting').innerHTML=costs()

 function citation(r,row,v){
   const papers=[...new Set(row.spans.map(i=>r.spans[i].key))]
   const sources=row.spans.map((i,j)=>{
     const s=r.spans[i],d=r.docs[s.key],ref='r'+(1+papers.indexOf(s.key))
     const contribution=v?tag(v[ref+'_contributes']?'Contributes':'No contribution'):''
     return `<div class="source">${tag('Line '+(j+1)+' · '+ref)}${contribution}<code>${escape(i)}</code>
       <h4>${escape(d.title)}</h4><small>${escape([(d.authors||[])[0],d.year,d.journal,'PMID '+(d.pmid||s.key),d.pmcid].filter(Boolean).join(' · '))}</small>
       <p>${escape(s.text)}</p></div>`
   }).join('')
   const labels=papers.map(k=>{
     const d=r.docs[k]
     return [(d.authors||[])[0],d.year,'PMID '+(d.pmid||k)].filter(Boolean).join(' · ')
   })
   return `<small>${escape(labels.join(' / '))}</small>`+details(`View cited passages · ${row.spans.length}`,sources)
 }
 function displayAnswer(r,arm){
   const score=r.scores[arm],a=score.stats
   const result=answer(r,arm).map((row,j)=>{
     const v=score.verdicts[j],extra=j>=r.answer.length
     const flags=Object.values(score.readers).map((reader,n)=>{
       const reason=reader.flags[j+1]
       return reason?`<p class="note">Reader ${n+1} assignment flag · ${escape(reason)}</p>`:''
     }).join('')
     return `<div class="sentence ${extra?'add':''}">${tag('S'+(j+1))}${tag(v.support,v.support==='full'?'good':'bad')}
         ${v.overreach?tag('Overreach','bad'):''}${extra?tag('Added '+r.first.cid):''}
         <p>${escape(row.text)}</p>${flags}${details('Citation judgment',`<p>${escape(v.reason)}</p>`,extra||v.support!=='full')}
         ${citation(r,row,v)}</div>`
   }).join('')
   return `<article class="answer"><b>${arm}</b> ${tag(arm==='STOP'?'Archived':r.first[arm].added?'Added one':'Identical to STOP')}
    <p>${ratio(a.grounded,a.facts)} grounded · ${ratio(a.supported,a.sentences)} full</p>${result||'<p>No answer.</p>'}</article>`
 }
 function target(r,t,j){
   const id=r.qid+'.n'+(j+1)
   const result=keys.map(k=>{
     const s=r.scores[k]
     const label=s.grounded.includes(id)?'Grounded':s.credited.includes(id)?'Both readers only':s.split.includes(id)?'Split':'No credit'
     const votes=Object.values(s.readers).map((reader,n)=>{
       const groups=reader.groups[j].map(g=>g.map(z=>'S'+z).join(' + ')).join(' or ')
       return `<small>Reader ${n+1} · ${groups||'No group'}</small><p>${escape(reader.reasons[j])}</p>`
     }).join('')
     return `<div><b>${k}</b> ${tag(label,label==='Grounded'?'good':'')}${votes}</div>`
   }).join('')
   return details(`T${j+1} · ${t}`,`<div class="grid">${result}</div>`)
 }
 function check(pair,k){
   const policy=pair[k]
   const find=name=>policy.events.find(e=>e.stage===name)||{}
   const scope=find('recheck_scope'),raw=scope.response||{},link=find('recheck_link')
   const refusal=find('binding_refused').reason
   const linkText=link.request?`<blockquote>${escape(link.request)}</blockquote><code>${escape(link.span)}</code>`:
     `<p>${scope.stage?'No valid result link.':'No scope call.'}</p>`
   const unfinished=scope.error||scope.truncated
   const verdict=unfinished?'Incomplete response':raw.request?`Request ${raw.request} · Line ${raw.line}`:scope.stage?'No matching request':'Skipped'
   const status=tag(unfinished&&policy.stage==='scope'?'Stopped after incomplete scope check':stages[policy.stage]||policy.stage,policy.added?'good':'')
   const event=name=>{
     const ev=find(name)
     const label={recheck_source:'Blind source support',recheck_novel:'Novelty',recheck_limits:'Restrictions'}[name]
     if(!ev.stage)return `<p>${label} · Skipped</p>`
     const response=ev.response||{}
     const value={recheck_source:response.supported?'Supported':'Unconfirmed',recheck_novel:response.decision,
       recheck_limits:response.compatible?'Compatible':'Unconfirmed'}[name]
     const stamp=ev.gap_id?`<small>Gap ${escape(ev.gap_id)} · Request ${escape(ev.bound_request)}</small>`:''
     return `<div class="item"><b>${label}</b> ${tag(ev.error||value||'Incomplete')}
       ${ev.truncated?tag('Truncated','bad'):''}${stamp}<p>${escape(response.reason)}</p></div>`
   }
   const flags=policy.checks.flags||[]
   return `<div class="box"><b>${k}</b> ${status}
     <h4>Scope · ${escape(verdict)}</h4>${linkText}
     ${refusal?tag('Binding refused · '+refusal,'bad'):''}${scope.error?tag(scope.error,'bad'):''}${scope.truncated?tag('Truncated','bad'):''}
     ${scope.gap_id?`<small>Gap ${escape(scope.gap_id)}</small>`:''}
     ${unfinished?'<p>The verifier did not finish this check. The system withheld the candidate without a complete relevance judgment.</p>':''}
     <p>${escape(raw.reason)}</p>${flags.length?`<p class="note">Guard · ${escape(flags.join(', '))}</p>`:''}
     ${details('Source, novelty and restrictions',event('recheck_source')+event('recheck_novel')+event('recheck_limits'),policy.added||changed(pair))}
     <small>${policy.cost.calls} calls · ${num(policy.cost.tokens)} logical tokens</small></div>`
 }
 function nomination(r,pair){
   const chosen=r.candidates[pair.cid],gap=pair.gap
   const text=gap?`<mark>${escape(gap.quote)}</mark>`:escape(pair.pick.request||'No quote')
   const marker=gap?`<small>Gap ${escape(gap.id)} · characters [${gap.start}, ${gap.end}) · numbered requests ${gap.requests.join(', ')}</small>`:
     '<small>No unique P1 anchor.</small>'
   const first=pair.P0.events.find(e=>e.stage==='preserve_pick')
   const shared=pair.eligible?tag('Shared opportunity','good'):tag('Outside shared opportunities')
   const selection=chosen?`<h4>Candidate ${escape(pair.cid)} · ${r.offered[pair.cid]==='eligible'?'Previously eligible':'Previously unadmitted'}</h4>
       <blockquote>${escape(chosen.text)}</blockquote>${citation(r,chosen)}`:'<p>No candidate selected.</p>'
   return `<div class="chips">${shared}${tag(changed(pair)?'Different answers':'P0 and P1 identical')}
     ${tag('Order · '+pair.order.join(' → '))}${first?.error?tag(first.error,'bad'):''}${first?.truncated?tag('Truncated','bad'):''}</div>
    <div class="pair"><div><b>Proposed missing item</b><p>${escape(gap?.missing||pair.pick.missing||'No proposal')}</p></div>
    <div><b>Original question excerpt</b><p>${text}</p>${marker}</div></div>
    ${selection}<div class="pair">${policies.map(k=>check(pair,k)).join('')}</div>
    <small>Physical pair · ${pair.actual.calls} calls · ${num(pair.actual.tokens)} tokens, including ${num(pair.shared.tokens)} shared tokens.</small>`
 }
 function menu(r){
   const items=Object.entries(r.candidates).map(([cid,row])=>{
     const previous=r.eligible.includes(cid)?'Eligible':'Unadmitted'
     const action=r.first.cid===cid?'Nominated':r.offered[cid]?'Offered':skip[r.exclusions[cid]]||r.exclusions[cid]
     const checked=r.checked.includes(cid)?tag('Exact prior check'):''
     return details(`${cid} · ${previous} · ${action}`,checked+`<p>${escape(row.text)}</p>`+citation(r,row))
   }).join('')
   const requests=r.facets.map(f=>`<p>${escape(f.part)} ${tag(f.ids.join(', ')||'Empty')}</p>`).join('')
   return details(`Candidate history · ${Object.keys(r.offered).length} offered out of ${Object.keys(r.candidates).length}`,
     `<p>Control used ${r.answer.length} of ${r.max_sentences} sentence slots. Earlier selection · ${escape(r.selected.join(', ')||'None')}</p>`+
     details('Earlier review requests',requests)+items)
 }
 function openCase(r){
   $$('[data-qid]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.qid===r.qid)))
   $('#case').innerHTML=`<h3>${escape(r.qid)} · W16 A</h3><p>${escape(r.question)}</p>
    <h3>Shared nomination and decisions</h3>${nomination(r,r.first)}
    ${details(`Repeat · P0 ${stable(r,'P0')?'same answer':'changed'} · P1 ${stable(r,'P1')?'same answer':'changed'}`,nomination(r,r.repeat))}
    ${menu(r)}<h3>Full answers and citation support</h3>
    <div class="grid">${keys.map(k=>displayAnswer(r,k)).join('')}</div>
    <h3>Provisional references and reader groups</h3>
    <p>These four facts are team-authored. Sentence numbers belong to each answer above. A rationale may refer to other variants in the same masked question.</p>
    <div class="facts">${r.targets.map((t,i)=>target(r,t,i)).join('')}</div>`
 }
 $('#questions').innerHTML=cases.map(r=>{
   const p=r.first
   const label=changed(p)?`${p.P1.added?'P1':'P0'} added one`:p.P1.added?'Both added one':p.cid?'Both withheld':Object.keys(r.offered).length?'No nominee':'No menu'
   return `<button data-qid="${r.qid}">${title(r)} · ${label}<small>${keys.map(k=>`${k} ${r.scores[k].stats.grounded}`).join(' · ')} / 4</small></button>`
 }).join('')
 $$('[data-qid]').forEach(b=>b.onclick=()=>openCase(cases.find(r=>r.qid===b.dataset.qid)))
 openCase(cases.find(r=>changed(r.first))||cases.find(r=>r.first.eligible)||cases.find(r=>r.first.cid)||cases[0])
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
            raise ValueError("Stale P1 report")
    else:
        path.write_bytes(html.encode())
    print(path, sha256(html.encode()).hexdigest())
