"""Prepend the 2026-12-26 night-iteration section (dev rounds + sealed held-out validation) to docs/v2/notes.html."""
import json
from pathlib import Path

ROOT = Path("/home/qiurui96/MedicalHarness")
R = ROOT / "runs"
gold = {json.loads(l)["qid"]: json.loads(l) for l in open(ROOT / "eval/v2_final34_gold.jsonl")}
gold40 = {json.loads(l)["qid"]: json.loads(l) for l in open(ROOT / "eval/v2_heldout40_gold.jsonl")}


def st(q, g):
    return g.get(q, {}).get("stratum") or ("official" if q.startswith("PMT2") else "other")


def macro(run, qs, k):
    S = json.load(open(R / run / "eval/scores.json"))["per_question"]
    vals = [(S[q]["mean"].get(k) or 0.0) if q in S else 0.0 for q in qs]  # a failed export counts as 0
    return 100 * sum(vals) / len(vals)


dev = {"v2.0 (frozen)": "v2-final34-cold", "r1a": "v2-dev34-r1a", "r1b": "v2-dev34-r1b", "r1c": "v2-dev34-r1c", "r1e (chosen)": "v2-dev34-r1e"}
allq = sorted(json.load(open(R / "v2-final34-cold/eval/scores.json"))["per_question"])
strata = {}
for q in allq:
    strata.setdefault(st(q, gold), []).append(q)
order = ["clinical_named", "clinical_open", "basic_open", "official", "other"]
h = ["<h2>Night iteration 2026-12-26 (v2.1): dev rounds, then one validation on a fresh sealed held-out set</h2>",
     "<p><b>Protocol.</b> All 34 earlier questions became the development set. A fresh held-out set of 40 unused EXT questions "
     "(seed 20261226; 16 basic_open, 12 clinical_open, 12 clinical_named) was sealed and committed before any change "
     "(<code>eval/v2_heldout40_*</code>, commit 52e6052e) and not inspected until the final candidate was frozen. Every round: cold-start "
     "batch on 4 shared H100s, two independent Claude readers per answer (target-blind claim inventory, then matching + excerpt support), "
     "macro scores by stratum. The final candidate was chosen by dev all-question GNF1 (failed exports count 0); only that candidate "
     "and the frozen v2.0 baseline were judged on the held-out set.</p>",
     "<h3>Development rounds (dev34, two readers)</h3><table><tr><th>run</th><th>all GNF1</th><th>GNP</th><th>GNR</th>" +
     "".join(f"<th>{s}</th>" for s in order) + "<th>excerpt GNF1</th><th>strict GNF1</th></tr>"]
for name, run in dev.items():
    h.append(f"<tr><td>{name}</td><td class='n'><b>{macro(run, allq, 'GNF1'):.1f}</b></td><td class='n'>{macro(run, allq, 'GNP'):.1f}</td>"
             f"<td class='n'>{macro(run, allq, 'GNR'):.1f}</td>" + "".join(f"<td class='n'>{macro(run, strata[s], 'GNF1'):.1f}</td>" for s in order) +
             (f"<td class='n'>{macro(run, allq, 'GNF1_excerpt'):.1f}</td>" if run != "v2-final34-cold" else "<td>-</td>") +
             f"<td class='n'>{macro(run, allq, 'GNF1_strict'):.1f}</td></tr>")
h.append("</table><p class='small'>Stratum sizes: " + ", ".join(f"{s} {len(strata[s])}" for s in order) +
         ". r1c lost one export (planner looped to max tokens on W11_EXT_10, counted 0); v2.1d added a re-plan / minimal-plan fallback and "
         "map/write fallbacks so a question can no longer be lost to one failed call.</p>")
