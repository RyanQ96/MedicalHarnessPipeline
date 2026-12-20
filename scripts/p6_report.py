"""Reproducible private P6 review. Use only after scoring is complete."""
from argparse import ArgumentParser
from collections import Counter
from html import escape as h
from pathlib import Path

from scripts import p5_blind as b, p6_readers as readers
from scripts.p5m_report import table, ratio, STYLE
from scripts.p6_stats import stats
from scripts.p6_run import BASE, main as validate
from scripts.p6_preflight import PAPER

ADM = BASE / "blind/administration"
ARMS = ("R", "R_post", "A", "A_post", "B", "B_post", "C_raw", "C_delivered")
COMPARE = [("B_post", "A_post"), ("C_delivered", "B_post"), ("A_post", "R_post"), ("B_post", "R_post")]
NAMES = ("W16 · 1", "W16 · 2", "W14 · 1", "W14 · 2", "W12 · 1", "W12 · 2")


def read():
    validate(True)
    readers.run("score", BASE, True)
    root = BASE / "blind"
    def files(folder):
        return [root / folder / (s + ".jsonl") for s in b.READERS]
    def votes(phase):
        return [root / "chambers" / s / (phase + ".jsonl") for s in b.READERS]
    batches = b.packets(files("readers"))
    ballots = b.decode(ADM, batches, votes("first"), votes("second"), files("sealed"), ARMS, True)
    records = [b.load(BASE / "outputs" / f"{n}.json") for n in range(1, 7)]
    m = b.load(ADM / "metrics.json")
    info = stats(records, m)
    info["timing"] = b.load(BASE / "timing.json")
    info["probe_tokens"] = sum(x["prompt"] + x["completion"] for x in
        (b.load(p)["meta"] for p in (BASE / "probe").glob("*.json")))
    info["plans"] = dict(Counter(r["action"] for rec in records
                                for r in (rec["result"]["plan"] or {}).get("rows", [])))
    info["failed_plans"] = sum(not r["result"]["plan"] for r in records)
    return records, {r["question_sha256"]: r["arms"] for r in ballots}, m, info


def outcomes(m, info):
    data = []
    for a in ARMS:
        s, r = m["arms"][a], info["retention"][a]
        data.append([a, s["credited"], s["grounded"], s["strict"], s["shared"],
                     ratio(r["retained"], r["at_risk"]), r["lost"], r["new"],
                     ratio(s["supported"], s["sentences"]), s["misbound_any"], s["overreach_any"],
                     s["empty"], s["split"], s["unresolved"]])
    return table(["Arm", "Both", "Grounded", "Strict", "Shared", "Kept / R_post", "Lost", "New",
                  "Full / sent.", "Misbound", "Overreach", "Empty", "Split", "Abstain"], data)


def pairs(m, info):
    data, dims = [], []
    for left, right in COMPARE:
        p = next(x for x in m["pairs"] if {x["left"], x["right"]} == {left, right})
        gain, loss, win, lose = ("gained","lost","wins","losses") if p["left"] == left else (
            "lost","gained","losses","wins")
        def wtl(x):
            return f"{x[win]} / {x['ties']} / {x[lose]}"
        change = p["drift"]["grounded"]
        pref = p["preference"]
        x = info["pairs"][left + "_vs_" + right]
        data.append([left + " vs " + right, change[gain], change[loss], wtl(change), wtl(pref),
                     pref["split"], pref["abstain"], x["text_changed"], x["rendered_changed"],
                     x["visible_only"]])
        dims.append([left + " vs " + right] + [wtl(p["dimensions"][d]) for d in
                    ("direct","coverage","order","reference","concise")] + [p["content"]["eligible"]])
    return (table(["First vs second", "New", "Lost", "Grounded W/T/L", "Preference W/T/L", "Split",
                   "Abstain", "Text Δ", "Export Δ", "Local only"], data)
            + '<p class="note">Whole-answer dimensions give agreed wins, ties and losses. Any remaining questions reflect disagreement or abstention. Style pairs require both readers to agree on equivalence, matched grounded targets, clean support and valid or unnecessary relationships.</p>'
            + table(["First vs second", "Direct", "Coverage", "Order", "Antecedents", "Economy", "Style pairs"], dims))


