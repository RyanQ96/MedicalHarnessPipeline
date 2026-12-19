"use strict";
const byId = id => document.getElementById(id);
const {schema, packet_id, cases} = JSON.parse(byId("packet").textContent);
const names = {
  full: "Full", partial: "Partial", none: "None", contradiction: "Contradiction",
  in_scope: "In scope", out_of_scope: "Out of scope", covered: "Covered", not_covered: "Not covered",
  consistent: "Consistent", mixed: "Mixed", conflict: "Conflict", not_comparable: "Not comparable",
  A: "Prefer A", B: "Prefer B", tie: "Tie", both_poor: "Both poor", unsure: "Unsure", skip: "Skip"
};
let position = 0;
let decisions = new Map();
let reviewer = "r" + Array.from(crypto.getRandomValues(new Uint8Array(8)),
  byte => byte.toString(16).padStart(2, "0")).join("");
let dirty = false;

function append(container, tag, text, style) {
  const child = document.createElement(tag);
  if (text) child.textContent = text;
  if (style) child.className = style;
  container.append(child);
  return child;
}

function block(label, text, style = "") {
  const box = append(byId("materials"), "section", "", "block " + style);
  append(box, "h3", label);
  if (text) append(box, "p", text);
  return box;
}

function sources(box, items) {
  const papers = new Map();
  for (const item of items) {
    if (!papers.has(item.pmid)) {
      const paper = append(box, "div", "", "paper");
      append(paper, "strong", "PMID " + item.pmid + (item.year ? " · Published " + item.year : ""));
      if (item.title) append(paper, "p", item.title, "article");
      papers.set(item.pmid, paper);
    }
    if (item.excerpt !== item.title) append(papers.get(item.pmid), "p", item.excerpt, "quote");
  }
}

function materials(prompt) {
  byId("materials").replaceChildren();
  if (prompt.question) block("Research question", prompt.question);
  if (prompt.claim) block(prompt.question ? "Finding" : "Sentence to check", prompt.claim, "claim");
  if (prompt.focus) block("Focus", prompt.focus, "claim");
  if (prompt.target) block("Target to check", prompt.target, "claim");
  if (!prompt.answers) {
    sources(block("Source excerpts"), prompt.evidence);
    return;
  }
  for (const answer of prompt.answers) {
    const box = block(answer.side ? "Answer " + answer.side : "Answer");
    for (const line of answer.lines) {
      const row = append(box, "div", "", "sentence");
      append(row, "p", line.text);
      const detail = append(row, "details");
      const items = line.citations.map(index => prompt.evidence[index - 1]);
      const pmids = [...new Set(items.map(item => item.pmid))];
      append(detail, "summary", "Cited excerpts · PMID " + pmids.join(", "));
      sources(detail, items);
    }
  }
}

function progress() {
  const count = decisions.size;
  byId("progress").textContent = count + " of " + cases.length + " marked";
  byId("save").disabled = count === 0;
  byId("back").disabled = position === 0;
  byId("next").textContent = position < cases.length - 1 ? "Next" :
    count < cases.length ? "First unmarked" : "Export JSONL";
  const marked = decisions.has(cases[position].case_id);
  byId("flag").disabled = byId("comment").disabled = !marked;
  for (const [i, button] of Array.from(byId("steps").children).entries()) {
    const done = decisions.has(cases[i].case_id);
    button.classList.toggle("marked", done);
    button.setAttribute("aria-label", "Item " + (i + 1) + (done ? ", marked" : ", unmarked"));
    if (i === position) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
  }
}

function edit() {
  const item = cases[position];
  decisions.set(item.case_id, {
    schema, packet_id, case_id: item.case_id, task: item.task, case_hash: item.case_hash,
    reviewer_id: reviewer, label: document.querySelector("input[name=choice]:checked").value,
    flagged: byId("flag").checked, comment: byId("comment").value
  });
  dirty = true;
  byId("status").textContent = "Changes in this tab · Export JSONL before closing.";
  progress();
}

