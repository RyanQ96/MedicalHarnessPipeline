"""Post-unmask P5.M review, private HTML. Never copy opaque aliases or model service logs."""
from collections import Counter
from html import escape as h
from pathlib import Path

from scripts import p5_blind as blind
from scripts.p5m_finish import MASK, audit
from scripts.p5m_run import RUN, source, SETTINGS, BUNDLES
from scripts.p5_metrics import evaluate

ROOT = MASK / "administration"
NAMES = dict(qwen_off="Qwen · off", qwen_on="Qwen · on", gpt_low="GPT-OSS · low")
PANELS = ["W16 · Pediatric reflux", "W14 · Amyloid cardiomyopathy", "W12 · Sepsis"]
LABELS = [b + "_" + s for b in BUNDLES for s in SETTINGS]


def checked():
    def paths(folder):
        return [MASK / folder / (r + ".jsonl") for r in blind.READERS]
    def votes(stage):
        return [MASK / "chambers" / r / (stage + ".jsonl") for r in blind.READERS]
    batches = blind.packets(paths("readers"), blind.panel("M"))
    keys = paths("sealed")
    manifest = blind.load(MASK / "commitments.json")
    require = blind.require
    require(blind.file_hashes(keys) == manifest["sealed"] and
            blind.file_hashes(paths("readers")) == manifest["readers"], "Uncommitted reader files")
    decoded = blind.decode(ROOT, batches, votes("first"), votes("second"), keys, manifest["arms"], check=True)
    metrics = evaluate(decoded)
    blind.seal(ROOT / "metrics.json", metrics, True)
    items, costs = audit()
    raw = {x["question_sha256"]: x["arms"] for x in decoded}
    by_q = {x["question_sha256"]: x["arms"] for x in metrics["items"]}
    # Confirm the revealed map against audited first-pass outputs, even if both mappings agree.
    from scripts.p5m_packets import _project
    for x in items:
        q = blind.qhash(x["question"])
        for arm, answer in x["arms"].items():
            require(_project(answer)[0] == raw[q][arm]["visible"], "Source-to-ballot mismatch")
    return items, costs, raw, by_q, metrics


def label(a):
    b, s = a.removesuffix("_post").split("_", 1)
    return b + " / " + NAMES[s]


def failure(i, arm, wave="first"):
    b, s = arm.removesuffix("_post").split("_", 1)
    payload = blind.load(RUN / wave / str(i) / b / (s + ".json"))
    if payload["meta"]["error"]:
        return payload["meta"]["error"]
    rows = payload["result"]["sentences"]
    errors = []
    if not 1 <= len(rows) <= 10:
        errors.append("empty or over ten sentences")
    for n, row in enumerate(rows, 1):
        ids = row["source_ids"]
        if not row["text"].strip():
            errors.append(f"S{n} empty text")
        if not ids:
            errors.append(f"S{n} missing citation")
        if len(set(ids)) != len(ids):
            errors.append(f"S{n} duplicate citation")
        if set(ids) - set(source(i, b)):
            errors.append(f"S{n} unknown citation")
    return ", ".join(errors)


def table(head, rows):
    def cells(tag, cols):
        return "<tr>" + "".join(f"<{tag}>{h(str(x))}</{tag}>" for x in cols) + "</tr>"
    return ('<div class="scroll"><table><thead>' + cells("th", head) + '</thead><tbody>'
            + "".join(cells("td", r) for r in rows) + "</tbody></table></div>")


def title(a, post=False):
    return label(a) + (" · admitted" if post else " · raw")


def ratio(n, d):
    return f"{n}/{d}" if d else "—"


def summaries(metrics):
    rows = []
    for base in LABELS:
        for suffix in ("", "_post"):
            s = metrics["arms"][base + suffix]
            rows.append([title(base, bool(suffix)), s["credited"], s["grounded"], s["shared"], s["strict"],
                         ratio(s["supported"], s["sentences"]), s["misbound_any"], s["overreach_any"],
                         s["empty"], s["split"], s["unresolved"]])
    return table(["Condition", "Both /12", "Grounded /12", "Shared", "Strict", "Full sentences",
                  "Misbound", "Overreach", "Empty /3", "Split", "Unresolved"], rows)


