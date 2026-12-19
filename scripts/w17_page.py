"""Render the scored W17 notebook offline with python -m scripts.w17_page."""
import json
from hashlib import sha256
from html import escape
from math import comb
from pathlib import Path

ROOT = Path("docs/results/w17")
HISTORY = Path("docs/results/w16/notebook.json")
ARMS = {
    "A": "Frozen W16 baseline",
    "C": "Late graph",
    "D": "Late graph + gap planner",
    "R": "Early graph",
    "B": "Early graph + cross-paper audit",
}
PAIRS = {
    "B-A": "Generation and audit",
    "R-A": "Generation",
    "B-R": "Cross-paper audit",
    "C-A": "Late graph",
    "D-C": "Gap planner replication",
    "B-C": "Early + audit vs. late",
    "D-A": "Late graph and planner",
}


def signed(n):
    return f"{n:+,}" if n else "0"


def ratio(a, b):
    return f"{a / b:.3f}×" if b else "—"


def full(t, prefix=""):
    num, den = t[prefix + "supported"], t[prefix + "sentences"]
    return f"{num}/{den}" if den else "—"


def table(heads, rows):
    """Cells are HTML. Escape all free text at the call site."""
    titles = "".join(f'<th scope="col">{escape(h)}</th>' for h in heads)
    cells = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return (f'<div class="scroll" tabindex="0"><table><thead><tr>{titles}</tr></thead>'
            f'<tbody>{cells}</tbody></table></div>')


def details(label, html):
    return f"<details><summary>{escape(label)}</summary>{html}</details>"


def counts(arm):
    answer, votes = arm["answer"], arm["votes"]
    return dict(facts=len(votes), both=votes.count(2), split=votes.count(1), sentences=len(answer),
                supported=sum(s["support"] == "full" for s in answer),
                overreach=sum(s["overreach"] for s in answer))


def check(questions, summary):
    """Check the displayed counts before combining answers with the measured costs."""
    ids = {q["id"] for q in questions}
    rows = {r["qid"]: r for r in summary.get("rows", [])}
    if not ids or len(ids) != len(questions) or (rows and set(rows) != ids):
        raise ValueError("Expected distinct, matching question IDs")
    for name in ARMS:
        totals = summary["totals"][name]
        records = []
        for q in questions:
            qid = q["id"]
            arm = q["arms"][name]
            votes = arm["votes"]
            if len(votes) != len(q["targets"]) or set(votes) - {0, 1, 2}:
                raise ValueError(f"Invalid target votes for {qid}/{name}")
            record = counts(arm)
            if rows:
                measured = rows[qid][name]
                if any(measured.get(k, n) != n for k, n in record.items()):
                    raise ValueError(f"Stale measurements for {qid}/{name}")
                for key in ("tokens", "calls", "multi_sentences", "multi_supported"):
                    if key in measured:
                        record[key] = measured[key]
            records.append(record)
        for k in records[0]:
            if sum(r[k] for r in records) != totals[k]:
                raise ValueError(f"Inconsistent total for {name}/{k}")
    return rows


def answer_key(q, name):
    return tuple((s["text"], tuple(s["spans"])) for s in q["arms"][name]["answer"])


def paired(q, pair):
    """Compare the same targets even when an answer is empty, reordered or shorter."""
    new, base = pair.split("-")
    hits = {name: {i for i, v in enumerate(arm["votes"]) if v == 2}
            for name, arm in q["arms"].items()}
    gained = hits[new] - hits[base]
    lost = hits[base] - hits[new]
    return dict(gained=len(gained), lost=len(lost), net=len(gained) - len(lost),
                missed=len(lost - hits["A"]), baseline_loss=len(lost & hits["A"]))


def compare(questions, pair):
    changes = [paired(q, pair) for q in questions]
    deltas = [c["net"] for c in changes]
    wins, losses = sum(d > 0 for d in deltas), sum(d < 0 for d in deltas)
    n = wins + losses
    p = min(1, 2 * sum(comb(n, i) for i in range(min(wins, losses) + 1)) / 2**n)
    net = sum(deltas)
    return dict(wtl=f"{wins} / {deltas.count(0)} / {losses}", p=f"{p:.4f}",
                omit=f"{signed(net - max(deltas))} to {signed(net - min(deltas))}",
                **{key: sum(c[key] for c in changes) for key in changes[0]})