function show(i, move = true) {
  position = i;
  const {task, case_id, prompt, choices} = cases[i];
  const saved = decisions.get(case_id);
  byId("counter").textContent = "Item " + (i + 1) + " of " + cases.length;
  byId("title").textContent = prompt.name;
  byId("ask").textContent = prompt.ask;
  byId("rule").textContent = prompt.rule;
  materials(prompt);
  byId("choices").replaceChildren();
  for (const choice of choices) {
    const label = append(byId("choices"), "label", "", "option");
    const input = append(label, "input");
    Object.assign(input, {type: "radio", name: "choice", value: choice, checked: saved?.label === choice});
    input.addEventListener("change", edit);
    append(label, "span", names[choice]);
  }
  byId("flagText").textContent = task === "coverage" ?
    "Flag a questionable target" : "Flag a problem with this review item";
  byId("flag").checked = saved?.flagged ?? false;
  byId("comment").value = saved?.comment ?? "";
  progress();
  if (move) {
    byId("title").focus({preventScroll: true});
    window.scrollTo(0, 0);
  }
}

function download() {
  const lines = cases.filter(c => decisions.has(c.case_id)).map(c => JSON.stringify(decisions.get(c.case_id)));
  if (!lines.length) return;
  const file = new Blob([lines.join("\n") + "\n"], {type: "application/x-ndjson"});
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = "evidence-review-" + reviewer + ".jsonl";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  dirty = false;
  byId("status").textContent = "Export requested · Check your downloads for " + lines.length +
    (lines.length === 1 ? " response." : " responses.");
}

function parseReturn(content) {
  const loaded = new Map();
  let id;
  for (const line of content.trim().split(/\r?\n/)) {
    const row = JSON.parse(line);
    const item = cases.find(c => c.case_id === row?.case_id);
    if (!item || row.schema !== schema || row.packet_id !== packet_id || row.task !== item.task ||
        row.case_hash !== item.case_hash || loaded.has(row.case_id) || !item.choices.includes(row.label) ||
        typeof row.reviewer_id !== "string" || !/^r[0-9a-f]{16}$/.test(row.reviewer_id) ||
        (id && id !== row.reviewer_id) || typeof row.flagged !== "boolean" ||
        typeof row.comment !== "string" || row.comment.length > 500 || Object.keys(row).length !== 9) {
      throw new Error("Invalid return");
    }
    id = row.reviewer_id;
    loaded.set(item.case_id, row);
  }
  return loaded;
}

function firstUnmarked() {
  return Math.max(0, cases.findIndex(c => !decisions.has(c.case_id)));
}

byId("file").onchange = async event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  try {
    if (file.size > 100000) throw new Error("Too large");
    const loaded = parseReturn(await file.text());
    if (decisions.size && !window.confirm("Replace this tab’s work with the selected file?")) return;
    decisions = loaded;
    reviewer = loaded.values().next().value.reviewer_id;
    dirty = false;
    show(firstUnmarked());
    byId("status").textContent = "Imported " + loaded.size + " of " + cases.length + " items.";
  } catch {
    byId("status").textContent = "Could not import. Choose one JSONL export from this review. Your work is unchanged.";
  }
};

cases.forEach((item, i) => {
  const button = append(byId("steps"), "button", String(i + 1));
  button.onclick = () => show(i);
});
byId("comment").oninput = byId("flag").onchange = edit;
byId("save").onclick = download;
byId("resume").onclick = () => byId("file").click();
byId("back").onclick = () => show(position - 1);
byId("next").onclick = () => {
  if (position < cases.length - 1) show(position + 1);
  else if (decisions.size === cases.length) download();
  else show(firstUnmarked());
};
window.addEventListener("beforeunload", event => {
  if (dirty) {
    event.preventDefault();
    event.returnValue = true;
  }
});
show(0, false);
