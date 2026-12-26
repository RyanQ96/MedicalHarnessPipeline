"""Render docs/v2/diagram/pipeline.html (self-contained, interactive) from docs/v2/diagram/pipeline_spec.json."""
import json
from pathlib import Path

ROOT = Path("/home/qiurui96/MedicalHarness")
spec = json.loads((ROOT / "docs/v2/diagram/pipeline_spec.json").read_text())
layout = {  # (row, col) in a 6-column snake grid; rows 1/7/9 are lane headers
    "question": (2, 1), "plan": (2, 2), "retrieve": (2, 3), "rerank": (2, 4), "select": (2, 5), "packet": (2, 6),
    "named": (3, 3),
    "read": (4, 6), "cards": (4, 5), "map": (4, 4), "write": (4, 3), "verify": (4, 2), "resolve": (4, 1),
    "followup": (5, 4),
    "guard": (6, 1), "export": (6, 2),
    "judge_u": (8, 2), "judge_me": (8, 3),
    "qwen": (10, 2), "medcpt": (10, 3), "indexes": (10, 4),
}
lanes = [[1, "Runtime pipeline — runs once per question; this is everything that produces a submission"],
         [7, "Offline evaluation — our local judge (not part of the submission)"],
         [9, "Shared models and indexes — click one to see where it is used"]]
spec["layout"] = layout
spec["lanes"] = lanes
links = {"qwen": ["plan", "read", "map", "followup", "write", "verify"], "medcpt": ["rerank"], "indexes": ["retrieve", "named", "packet"]}
spec["resource_links"] = links
data = json.dumps(spec, ensure_ascii=False).replace("</", "<\\/")

HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SPARK v2.1e pipeline — interactive diagram</title>
<style>
:root{--bg:#ffffff;--fg:#1d2228;--muted:#5b6470;--line:#d6dbe1;--panel:#f6f8fa;--llm:#6d4aff;--code:#2f7d4f;--ret:#c26a00;--model:#b0306b;--cond:#7a7f87;--eval:#0b6fa4;--res:#444;}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:var(--fg);background:var(--bg);color-scheme:light}
header{padding:14px 20px 8px;border-bottom:1px solid var(--line)}h1{font-size:19px;margin:0 0 4px}
.sub{color:var(--muted);font-size:12.5px}.chips span{display:inline-block;margin:6px 6px 0 0;padding:2px 8px;border-radius:10px;background:var(--panel);border:1px solid var(--line);font-size:12px}
.legend{margin-top:8px;font-size:12px;color:var(--muted)}.legend b{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 10px;vertical-align:-1px}
main{display:grid;grid-template-columns:minmax(640px,1.15fr) minmax(420px,1fr);gap:0;height:calc(100vh - 118px)}
#left{position:relative;overflow:auto;padding:16px 18px 30px;border-right:1px solid var(--line)}
#grid{position:relative;display:grid;grid-template-columns:repeat(6,minmax(98px,1fr));grid-auto-rows:auto;gap:26px 22px;z-index:1}
#arrows{position:absolute;left:0;top:0;pointer-events:none;z-index:0}
.lanehdr{grid-column:1/-1;align-self:end;font-size:11.5px;letter-spacing:.05em;text-transform:uppercase;color:var(--muted);border-top:1px solid var(--line);padding-top:7px;margin-top:4px}
.lanehdr.first{border-top:none;margin-top:0;padding-top:0}
#grid{grid-template-rows:auto}
.node .b span.warnb{background:#fff4e5;border-color:#f0c27b;color:#8a4b00}.node .b span.b-bug{background:#fdecec;border-color:#e8a3a3;color:#9b1c1c}.node .b span.b-latent{background:#f3f3f3;border-color:#ccc;color:#555}.node .b span.b-perf{background:#eaf3ff;border-color:#9cc3f5;color:#174ea6}.node .b span.b-fixed{background:#e9f7ee;border-color:#9fd3b0;color:#1a7f37}
li.iss{border-radius:6px;padding:5px 8px;margin:6px 0;list-style:none;margin-left:-18px}li.iss-bug{background:#fdecec;border:1px solid #e8a3a3}li.iss-fixed{background:#e9f7ee;border:1px solid #9fd3b0}li.iss-gap{background:#fff4e5;border:1px solid #f0c27b}li.iss-latent{background:#f5f5f5;border:1px solid #ddd}li.iss-perf{background:#eaf3ff;border:1px solid #9cc3f5}
h3.sech{font-size:12.5px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);margin:16px 0 4px}.note.warn{background:#fff4e5;border:1px solid #f0c27b;border-radius:6px;padding:6px 9px;color:#5a3b00}
table.glance{border-collapse:collapse;width:100%;font-size:12.5px}table.glance th,table.glance td{border:1px solid var(--line);padding:4px 6px;text-align:left;vertical-align:top}table.glance th{background:var(--panel)}table.glance tr.click{cursor:pointer}table.glance tr.click:hover{background:#eef4ff}
.dot{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px;vertical-align:0}
.node{position:relative;background:#fff;border:1.5px solid var(--line);border-left:6px solid var(--res);border-radius:8px;padding:7px 8px 6px;cursor:pointer;box-shadow:0 1px 2px rgba(0,0,0,.04);transition:box-shadow .12s,transform .12s}
.node:hover{box-shadow:0 2px 8px rgba(0,0,0,.12);transform:translateY(-1px)}
.node.sel{outline:3px solid #1d6fe0;outline-offset:1px}.node.hl{background:#fffbe6}.node.dim{opacity:.35}
.node .t{font-weight:650;font-size:13px}.node .s{color:var(--muted);font-size:11.5px;margin-top:2px}
.node .b{margin-top:5px;font-size:10.5px;color:#333}.node .b span{display:inline-block;background:var(--panel);border:1px solid var(--line);border-radius:7px;padding:0 5px;margin:2px 3px 0 0}
.k-llm{border-left-color:var(--llm)}.k-code{border-left-color:var(--code)}.k-retrieval{border-left-color:var(--ret)}.k-model{border-left-color:var(--model)}
.k-conditional{border-left-color:var(--cond);border-style:dashed}.k-eval{border-left-color:var(--eval)}.k-resource{border-left-color:var(--res);background:#fafafa}.k-io{border-left-color:#111}
#right{overflow:auto;padding:14px 18px 40px;background:#fcfcfd}
#right h2{font-size:17px;margin:2px 0 2px}.kindtag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:9px;color:#fff;margin-left:6px;vertical-align:2px}
.tabs{display:flex;flex-wrap:wrap;gap:4px;margin:10px 0 8px;border-bottom:1px solid var(--line)}
.tabs button{border:1px solid var(--line);border-bottom:none;background:var(--panel);padding:5px 10px;border-radius:6px 6px 0 0;cursor:pointer;font-size:12.5px}
.tabs button.on{background:#fff;font-weight:650;position:relative;top:1px}
.sec{margin:8px 0 12px}.sec h3{font-size:12.5px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);margin:12px 0 4px}
ul.rules{padding-left:18px;margin:4px 0}ul.rules li{margin:5px 0}
pre{white-space:pre-wrap;word-break:break-word;background:#f6f8fa;border:1px solid var(--line);border-radius:6px;padding:9px 10px;font:12px/1.42 SFMono-Regular,Menlo,Consolas,monospace;max-height:520px;overflow:auto}
table.kv{border-collapse:collapse;width:100%;font-size:12.5px}table.kv td{border:1px solid var(--line);padding:4px 7px;vertical-align:top}table.kv td:first-child{width:38%;color:var(--muted)}
table.ex{border-collapse:collapse;width:100%;font-size:12px;margin:4px 0}table.ex th,table.ex td{border:1px solid var(--line);padding:3px 6px;text-align:left;vertical-align:top}table.ex th{background:var(--panel)}
.yes{color:#1a7f37;font-weight:650}.no{color:#999}.mark{background:#fff3b0}
.note{font-size:12px;color:var(--muted)}.warn{background:#fff4e5;border:1px solid #f0c27b;border-radius:6px;padding:6px 9px;font-size:12.5px;margin:6px 0}
.code span{display:inline-block;font:11.5px SFMono-Regular,Menlo,monospace;background:#eef1f5;border-radius:4px;padding:1px 6px;margin:2px 4px 2px 0}
.hbtn{margin-left:10px;font-size:12px;padding:3px 10px;border:1px solid #1d6fe0;color:#1d6fe0;background:#fff;border-radius:12px;cursor:pointer;vertical-align:2px}
details summary{cursor:pointer;color:#1d6fe0;font-size:12.5px}
</style></head><body>
<header>
<h1>SPARK Task 2 · __VERSION__ runtime pipeline <button id="glancebtn" class="hbtn">☰ at a glance</button><button id="walk" class="hbtn" title="Step through the stages with a real dev question">▶ walk through an example</button></h1>
<div class="sub" id="subline"></div>
<div class="chips" id="chips"></div>
<div class="legend">Click any box for what it does, its rules, the exact LLM prompt and schema, model, parameters, cost and a real example.
<b style="background:var(--llm)"></b>LLM call (Qwen3.5) <b style="background:var(--code)"></b>deterministic code <b style="background:var(--ret)"></b>BM25 retrieval
<b style="background:var(--model)"></b>cross-encoder <b style="background:var(--cond)"></b>conditional <b style="background:var(--eval)"></b>offline evaluation (not in submission) <b style="background:var(--res)"></b>model / index</div>
</header>
<main><div id="left"><svg id="arrows"><defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#8a929c"/></marker>
<marker id="ahd" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#b6bcc4"/></marker></defs></svg>
<div id="grid"></div></div><div id="right"></div></main>
<script type="application/json" id="spec">__DATA__</script>
<script>
const S = JSON.parse(document.getElementById('spec').textContent);
const byId = Object.fromEntries(S.nodes.map(n => [n.id, n]));
const kindColor = {llm:'var(--llm)',code:'var(--code)',retrieval:'var(--ret)',model:'var(--model)',conditional:'var(--cond)',eval:'var(--eval)',resource:'var(--res)',io:'#111'};
const kindName = {llm:'LLM call',code:'deterministic code',retrieval:'retrieval',model:'neural reranker',conditional:'conditional step',eval:'offline evaluation',resource:'model / index',io:'input'};
const ISSUE = [[/^KNOWN BUG/, 'bug', '⚠ known bug'], [/^Fixed in v2\.1[a-z\-]+/, 'fixed', '✓ fixed in v2.1f-h'], [/^Known gap/, 'gap', 'gap'], [/^Latent bug/, 'latent', 'latent bug'], [/^(Bottleneck|Inefficiency)/, 'perf', 'bottleneck']];
const issueOf = r => (ISSUE.find(([re]) => re.test(r)) || [null, null, null]);
const el = (tag, attrs={}, ...kids) => { const e = document.createElement(tag); for (const [k,v] of Object.entries(attrs)) { if (k==='class') e.className=v; else if (k==='html') e.innerHTML=v; else e.setAttribute(k,v); } for (const c of kids) { if (c==null) continue; e.append(c instanceof Node ? c : document.createTextNode(String(c))); } return e; };
const t = S.timing, tot = S.totals;
document.getElementById('subline').textContent = `Branch v2/evidence-cards · runtime code ${S.pipeline_commit} (${S.version}) · one LLM for every LLM stage · stats from the held-out run (${S.questions_in_stats} questions, a set used several times by now; cold start on 4 H100s shared with another user's jobs).`;
const chips = [`LLM: Qwen3.5-35B-A3B FP8 · SGLang · temp 0 · thinking off`, `≈${tot.calls_per_q} LLM calls / question`, `≈${Math.round(tot.prompt_tok_per_q/1000)}K prompt + ${Math.round(tot.completion_tok_per_q/1000)}K completion tokens / question`,
  `cold start → all ${t.valid_exports} exports: ${t.cold_to_all_exports_s}s = ${t.amortized_cold_s_per_question} s/question`, `server cold start ${t.server_cold_start_s}s`, `latency with ${t.questions} in flight: mean ${t.latency_mean_s}s`, `reranker: MedCPT cross-encoder`, `retrieval: Tantivy BM25 (PubMed + PMC)`];
const cw = document.getElementById('chips'); chips.forEach(c => cw.append(el('span', {}, c)));
// ---------- grid
const grid = document.getElementById('grid');
for (const n of S.nodes) {
  const [r, c] = S.layout[n.id] || [7, 1];
  const badges = el('div', {class:'b'});
  if (n.kind==='llm') badges.append(el('span', {}, 'Qwen3.5'));
  if (n.kind==='model') badges.append(el('span', {}, 'MedCPT'));
  if (n.kind==='retrieval') badges.append(el('span', {}, 'BM25'));
  if (n.kind==='eval') badges.append(el('span', {}, 'Claude judge'));
  if (n.cost) badges.append(el('span', {}, `${n.cost.calls_per_q} calls/q`));
  if (n.time_median_s != null) badges.append(el('span', {title: 'median stage wall time per question in the 40-question cold batch (all questions in flight together)'}, n.id==='retrieve' ? `~${n.time_median_s}s (steps 2–5)` : `~${n.time_median_s}s`));
  const cats = [...new Set((n.rules||[]).map(r => issueOf(r)[1]).filter(Boolean))];
  for (const c of ['bug','fixed','gap','latent','perf']) if (cats.includes(c)) badges.append(el('span', {class:'warnb b-' + c, title:'see the Rules tab'}, ISSUE.find(x => x[1]===c)[2]));
  const d = el('div', {class:`node k-${n.kind}`, id:'n_'+n.id, style:`grid-row:${r};grid-column:${c}`}, el('div', {class:'t'}, n.title), el('div', {class:'s'}, n.short || ''), badges);
  d.addEventListener('click', () => select(n.id));
  grid.append(d);
}
const L = document.getElementById('left');
for (const [row, text] of S.lanes) grid.prepend(el('div', {class: row===1 ? 'lanehdr first' : 'lanehdr', style:`grid-row:${row}`}, text));
// ---------- arrows
function box(id) { const e = document.getElementById('n_'+id); const g = L.getBoundingClientRect(); const b = e.getBoundingClientRect();
  return {x: b.left - g.left + L.scrollLeft, y: b.top - g.top + L.scrollTop, w: b.width, h: b.height}; }
function anchor(a, b) { const ac = {x:a.x+a.w/2, y:a.y+a.h/2}, bc = {x:b.x+b.w/2, y:b.y+b.h/2}; const dx = bc.x-ac.x, dy = bc.y-ac.y;
  if (Math.abs(dy) > Math.abs(dx)*0.6) return [{x:ac.x, y: dy>0 ? a.y+a.h : a.y}, {x:bc.x, y: dy>0 ? b.y : b.y+b.h}];
  return [{x: dx>0 ? a.x+a.w : a.x, y:ac.y}, {x: dx>0 ? b.x : b.x+b.w, y:bc.y}]; }
function draw() {
  const svg = document.getElementById('arrows'); [...svg.querySelectorAll('path.e')].forEach(p => p.remove());
  svg.setAttribute('width', L.scrollWidth); svg.setAttribute('height', L.scrollHeight);
  const edges = S.edges.map(e => ({a:e[0], b:e[1], dash: (e[0]==='map'&&e[1]==='followup')||(e[0]==='followup'&&e[1]==='map')||e[0]==='export'}));
  if (current && S.resource_links[current]) for (const tg of S.resource_links[current]) edges.push({a:current, b:tg, res:true});
  for (const e of edges) {
    const A = box(e.a), B = box(e.b); let [p, q] = anchor(A, B);
    if (e.a==='followup' && e.b==='map') { p = {x:A.x+A.w*0.7, y:A.y}; q = {x:B.x+B.w*0.7, y:B.y+B.h}; }
    if (e.a==='map' && e.b==='followup') { p = {x:A.x+A.w*0.3, y:A.y+A.h}; q = {x:B.x+B.w*0.3, y:B.y}; }
    const mx = (p.x+q.x)/2, my = (p.y+q.y)/2; const horiz = Math.abs(q.x-p.x) > Math.abs(q.y-p.y);
    const d = horiz ? `M${p.x},${p.y} C${mx},${p.y} ${mx},${q.y} ${q.x},${q.y}` : `M${p.x},${p.y} C${p.x},${my} ${q.x},${my} ${q.x},${q.y}`;
    const path = document.createElementNS('http://www.w3.org/2000/svg','path'); path.setAttribute('class','e'); path.setAttribute('d', d);
    path.setAttribute('fill','none'); path.setAttribute('stroke', e.res ? '#1d6fe0' : '#8a929c'); path.setAttribute('stroke-width', e.res ? 1.4 : 1.6);
    if (e.dash || e.res) path.setAttribute('stroke-dasharray', e.res ? '3 4' : '6 4');
    path.setAttribute('marker-end', e.res ? 'url(#ahd)' : 'url(#ah)'); svg.append(path);
  }
}
window.addEventListener('resize', draw); L.addEventListener('scroll', draw);
// ---------- details panel
const R = document.getElementById('right');
function kv(obj) { const tb = el('table', {class:'kv'}); for (const [k,v] of Object.entries(obj||{})) tb.append(el('tr', {}, el('td', {}, k), el('td', {}, typeof v==='object' ? JSON.stringify(v) : String(v)))); return tb; }
function pre(text) { return el('pre', {}, text); }
function list(items) { const u = el('ul', {class:'rules'}); for (const it of items||[]) { const li = el('li'); const [, cls] = issueOf(it); if (cls) li.className = 'iss iss-' + cls; li.textContent = it; u.append(li); } return u; }
function sec(title, ...kids) { return el('div', {class:'sec'}, el('h3', {}, title), ...kids); }
function exampleView(key) {
  const E = S.examples, w = el('div');
  w.append(el('div', {class:'note'}, 'Real run (dev question W16_EXT_02, round r1e). Question: ' + E.question));
  if (key==='question') w.append(pre(E.question));
  if (key==='plan') w.append(pre(JSON.stringify(E.plan, null, 1)));
  if (key==='candidates') { w.append(el('div', {class:'note'}, `${E.n_candidates} candidates, ${E.n_chosen} chosen. ${E.candidates_note}`));
    const tb = el('table', {class:'ex'}, el('tr', {}, el('th', {}, 'PMID'), el('th', {}, 'CE'), el('th', {}, 'chosen'), el('th', {}, 'year'), el('th', {}, 'title')));
    for (const c of E.candidates) tb.append(el('tr', {}, el('td', {}, c.key), el('td', {}, c.ce), el('td', {class: c.chosen?'yes':'no'}, c.chosen?'yes':'no'), el('td', {}, c.year), el('td', {}, c.title)));
    w.append(tb); }
  if (key==='packet') { w.append(el('div', {class:'note'}, E.packet_note));
    const tb = el('table', {class:'ex'}, el('tr', {}, el('th', {}, 'id'), el('th', {}, 'section'), el('th', {}, 'text')));
    for (const u of E.packet.units) { const tr = el('tr', {}, el('td', {}, u.id), el('td', {}, u.section), el('td', {}, u.text)); if (/ClinicalTrials\.gov/.test(u.text)) tr.className = 'mark'; tb.append(tr); }
    w.append(tb); }
  if (key==='reader_output') w.append(pre(JSON.stringify(E.reader_output, null, 1)));
  if (key==='cards') { w.append(el('div', {class:'note warn'}, E.cards_note)); w.append(pre(JSON.stringify(E.cards, null, 1))); }
  if (key==='map') w.append(pre(JSON.stringify(E.map, null, 1)));
  if (key==='draft_verify') { const tb = el('table', {class:'ex'}, el('tr', {}, el('th', {}, 'draft sentence'), el('th', {}, 'cards'), el('th', {}, 'verdict'), el('th', {}, 'verifier rewrite')));
    for (const r of E.draft_verify) tb.append(el('tr', {}, el('td', {}, r.draft), el('td', {}, r.cards.join(', ')), el('td', {}, r.verdict), el('td', {}, r.revised || '')));
    w.append(tb); }
  if (key==='final') { const tb = el('table', {class:'ex'}, el('tr', {}, el('th', {}, 'action'), el('th', {}, 'final sentence'), el('th', {}, 'cards')));
    for (const r of E.final) tb.append(el('tr', {}, el('td', {}, r.action), el('td', {}, r.text), el('td', {}, r.cards.join(', '))));
    w.append(tb); w.append(el('div', {class:'note warn'}, E.final_note)); }
  if (key==='export') { w.append(pre(E.export.response_str)); w.append(el('h3', {}, 'references')); w.append(pre(JSON.stringify(E.export.references, null, 1))); }
  return w;
}
const tabsFor = n => ['Overview', 'Rules', ...(n.prompt?['Prompt']:[]), ...(n.schema?['Schema']:[]), ...(n.example?['Example']:[]), 'Model & cost'];
let current = null;
function render(n, tab) {
  R.innerHTML = '';
  R.append(el('h2', {}, n.title, el('span', {class:'kindtag', style:`background:${kindColor[n.kind]}`}, kindName[n.kind]||n.kind)));
  R.append(el('div', {class:'note'}, n.short || ''));
  const tabs = el('div', {class:'tabs'});
  for (const tb of tabsFor(n)) { const b = el('button', {class: tb===tab ? 'on' : ''}, tb); b.onclick = () => render(n, tb); tabs.append(b); }
  R.append(tabs);
  if (tab==='Overview') { R.append(el('p', {}, n.summary||''));
    if (n.inputs) R.append(sec('inputs', list(n.inputs))); if (n.outputs) R.append(sec('outputs', list(n.outputs)));
    const links = S.resource_links[n.id]; if (links) R.append(sec('used by', el('div', {}, links.map(x => byId[x].title).join(' · ')))); }
  if (tab==='Rules') { R.append(sec('deterministic rules and behaviour', list(n.rules)));
    if (n.code) R.append(sec('code', el('div', {class:'code'}, ...n.code.map(c => el('span', {}, c))))); }
  if (tab==='Prompt') { R.append(sec('system prompt (' + n.prompt + ', spark2/prompts.py — verbatim)', pre(S.prompts[n.prompt])));
    R.append(sec('user message template', pre(n.user_template||''))); }
  if (tab==='Schema') R.append(sec('JSON schema enforced by constrained decoding (' + n.schema + ')', pre(JSON.stringify(S.schemas[n.schema], null, 1))));
  if (tab==='Example') R.append(exampleView(n.example));
  if (tab==='Model & cost') { R.append(sec('model', el('div', {}, n.model || (n.kind==='code' ? 'none (deterministic Python)' : '—'))));
    if (n.params) R.append(sec('parameters', kv(n.params)));
    if (n.cost) R.append(sec('cost per question (held-out run)', kv({'LLM calls': n.cost.calls_per_q, 'prompt tokens': n.cost.prompt_tok_per_q, 'completion tokens': n.cost.completion_tok_per_q})));
    if (n.cost_note) R.append(el('div', {class:'note'}, n.cost_note));
    if (n.time_median_s != null) R.append(sec('stage wall time', el('div', {}, `median ${n.time_median_s}s per question with ${S.timing.questions} questions in flight on 4 shared H100s (not single-question latency). ${n.time_note||''}`))); else if (n.time_note) R.append(sec('stage wall time', el('div', {}, n.time_note)));
    if (n.id==='question' || n.kind==='resource') R.append(sec('pipeline configuration (Pipeline.cfg defaults)', kv(S.cfg))); }
}
function select(id, tab) {
  current = id; document.querySelectorAll('.node').forEach(e => e.classList.remove('sel','hl','dim'));
  const e = document.getElementById('n_'+id); e.classList.add('sel');
  const links = S.resource_links[id]; if (links) links.forEach(x => document.getElementById('n_'+x).classList.add('hl'));
  for (const [res, tg] of Object.entries(S.resource_links)) if (tg.includes(id)) document.getElementById('n_'+res).classList.add('hl');
  const n = byId[id]; render(n, tab && tabsFor(n).includes(tab) ? tab : 'Overview'); draw();
}
// ---------- walkthrough
const order = ['question','plan','retrieve','named','rerank','select','packet','read','cards','map','write','verify','resolve','guard','export'];
let wi = -1, timer = null;
document.getElementById('walk').onclick = () => { if (timer) { clearInterval(timer); timer = null; document.getElementById('walk').textContent = '▶ walk through an example'; return; }
  document.getElementById('walk').textContent = '❚❚ stop'; wi = -1; const step = () => { wi = (wi+1) % order.length; const n = byId[order[wi]]; select(n.id, n.example ? 'Example' : 'Overview');
    document.getElementById('n_'+n.id).scrollIntoView({block:'nearest', inline:'nearest'}); }; step(); timer = setInterval(step, 6000); };
function glance() {
  current = null; document.querySelectorAll('.node').forEach(e => e.classList.remove('sel','hl','dim')); draw();
  R.innerHTML = ''; R.append(el('h2', {}, 'Pipeline at a glance'));
  R.append(el('p', {}, `Every LLM step uses the same model (Qwen3.5-35B-A3B FP8 on SGLang, JSON-schema constrained decoding, temperature 0, thinking off). Everything else is deterministic Python, BM25 (Tantivy) or the MedCPT cross-encoder. Click a row or a box for details.`));
  const tb = el('table', {class:'glance'}, el('tr', {}, el('th', {}, 'step'), el('th', {}, 'type'), el('th', {}, 'what it does'), el('th', {}, 'LLM calls / q'), el('th', {}, 'median s')));
  for (const id of S.nodes.map(n => n.id).filter(x => (S.layout[x]||[99])[0] <= 6)) { const n = byId[id];
    const tr = el('tr', {class:'click'}, el('td', {}, n.title), el('td', {}, el('span', {class:'dot', style:`background:${kindColor[n.kind]}`}), kindName[n.kind]||n.kind), el('td', {}, n.short||''),
      el('td', {}, n.calls_label || (n.cost ? String(n.cost.calls_per_q) : '—')), el('td', {}, n.time_median_s != null ? String(n.time_median_s) + (n.id==='retrieve' ? ' (2–5)' : '') : (n.time_note_short||'')));
    tr.onclick = () => select(id); tb.append(tr); }
  R.append(tb);
  R.append(el('p', {class:'note'}, `Median seconds are stage wall times per question measured in the cold 40-question batch, with all questions in flight at once on 4 GPUs shared with another user's jobs, so they include queueing. Whole batch: ${S.timing.cold_to_all_exports_s}s from server cold start to all ${S.timing.valid_exports} exports = ${S.timing.amortized_cold_s_per_question} s/question amortized; latency per question mean ${S.timing.latency_mean_s}s, max ${S.timing.latency_max_s}s.`));
  R.append(el('h3', {class:'sech'}, 'Issues found while building this diagram'));
  R.append(el('div', {class:'note'}, 'Four rounds of sub-agents checked this diagram against the code and run data: round 1 (4 agents) ≈470 statements in the 21 boxes, 44 corrected; round 2 (5 agents, also covering the page text, edges and examples) ≈445 statements, 26 corrected; round 3 (1 agent, only the rewritten statements) ≈144 statements, 4 corrected; round 4 (v2.1h update: 5 checkers against the v2.1h code and runs, each followed by a refuter) ≈660 statements, 25 corrected. The issues below were then re-checked by replaying the held-out traces.'));
  for (const [re_, cls, label] of ISSUE) { const items = S.nodes.flatMap(n => (n.rules||[]).filter(r => re_.test(r)).map(r => ({n, r}))); if (!items.length) continue;
    const u = el('ul', {class:'rules'}); for (const {n, r} of items) { const li = el('li', {class:'iss iss-' + cls}); const a = el('a', {href:'#'}, n.title); a.onclick = (ev) => { ev.preventDefault(); select(n.id, 'Rules'); }; let rest = r.replace(re_, ''); const m = rest.match(/^\s*\(([^)]*)\)\s*:\s*/); const ttl = m ? m[1] : ''; rest = m ? rest.slice(m[0].length) : rest.replace(/^[\s:]+/, '');
      li.append(a, ' — '); if (ttl) li.append(el('b', {}, ttl + ': ')); li.append(rest); u.append(li); }
    R.append(sec(label, u)); }
}
document.getElementById('glancebtn').onclick = glance;
requestAnimationFrame(() => { glance(); });
</script></body></html>"""
out = ROOT / "docs/v2/diagram/pipeline.html"
out.write_text(HTML.replace("__DATA__", data).replace("__VERSION__", spec["version"]))
print("wrote", out, out.stat().st_size, "bytes")
