"""Read-only English inspector for EF4B and EF4C development evidence."""
from argparse import ArgumentParser
from html import escape
import json
from pathlib import Path

from medharness.pipeline import Harness
from scripts.ef3_run import checkpoint

ACTIONS = {"observed": "Recorded gaps", "reopen_all": "Reopen all", "time_probe": "Time check"}
NAMES = {"D": "Direct", "S": "Study Map", "I": "Independent"}
NOTES = {
    "EF2_EXT_06": ("Which gap brings back the week 12 results?",
        "The week 24 sleep result was linked to the SKYLIGHT 2 week 12 request. A time check reopens only that link. "
        "The target paper moves from sixth in the 30-paper pool to first among the unopened reports. "
        "Four of six single reopenings reach it. Reopening everything puts it third, outside the two-paper limit. "
        "The time check itself misses W4 and W12. The severity estimates for 45 mg are both −0.29. Their standard "
        "errors differ, 0.06 at week 4 and 0.08 at week 12. Retrieving both values still leaves a binding problem."),
    "W17_EXT_01": ("What happens when the result contradicts the premise?",
        "A same-report read exposes the Caravaggio results. Direct nomination missed both. The independent reader "
        "found them but the matcher treated the question about an increase as requiring an increase. The estimate "
        "with a confidence interval spanning one remains relevant to that question. Two other fields were unresolved. "
        "The primary Hokusai report is outside the 30-paper pool. A secondary source gives partial evidence."),
    "W17_EXT_11": ("When does an outcome become background?",
        "All four result lines were already present. The clone count was used only as context by D. "
        "No reader proposed it as a result. Repeating an identical I request produced two additional direct "
        "results. The three methods have different candidate costs even with equal call caps."),
    "EF2_EXT_03": ("Which vaccine does each result belong to?",
        "Every reader found all four requested result lines. D still linked two of them to the opposite vaccine "
        "in its raw proposals. A correct report ID cannot independently supply dose, formulation or the confidence "
        "level. The original question requests the reported confidence level rather than a universal 95%.")
}


def read(path):
    return json.loads(Path(path).read_bytes())


def table(heads, rows):
    return ('<div class="scroll"><table><thead><tr>' + ''.join(f'<th>{escape(h)}</th>' for h in heads)
            + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(f'<td>{escape(str(v))}</td>' for v in row)
              + '</tr>' for row in rows) + '</tbody></table></div>')


def action(c, d):
    name = c["name"]
    if name in ACTIONS:
        return ACTIONS[name]
    i = c["reopened"][0]
    return f'{i} · ' + d["requirements"][i-1]


def steps(row, d):
    parts = [("Initial window", d["first"]), ("Same reports", row["reread"]),
             ("Original order", row["old"]), ("Reranked", row["final"])]
    flow = ''.join(f'<div><small>{name}</small><strong>{len(items["direct"])}/4</strong>'
                   f'<small>{", ".join(items["direct"]) or "No anchors"}</small></div>' for name, items in parts)
    ranks = ', '.join(f'{k} at rank {v}' for k, v in row["ranked"].items() if v is not None)
    return (f'<div class="flow">{flow}</div>'
            '<p class="muted">Original order and reranking are alternatives after the same reread.</p>'
            f'<p><b>{row["additional_after"]} of {row["additional"]}</b> additional lines survive filtering. '
            f'Newly opened reports include {", ".join(row["opened"]) or "none"}. '
            f'{"Eligible reference reports among new candidates include " + ranks + "." if ranks else ""}</p>')