def report(records, votes, metrics, info):
    from scripts.p6_view import case_html
    findings = (PAPER / "findings.txt").read_text().strip().splitlines()
    cases = []
    summary = []
    scores = {x["question_sha256"]: x["arms"] for x in metrics["items"]}
    targets = b.targets()
    for i, rec in enumerate(records, 1):
        q = b.qhash(rec["input"]["question"])
        facts = "".join(f"<li>T{j} · {h(t)}</li>" for j,t in enumerate(targets[q], 1))
        summary.append([NAMES[i-1], len(rec["input"]["selected"]), len(rec["input"]["sources"])] +
                       [len(scores[q][a]["grounded"]) for a in ("R_post","A_post","B_post","C_delivered")] +
                       [rec["result"]["correction"]["state"]])
        text = case_html(i, rec, votes[q], scores[q])
        cases.append(f'<div class="case" data-case="{i}"><details><summary>Four provisional targets</summary><ul>{facts}</ul></details>{text}</div>')
    menu = "".join(f'<option value="{i}">{h(n)}</option>' for i,n in enumerate(NAMES, 1))
    counts = info["correction"]
    costs = info["cost"]
    total = costs["total"]
    cost_table = table(["Operation","Calls","Input","Output","Total","Truncated","Error incl. truncation","Missing usage"],
        [[k, v["attempts"], v["prompt"], v["completion"], v["prompt"]+v["completion"],
          v["truncated"], v["errors"], v["missing"]] for k,v in (list(costs["operations"].items()) + [("Total",total)])])
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Medical Harness | P6</title>
<style>{STYLE}
.case details{{overflow:auto}}.case details details{{background:#f5f9f7}}.case pre{{white-space:pre-wrap;overflow-wrap:anywhere}}
.case table td,.case table th{{white-space:normal;min-width:110px;vertical-align:top}}.case li{{margin:.6em 0}}
.nowrap{{overflow:auto}}.case>details:first-child{{margin:24px 0}}
</style><header><div><small>SPARK TASK 2 · P6.V1 · RETIRED DEVELOPMENT REPLAY</small>
<h1>Can a full answer preserve verified evidence?</h1>
<p>{h(findings[0])}</p><nav><a href="#context">Context</a><a href="#results">Results</a>
<a href="#qa">Questions, answers &amp; references</a><a href="#cost">Cost &amp; limitations</a></nav></div></header>
<main><section id="context"><h2>What changed in the pipeline</h2>
<p>Six questions from the previously used W16, W14 and W12 panels were selected by question hash after excluding P5.S. The research team developed the questions and reference targets. The competition supplies the task format. All evidence comes from the frozen upstream archive. No gold target, prior verdict or historical final comparison went to the Writer.</p>
{table(["Arm","Input and action"],[
("R","Replay only the original selected single-report findings in order."),
("A","Write a complete answer from the same menu and selection flags."),
("B","Plan cited result and context pointers first. Use the identical Writer with the plan added."),
("C","Audit admitted B. Permit one local edit, then verify the entire result and its relationships.")])}
<p>R, A and B use a common admission step. The suffix _post shows what survived. C_raw is the proposed list if changed and B_post otherwise. C_delivered includes only accepted changes. An empty B stays empty. Original wording is optional. Scientific meaning and links to the right source matter.</p></section>
<section id="results"><h2>What the two readers found</h2>
{"".join("<p>"+h(x)+"</p>" for x in findings[1:] if x)}
{outcomes(metrics, info)}
<p class="note">Each arm faces 24 targets. Both gives joint coverage. Grounded additionally requires a sufficient sentence group per reader with every member fully supported by both. Shared requires the same group. Strict excludes attribution and overreach flags. Retention is relative to grounded R_post targets. Full support uses each sentence’s own excerpts. Split and abstention count targets.</p>
<h3>Paired changes</h3>{pairs(metrics, info)}
<p class="note">The first two comparisons were prespecified. Positive differences favor the first arm. Gains and losses count specific targets. Wins, ties and losses count questions. Local only means the links changed without a change to the actual rendered submission.</p>
{table(["Question","Selected","Sources","R_post","A_post","B_post","C_delivered","C disposition"],summary)}
</section>
<section id="qa"><h2>Questions, answers and original references</h2>
<label>Choose a retired question<select id="question">{menu}</select></label>
<p class="note">All A and B prose and any C edits were generated this round. R reuses the archived original findings. Open a version to inspect both reads, the evidence and the actual export. These are research outputs and can contain errors.</p>
{"".join(cases)}</section>
<section id="cost"><h2>Cost and limitations</h2>
<p>Across six questions, {counts["triggered"]} edits were triggered, {counts["proposed"]} produced a changed list, {counts["fallback"]} reverted and {counts["delivered"]} survived. B had {info["failed_plans"]} absent or invalid plans. Stable within-sentence deduplication removed {info["duplicates"]["total"]} redundant citation IDs.</p>
{cost_table}
<p>End-to-end execution took {info["timing"]["wall_seconds"]:.1f} seconds including stage startups. Two synthetic probes used {info["probe_tokens"]:,} tokens separately. The original launcher stopped before it sent any requests because its local guard rejected the probe cap. The amended transport enforces each frozen role and cap. That initial setup is outside the dispatch timer.</p>
<p>Frozen Qwen3.5-35B-A3B with thinking off handled generation and revision. GPT-OSS-20B low handled admission. Two independent AI readers first assessed the entire answer and citation support, then saw masked targets only after both first ballots were locked. They may share biases. The comparison measures a single pass on six retired questions. There is no independent clinical adjudication or generalization claim.</p></section>
<footer>Medical Harness · Private research report · December 20, 2026 · Competition defaults unchanged</footer></main>
<script>
const selector=document.getElementById('question');
function choose(){{for(const c of document.querySelectorAll('.case'))c.hidden=c.dataset.case!==selector.value}}
selector.addEventListener('change',choose);choose();
</script></html>"""


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--html", action="store_true")
    args = parser.parse_args()
    records, votes, metrics, info = read()
    b.seal(BASE / "analysis.json", info, (BASE / "analysis.json").exists())
    if args.html:
        (BASE / "P6.html").write_text(report(records, votes, metrics, info))
    print("Reconciled schedules, exports, ballots and target sets")