def overview(questions, totals):
    scores = {pair: compare(questions, pair) for pair in PAIRS}
    a, b = totals["A"], totals["B"]
    d_matches_a = sum(answer_key(q, "D") == answer_key(q, "A") for q in questions)
    c_matches_a = sum(answer_key(q, "C") == answer_key(q, "A") for q in questions)
    primary, replication = scores["B-A"], scores["D-C"]
    cards = [
        ("Credited targets", f'{a["both"]} → {b["both"]}', f'{primary["gained"]} gained · {primary["lost"]} lost'),
        ("Full sentence support", f'{full(a)} → {full(b)}', 'Independent Qwen review'),
        ("Overreach flags", f'{a["overreach"]} → {b["overreach"]}', 'Flagged sentences'),
        ("Logical tokens", ratio(b["tokens"], a["tokens"]), f'{signed(b["tokens"] - a["tokens"])} tokens'),
    ]
    metrics = "".join(f"<div>{k}<strong>{v}</strong>{note}</div>" for k, v, note in cards)
    arms, pairs = [], []
    for name, label in ARMS.items():
        t = totals[name]
        width = 100 * t["both"] / t["facts"] if t["facts"] else 0
        bar = f'<span class="bar"><i style="width:{width:.2f}%"></i></span>'
        empty = sum(not q["arms"][name]["answer"] for q in questions)
        arms.append([f"<b>{name}</b> · {label}", f'{bar}{t["both"]}/{t["facts"]}', t["split"],
                     full(t), full(t, "multi_"), t["overreach"], empty, f'{t["calls"]:,}', f'{t["tokens"]:,}'])
    for pair, label in PAIRS.items():
        new, base = pair.split("-")
        x, y = totals[new], totals[base]
        p = scores[pair]
        pairs.append([f'<button data-pick="{pair}">{base} → {new} · {label}</button>',
                      p["gained"], p["lost"], f'<b>{signed(p["net"])}</b>', p["wtl"], p["p"], p["omit"],
                      signed(x["tokens"] - y["tokens"]), ratio(x["tokens"], y["tokens"])])
    return f"""
    <section id="results"><div class="kicker">01 &nbsp; Primary comparison · A → B</div>
    <h2>What changed with earlier use of study context and an audit?</h2>
    <div class="metrics">{metrics}</div>
    <p>Across {len(questions)} questions and {a["facts"]} provisional targets,
    the net change in credit was <b>{signed(primary["net"])}</b>.
    The generation step (A → R) accounted for {signed(scores["R-A"]["net"])} and
    the audit step (R → B) for {signed(scores["B-R"]["net"])}.
    These are observed differences on the same questions.</p>
    <aside><h3>Keep the competition default unchanged</h3>
    <p>The two readers agreed on more targets with R, but sentence support fell and question 05 ended
    with an empty answer. Across the five gains, three targets had a single positive vote under A.
    The first reader credited 29 targets in both A and R. The second credited 28 and 30 respectively.
    These readers share a model family. No medical review has been applied here.</p>
    <p>On 03, the early version retained the risk estimate but lost the definition of IC2/3.
    On 08, an additional sentence explicitly paired the 12-hour window with the outcome and cited the
    relevant methods. On 05, separate office and ambulatory blood pressure results were rejected during
    scope review. Each was faulted for lacking other requested results. The final cross-paper check
    received an already empty answer.</p></aside>
    <h3>Coverage, support and cost by arm</h3>
    {table(["Arm", "Credit", "Splits", "Full / all", "Full / multi", "Overreach", "Empty", "Calls", "Tokens"], arms)}
    <p class="note">Two masked AI readers must both credit a target. A split means one vote.
    Qwen independently checked each sentence against its cited excerpts. “Multi” covers sentences
    citing multiple papers. A dash means there were no such sentences. “Empty” counts unanswered questions.
    Logical tokens count input and output for generation, including shared work and excluding evaluation.</p>
    <h3>Paired outcomes</h3>
    <p>Select a comparison to see gains and losses by question. Each arrow runs from control to candidate.</p>
    {table(["Control → candidate", "Gained", "Lost", "Net", "Win / tie / loss", "Sign p", "Omit one",
            "Δ tokens", "Ratio"], pairs)}
    <p class="note">Gains and losses count individual targets. Wins, ties and losses count questions by net change.
    An equal swap is a tie. The exact two-sided sign test excludes ties and has no adjustment for multiple comparisons.
    “Omit one” shows the range of net changes after dropping each question in turn.
    The token ratio divides candidate cost by control cost.</p>
    <aside><div class="kicker">Replication · C → D</div>
    <h3>Did planning preserve the gains from late editing?</h3>
    <p>D gained {replication["gained"]} targets over C and lost {replication["lost"]}.
    Of those losses, <b>{replication["missed"]}</b> were gains that C made over A and D missed.
    The other <b>{replication["baseline_loss"]}</b> had credit in both A and C.</p>
    <p>C reproduced A’s answer on {c_matches_a}/{len(questions)} questions.
    D did so on {d_matches_a}/{len(questions)}. Exact matches require the same sentence text and
    citations in the same order. A missed gain can occur even when D preserves the entire baseline answer.</p>
    <button data-pick="D-C">Inspect C → D</button> &nbsp; <a href="#history">Read the W16 case</a></aside>
    </section>"""