def case(q, d, b, audit):
    title, note = NOTES[q]
    s = checkpoint(q)
    originals = {i: x["text"] for i, x in s.spans.items()}
    for doc in s.docs.values():
        for sp in Harness.spans_of(None, dict(doc, passages={})):
            originals[sp["id"]] = sp["text"]
    targets = []
    for target in audit[q]["targets"]:
        k = target["id"]
        sid = d["targets"][k][-1]
        presence = [("Result" if k in h["direct"] else "Context only" if k in h["context_only"] else "Missed")
                    if target["results"] else "Outside input" for h in b.values()]
        targets.append([k, sid, *presence])
    exposed = table(["Target", "Result line", "Direct", "Study Map", "Independent"], targets)
    scenarios = []
    for n, c in enumerate(d["scenarios"]):
        reached = set(c["final"]["direct"])
        cards = []
        for target in audit[q]["targets"]:
            k = target["id"]
            sid = d["targets"][k][-1]
            status = "Available" if k in reached else "Unavailable"
            if k in reached and sid not in originals:
                raise ValueError("Missing source for available line")
            quote = escape(originals[sid]) if k in reached else "Outside this reading window."
            cards.append(f'<details><summary>{k} · {status} · {escape(sid)}</summary>'
                         f'<p>{escape(target["description"])}</p><blockquote>{quote}</blockquote>'
                         f'<p class="muted">{escape(target["note"])}</p></details>')
        scenarios.append(f'<div class="scenario" data-step="{n}" hidden>{steps(c,d)}{"".join(cards)}</div>')
    options = ''.join(f'<option value="{i}">{escape(action(c,d))}</option>' for i,c in enumerate(d["scenarios"]))
    question = escape(d["question"])
    return (f'<section id="{q}" hidden><h2>{title}</h2><details><summary>Original team question</summary>'
            f'<p>{question}</p></details><p>{note}</p><h3>What did the readers extract?</h3>{exposed}'
            '<p class="muted">This table uses the recorded reading schedule. The replay below changes only '
            'line accessibility. It does not rerun these readers.</p><h3>Replay one recovery decision</h3>'
            f'<label>Reopen a request <select>{options}</select></label>{"".join(scenarios)}</section>')


def build():
    b = read("docs/results/ef4b/summary.json")
    audit = read("docs/results/ef4b/audit.json")
    c = read("docs/results/ef4c/summary.json")
    assert list(b) == list(NAMES) and set(c["rows"]) == set(NOTES)
    reader = table(["Reader", "Anchors found", "First replies only", "Off list", "Read tokens", "Check tokens", "Total"],
        [[NAMES[m], f'{len(r["direct"])}/12', f'{len(r["first_per_request"])}/12', r["outside_list"],
          f'{r["read_tokens"]:,}', f'{r["check_tokens"]:,}', f'{r["check_tokens"]+r["read_tokens"]:,}']
         for m,r in b.items()])
    actions = table(["Recovery decision", "Questions reread", "Additional lines after filter", "Result lines reachable"],
        [[ACTIONS[m], f'{r["triggered"]}/4', r["additional_after"], f'{r["final"]["direct"]}/16']
         for m,r in c["totals"].items()])
    buttons = ''.join(f'<button data-q="{q}">{escape(q.replace("_EXT_"," · Q"))}</button>' for q in NOTES)
    panels = ''.join(case(q, c["rows"][q], b, audit) for q in NOTES)
    prior = ''.join(f'<details><summary>{escape(r["qid"])} · {r["candidate"]} · Passed check '
                    f'{r["approved"][0]}</summary><p>{escape(r["text"])}</p>'
                    f'<small>{escape(", ".join(r["citations"]))}</small></details>' for r in c["excluded"])
    return (HTML.replace("@READERS@",reader).replace("@ACTIONS@",actions).replace("@BUTTONS@",buttons)
            .replace("@PANELS@",panels).replace("@PRIOR@",prior))


HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>Evidence recovery · EF4B and EF4C</title>
<style>
*{box-sizing:border-box;min-width:0}body{margin:0;background:#f0f4f1;color:#13333a;font:16px/1.55 system-ui,sans-serif}
header{background:#103539;color:#fff;padding:32px 0}main,header div{max-width:1090px;width:94%;margin:auto}
h1{font:normal clamp(2rem,5vw,3.4rem)/1.12 Georgia,serif;max-width:870px;margin:14px 0}
h2{font:normal 1.85rem/1.17 Georgia,serif;margin:6px 0 .8rem}h3{margin:1.4rem 0 .5rem}p{max-width:84ch}
main{padding:20px 0 70px;overflow-wrap:anywhere}article,section{border:1px solid #d1e0dc;background:white;
padding:clamp(14px,3vw,27px);border-radius:16px;margin:14px 0}section{border-top:5px solid #167063}
small,.muted{display:block;color:#466261;font-size:.89rem}header small{color:#a2dbcc;letter-spacing:.11em}
.scroll{overflow:auto;border:1px solid #cfdfda;border-radius:9px}table{width:100%;border-collapse:collapse;font-size:.91rem}
th,td{text-align:left;padding:.6rem .8rem;border-bottom:1px solid #e0ebe8;white-space:nowrap}
th{background:#e1f0eb;color:#154942}nav,.flow{display:grid;gap:.6rem;grid-template-columns:repeat(4,1fr)}
button,select{cursor:pointer;font:inherit;border:1px solid #8faeaa;background:white;color:#103539;border-radius:9px;padding:.65rem}
select{display:block;width:100%;margin:.4rem 0 1rem}button[aria-pressed=true]{color:white;background:#12675a}
.flow div{padding:.8rem;background:#ecf6f3;border-radius:10px}strong{font-size:1.9rem;color:#12675a}
details{border-top:1px solid #d1e0dc;padding:.6rem 0}summary{color:#12675a;cursor:pointer;font-weight:600}
blockquote{margin:12px 0;padding:.7rem 1rem;background:#f3f6f6;border-left:3px solid #136959}
:focus-visible{outline:3px solid #c78645;outline-offset:2px}
@media(max-width:650px){nav,.flow{grid-template-columns:1fr 1fr}body{font-size:15px}h2{font-size:1.5rem}}
</style></head><body><header><div><small>MEDHARNESS · SPARK TASK 2 · EF4B / EF4C</small>
<h1>Which evidence is still missing?</h1>
<p>On four previously studied questions, we traced how an agent can miss a finding it already has, or search for a study it still needs.</p>
</div></header><main><article><h2>Context and decision</h2>
<p>Keep the current single-draft control. EF4A missed its safety and recall thresholds. EF4B compared readers offline.
EF4C replayed retrieval decisions without generating answers. These 16 provisional targets come from team-authored
development questions. The same four cases informed the design. No official score or expert agreement is available.</p>
<p>Ten target lines were already in the first windows. Rereading brought two more into view.
A time check in one case exposed two further results. The final two require a report outside the current pool.</p>
</article><article><h2>EF4B · What each reader found</h2>
<p>Twelve of 16 targets had a direct result line in the archived inputs. Each method saw the same 34 batches,
up to 1,400 output tokens per batch and no article titles. Only Direct saw the question and original remaining facets.</p>
@READERS@
<p>Off-list findings include partial evidence, other outcomes and study design. A broader list made verification expensive.
The independent reader needed a second reply to an identical request to find two of its ten targets.</p>
<p>Each method yielded a single accepted link. Study Map linked an edoxaban estimate in a review to Caravaggio, which tested
apixaban. The review discussed both studies. A paper ID alone cannot identify which study produced a result.</p>
</article><article><h2>EF4C · What the agent could read</h2>
@ACTIONS@
<p>Keep the initial lines. When triggered, reread up to four abstracts and open up to two others from the same pool.
The per-question limit is fixed, but the actions use different amounts of evidence. Each count measures access to
the archived source line. It says nothing about whether the final answer would include it.</p></article>
<h2>Follow one question</h2><nav aria-label="Choose an example">@BUTTONS@</nav>@PANELS@
<article><h2>Three earlier findings to reconsider</h2>
<p>These candidates passed a study check in earlier EF1 A and EF2 D runs, then lost eligibility in selection.
Inspect whether each can be safely retained with its own context. This retrospective check gives no answer credit.</p>
@PRIOR@</article></main><script>
const tabs=[...document.querySelectorAll('button[data-q]')];
for(const tab of tabs){
 const page=document.getElementById(tab.dataset.q), sel=page.querySelector('select');
 sel.onchange=()=>page.querySelectorAll('.scenario').forEach((el,i)=>el.hidden=i!==sel.selectedIndex);
 sel.selectedIndex=tab.dataset.q==='EF2_EXT_06'?sel.options.length-1:0;
 sel.onchange();
 tab.onclick=()=>{for(const x of tabs){x.setAttribute('aria-pressed',String(tab===x));document.getElementById(x.dataset.q).hidden=tab!==x}};
}
tabs[0].click();
</script></body></html>"""


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    html = build()
    path = Path("data/ef4c/report.html")
    if args.check:
        if html != path.read_text():
            raise ValueError("Stale report")
    else:
        path.write_text(html)