def resources(costs):
    def total(data):
        return f'{data["prompt"] + data["completion"]:,}'
    rows = []
    for a in LABELS:
        c = costs["arms"][a]
        rows.append([label(a), total(c["first"]), total(c["logical_admission"]), total(c["repeat"]),
                     ratio(c["identical_valid"], c["both_valid"]), c["first"]["truncated"],
                     c["first_failures"].get("invalid_links_or_count", 0)])
    return table(["Condition", "Writer", "Admission", "Repeat", "Exact / valid pairs",
                  "Truncated /3", "Invalid /3"], rows)


def comparisons(metrics):
    pairs = {(r["left"], r["right"]): r for r in metrics["pairs"]}
    rows = []
    for suffix in ("", "_post"):
        for a, b in (("B_gpt_low", "B_qwen_off"), ("E_gpt_low", "E_qwen_off"),
                     ("E_gpt_low", "B_gpt_low"), ("E_qwen_off", "B_qwen_off")):
            x, y = a + suffix, b + suffix
            p = pairs[tuple(sorted((x, y)))]
            d, v = p["drift"]["grounded"], p["preference"]
            w, l = ("wins", "losses") if x < y else ("losses", "wins")
            g, z = ("gained", "lost") if x < y else ("lost", "gained")
            rows.append([("Post" if suffix else "Raw"), label(x), label(y), d[g], d[z],
                         f'{d[w]} / {d["ties"]} / {d[l]}', f'{v[w]} / {v["ties"]} / {v[l]}',
                         v["split"], v["abstain"], p["content"]["eligible"]])
    return table(["Stage", "First", "Second", "Gains", "Losses", "Facts W/T/L", "Overall W/T/L",
                  "Split", "Abstain", "Style pairs"], rows)


def groups(g):
    if g is None:
        return "Abstain"
    return " or ".join("+".join(f"S{i}" for i in group) for group in g) or "Missing"


def detail(i, a, answer, votes, facts, score):
    rows = answer["sentences"]
    issue = failure(i, a)
    status = "Admitted" if a.endswith("_post") else "Raw"
    block = [f'<p class="tag">{status} · {label(a)} · {score["stats"]["grounded"]}/4 grounded</p>']
    if not rows:
        block.append('<p class="note">Empty response. ' + h(issue or "No sentence survived admission.") + '</p>')
    else:
        block.append('<div class="prose">' + " ".join(
            f'{h(s["text"])} <sup>S{k}</sup>' for k, s in enumerate(rows, 1)) + '</div>')
    block.append("<h4>Whole answer</h4>")
    dims = ("direct", "coverage", "order", "reference", "concise")
    block.append(table(["Reader", "Rank", *dims, "Relation"],
                       [[j, r["rank"] or "—", *["—" if r[k] is None else r[k] for k in dims], r["relation"]]
                        for j, r in enumerate(votes["first"], 1)]))
    for j, r in enumerate(votes["first"], 1):
        block.append(f'<p><b>R{j}</b> {h(r["why"])}</p>')
    if rows:
        block.append("<h4>Sentence support and exact excerpts</h4>")
    for k, s in enumerate(rows, 1):
        judgment = [v["sentences"][k-1] for v in votes["first"]]
        caption = " / ".join(v["support"] for v in judgment)
        block.append(f'<details><summary>S{k} · {caption} · {h(s["text"])}</summary>')
        for j, v in enumerate(judgment, 1):
            flags = "".join(" · " + f for f in ("misbound", "overreach") if v[f])
            block.append(f'<p><b>R{j} · {v["support"]}{flags}</b> {h(v["why"])}</p>')
        for sid in s["source_ids"]:
            src = answer["sources"][sid]
            block.append(f'<blockquote><b>{h(src["record_id"])} · {src["year"]}</b> {h(src["title"] or "")}'
                         f'<br>{h(src["text"])}</blockquote>')
        block.append("</details>")
    block.append("<h4>Reference targets and sufficient groups</h4>")
    for k, fact in enumerate(facts, 1):
        name = "Grounded" if f"t{k}" in score["grounded"] else (
            "Both readers only" if f"t{k}" in score["credited"] else "No joint credit")
        block.append(f'<details><summary>{k} · {name} · {h(fact)}</summary>')
        for j, v in enumerate(votes["second"], 1):
            entry = v[k-1]
            block.append(f'<p><b>R{j} · {groups(entry["groups"])}</b> {h(entry["why"])}</p>')
        block.append("</details>")
    return "".join(block)