def review_flags(pair, change, old, new):
    flags = []
    if pair == "D-C":
        if change["missed"]:
            flags.append("Missed C gain")
        if change["baseline_loss"]:
            flags.append("Lost A credit")
    elif change["lost"]:
        flags.append("Lost credit")
    if not new["sentences"]:
        flags.append("Empty answer")
    if new["supported"] * old["sentences"] < old["supported"] * new["sentences"]:
        flags.append("Lower support rate")
    elif new["supported"] < new["sentences"]:
        flags.append("Below full")
    if new["overreach"]:
        flags.append("Overreach")
    return " · ".join(flags)


def comparison(questions, pair, rows):
    new, base = pair.split("-")
    lines = []
    show_tokens = bool(rows) and "tokens" in rows[questions[0]["id"]][new]
    for q in questions:
        qid = q["id"]
        x, y = (counts(q["arms"][key]) for key in (new, base))
        c = paired(q, pair)
        flags = review_flags(pair, c, y, x)
        line = [f'<button data-question="{escape(qid)}">{escape(qid)}</button>',
                f'{y["both"]} → {x["both"]}', c["gained"], c["lost"], signed(c["net"]),
                f'{full(y)} → {full(x)}', f'{y["overreach"]} → {x["overreach"]}']
        if show_tokens:
            line.append(signed(rows[qid][new]["tokens"] - rows[qid][base]["tokens"]))
        if pair == "D-C":
            line.append("Yes" if answer_key(q, "D") == answer_key(q, "A") else "No")
        lines.append([*line, f'<span class="warn">{flags}</span>'])
    heads = ["Question", f"Credit · {base} → {new}", "Gained", "Lost", "Net", "Full / all", "Overreach"]
    if show_tokens:
        heads.append("Δ tokens")
    if pair == "D-C":
        heads.append("D matches A")
    return f'<div data-pair="{pair}" hidden>' + table([*heads, "Review flags"], lines) + "</div>"


def excerpts(ids, refs):
    return "".join(f'<p><b>{escape(sid)}</b> · {escape(refs[sid]["title"] or "")}</p>'
                   f'<blockquote>{escape(refs[sid]["excerpt"])}</blockquote>' for sid in ids)


def sentence(i, s, refs):
    label = escape(s["support"]) + (" · overreach" if s["overreach"] else "")
    level = "ok" if label == "full" else "warn"
    reason = f'<p><b>Qwen</b> · {escape(s["reason"] or "")}</p>'
    count = len(s["spans"])
    title = f"Review and {count} cited excerpt" + ("" if count == 1 else "s")
    return (f'<div class="finding"><b>Sentence {i}</b> &nbsp; <span class="{level}">{label}</span>'
            f'<p class="claim">{escape(s["text"])}</p>'
            + details(title, reason + excerpts(s["spans"], refs)) + "</div>")