h.append("""<h3>What each round changed (all general mechanisms; no question-specific rules)</h3><ul>
<li><b>D1 excerpt identity (export only)</b>: when a sentence names a trial, the cited paper's unit that prints the name (usually the NEJM/Lancet
'(Funded by ...; ACRONYM ClinicalTrials.gov number ...)' line) is added to the verbatim excerpt. Component test with the answers held fixed and
only the excerpt re-judged: primary GNF1 67.2 &rarr; 67.5 (unchanged), strict 27.8 &rarr; 36.7; on the 12 touched questions strict 18.1 &rarr; 55.3
(untouched questions moved within &plusmn;6.5, the re-judging noise of strict).</li>
<li><b>r1a</b>: registry-line phrase retrieval for named studies (exact token order: <i>"EARLY-AF ClinicalTrials.gov"</i>, <i>"The STRENGTH
Randomized Clinical Trial"</i>), +3 primary-report bonus for those hits; identity guard (drop a sentence that names a question trial none of its
cited papers prints); writer rule against moving a trial name onto another study. All 4 previously missed primary reports were read
(BELINDA, STRENGTH, EARLY-AF, DELIVER; until r1e BELINDA came in through the follow-up round); clinical_named 71.3 &rarr; 82.8; W16_EXT_02 0 &rarr; 100.</li>
<li><b>r1b</b>: fixes from a 10-analyst first-error analysis of all 34 questions: map card ids (the map cited paper ids, so PMT2_1/PMT2_2
had empty plans), reader label validation (a trial acronym the paper never prints is removed, e.g. ACCENT II on the SONIC report) with the
identity unit carried in card context (verify and export), number parsing (spelled-out compounds, '47 000', 10^9), journal-name bonus bug,
planner limited to studies the question names, review conclusions allowed as findings (zero-finding reads 499 &rarr; 350 of ~995), card-faithful
key points (&le;3 cards, no unrequested reasons or recommendations), evidence-level near-tie fill with a narrative-review cap. Precision rose
(GNP 73.0 &rarr; 77.4) but recall fell (GNR 72.7 &rarr; 68.3): the verifier/fallback path dropped supported sentences.</li>
<li><b>r1c</b>: keep a sentence whose rewrite only strips an excerpt-supported study name; fallback de-duplicated by stated result numbers; the
writer must cover every key point. GNR back to 72.9 with GNP 76.2.</li>
<li><b>r1e</b> (chosen, commit 588b3c5b): corrections suggested by two synthesis agents that replayed changes against fixed verdicts:
an unchanged verifier rewrite counts as supported (dropping them cost ~2.7 points); sentence-level number check now repairs from the same
cited paper's units (exported verbatim) and parses '.017' and identifier digits (GOG-0213, IMpassion130); number-free drafts fall back only to a
card they paraphrased; neutral prompt examples (dev entities removed) and no single-question planner rule.</li></ul>""")
# held-out
hc = ROOT / "docs/v2/results/night/heldout40_v20_vs_v21e.json"
if hc.exists():
    c = json.load(open(hc))
    keys = ["GNP", "GNR", "GNF1", "GNF1_excerpt", "GNF1_strict"]
    h.append("<h3>Validation on the sealed held-out 40 (two readers each)</h3><table><tr><th>stratum</th><th>n</th>" +
             "".join(f"<th>v2.0 {k}</th>" for k in keys[:3]) + "".join(f"<th>v2.1e {k}</th>" for k in keys) + "</tr>")
    for name in ["ALL", "basic_open", "clinical_open", "clinical_named"]:
        r = c["strata"].get(name)
        if not r:
            continue
        f = lambda v: "-" if v is None else f"{v:.1f}"
        h.append(f"<tr><td>{name}</td><td class='n'>{r['n']}</td>" + "".join(f"<td class='n'>{f(r['base'][k])}</td>" for k in keys[:3]) +
                 "".join(f"<td class='n'>{'<b>' if k == 'GNF1' else ''}{f(r['cand'][k])}{'</b>' if k == 'GNF1' else ''}</td>" for k in keys) + "</tr>")
    h.append(f"</table><p>Paired difference v2.1e &minus; v2.0: <b>{c['delta_GNF1']:+.1f}</b> GNF1 points (95% bootstrap CI "
             f"{c['delta_GNF1_ci95'][0]:+.1f} to {c['delta_GNF1_ci95'][1]:+.1f}); questions better / worse / tied (&plusmn;2 points): "
             f"{c['wins']} / {c['losses']} / {c['ties']}.</p>")
    t20 = json.load(open(R / "v2-heldout40-v20/cold_batch.json"))
    t21 = json.load(open(R / "v2-heldout40-v21e/cold_batch.json"))
    h.append(f"<p><b>Timing on the held-out 40</b> (4 H100s shared with another user's jobs at 80-100% utilisation, so slower than the first "
             f"night's 9.7 s): v2.1e cold start {t21['server_cold_start_s']} s, batch {t21['batch_wall_s']} s, cold start &rarr; all 40 valid exports "
             f"{t21['cold_to_all_exports_s']} s = <b>{t21['amortized_cold_s_per_question']} s/question</b> (warm {t21['amortized_warm_s_per_question']} s); "
             f"single-question latency with 40 in flight mean {t21['latency_mean_s']} s, max {t21['latency_max_s']} s; {t21['usage']['calls']} LLM calls; "
             f"0 failures. v2.0 under the same conditions: {t20['amortized_cold_s_per_question']} s/question.</p>")
h.append("""<h3>Known open problems after this night</h3><ul>
<li>Run-to-run variance is large at question level (temperature 0 but batch-dependent decoding): rounds with +3 to +8 mean gains still lose
8-15 of 34 questions. Small effects need two replicate runs per config.</li>
<li>Official samples stay low (17-27 across rounds, n=6): two-paper expert references, figure/supplement-only facts and an out-of-corpus report.</li>
<li>W16_EXT_09 regressed in r1b/r1e (the map built the '1998 study' answer from a different 1998 paper); W14_EXT_16 and PMT2_2 also lower.</li>
<li>Not yet done (ranked by the analysis): decoder-enforced card ids (schema enum), objective follow-up triggers (facet unanswered, named study
without its own report), one result and one paper per numeric sentence, citation repair from sibling cards before deletion, a case-sensitive
acronym check on registry hits, judge rubric clarifications (identity from body descriptors, same-result details).</li></ul>""")
notes = ROOT / "docs/v2/notes.html"
old = notes.read_text()
marker = "<h2>Night iteration 2026-12-26"
if marker in old:
    old = old[old.index("<h2>Final measured run"):] if "<h2>Final measured run" in old else old
notes.write_text("\n".join(h) + "\n" + old)
print("notes updated")