STYLE = """
:root{--ink:#132e38;--muted:#46636a;--line:#c8d7d5;--paper:#f6f7f2;--green:#116756}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 system-ui,sans-serif}
main,header>div{width:min(1150px,94vw);margin:auto}header{background:#103b41;color:#fff;padding:42px 0}
h1{font-size:clamp(32px,5vw,54px);line-height:1.05;letter-spacing:-.04em;max-width:880px;margin:.35em 0}
h2{font-size:27px;line-height:1.22;letter-spacing:-.02em;margin:0 0 .65em}h4{margin-bottom:8px}
header p{color:#d7ece9;font-size:18px;max-width:870px;margin-bottom:0}
small,.tag{font:700 13px/1.5 ui-monospace,monospace;letter-spacing:.04em}.tag{color:var(--green)}
nav{display:flex;gap:1.5em;padding-top:22px;flex-wrap:wrap}nav a{color:#c6f6d9;text-underline-offset:4px}
section{margin:32px 0;border-top:1px solid var(--line);padding-top:22px}
.scroll{overflow:auto;background:#fff;border:1px solid var(--line);border-radius:9px}
table{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
th,td{padding:10px 12px;text-align:left;white-space:nowrap}th{background:#d9eae5}
td{border-top:1px solid #dce5e1}tr:nth-child(even){background:#f5f9f7}p{max-width:90ch}
.note{font-size:15px;color:var(--muted)}.prose,blockquote{font:18px/1.6 Georgia,serif;background:white;padding:20px;border-left:4px solid #399e82;margin:14px 0}
blockquote{font-size:16px;border-color:#9ab9bc}blockquote b{font:600 13px/1.5 system-ui}
sup{font:700 11px ui-monospace,monospace;color:#147061}
details{margin-top:10px;padding:12px 16px;background:white;border:1px solid var(--line);border-radius:7px}
summary{cursor:pointer;font-weight:550}select{font:inherit;display:block;max-width:100%;border-radius:6px;padding:10px;background:white;color:var(--ink);border:1px solid var(--green)}
.controls{display:flex;flex-wrap:wrap;gap:1em;align-items:end;margin-bottom:22px}label{font-size:15px;font-weight:650}
footer{padding:26px 0 50px;color:var(--muted)}[hidden]{display:none!important}
"""