def record(data):
    return f'<pre>{escape(json.dumps(data, ensure_ascii=False, indent=2))}</pre>'


def trace(arm):
    events = arm["events"]
    if not events:
        return "<p>No events included for this answer.</p>"
    if not isinstance(events, list):
        return record(events)
    entries = []
    for i, event in enumerate(events, 1):
        name = str(event.get("stage", "Event")) if isinstance(event, dict) else "Event"
        entries.append(details(f"{i} · {name}", record(event)))
    return "".join(entries)


def question(q, row):
    targets, answers, logs = [], [], []
    for i, target in enumerate(q["targets"]):
        votes = []
        for name in ARMS:
            n = q["arms"][name]["votes"][i]
            votes.append(f'<span data-vote="{name}" data-n="{n}" class="v{n}">{name} · {n}/2</span>')
        targets.append(f'<li><div class="votes">{"".join(votes)}<b class="change"></b></div>{escape(target)}</li>')
    for name, label in ARMS.items():
        arm = q["arms"][name]
        lines = "".join(sentence(i, s, arm["refs"]) for i, s in enumerate(arm["answer"], 1))
        if not lines:
            lines = '<p class="warn">Empty answer</p>'
        head = f'<h4>{name} · {label}</h4>'
        costs = row.get(name, {})
        usage = " · ".join(f'{costs[k]:,} {k}' for k in ("tokens", "calls") if k in costs)
        answers.append(f'<div data-arm="{name}">{head}<small>{usage}</small>{lines}</div>')
        refs = arm["refs"]
        sources = details(f"All {len(refs)} source excerpts", excerpts(refs, refs)) if refs else ""
        logs.append(f'<div data-arm="{name}">{head}{trace(arm)}{sources}</div>')
    return f"""<article data-id="{escape(q["id"])}" hidden>
    <div class="kicker">{escape(q["id"])}</div><h3>{escape(q["question"])}</h3>
    <h4>Target votes</h4><p class="note">Outlines mark the selected arms. Only 2/2 earns credit.</p>
    <ol>{"".join(targets)}</ol>
    <h3>Answers and cited evidence</h3>
    <p class="note">Sentence numbers follow each answer separately. Expand a review to see the evidence and rationale.</p>
    <div class="columns">{"".join(answers)}</div>
    <h3>How each answer was produced</h3>
    <p class="note">Open a recorded event to inspect planning, writing or verification.
    A proposal can be rejected before it reaches the final answer.</p>
    <div class="columns">{"".join(logs)}</div>
    <p><a href="#answers">Select another question</a> &nbsp; <a href="#questions">Change comparison</a></p>
    </article>"""


def history(old):
    """Use the archived W16 record so that later changes to the planner cannot alter this case."""
    q = next(q for q in old["questions"] if q["id"] == "W16_EXT_06")
    arm = q["arms"]["D"]
    events = arm["events"]
    stages = {e["stage"]: e for e in events}
    graph = stages["binding_graph"]["spans"]
    gaps = stages["binding_coverage"]["response"]["gaps"]
    edits = stages["binding_write"]["response"]["edits"]
    gap = next(g for g in gaps if g["finding"] == "F2")
    edit = next(e for e in edits if e["finding"] == "F2")
    decision = next(e for e in events if e["stage"] == "binding_decision" and e["finding"] == "F2")
    evidence = [graph[key] for key in edit["evidence"]]
    f2 = arm["answer"][1]
    credits = [q["arms"][key]["votes"].count(2) for key in "ACD"]
    if (credits != [0, 4, 0] or arm["answer"] != q["arms"]["A"]["answer"]
            or "21288078#a8" not in f2["spans"] or evidence != ["22321770#t", "22321770#a2"]
            or decision["accepted"] or decision["flags"] != ["invalid_text"]):
        raise ValueError("Unexpected W16 Q6 record")
    return f"""
    <section id="history"><div class="kicker">04 &nbsp; Historical case · W16_EXT_06 · Excluded from W17</div>
    <h2>How the planner attached a result to the wrong trial</h2>
    <p>{escape(q["question"])}</p>
    <p>F1 and F2 were two analyses from the <b>same</b> report, PMID 21288078.
    The planner treated F2 as though it came from the second trial.
    The writer then proposed inserting a trial description from PMID 22321770 after
    “{escape(edit["anchor"])}”.</p>
    <div class="columns">
    <div><h4>F2 · Original finding</h4><p class="claim">{escape(f2["text"])}</p>
    {excerpts(["21288078#a8"], arm["refs"])}</div>
    <div><h4>F2 · Planner request</h4><blockquote>{escape(gap["missing"])}</blockquote>
    <h4>Writer proposal</h4><blockquote>{escape(edit["phrase"])}</blockquote>
    {details("Proposed sources · " + ", ".join(edit["evidence"]), excerpts(evidence, arm["refs"]))}</div></div>
    <p>Both proposed edits contained a year. The W16 text rule blocked them with
    <code>invalid_text</code> before checking whether the sources belonged to the same paper.
    The recorded rejection therefore tells us nothing about the system’s ability to spot this attribution error.</p>
    <p>A and D returned the same answer and received 0/4 targets. C received 4/4.
    D missed four gains relative to C while preserving the original answer.
    This historical case motivates the C → D comparison above. Its scores are excluded from the W17 totals.</p>
    {details("Archived W16 D events and decisions", trace(arm))}
    </section>"""


