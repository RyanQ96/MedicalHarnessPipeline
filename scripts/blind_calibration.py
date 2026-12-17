"""Create an offline review form for a selected subset of blinded calibration pairs.

    python scripts/blind_calibration.py --input subset.jsonl --out review.html
    python scripts/blind_calibration.py --input subset.jsonl --check answers.jsonl

Give each reviewer a fresh HTML file. Keep the sample key and returned JSONL files
separate. Each export contains every item, including pending and unsure items.
The hash detects mismatched batches. It does not authenticate a reviewer.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path


def public_item(row):
    """Mirror the inputs of calibration.review_one, stripping all experiment metadata."""
    if not isinstance(row, dict) or row.get("task") not in ("match", "support"):
        raise ValueError("Expected a match or support item")
    if not isinstance(row.get("id"), str) or not re.fullmatch(r"[0-9a-f]{20,64}", row["id"]):
        raise ValueError("Use opaque hexadecimal pair IDs from the calibration sampler")

    def text(s):
        if not isinstance(s, str) or not s.strip():
            raise ValueError("Missing review text")
        return s

    item = dict(id=row["id"], task=row["task"], claim=text(row.get("claim")))
    if row["task"] == "match":
        item.update(question=text(row.get("question")), nugget=text(row.get("nugget")))
    else:
        if not isinstance(row.get("excerpts"), list) or not row["excerpts"]:
            raise ValueError("Missing excerpts")
        item["excerpts"] = [text(x) for x in row["excerpts"]]
    return item


def batch(rows):
    items = [public_item(r) for r in rows]
    if not 1 <= len(items) <= 50:
        raise ValueError("Select a review batch of 1–50 pairs before making a form")
    if len(set(r["id"] for r in items)) != len(items):
        raise ValueError("Duplicate pair ID")
    # Keep any sorting by disagreement or experiment out of the presentation order.
    items.sort(key=lambda r: hashlib.sha256(r["id"].encode()).digest())
    canonical = json.dumps(["blind-v1", items], sort_keys=True, separators=(",", ":"))
    return dict(items=items, batch_sha256=hashlib.sha256(canonical.encode()).hexdigest())


def check(data, answers):
    pending = {r["id"]: r["task"] for r in data["items"]}
    fields = {"id", "task", "batch_sha256", "reviewed", "decision", "reason"}
    counts = dict(yes=0, no=0, unsure=0, unanswered=0)
    for a in answers:
        if not isinstance(a, dict) or set(a) != fields:
            raise ValueError("Unexpected answer fields")
        if (a["batch_sha256"] != data["batch_sha256"] or not isinstance(a["id"], str)
                or a["id"] not in pending or a["task"] != pending.pop(a["id"])):
            raise ValueError("Wrong batch, duplicate or unknown pair")
        if (type(a["reviewed"]) is not bool or (a["decision"] is not None and
                (not a["reviewed"] or type(a["decision"]) is not bool))
                or not isinstance(a["reason"], str) or len(a["reason"].encode("utf-16-le")) > 2000):
            raise ValueError("Invalid answer")
        state = {True: "yes", False: "no", None: "unsure"}[a["decision"]]
        counts[state if a["reviewed"] else "unanswered"] += 1
    if pending:
        raise ValueError("Incomplete export")
    return counts


# No network, storage, remote assets or dynamic HTML. Treat even sample strings as untrusted.
PAGE = r"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>SPARK · Evidence review</title>
<style>
* {box-sizing:border-box}
body {margin:0; background:#f3f6f8; color:#173246; font:16px/1.55 system-ui,sans-serif}
main {max-width:1050px; margin:auto; padding:24px clamp(14px,4vw,40px)}
header,nav,footer,.row {display:flex; flex-wrap:wrap; align-items:center; gap:10px; justify-content:space-between}
h1,h2,p {margin:0}
h1 {font-weight:640; letter-spacing:-.03em; font-size:1.6rem}
h2 {font-size:1.08rem; padding-bottom:7px}
small,.hint {font-size:.88rem; color:#486477}
.tag {font-weight:700; font-size:.77rem; letter-spacing:.09em; text-transform:uppercase; color:#00685f}
button,select,textarea {font:inherit; background:white; color:inherit; padding:9px 14px;
 border:1px solid #94afbd; border-radius:8px}
button,select {cursor:pointer; font-weight:550; font-size:.94rem}
button:hover {background:#e7f1f7}
button[aria-pressed=true],.primary {background:#00685f; color:white; border-color:#00685f}
.primary:hover {background:#054e47}
button:disabled {opacity:.45; cursor:default}
:focus-visible {outline:3px solid #bc5c0d; outline-offset:3px}
nav,footer {margin-top:18px}
progress {width:100%; height:9px; display:block; accent-color:#00796e; margin:9px 0 20px}
.panel {border-radius:13px; padding:clamp(15px,3vw,24px); background:white; border:1px solid #dae2e9}
.grid {display:grid; grid-template-columns:1fr 1fr; gap:14px; margin:14px 0; align-items:start}
article {min-width:0}
article p {overflow-wrap:anywhere; white-space:pre-wrap}
article p+p {border-top:1px solid #dae2e9; margin-top:14px; padding-top:14px}
#prompt {border-left:4px solid #00796e}
#actions {display:flex; gap:8px; margin:14px 0; flex-wrap:wrap}
#actions [aria-pressed] {min-width:88px; flex:1}
textarea {width:100%; display:block; resize:vertical; margin-top:5px}
#status {font-weight:600; color:#005d55; margin:8px 0}
#status.error {color:#962209}
details {margin-top:10px}
summary {cursor:pointer; font-weight:600}
@media(min-width:701px) {.grid article:last-child {position:sticky; top:12px}}
@media(max-width:700px) {.grid {grid-template-columns:1fr}}
</style></head>
<body><main>
<header><div><p class="tag">SPARK · Independent review</p><h1>Medical evidence</h1></div>
<div class="row"><input hidden id="restore" type="file" accept=".jsonl,application/json,text/plain">
<button id="load">Import progress</button><button class="primary" id="save">Export JSONL</button></div></header>
<p class="hint">Your work stays in this tab. Export before closing and import the file to resume.</p>
<p id="status" role="status"></p>
<noscript>Open this file in a browser with JavaScript enabled.</noscript>
<nav><select id="jump" aria-label="Choose item"></select><span id="count" aria-live="polite"></span></nav>
<progress id="meter" aria-label="Items reviewed"></progress>
<section class="panel" id="prompt"><h2 id="ask"></h2><p class="hint" id="rule"></p>
<details class="hint"><summary>How to decide</summary>
<p>Use only the text shown. Accept equivalent wording and units. Check the population, intervention,
outcome, time, quantities and uncertainty. An association alone cannot establish causation.
Choose No for missing or contradictory information. Choose Unsure when you cannot resolve an ambiguity.</p></details>
<article id="context"><p class="tag" style="margin-top:12px">Research question</p><p id="question"></p></article>
</section>
<div class="grid"><article class="panel"><h2 id="left"></h2><div id="source"></div></article>
<article class="panel"><h2 id="right"></h2><p id="target"></p></article></div>
<section class="panel"><h2>Your assessment</h2>
<div id="actions" role="group" aria-labelledby="ask">
<button id="yes" aria-pressed="false">Yes</button><button id="no" aria-pressed="false">No</button>
<button id="unsure" aria-pressed="false">Unsure</button><button id="clear">Clear choice</button></div>
<label class="hint" for="reason">Reason (optional)</label>
<textarea maxlength="1000" rows="2" id="reason" placeholder="Which detail matters most?"></textarea>
<footer><button id="prev">Previous</button><button id="open">Next unanswered</button>
<button id="next" class="primary">Next</button></footer>
</section>
<footer class="hint"><span id="batch"></span><span id="changed" aria-live="polite"></span></footer>
</main>
<script type="application/json" id="packet">__DATA__</script>
<script>
"use strict";
const byId = id => document.getElementById(id);
const {items, batch_sha256} = JSON.parse(byId("packet").textContent);
const choices = {yes:true, no:false, unsure:null};
let answers = items.map(({id, task}) => ({id, task, batch_sha256, reviewed:false, decision:null, reason:""}));
let index = 0, dirty = false;
const jump = byId("jump");
items.forEach((_, i) => jump.add(new Option("", String(i))));
byId("meter").max = items.length;
byId("batch").textContent = "Batch " + batch_sha256.slice(0, 12);

function message(text, error=false) {
  byId("status").textContent = text;
  byId("status").className = error ? "error" : "";
}
function mark(value) {
  dirty = value;
  byId("changed").textContent = dirty ? "Updates pending export" : "";
  message("");
}
function progress() {
  const count = answers.filter(a => a.reviewed).length;
  byId("count").textContent = count + " of " + items.length + " reviewed";
  byId("meter").value = count;
  byId("prev").disabled = index === 0;
  byId("next").disabled = index === items.length - 1;
  byId("open").disabled = count === items.length;
  for (const [i,a] of answers.entries())
    jump.options[i].text = "Item " + (i+1) + (a.reviewed ? (a.decision === null ? " · Unsure" : " · Done") : "");
  jump.value = String(index);
  const a = answers[index];
  for (const [id,value] of Object.entries(choices))
    byId(id).setAttribute("aria-pressed", String(a.reviewed && a.decision === value));
  if (count === items.length && dirty) message("Review complete. Export JSONL to save your work.");
}
function show(i) {
  index = i;
  const item = items[i], match = item.task === "match";
  byId("ask").textContent = match ? "Does the claim express the entire reference fact?"
    : "Do the excerpts support the entire claim?";
  byId("rule").textContent = match ? "Use the question only to resolve pronouns. The claim may include extra details."
    : "Use excerpts together only when their study settings agree.";
  byId("context").hidden = !match;
  byId("question").textContent = item.question || "";
  byId("left").textContent = match ? "Answer claim" : "Cited excerpts";
  byId("right").textContent = match ? "Reference fact" : "Answer claim";
  byId("target").textContent = match ? item.nugget : item.claim;
  const source = byId("source");
  source.replaceChildren();
  for (const text of match ? [item.claim] : item.excerpts) {
    const p = document.createElement("p");
    p.textContent = text;
    source.append(p);
  }
  byId("reason").value = answers[i].reason;
  progress();
  window.scrollTo(0,0);
}
for (const id of [...Object.keys(choices), "clear"]) {
  byId(id).onclick = () => {
    answers[index].reviewed = id !== "clear";
    answers[index].decision = choices[id] ?? null;
    mark(true);
    progress();
  };
}
byId("reason").oninput = e => {
  answers[index].reason = e.target.value;
  mark(true);
};
jump.onchange = () => show(Number(jump.value));
byId("prev").onclick = () => show(index-1);
byId("next").onclick = () => show(index+1);
byId("open").onclick = () => {
  const after = answers.findIndex((a,i) => i > index && !a.reviewed);
  show(after < 0 ? answers.findIndex(a => !a.reviewed) : after);
};
byId("save").onclick = () => {
  const text = answers.map(a => JSON.stringify(a)).join("\n") + "\n";
  const url = URL.createObjectURL(new Blob([text], {type:"application/x-ndjson"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = "review-" + batch_sha256.slice(0,12) + ".jsonl";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
  mark(false);
  message("Check your downloads for " + link.download + " before closing this tab.");
};
function restore(text) {
  const remaining = new Map(items.map(i => [i.id, i.task]));
  const saved = new Map();
  const fields = Object.keys(answers[0]).sort().join();
  for (const line of text.trim().split(/\r?\n/)) {
    const a = JSON.parse(line);
    if (!a || Object.keys(a).sort().join() !== fields || a.batch_sha256 !== batch_sha256 ||
        !remaining.has(a.id) || remaining.get(a.id) !== a.task ||
        typeof a.reviewed !== "boolean" || typeof a.reason !== "string" || a.reason.length > 1000 ||
        (a.decision !== null && (!a.reviewed || typeof a.decision !== "boolean"))) {
      throw Error("Invalid answer");
    }
    remaining.delete(a.id);
    saved.set(a.id,a);
  }
  if (remaining.size) throw Error("Incomplete file");
  return items.map(i => saved.get(i.id));
}
byId("load").onclick = () => byId("restore").click();
byId("restore").onchange = async e => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  try {
    if (file.size > 500000) throw Error("Unexpected file size");
    const restored = restore(await file.text());
    if (dirty && !confirm("Replace the current unexported changes with this file?")) return;
    answers = restored;
    mark(false);
    show(Math.max(0, answers.findIndex(a => !a.reviewed)));
    message("Progress restored from this batch.");
  } catch {
    message("Import failed. Choose a complete JSONL export for this batch.", true);
  }
};
window.addEventListener("beforeunload", e => {
  if (dirty) { e.preventDefault(); e.returnValue = ""; }
});
show(0);
</script></body></html>
"""


def render(data):
    if data != batch(data["items"]):
        raise ValueError("Unexpected packet or unmasked fields")
    payload = json.dumps(data, ensure_ascii=True).replace("<", r"\u003c")
    return PAGE.replace("__DATA__", payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()

    def read(path):
        return [json.loads(x) for x in path.read_text(encoding="utf-8").split("\n") if x.strip()]

    data = batch(read(args.input))
    summary = dict(count=len(data["items"]), batch_sha256=data["batch_sha256"])
    if args.check:
        summary.update(check(data, read(args.check)))
    else:
        with args.out.open("x", encoding="utf-8") as output:
            output.write(render(data))
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