def report():
    items, costs, votes, scores, metrics = checked()
    facts = blind.targets()
    sections = []
    for i, item in enumerate(items, 1):
        key = blind.qhash(item["question"])
        for a, answer in item["arms"].items():
            entry = (f'<article data-q="{i}" data-a="{a}" hidden><p>{h(item["question"])}</p>' +
                     detail(i, a, answer, votes[key][a], facts[key], scores[key][a]) + '</article>')
            sections.append(entry)
    opts = "".join(f'<option value="{i}">{x}</option>' for i, x in enumerate(PANELS, 1))
    settings = "".join(f'<option value="{a}">{label(a)}</option>' for a in LABELS)
    finding = (blind.PAPER / "findings.txt").read_text().strip().splitlines()
    contents = "".join("<p>" + h(v) + "</p>" for v in finding[1:] if v)
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>P5.M | Scientific synthesis</title><style>{STYLE}</style>
<header><div><small>MEDICAL HARNESS &nbsp; / &nbsp; SPARK TASK 2 &nbsp; / &nbsp; P5.M</small>
<h1>Scientific synthesis under a fixed output budget</h1>
<p>{h(finding[0])}</p><nav><a href="#context">Context</a><a href="#results">Results</a>
<a href="#example">Questions &amp; evidence</a><a href="#paired">Paired comparisons</a><a href="#cost">Cost &amp; limits</a></nav></div></header>
<main><section id="context"><h2>What this comparison tests</h2>
<p>Three previously used development questions came from W16, W14 and W12. We selected the first question in each fixed P5.S panel by question hash. Our team constructed these questions and their four provisional targets per question. The competition provided the task format. The trial evidence comes from archived publication abstracts and excerpts. All displayed answers were generated for P5.M.</p>
<p><b>B</b> supplies the existing eligible findings and their exact sources. <b>E</b> uses privileged source locations and selected study context. Each E finding repeats an original excerpt. Neither prompt includes reference answers or prior assessments. E changes access, length and presentation. It is a diagnostic condition that cannot be used as a competition strategy.</p>
{table(["Panel", "B papers", "B excerpts", "E papers", "E excerpts"], list(zip(PANELS,(3,3,1),(24,14,4),(2,3,3),(6,10,14))))}
<p>We asked for one coherent, direct scientific answer with sentence-level citations. Qwen3.5-35B-A3B ran with thinking off and on. GPT-OSS-20B used low reasoning. Each had the same 2,048-token completion limit, including reasoning. The model, tokenizer and reasoning interface differ across families.</p></section>
<section id="results"><h2>What survived generation and verification</h2>{contents}
{summaries(metrics)}
<p class="note">Both means both readers could identify sufficient sentences. Grounded adds full citation support from both readers for each reader’s group. Shared requires an identical sufficient supported group. Strict excludes group members flagged for attribution or overreach by either reader. Misbound and overreach count flagged sentences. A dash means no eligible denominator.</p>
<p class="note">Raw measures complete renderable outputs. Unrenderable answers count as empty. Admission checks numeric provenance, local support and whole-answer relationships. It can remove sentences or abstain. The same GPT-OSS family performed admission for every writer, so post-admission comparisons can reflect model affinity. Historical fallback was disabled.</p></section>
<section id="example"><h2>Questions, answers and references</h2>
<div class="controls"><label>Development question<select id="q">{opts}</select></label>
<label>Evidence and writer<select id="a">{settings}</select></label>
<label>Stage<select id="stage"><option value="">Raw</option><option value="_post">After admission</option></select></label></div>
<p class="note">R1 and R2 are independent AI reads of separately randomized packets. Each first judged whole answers and sentence support without targets. Both sets of judgments were locked before they received targets for minimal sentence groups. Rank 1 is best within a question. Each dimension runs from 0 to 2. Open any row below to inspect the two rationales and original excerpts.</p>
{"".join(sections)}</section>
<section id="paired"><h2>Paired comparisons</h2>
{comparisons(metrics)}
<p class="note">All changes favor the first member when positive. Gains and losses count target identities. Wins, ties and losses count questions. A reader split or abstention has its own column. Identical displayed answers tie automatically. Style pairs require different prose, agreement on equivalent content, the same grounded targets, full support and no safety or relation issue. The thinking-on setting failed to complete, so a quality ranking against it is uninformative.</p></section>
<section id="cost"><h2>Cost and repeatability</h2>
{resources(costs)}
<p>Token totals include input and completion. Repeat runs reverse question order and never select a better answer. Exact stability compares both sentence text and ordered links when both attempts were renderable. No cache-controlled latency claim is possible.</p>
<p>First generation used 61,973 tokens. Repeat generation used 62,129. Common admission used 26,224 across 20 requests. The three readiness probes used another 1,219. The initial service launch failed while linking CUDA before any request. The child process library path was corrected before the first probe. No changes to the frozen questions or prompts were made.</p>
<p>Two AI readers can share biases. Targets are provisional and the three questions were seen before. There is no external medical adjudication, independent generalization estimate, new retrieval run or competition score here.</p></section>
<footer>Private research review · December 20, 2026 · Frozen weights · Competition defaults unchanged</footer></main>
<script>
const question=document.getElementById('q'),arm=document.getElementById('a'),stage=document.getElementById('stage');
function showAnswer(){{for (const row of document.querySelectorAll('article')) row.hidden=!(row.dataset.q===question.value && row.dataset.a===arm.value+stage.value)}}
for(const el of [question,arm,stage]) el.addEventListener('change',showAnswer);
showAnswer();
</script></html>"""
    return html


if __name__ == "__main__":
    target = Path("data/p5m/P5M.html")
    target.write_text(report())