CSS = """
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;background:#f1f4f6;color:#1a3245;font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
main,.container{width:min(1170px,94%);margin:auto}
header{background:#102d41;color:white;padding:36px 0;border-bottom:5px solid #4ca898}
.kicker{font:700 12px/1.5 monospace;text-transform:uppercase;letter-spacing:1.4px;color:#086b64}
header .kicker{color:#91e8d4}
header p{max-width:850px;color:#e0ecf4}
h1{font:normal clamp(33px,4.5vw,56px)/1.1 Georgia,serif;margin:16px 0}
h2,h3,h4{margin:18px 0 8px;line-height:1.3}
h2{font-size:clamp(23px,2.5vw,28px)}h3{font-size:21px;margin-top:26px}
p{margin:10px 0}
nav,.controls,.votes{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px}
nav{margin-top:22px}
a{color:inherit;text-underline-offset:4px}
section,article{background:white;border:1px solid #d6e0e5;padding:clamp(13px,2vw,26px);margin:18px 0;border-radius:14px}
.metrics,.columns{display:grid;gap:12px;grid-template-columns:repeat(4,minmax(0,1fr))}
.metrics{margin:18px 0}
.metrics>div,.columns>div{border-radius:10px;background:#f0f5f8;padding:14px;min-width:0}
.metrics>div{font-size:14px;color:#435b6a}
.metrics>div:first-child,.candidate{background:#e5f5ef!important}
.metrics strong{display:block;font:normal clamp(24px,2.7vw,34px)/1.45 Georgia,serif;color:#075c51}
.controls{margin:16px 0}
aside{margin:20px 0 0;padding:16px 20px;border-left:4px solid #137c6b;background:#f1f7f5}
aside h3,.columns h4{margin-top:4px}
.note,footer,small{color:#41596b;font-size:14px}
.scroll{overflow-x:auto}
table{font-size:14px;text-align:right;white-space:nowrap;border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:9px 7px;border-bottom:1px solid #dfe8ec}
th{background:#e9f0f4;font-weight:600}
td:first-child,th:first-child{text-align:left;position:sticky;left:0}
td:first-child{background:white}
tr:hover,tr:hover td{background:#f4f8fa}
.bar{display:inline-block;background:#e0ebee;width:55px;height:8px;border-radius:6px;overflow:hidden;margin-right:8px}
.bar i{display:block;height:100%;background:#167c70}
select,button{font:inherit;max-width:100%;padding:8px 10px;border:1px solid #91b5ac;background:white;color:#075c51;border-radius:7px}
button,select,summary{cursor:pointer}
td button{font-weight:600;padding:4px 8px}
button:hover,summary:hover{color:#064d41;background:#e3f3ee}
button[aria-pressed=true]{background:#0f665a;color:white}
.columns{grid-template-columns:repeat(2,minmax(0,1fr))}
.columns>div{border:1px solid #dce7e4}
.votes{margin:8px 0 4px;gap:6px}
.votes span,.warn,.ok,.change{font-size:14px;padding:2px 7px;border-radius:4px}
.votes span{border:1px solid transparent}
.votes .chosen{border-color:#093f45;font-weight:700}
.v0{background:#edf1f3;color:#405357}
.v2,.ok{background:#d4eee3;color:#065645}
.v1,.warn{background:#fbe8cb;color:#863907}
.warn:empty{display:none}
li,.finding{margin:16px 0}
.finding{background:#ffffffb0;padding:15px;border-radius:8px}
.claim{font:20px/1.5 Georgia,serif}
summary{color:#0b5b50;font-weight:600;padding:10px 0}
details{border-top:1px solid #d4dfdd;margin-top:10px}
blockquote,pre{margin:12px 0;padding:12px;background:white;border-left:3px solid #6da09a;font-size:15px;white-space:pre-wrap}
pre{font-size:14px;max-height:26rem;overflow:auto}
footer{padding:12px 0 30px}
@media(max-width:980px){.metrics{grid-template-columns:1fr 1fr}.controls{gap:7px}ol,ul{padding-left:22px}}
@media(max-width:700px){
.columns{grid-template-columns:1fr}.metrics{gap:8px}
.metrics>div,.columns>div,.finding{padding:10px}
.metrics>div,.votes span,.change{font-size:12px}
.metrics strong{font-size:clamp(18px,4.9vw,26px)}
.claim{font-size:18px}header{padding:22px 0}
.controls select{flex:1 1 100%;width:0}#pick{order:-1}
td,th{padding:6px}td button{font-size:13px}
td:first-child,th:first-child{min-width:128px;max-width:130px;white-space:normal;overflow-wrap:normal}
td button[data-question]{white-space:nowrap}
td button[data-pick]{text-align:left;width:110px}
.votes{gap:3px}.votes span{padding:2px 4px}
aside{padding:12px}#answers .controls{font-size:14px}}
"""


