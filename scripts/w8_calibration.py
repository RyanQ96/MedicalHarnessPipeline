"""Build and tally an offline blind review of selected W7 statements.

python -m scripts.w8_calibration build
python -m scripts.w8_calibration summarize response1.json response2.json

Share only the HTML. Keep the item key private. Recompute the packet from
the same W7 inputs before accepting a response. No gold labels are written.
"""
import argparse
from collections import Counter
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from string import Template


ROOT = Path(__file__).resolve().parents[1]
# W7 arm, question, target, 1-based sentence positions within the same answer.
# Select only the disputed passages. The reviews do not score the entire answer.
CASES = [
    ("C", 3, 4, (1,)),
    ("graph", 5, 8, (4,)),
    ("A", 4, 1, (2, 5)),
    ("Acap", 6, 5, (7,)),
    ("Acap", 5, 4, (9,)),
]
CRITERIA = {
    "coverage": "Does the candidate express the target in full?",
    "support": "Do this statement’s own cited passages support every assertion in it?",
    "overreach": "Does this statement claim more than its cited passages establish?",
}
OPTIONS = ("Yes", "No", "Uncertain")
INTRO = ("Read each case independently. Assess coverage from the candidate wording in the context of the "
         "question. Accept equivalent medical language. Treat the target as a proposed criterion that may "
         "itself be ambiguous. For each statement, assess its own citations separately. Check the study, "
         "population, timing, endpoint, effect and degree of certainty. Choose Uncertain if the supplied "
         "material does not let you decide.")
SCHEMA = "evidence-review/v1"


def unique_dict(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field {key!r}")
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_dict)


def item(gold, packet, aliases, exported, arm, question, target, positions):
    """Use the anonymous sentence map to avoid pooling passages across a paper."""
    qid = f"PMT2_{question}"
    alias, = [a for a, names in aliases.items() if arm in names]
    original, = [row for row in exported if row["metadata"]["info_need_id"] == qid]
    nugget, = [n for n in gold["nuggets"] if n["id"] == f"n{target}"]
    ids = packet["answers"][alias]
    if (gold["qid"] != qid or packet["question"] != gold["question"]
            or original["metadata"]["info_need"] != gold["question"]
            or nugget["text"] != packet["targets"][target - 1]
            or len(ids) != len(original["sentences"])):
        raise ValueError("Question, target or answer mismatch")

    refs = {r["reference_id"]: r for r in original["references"]}
    bibliography = original["response_str"].split("\nReferences\n", 1)[1].splitlines()
    statements = []
    for pos in positions:
        row = original["sentences"][pos - 1][f"sentence{pos}"]
        marked = packet["sentences"][str(ids[pos - 1])]
        prefix = row["text"] + " "
        if not marked.startswith(prefix):
            raise ValueError("Answer mismatch")
        lines = marked[len(prefix):].split()
        sources = []
        for number in row["supported_citations"]:
            ref = refs[number]
            paper = ref["record_id"]
            pmid = re.search(r"\bPMID: (\d+)\b", paper)
            if not pmid:
                raise ValueError("Missing PMID")
            pmc = re.search(r"\bPMCID: (PMC\d+)\b", paper)
            citation, = [line.split("] ", 1)[1] for line in bibliography if line.startswith(f"[{number}] ")]
            if not citation.endswith(paper + "."):
                raise ValueError("Bibliography mismatch")
            spans = []
            for sid in lines:
                if sid.startswith(pmid[1] + "#") or (pmc and sid.startswith(pmc[1] + ":")):
                    text = packet["sources"][sid]
                    if not text.strip() or text not in ref["ref_excerpt"].split(" ... "):
                        raise ValueError("Source mismatch")
                    spans.append(dict(id=sid, text=text))
            if not spans:
                raise ValueError("No excerpt for a cited paper")
            sources.append(dict(citation=citation, spans=spans))
        matched = [s["id"] for src in sources for s in src["spans"]]
        if not matched or sorted(matched) != sorted(lines) or len(set(matched)) != len(matched):
            raise ValueError("Ambiguous or missing source")
        statements.append(dict(text=row["text"], sources=sources))
    return dict(question=gold["question"], target=nugget["text"], statements=statements)


