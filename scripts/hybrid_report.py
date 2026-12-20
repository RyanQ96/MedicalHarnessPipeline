"""Private, standalone English inspector for the original paired P0 preservation run."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.hybrid_blind import ARMS, panel


DATA = Path("data/hybrid")
RESULTS = Path("docs/results/hybrid")


def load(name):
    return json.loads(name.read_bytes())


def paths(name):
    items = list(map(json.loads, name.read_bytes().splitlines()))
    result = {(r["qid"], r["arm"]): r for r in items}
    if len(result) != 36 or len(items) != 36:
        raise ValueError("Expected 36 unique paths")
    return result


def compact(events):
    return [{k: v for k, v in e.items() if k not in ("usage", "seconds")} for e in events]


def tokens(row):
    return row["cost"]["prompt_tokens"] + row["cost"]["completion_tokens"]


def same_keys(a, b):
    return set(a) == set(b)


def data():
    for name in ("freeze.sha256", "outputs.sha256", "score.sha256"):
        for line in (RESULTS / name).read_text().splitlines():
            expected, path = line.split(maxsplit=1)
            if sha256(Path(path).read_bytes()).hexdigest() != expected:
                raise ValueError(f"Changed frozen input {path}")
    gold = panel()
    summary = load(RESULTS / "summary.json")
    readings = {r["qid"]: r for r in load(RESULTS / "readings.json")}
    checkpoints = paths(DATA / "checkpoint/paths.jsonl")
    first, repeat = [paths(DATA / "run" / (name + ".jsonl")) for name in ("first", "repeat")]
    expected = {(q, a) for q in gold for a in "AC"}
    if not same_keys(readings, gold) or any(set(rows) != expected for rows in (checkpoints, first, repeat)):
        raise ValueError("Incomplete question or path set")
    totals = {a: Counter() for a in "AC"}
    cases, revised = [], set()
    support = load(DATA / "support.json")
    if support["seal"] != summary["audit"]["seal"]:
        raise ValueError("Stale citation screen")
    for q, arm in sorted(expected, key=lambda t: (t[0].startswith("EF2"), t)):
        g, p = gold[q], checkpoints[q, arm]
        d, repeat_d = first[q, arm], repeat[q, arm]
        if g["question"] != p["question"]:
            raise ValueError("Question changed")
        records = p["candidates"]
        for variant in (d, repeat_d):
            action = variant["decision"]
            offered, excluded = action["offered"], action["exclusions"]
            if set(offered) & set(excluded) or set(offered) | set(excluded) != set(records):
                raise ValueError("A candidate lacks a unique decision")
            if action["cid"] and action["cid"] not in offered:
                raise ValueError("Selected unavailable candidate")
            added = [records[action["cid"]]] if action["accepted"] else []
            if variant["answer"] != p["answer"] + added:
                raise ValueError("Changed original answer or addition")
        scores = [readings[q]["arms"][arm + suffix] for suffix in "01"]
        for i, (answer, score) in enumerate(zip([p["answer"], d["answer"]], scores)):
            key = arm + str(i)
            trace = load(DATA / "run" / key / "traces" / (q + ".json"))
            checks = [support["reviews"][code]["result"] for code in support["inputs"][key][q]]
            if (trace["answer"] != answer or checks != score["verdicts"] or len(answer) != len(checks)
                    or any(p["spans"][sid] != sp for sid, sp in trace["spans"].items())):
                raise ValueError("Displayed answer or citation differs from its evaluation")
        act, retry = d["decision"], repeat_d["decision"]
        changed = d["answer"] != p["answer"]
        if changed:
            revised.add((q, arm))
        stable = d["answer"] == repeat_d["answer"]
        offered = Counter(act["offered"].values())
        cnt = totals[arm]
        cnt.update(dict(paths=1, calls=d["cost"]["llm_calls"], base=tokens(p), added=tokens(d),
                        repeat=tokens(repeat_d), seconds=d["seconds"], stable=stable,
                        stable_change=stable and changed, changes=changed, same_id=act["cid"] == retry["cid"],
                        chosen=bool(act["cid"]), offered=sum(offered.values()), admitted=offered["eligible"],
                        outside=offered["not_admitted"], repeat_calls=repeat_d["cost"]["llm_calls"],
                        incomplete=sum(bool(e.get("error")) for e in d["events"])))
        c = {k: p[k] for k in ("qid", "arm", "question", "answer", "candidates", "eligible", "checked",
                                 "selected", "blocked", "prior_reviewed", "max_sentences", "facets")}
        span_ids = {i for row in [*d["answer"], *records.values()] for i in row["spans"]}
        spans = {i: {k: p["spans"][i][k] for k in ("key", "text")} for i in sorted(span_ids)}
        refs = {sp["key"] for sp in spans.values()}
        docs = {k: {field: p["docs"][k].get(field) for field in ("title", "authors", "year", "journal",
                                                                  "pmid", "pmcid")} for k in sorted(refs)}
        for score in scores:
            for r in score["readers"].values():
                r.pop("packet", None)
        cases.append(dict(c, cohort=g["cohort"], targets=g["targets"], scores=scores, spans=spans, docs=docs,
                          first=act, repeat=retry, events=compact(d["events"]), retry=compact(repeat_d["events"]),
                          tokens=tokens(d), calls=d["cost"]["llm_calls"], seconds=d["seconds"], stable=stable))
    if revised != {("W17_EXT_09", "A"), ("W17_EXT_08", "C"), ("W17_EXT_12", "C")}:
        raise ValueError("Revisit case notes before rendering a different study")
    # The retrospective counterexample compares only the specific sentence across controls.
    q = "EF2_EXT_02"
    path_a, path_c = checkpoints[q, "A"], checkpoints[q, "C"]
    candidate = path_a["candidates"]["C7"]
    comparison = readings[q]["arms"]["C0"]
    if (first[q, "A"]["decision"]["stage"] != "restrictions"
            or first[q, "A"]["decision"]["cid"] != "C7"
            or candidate != path_c["answer"][0]
            or any(path_a["spans"][sid] != path_c["spans"][sid] for sid in candidate["spans"])
            or comparison["verdicts"][0]["support"] != "full"
            or not all([1] in r["groups"][0] for r in comparison["readers"].values())):
        raise ValueError("Recheck the withheld candidate before rendering")
    for cohort in ("all", "EF1", "EF2"):
        for name in ARMS:
            expected_stats = summary[cohort]["arms"][name]
            observed = Counter()
            for c in cases:
                if c["arm"] == name[0] and cohort in ("all", c["cohort"]):
                    observed.update(c["scores"][int(name[1])]["stats"])
            if dict(observed) != expected_stats:
                raise ValueError("Cohort statistics mismatch")
    return dict(cases=cases, totals=totals, summary=summary)


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Does one more verified finding improve the answer? · MedHarness</title>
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
</style></head><body><header><div class="wrap"><div class="eyebrow">MedHarness · SPARK Task 2 · Private P0 study</div>
<h1>Does one more verified finding improve the answer?</h1>
<p>We replayed two existing answer paths on the same 18 retired development questions. Each path could add one
previously checked sentence, unchanged, if the system found a gap. All original sentences and citations stayed in place.</p>
<nav><a href="#context">Context</a><a href="#results">Scores</a><a href="#explorer">Question explorer</a>
<a href="#stability">Stability and cost</a></nav></div></header>
<main><section id="context"><div class="eyebrow">Context · Keep the current control</div>
<h2>Three additions. No new grounded targets.</h2>
<p>A used one early draft and served as the primary comparison. The no-draft comparison C was exploratory. Both used the same
72 provisional reference facts across two team-authored panels. A met the cost limit but missed the required
two net gains. C added a partially supported sentence and a new attribution warning. Neither advances.</p>
<div class="cards" id="overview"></div>
<p>A supported sentence can add detail while leaving the requested fact incomplete.
The chooser and checker each found something relevant, yet they could focus on different requests.</p>
<div class="grid" id="stories"></div>
<p class="muted">All three additions were eligible earlier and unselected. The policy recovered no previously
unadmitted candidate. These are retired examples. No expert calibration, official competition score or
independent generalization result follows from this run.</p>
</section>
<section id="results"><div class="eyebrow">Blind evaluation</div><h2>Answer quality and source support</h2>
<div class="chips" id="cohorts"><button data-set="all">Pooled · 18 questions</button><button data-set="EF1">EF1 · 12</button>
<button data-set="EF2">EF2 · 6</button></div>
<div id="scores"></div><details><summary>What did the two readers judge?</summary>
<p>Two independent same-family AI readers evaluated the four paths in a new mixed batch. They saw a question,
four targets, masked answers and cited excerpts. Identical full answers shared an alias within each question.
The two readers had independent masks. No arm labels, screening results or historical votes were shown.</p>
<p>A target receives joint credit if each reader identifies a sufficient group of sentences within the same
answer. Grounded credit additionally requires that each reader has at least one group whose sentences all
received full support in a separate Qwen3-30B check. A split means exactly one reader gave credit. A sentence
can be flagged for a wrong assignment even if every number matches a source. A missing identity alone is
insufficient for a flag.</p><p id="audit"></p></details></section>
<section id="explorer" tabindex="-1"><div class="eyebrow">Question explorer · Original pass</div>
<h2>Trace a decision from candidate to answer</h2>
<div class="picker"><label>Question<select id="qid"></select></label><div class="chips" id="arms">
<button data-arm="A">A · Single draft</button><button data-arm="C">C · No draft</button></div></div>
<div id="case" aria-live="polite"></div></section>
<section id="stability"><div class="eyebrow">Repeat and cost audit</div>
<h2>How often did the same decision survive?</h2><div id="repeat"></div>
<p>The first completed pass defines every score. We ran the selection policy once more on the same checkpoints
in reverse order without application-level response caching. Model servers may reuse internal prefixes.
Candidate ID agreement includes pairs that both returned no candidate. The same choice can still produce a different answer after verification.</p>
<p>Costs use logical model tokens for the first pass, including the archived control’s original generation cost.
Mean extra time divides summed intervention durations by all 18 questions per path. This excludes retrieval,
control generation and evaluation, and overlapping calls preclude interpreting it as batch wall time.</p>
<div id="cost"></div>
<details><summary>Frozen design and evaluation limits</summary>
<p>Qwen3.5-35B selected at most one ID. GPT-OSS-20B checked support, relevance, novelty and compatibility.
The extra step did not alter retrieval, earlier drafts, candidate wording or publication dates.
Only literal single-report candidates with exact earlier checks, space in the answer and no prior veto or
reconsideration could be offered. Empty review requests were preserved. No second choice was allowed.</p>
<p>The primary comparison required at least two net new grounded facts with no loss in either cohort.
Unsupported sentences, overreach, binding warnings from either reader and empty answers could not increase.
Exact repeatability had to reach 90% of A paths and token overhead could not exceed 8%. The measured extra
step never changes an earlier answer sentence. The results here precede any later correction or veto.</p>
<p>We reconstructed the earlier answer from the last upstream merge. We reproduced all 36 answers and 408 downstream events, excluding timing. If we had used the final answer instead, the earlier-answer flag would have changed for at least one candidate in 31 paths, and IDs or order would have changed in 27. The candidate text and citation sets would have stayed the same.</p>
</details>
<details id="posthoc"><summary>Separate replay after scoring · ambiguous subjects</summary>
<p>After seeing the attribution warning on EF1 Q12, we tested a single veto. For an addition beginning with an unqualified subject such as “The investigators”, we required the preceding sentence to cite the same single paper. Even this cannot establish that two sentences refer to the same experiment.</p>
<p>Only candidate C6 on the no-draft path for EF1 Q12 was blocked in both passes. The other 70 records stayed unchanged. The rule did not choose a replacement. We did not rescore these replays. The explorer shows the original decisions and scores throughout.</p>
</details></section></main>
<script>
const data=__DATA__;
function showReport(){
 const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)]
 const e=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
 const n=v=>v.toLocaleString('en-US')
 const ratio=(a,b)=>`${a}/${b}`
 const fmt=(a,b)=>`${ratio(a,b)} · ${(100*a/b).toFixed(1)}%`
 const table=(cols,rows)=>`<div class="scroll" tabindex="0"><table><thead><tr>${cols.map(h=>`<th>${e(h)}</th>`).join('')}</tr></thead>
 <tbody>${rows.map(row=>`<tr>${row.map(x=>`<td>${e(x)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
 const tag=(text,kind='')=>`<span class="tag ${kind}">${e(text)}</span>`
 const cards=items=>`<div class="cards">${items.map(([value,text])=>`<div><strong>${e(value)}</strong><small>${e(text)}</small></div>`).join('')}</div>`
 const details=(title,body,open=false)=>`<details ${open?'open':''}><summary>${e(title)}</summary>${body}</details>`
 const report=data.summary, all=report.all, a=data.totals.A, c=data.totals.C
 const byArm=['A','C'], title=q=>q.replace('W17_EXT_','EF1 · Q').replace('EF2_EXT_','EF2 · Q')
 const names={A:'Single draft',C:'No draft'}
 const statuses={accepted:'Added',no_option:'No safe option',stop:'Selector stopped',invalid_pick:'Invalid selection',unlinked_question:'Question excerpt failed',date:'Date check failed',support:'Source check failed',scope:'Scope check failed',novel:'Novelty check failed',restrictions:'Compatibility check failed',incomplete:'Check incomplete'}
 const excluded={retained:'Already retained',no_exact_check:'No exact earlier check',veto_or_prior_review:'Prior veto or review',unsafe_attachment:'Unsafe to append',full_answer:'No room',nonlocal:'No single source',report_date:'Report date excluded'}
 const notes={
  W17_EXT_09A:['A different gap was checked','The selector asked for female lifespan in the 2012 study. The checker matched male IGF1. It accepted new information about IGFBP1 and phosphorylation while the female lifespan result stayed missing. The added sentence had full citation support.'],
  W17_EXT_08C:['A different cutoff was checked','The selector named the original Rankin 0–4 analysis. The checker matched the 0–3 outcome. The addition left out the 6–24-hour enrollment window and the 90-day assessment. Its citations supported the reported figures.'],
  W17_EXT_12C:['“The investigators” may point to the wrong study','The last control sentence cites Chen et al. (2022). The new sentence begins “The investigators” but cites Wang et al. (2021). One reader flagged the shift. The citation screen gave partial support. The excerpts did not establish that the virus retrogradely labeled the neurons. This is a retrospective attribution risk. The frozen score is unchanged.'],
  EF2_EXT_02A:['A potentially useful finding was withheld','The checker rejected C7 because it did not also report FIGARO-DKD. The same text, ordered citations and excerpts appear as sentence 1 in C0. Both readers credited that sentence for target 1, and the support screen rated it full. The 40% threshold appears only in the excerpts. The surrounding answer differs, so adding C7 here has no guaranteed value.']
 }
 const find=(q,arm)=>data.cases.find(row=>row.qid===q&&row.arm===arm)
 const key=row=>row.qid+row.arm
 const accepted=data.cases.filter(r=>r.first.accepted)
 const shortcut=r=>`<button class="jump" data-jump="${r.qid}" data-path="${r.arm}">${title(r.qid)} · ${r.arm} ↘</button>`
 $('#overview').innerHTML=[[ratio(all.arms.A1.grounded,all.arms.A1.facts),'A0 and A1 grounded facts'],[ratio(all.arms.C1.grounded,all.arms.C1.facts),'C0 and C1 grounded facts'],[ratio(a.changes+c.changes,36),'Answer paths changed'],[ratio(a.stable_change+c.stable_change,3),'Additions survived a second pass']].map(([v,t])=>`<div><strong>${v}</strong><small>${t}</small></div>`).join('')
 $('#stories').innerHTML=['W17_EXT_09A','W17_EXT_08C','W17_EXT_12C'].map(k=>{
    const r=accepted.find(x=>key(x)===k)
    return `<article>${shortcut(r)}<h3>${notes[k][0]}</h3><p>${notes[k][1]}</p></article>`
 }).join('')
 const counter=find('EF2_EXT_02','A')
 $('#stories').insertAdjacentHTML('afterend',`<div class="box"><div class="heading"><b>What did the policy reject?</b>${shortcut(counter)}</div><p>${notes[key(counter)][1]}</p></div>`)
 function score(cohort){
   $$('[data-set]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.set===cohort)))
   const s=report[cohort], items=Object.entries(s.arms)
   $('#scores').innerHTML=table(['Path','Grounded','Both readers','Reader 1 / 2','Split','Full sentences','Full multi-paper','Empty'],items.map(([k,t])=>[
    k+' · '+(k[1]==='1'?'With policy':'Control'),fmt(t.grounded,t.facts),ratio(t.both,t.facts),`${t.first} / ${t.second}`,t.split,fmt(t.supported,t.sentences),ratio(t.multi_supported,t.multi_sentences),ratio(t.empty,t.questions)]))+
   `<p class="muted">Both readers judged ${s.unique_answers} distinct complete answers. Reader 1 and 2 counts are out of ${s.arms.A0.facts} targets each. Sentence denominators vary with answer length.</p>`+
   table(['Paired paths','Changed answers','Grounded gains / losses','Question wins / ties / losses','Both-reader gains / losses'],Object.entries(s.pairs).map(([k,t])=>{
    const a=t.grounded;return [k,ratio(a.changed,s.arms.A0.questions),`${a.gained} / ${a.lost}`,`${a.wins} / ${a.ties} / ${a.losses}`,`${t.credited.gained} / ${t.credited.lost}`]
   }))+`<h3>Attribution and safety flags</h3>`+table(['Path','Reader 1','Reader 2','Either reader','Both readers','Not fully supported','Overreach'],items.map(([k,t])=>[
    k,...['misbound_first','misbound_second','misbound_any','misbound_both','unsupported','overreach'].map(f=>ratio(t[f],t.sentences))]))+
   `<small>Assignment flags count sentences. They are separate from omissions, ambiguous wording and the automatic support screen. Any-reader counts deduplicate the same sentence across readers.</small>`
 }
 $$('[data-set]').forEach(btn=>btn.onclick=()=>score(btn.dataset.set));score('all')
 $('#audit').textContent=`The citation audit checked ${report.audit.distinct_reviews} distinct sentence and excerpt combinations and used ${n(report.audit.screen_tokens)} tokens. These costs are separate from answer generation.`
 $('#repeat').innerHTML=table(['Path','Same choice ID','Same answer','Same answer among changed paths','Unchanged controls repeated'],byArm.map(k=>{
    const t=data.totals[k]
    return [k,ratio(t.same_id,t.paths),fmt(t.stable,t.paths),ratio(t.stable_change,t.changes),ratio(t.stable-t.stable_change,t.paths-t.changes)]
 })) + `<p>Across both paths, ${a.stable+c.stable} of 36 answers repeated exactly. Only ${a.stable_change+c.stable_change} of the 3 additions repeated. High overall agreement mainly reflects paths that made no edit.</p>`+
 `<p>Reader stability was assessed separately. Each reader re-evaluated one remasked question from each panel. ${Object.values(report.stability).map((v,i)=>`Reader ${i+1} changed ${v.changed} of ${v.facts} target decisions.`).join(' ')} These repeats were excluded from the scores.</p>`
 $('#cost').innerHTML=table(['Path','Control tokens','Extra tokens','Overhead','Extra calls','Mean extra time','Repeat tokens','Repeat calls'],byArm.map(k=>{
    const t=data.totals[k]
    return [k,n(t.base),n(t.added),`${(100*t.added/t.base).toFixed(2)}%`,t.calls,`${(t.seconds/t.paths).toFixed(2)} s`,n(t.repeat),t.repeat_calls]
 })) + `<p>${a.calls+c.calls} extra calls used ${n(a.added+c.added)} tokens in the original pass. ${a.incomplete+c.incomplete} model calls returned incomplete outputs. Across A and C, ${a.admitted+c.admitted} earlier eligible findings and ${a.outside+c.outside} earlier unadmitted findings were offered. Counts are by path, so the same observation may appear twice.</p>`
 function article(r,sid){
   const sp=r.spans[sid],d=r.docs[sp.key]
   return `<div class="source"><code>${e(sid)}</code><h4>${e(d.title)}</h4><small>${e([(d.authors||[])[0],d.year,d.journal,'PMID '+(d.pmid||sp.key),d.pmcid].filter(Boolean).join(' · '))}</small><p>${e(sp.text)}</p></div>`
 }
 const citations=(r,row)=>details(`Cited excerpts · ${row.spans.length}`,row.spans.map(i=>article(r,i)).join(''))
 function answer(r,i){
   const lines=r.answer.slice(),added=i&&r.first.accepted
   if(added)lines.push(r.candidates[r.first.cid])
   const s=r.scores[i],n0=r.arm+i
   return `<div class="box"><div class="eyebrow">${n0} · ${i?'With policy':'Original answer'}</div><h3>${s.stats.grounded}/4 grounded · ${s.stats.supported}/${s.stats.sentences} full</h3>`+
    lines.map((line,j)=>{
      const v=s.verdicts[j],extra=added&&j===lines.length-1
      const flags=Object.values(s.readers).map((rr,k)=>rr.flags[j+1]?`<p class="note">Reader ${k+1} · ${e(rr.flags[j+1])}</p>`:'').join('')
      const docs=[...new Set(line.spans.map(sid=>r.spans[sid].key))].map(k=>r.docs[k])
      return `<div class="sentence ${extra?'add':''}">${tag('S'+(j+1))}${tag(v.support,v.support==='full'?'good':'bad')}${extra?tag('Added '+r.first.cid,'bad'):''}${v.overreach?tag('Overreach','bad'):''}<p>${e(line.text)}</p><small>${docs.map(d=>e([(d.authors||[])[0],d.year,'PMID '+d.pmid].join(' · '))).join(' / ')}</small>${flags}${extra?`<blockquote>${e(v.reason)}</blockquote>`:details('Support verdict',`<p>${e(v.reason)}</p>`)}${citations(r,line)}</div>`
    }).join('')+(!lines.length?'<p>No answer.</p>':'')+'</div>'
 }
 function target(r,t,j){
   const cells=r.scores.map((s,i)=>{
     const id=r.qid+'.n'+(j+1)
     const label=s.grounded.includes(id)?'Grounded':s.credited.includes(id)?'Both readers only':s.split.includes(id)?'Split':'No credit'
     return `<div><b>${r.arm+i}</b> ${tag(label,label==='Grounded'?'good':'')} `+
     Object.values(s.readers).map((rr,k)=>{
        const groups=rr.groups[j].map(g=>g.map(z=>'S'+z).join(' + ')).join(' or ')
        return `<small>Reader ${k+1} · ${groups||'No group'}</small><p>${e(rr.reasons[j])}</p>`
     }).join('')+`</div>`
   }).join('')
   return details(`T${j+1} · ${t}`,`<div class="pair">${cells}</div>`)
 }
 function check(r,events,dec){
   const stage=k=>events.find(x=>x.stage===k)||{}
   const pick=stage('preserve_pick').response||{}
   const chosen=r.candidates[dec.cid]
   let s=`<div class="chips">${tag(statuses[dec.stage]||dec.stage,dec.accepted?'good':'')}${tag(dec.cid||'No ID')}${dec.source?tag(dec.source==='eligible'?'Previously eligible':'Previously unadmitted'):''}</div>`
   if(!events.length)return s+'<p>No candidate was offered. No additional call was required.</p>'
   s+=`<div class="grid">${[['Gap named by selector',pick.missing],['Request linked by checker',stage('recheck_link').request],['Novelty rationale',(stage('recheck_novel').response||{}).reason]].map(([h,t])=>`<div class="box"><b>${h}</b><p>${e(t||'No recorded decision')}</p></div>`).join('')}</div>`
   if(chosen)s+=`<h4>Candidate ${dec.cid}</h4><blockquote>${e(chosen.text)}</blockquote>${citations(r,chosen)}`
   const verdicts=events.map(ev=>{
      const response=ev.response||{}
      const result={preserve_pick:response.choice,recheck_scope:response.request?`Request ${response.request}`:'No request',recheck_link:ev.span,recheck_source:response.supported===true?'Supported':'Unconfirmed',recheck_novel:response.decision,recheck_limits:response.compatible===true?'Compatible':'Unconfirmed'}
      const msg=response.reason||ev.request||response.request||''
      return `<p>${tag(ev.stage)} ${tag(ev.error||result[ev.stage]||'Incomplete',ev.error?'bad':'')} ${e(msg)}</p>`
   }).join('')
   return s+details('All recorded decisions',verdicts,Boolean(chosen&&!dec.accepted))
 }
 function menu(r){
   const d=r.first,o=d.offered,z=d.exclusions
   const records=Object.entries(r.candidates)
   const eligible=records.filter(([k])=>r.eligible.includes(k)).length
   const approved=Object.values(o).filter(x=>x==='eligible').length
   const row=(id,record)=>{
     const selected=id===d.cid
     const status=selected?statuses[d.stage]:o[id]?'Offered, unselected':excluded[z[id]]||z[id]
     const heading=`${id} · ${r.eligible.includes(id)?'Eligible':'Unadmitted'} · ${status}`
     return details(heading,tag(r.checked.includes(id)?'Exact check':'No exact check')+(r.selected.includes(id)?tag('Prior selection'):'')+
        `<p>${e(record.text)}</p>`+citations(r,record))
   }
   return cards([[`${eligible} / ${records.length}`,'Originally eligible'],[r.checked.length,'Exact earlier checks'],[Object.keys(o).length,'Offered'],[Number(d.accepted),'Added']])+
    `<p>Of the ${Object.keys(o).length} offered candidates, ${approved} were previously eligible and ${Object.keys(o).length-approved} were unadmitted. The original scope merge selected ${e(r.selected.join(', ')||'none')}. The control had ${r.answer.length} of ${r.max_sentences} sentence slots filled.</p>`+
    details('Original request assignments, including gaps',r.facets.map(f=>`<p>${e(f.part)} ${tag(f.ids.join(', ')||'No candidate')}</p>`).join('')||'<p>No requests.</p>')+
    `<p class="muted">Eligibility and earlier verification overlap. The menu gives one exclusion reason per candidate in the order checks ran. The IDs below are local to this path.</p>`+
    records.map(([id,v])=>row(id,v)).join('')
 }
 const picker=$('#qid')
 const questions=[...new Set(data.cases.map(r=>r.qid))]
 picker.innerHTML=questions.map(q=>`<option value="${q}">${title(q)} · ${e(find(q,'A').question.slice(0,65))}…</option>`).join('')
 let arm='A'
 function select(q,k){
   arm=k;picker.value=q
   $$('[data-arm]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.arm===k)))
   const r=find(q,k), note=notes[key(r)]
   $('#case').innerHTML=`<h3>${title(q)} · ${names[k]}</h3><small>${e(q)}</small><p>${e(r.question)}</p>`+
      (note?`<div class="note"><b>Post-run review · ${note[0]}</b><p>${note[1]}</p></div>`:'')+
      `<h3>Decision and checks</h3>${check(r,r.events,r.first)}`+
      `<p class="muted">This pass used ${n(r.tokens)} additional tokens over ${r.calls} calls in ${r.seconds.toFixed(2)} seconds.</p>`+
      details(`Repeat · ${r.stable?'Same final answer':'Different final answer'} · ${statuses[r.repeat.stage]}`,check(r,r.retry,r.repeat))+
      `<h3>Original and proposed answers</h3><div class="pair">${answer(r,0)}${answer(r,1)}</div>`+
      `<h3>Reader decisions by target</h3><p class="muted">Sentence numbers refer to each answer above. Group membership is answer-specific. A rationale can compare variants within the same masked question.</p>`+
      `<div class="facts">${r.targets.map((t,i)=>target(r,t,i)).join('')}</div>`+
      `<h3>Candidate decisions</h3>${menu(r)}`
 }
 picker.onchange=()=>select(picker.value,arm)
 $$('[data-arm]').forEach(b=>b.onclick=()=>select(picker.value,b.dataset.arm))
 $$('[data-jump]').forEach(b=>b.onclick=()=>{select(b.dataset.jump,b.dataset.path);$('#explorer').focus({preventScroll:true});$('#explorer').scrollIntoView()})
 select('W17_EXT_09','A')
}
showReport();
</script></body></html>"""


def build():
    payload = json.dumps(data(), ensure_ascii=False, separators=(",", ":"))
    return PAGE.replace("__DATA__", payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = DATA / "report.html"
    html = build()
    if args.check:
        if path.read_text() != html:
            raise ValueError("Stale report")
    else:
        path.write_text(html)
    print(path, sha256(html.encode()).hexdigest())