JS = """
const pair = document.querySelector('#pair');
const pick = document.querySelector('#pick');
function show(){
  const [candidate,base] = pair.value.split('-');
  document.querySelectorAll('[data-pair]').forEach(el => el.hidden = el.dataset.pair !== pair.value);
  document.querySelectorAll('[data-pick]').forEach(el =>
    el.setAttribute('aria-pressed',el.dataset.pick === pair.value));
  document.querySelectorAll('[data-question]').forEach(el =>
    el.setAttribute('aria-pressed',el.dataset.question === pick.value));
  document.querySelectorAll('[data-id]').forEach(article => {
    article.hidden = article.dataset.id !== pick.value;
    if (article.hidden) return;
    article.querySelectorAll('[data-arm]').forEach(el => {
      const arm = el.dataset.arm;
      el.hidden = arm !== candidate && arm !== base;
      el.style.order = arm === candidate ? 2 : 1;
      el.classList.toggle('candidate',arm === candidate);
    });
    article.querySelectorAll('.votes').forEach(row => {
      const hit = {};
      row.querySelectorAll('[data-vote]').forEach(el => {
        hit[el.dataset.vote] = el.dataset.n === '2';
        el.classList.toggle('chosen',[candidate,base].includes(el.dataset.vote));
      });
      const label = row.querySelector('.change');
      const gain = hit[candidate] && !hit[base];
      const lost = hit[base] && !hit[candidate];
      label.textContent = gain ? 'Gained' : lost ? 'Lost' : '';
      if (lost && pair.value === 'D-C') label.textContent = hit.A ? 'Lost A credit' : 'Missed C gain';
      label.classList.toggle('ok',gain);
      label.classList.toggle('warn',lost);
    });
  });
  document.querySelector('#active').textContent = base + ' → ' + candidate;
}
pair.onchange = pick.onchange = show;
document.querySelectorAll('[data-step]').forEach(b => b.onclick = () => {
  pick.selectedIndex = (pick.selectedIndex + Number(b.dataset.step) + pick.length) % pick.length;
  show();
});
document.querySelectorAll('[data-pick]').forEach(b => b.onclick = () => {
  pair.value = b.dataset.pick;
  show();
  document.querySelector('#questions').scrollIntoView();
});
document.querySelectorAll('[data-question]').forEach(b => b.onclick = () => {
  pick.value = b.dataset.question;
  show();
  document.querySelector('#answers').scrollIntoView();
});
show();
"""