def build(root=ROOT):
    w7 = root / "data/w7"
    aliases = read(w7 / "key.json")
    gold = {g["qid"]: g for g in map(json.loads, (root / "eval/demo_gold_v2.jsonl").read_text().splitlines())}
    cases, key = {}, {}
    for i, (arm, q, n, positions) in enumerate(CASES, 1):
        rows = map(json.loads, (w7 / arm / "answers.jsonl").read_text().splitlines())
        case_id = f"R{i:02d}"
        cases[case_id] = item(gold[f"PMT2_{q}"], read(w7 / "review" / f"q{q}.json"),
                              aliases[str(q)], rows, arm, q, n, positions)
        key[case_id] = dict(arm=arm, target=f"{q}.{n}", sentence_positions=list(positions))
    payload = [SCHEMA, INTRO, CRITERIA, OPTIONS, cases]
    digest = sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return cases, dict(packet=digest, key=key)


def questions(case):
    yield "coverage", CRITERIA["coverage"]
    for i in range(1, len(case["statements"]) + 1):
        for kind in ("support", "overreach"):
            title = (f"Statement {i} · " if len(case["statements"]) > 1 else "") + CRITERIA[kind]
            yield f"{kind}_{i}", title


def card(name, case):
    parts = [f'<section id="{name}"><h2>{name}</h2><h3>Question</h3><p>{escape(case["question"])}</p>',
             f'<h3>Proposed target</h3><p>{escape(case["target"])}</p><h3>Candidate</h3>']
    for i, statement in enumerate(case["statements"], 1):
        parts.append(f'<article><strong>Statement {i}</strong> {escape(statement["text"])}</article>')
        for src in statement["sources"]:
            parts.append(f'<p class="cite">{escape(src["citation"])}</p>')
            for sp in src["spans"]:
                parts.append(f'<blockquote><small>{escape(sp["id"])}</small>{escape(sp["text"])}</blockquote>')
    for field, prompt in questions(case):
        parts.append(f'<fieldset data-key="{field}"><legend>{escape(prompt)}</legend>')
        for choice in OPTIONS:
            parts.append(f'<label><input required type="radio" name="{name}_{field}" value="{choice}"> {choice}</label>')
        parts.append('</fieldset>')
    parts.append('<label class="note">Optional rationale or suggested target edit'
                 '<textarea maxlength="600" rows="2"></textarea></label></section>')
    return "".join(parts)