def followups(gaps, shadow, examples):
    rows = []
    for arm, label in [("C", "No checklist"), ("D", "Recorded checklist"),
                       ("neutral12", "Neutral · F1 and F2"), ("neutral1234", "Neutral · F1–F4")]:
        edits = [edit for r in gaps["runs"] if r["arm"] == arm for edit in r["edits"]]
        rows.append([label, len(edits), sum(e["year"] for e in edits),
                     sum(e["same_paper"] for e in edits), sum(e["insert_ok"] for e in edits)])
    audits = []
    for kind, label in [("valid", "Synthetic · supported"), ("invalid", "Synthetic · altered"),
                        ("natural", "W17 · cross-paper")]:
        items = [r for r in shadow if r["kind"] == kind]
        for name, model in [("old", "W17 audit"), ("new", "Two questions")]:
            audits.append([label, model, *(sum(r[name] == k for r in items)
                                          for k in ("supported", "flag", "abstain"))])
    cases = []
    for ex in examples:
        predictions = {r["kind"]: r["new"] for r in shadow if r["id"] == ex["id"]}
        cases.append([escape(ex["id"]), escape(ex["valid"]), predictions["valid"],
                      escape(ex["invalid"]), predictions["invalid"], escape(ex["why"])])
    return f"""
    <section id="checks"><div class="kicker">Post hoc diagnostics · outside the primary comparison</div>
    <h2>Changing only the checklist on W16 question 06</h2>
    <p>Each setting used the same question and graph twice. The original planner saw the question,
    the four sentences and their paper IDs. It had no access to the source lines or publication metadata.
    Neutral prompts asked for study identification without suggesting a year or report.</p>
    {table(["Checklist", "Proposals", "Year added", "Own paper only", "Text check passed"], rows)}
    <p>The neutral four-item list restored proposals for all findings and avoided cross-paper IDs.
    All proposals still contained a year. With no checklist, this later replay added dosage details
    instead of the study descriptions observed in the archived experiment. Passing a text check
    cannot establish medical validity. No answer was rescored in this replay.</p>
    <h2>Can the cross-paper audit detect a changed claim?</h2>
    <p>The original audit produced an inconclusive verdict for every W17 cross-paper sentence.
    Some labels contradicted the accompanying explanation. We tested a separate check with the same
    GPT-OSS verifier. One prompt asks whether every clause is supported, the other reverses report
    order and requests an exact unsupported phrase. We flag only matching negative decisions with
    a literal quote and abstain when the checks disagree.</p>
    {table(["Set", "Audit", "Supported", "Flagged", "Abstained"], audits)}
    <p>The two flags on W17 (02 and 10) also received partial support from Qwen. On 12, Qwen
    rated a comparison partial but the new check accepted it. The two checks on 09 disagreed.
    All 20 synthetic sentences are constructed test cases. They provide no estimate of clinical
    accuracy on new questions. Both missed alterations involved swapping results or groups.
    These diagnostics changed no answer or competition setting.</p>
    {details("Synthetic pairs and new decisions", table(["ID", "Supported sentence", "Decision",
              "Altered sentence", "Decision", "Alteration"], cases))}
    </section>"""


def build(root=ROOT, archive=HISTORY):
    sources = [root / "notebook.json", root / "summary.json", archive,
               root / "gap-replay.json", root / "shadow.json", root / "cases.json"]
    raw = [path.read_bytes() for path in sources]
    notebook, summary, old, gaps, shadow, examples = map(json.loads, raw)
    questions = notebook["questions"]
    rows = check(questions, summary)
    pairs = []
    for pair, label in PAIRS.items():
        new, base = pair.split("-")
        pairs.append(f'<option value="{pair}">{base} → {new} · {label}</option>')
    choices, articles = [], []
    for q in questions:
        title = q["question"]
        if len(title) > 65:
            title = title[:65] + "…"
        choices.append(f'<option value="{escape(q["id"])}">{escape(q["id"])} · {escape(title)}</option>')
        articles.append(question(q, rows.get(q["id"], {})))
    hashes = "".join(f"<p>{escape(str(path))}<br><code>{sha256(data).hexdigest()}</code></p>"
                     for path, data in zip(sources, raw, strict=True))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>MedHarness · W17 study context experiment</title><style>{CSS}</style></head><body>
<header><div class="container"><div class="kicker">MedHarness &nbsp; / &nbsp; W17 &nbsp; / &nbsp; Offline research notebook</div>
<h1>When should study context enter an answer?</h1>
<p>Five approaches use the same questions. Two add study details after writing. Two use study
conditions while reading reports and composing answers. One of those also audits claims across papers.</p>
<p>All scores are provisional AI assessments. No clinician labels or official competition scores are available.</p>
<nav><a href="#results">Results</a><a href="#questions">Question explorer</a>
<a href="#answers">Evidence</a><a href="#history">W16 planner error</a><a href="#checks">Diagnostics</a><a href="#method">Methods</a></nav>
</div></header>
<main><noscript>Enable JavaScript to compare questions and inspect individual answers.</noscript>
{overview(questions, summary["totals"])}
<section id="questions"><div class="kicker">02 &nbsp; Question explorer</div>
<h2>Where did coverage or support change?</h2>
<div class="controls"><label for="pair">Control → candidate</label><select id="pair">{"".join(pairs)}</select></div>
<p>Select a question to compare the complete answers. “Below full” means Qwen flagged at least one
candidate sentence as less than fully supported. “Lower support rate” compares fractions across
answers of potentially different lengths. Overreach flags may also appear in the control.</p>
{"".join(comparison(questions, pair, rows) for pair in PAIRS)}
</section>
<div id="answers"><div class="kicker">03 &nbsp; Evidence explorer</div>
<h2>Answer comparison · <span id="active" aria-live="polite"></span></h2>
<div class="controls"><button data-step="-1">Previous</button><select id="pick" aria-label="Question">{"".join(choices)}</select>
<button data-step="1">Next</button><a href="#questions">Change comparison</a></div>
{"".join(articles)}</div>
{history(old)}
{followups(gaps, shadow, examples)}
<section id="method"><div class="kicker">05 &nbsp; Methods</div><h2>What does each comparison test?</h2>
<p>A uses the frozen W16 baseline. A study graph connects findings to the papers and excerpts
that describe their populations, treatments and outcome definitions.</p>
<ul><li><b>Late editing.</b> C applies the graph after A has written an answer. D also plans
which missing details to supply. C → D revisits the W16 planning experiment on the W17 questions.</li>
<li><b>Generation.</b> R uses study conditions during report reading and composition.
A → R measures the combined change to these stages.
The reader proposed 179 links. The structural checks kept 65. A link needs a literal question
fragment and all its references must belong to the result’s report. We stored only the accepted
links and a rejection count, so we cannot attribute the 114 rejections to individual rules.</li>
<li><b>Audit.</b> B adds a cross-paper audit to R. R → B isolates this added step.
A → B measures both steps together. C → B changes several stages at once.</li></ul>
<p>Target credit measures coverage over the whole answer. A credited target may still appear in
a poorly supported sentence. The independent Qwen assessment checks cited evidence and can also
make mistakes. These comparisons cannot establish clinical correctness or general superiority.</p>
<h3>Reproduce the report</h3>
<p>From the repository root, run <code>python -m scripts.w17_page</code> with the six archived
inputs below. The script reads saved assessments, checks counts, and computes paired outcomes from
the two-reader votes. It makes no model calls.</p>
{details("Input files and SHA-256 checksums", hashes)}</section>
<footer>MedHarness · W17 · AI-generated biomedical text may contain errors. For research review only.</footer>
</main><script>{JS}</script></body></html>"""


if __name__ == "__main__":
    output = Path("data/w17/MedHarness-W17.html")
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(build(), encoding="utf-8")