PAGE = Template("""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline';
style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">
<title>Clinical evidence review</title>
<style>
*{box-sizing:border-box}body{background:#f3f5f6;color:#193743;margin:0;font:16px/1.58 system-ui,sans-serif}
main{max-width:850px;margin:auto;padding:16px}section,header,footer{background:white;border-radius:16px;
padding:clamp(16px,4vw,33px);margin-bottom:18px;box-shadow:0 2px 8px #1733440c}
header{background:#133949;color:white}h1,h2{margin:0;line-height:1.25}h3,small{font-size:13px;color:#116755;
letter-spacing:.04em;margin:18px 0 3px;display:block}p{margin:3px 0 15px}header p{margin:13px 0 0}
nav{background:#f3f5f6;position:sticky;top:0;padding:10px 0;display:flex;align-items:center;gap:12px;
flex-wrap:wrap}a{color:#006650}section{scroll-margin-top:88px}article{background:#e9f6f2;padding:13px;border-radius:9px}
.cite,blockquote{font-size:14px}.cite{margin:13px 0 5px}blockquote{padding:0 13px;border-left:3px solid #bdced2;
margin:8px 0 14px}small{color:#4b6771;font-size:12px;margin:0}
fieldset{border:0;padding:0;margin:20px 0 10px}legend{font-weight:620;padding:0}label{display:inline-block;
cursor:pointer;padding:7px 13px 7px 0}input{accent-color:#006650}.note,textarea{display:block;width:100%}
textarea{font:inherit;border:1px solid #8fa9b1;border-radius:7px;padding:6px}button{border:0;border-radius:9px;
background:#006650;color:white;cursor:pointer;font:inherit;padding:11px 20px}button:hover{background:#003d35}
@media print{nav,footer{display:none}section{break-before:page}}
</style></head>
<body><main>
<header><h1>Clinical evidence review</h1><p>$intro</p>
<p>All entries remain in this tab until you download them. Reloading clears the form.
Please omit personal and patient information.</p></header>
<noscript>Open this file in a browser with JavaScript enabled to download your responses.</noscript>
<nav>$links <output id="progress" aria-live="polite"></output></nav>
<form autocomplete="off">$cards
<footer><p>Complete all ratings. You can revise them before downloading. The file is saved locally.
Nothing is sent automatically.</p><button type="submit">Download review JSON</button>
<details id="fallback" hidden><summary>Show JSON for manual saving</summary><textarea readonly rows="6"></textarea></details>
</footer></form></main>
<script>
const form = document.querySelector('form')
const cases = Array.from(form.querySelectorAll('section'))
const token = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('')
const backup = document.getElementById('fallback')
function update(){
  const done = cases.filter(card => !card.querySelector(':invalid')).length
  document.getElementById('progress').textContent = done + ' / ' + cases.length + ' complete'
  backup.hidden = true
}
form.addEventListener('input', update)
update()
form.addEventListener('submit', event => {
  event.preventDefault()
  if (!form.reportValidity()) return
  const items = {}
  for (const card of cases) {
    const values = {note:card.querySelector('textarea').value.trim()}
    for (const group of card.querySelectorAll('fieldset')) {
      values[group.dataset.key] = group.querySelector(':checked').value
    }
    items[card.id] = values
  }
  const data = JSON.stringify({schema:'$schema', packet:'$packet', response:token, items}, null, 2)
  backup.querySelector('textarea').value = data
  backup.hidden = false
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([data], {type:'application/json'}))
  a.download = 'review-' + token + '.json'
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(a.href), 5000)
})
</script></body></html>""")


def render(cases, manifest):
    return PAGE.substitute(intro=escape(INTRO), schema=SCHEMA, packet=manifest["packet"],
                           links="".join(f'<a href="#{name}">{name}</a>' for name in cases),
                           cards="".join(card(name, row) for name, row in cases.items()))


def summarize(cases, manifest, responses):
    seen = set()
    counts = {name: {k: Counter() for k, _ in questions(case)} for name, case in cases.items()}
    for response in responses:
        if (not isinstance(response, dict) or response.keys() != {"schema", "packet", "response", "items"}
                or response["schema"] != SCHEMA or response["packet"] != manifest["packet"]
                or not isinstance(response["items"], dict) or response["items"].keys() != cases.keys()
                or not isinstance(response["response"], str) or not re.fullmatch("[a-f0-9]{32}", response["response"])):
            raise ValueError("Mismatched packet, form or response code")
        if response["response"] in seen:
            raise ValueError("Duplicate response code")
        seen.add(response["response"])
        for name, row in response["items"].items():
            if (not isinstance(row, dict) or row.keys() != counts[name].keys() | {"note"}
                    or not isinstance(row["note"], str) or len(row["note"]) > 600):
                raise ValueError(f"{name} has missing or extra fields, or an invalid note")
            for k in counts[name]:
                if row[k] not in OPTIONS:
                    raise ValueError(f"Invalid {k} rating for {name}")
                counts[name][k][row[k]] += 1
    if not seen:
        raise ValueError("No reviews supplied")
    return dict(packet=manifest["packet"], submissions=len(seen), counts=counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("build").add_argument("--out", type=Path, default=ROOT / "data/w8/review")
    commands.add_parser("summarize").add_argument("responses", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        cases, manifest = build()
        if args.action == "build":
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / "clinical-review.html").write_text(render(cases, manifest), encoding="utf-8")
            (args.out / "private-key.json").write_text(json.dumps(manifest, indent=2) + "\n")
            print("Share only", args.out / "clinical-review.html")
        else:
            print(json.dumps(summarize(cases, manifest, map(read, args.responses)), indent=2))
    except (ValueError, KeyError, IndexError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
