"""Local proxy evaluation for Task 2 -- NOT the official scorer.

Gold (eval/*_gold.jsonl): per question, atomic reference nuggets, conflict/uncertainty events and example PMIDs,
adjudicated by us from the official demo answers. A judge LLM (own config, fixed across runs) splits the answer
into claims, matches claims to gold nuggets, checks support against the *submitted excerpts*, and maps conflict
statements. The counts feed pilot.metrics, so GNP/GNR/GNF1, CCA and the T2QS proxy follow the pilot conventions.
"""
import hashlib
import json
import os
import random
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from . import export, pilot, strict
from .llm import LLM

SYSTEM = "You are a meticulous biomedical evaluator. Reply with JSON only."

CLAIMS = """Split each numbered answer sentence into atomic factual claims: one checkable fact per claim, keeping
qualifiers such as population, direction, magnitude and study. Skip text with no factual content.

Answer sentences:
{sentences}

Return {{"claims": [{{"sentence": <sentence number>, "text": "..."}}]}}"""

MATCH = """Question: {question}

Reference nuggets (facts an ideal answer contains):
{gold}

Candidate claims from a system answer:
{claims}

For each candidate claim, list the reference nugget IDs whose specific fact the claim states.
- Match only if the claim asserts the same specific relation with the same key entities as the nugget (same gene,
  marker, cell type, population, intervention, outcome and direction; numbers must agree when given).
- A claim stating one part of a multi-part nugget exactly (e.g. one of several markers listed for the same cell
  type) matches that nugget.
- Generic, background or vague statements (e.g. "macrophages are heterogeneous", "more research is needed") match
  nothing. When unsure, do not match.
Return {{"matches": [{{"claim": <claim number>, "nuggets": ["n1"]}}]}} with one entry per claim."""

SUPPORT = """For each claim, decide whether the cited excerpts explicitly support it, including its numbers and
qualifiers. Background knowledge does not count; an excerpt that is merely on-topic does not count.

{items}

Return {{"results": [{{"claim": <claim number>, "supported": true}}]}} with one entry per claim."""

CONFLICT = """Question: {question}

Reference disagreement / uncertainty / controversy events in the literature for this question:
{gold}

System answer:
{answer}

For each reference event, decide whether the answer explicitly states that specific disagreement or source of
uncertainty (generic remarks such as \"more research is needed\" do not count). Then count the
statements in the answer that assert a disagreement, controversy or uncertainty matching none of the reference events.
Return {{"events": [{{"id": "c1", "addressed": true}}], "extra": <integer>}}"""


PROMPTS = hashlib.sha256((SYSTEM + CLAIMS + MATCH + SUPPORT + CONFLICT).encode()).hexdigest()[:12]


def _obj(props):
    return {"type": "object", "properties": props, "required": list(props)}


def _list_of(props):
    return {"type": "array", "items": _obj(props)}


S_CLAIMS = _obj({"claims": _list_of({"sentence": {"type": "integer"}, "text": {"type": "string"}})})
S_MATCH = _obj({"matches": _list_of({"claim": {"type": "integer"}, "nuggets": {"type": "array", "items": {"type": "string"}}})})
S_SUPPORT = _obj({"results": _list_of({"claim": {"type": "integer"}, "supported": {"type": "boolean"}})})
S_CONFLICT = _obj({"events": _list_of({"id": {"type": "string"}, "addressed": {"type": "boolean"}}),
                   "extra": {"type": "integer"}})


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


class Judge:
    def __init__(self, cfg):
        self.version = cfg.get("version", 1)
        if self.version not in (1, 2):
            raise ValueError(f"Unknown judge version {self.version}")
        self.llm = LLM(**cfg["llm"])
        self.model = cfg["llm"]["model"]
        self.fingerprint = PROMPTS
        if self.version == 2:
            protocol = [PROMPTS, strict.MATCH, strict.CHECK, strict.CHECK_SCHEMA,
                        strict.SUPPORT, strict.SUPPORT_SCHEMA, strict.CLAIMS, strict.CLAIM_SCHEMA,
                        cfg["llm"], self.version]
            self.fingerprint = hashlib.sha256(json.dumps(protocol, sort_keys=True).encode()).hexdigest()[:16]

    def ask(self, prompt, schema, max_tokens=4096):
        out, usage = self.llm.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}], schema,
                                   max_tokens=max_tokens)
        if self.version == 2 and (out is None or usage.get("finish") == "length"):
            raise ValueError("Invalid or truncated v2 judgment. No score will be cached.")
        return out, usage

    def assess_v1(self, claims, sents, refs, gold, *, paired=False):
        """Score a specified split for v1 or a paired review, without overwriting a cached run."""
        usage = []
        nuggets = gold["nuggets"]
        numbered = "\n".join(f"{i}. {c['text']}" for i, c in enumerate(claims, 1))
        out, u = self.ask(MATCH.format(question=gold["question"], claims=numbered,
                                       gold="\n".join(f"{n['id']}: {n['text']}" for n in nuggets)), S_MATCH)
        usage.append(u)
        valid = {n["id"] for n in nuggets}
        match = {m["claim"]: [g for g in m["nuggets"] if g in valid] for m in (out or {}).get("matches", [])}
        items = []
        for i, c in enumerate(claims, 1):
            cited = sents[c["sentence"] - 1]["supported_citations"]
            ex = "\n".join(f"  [{r}] {refs[r]['ref_excerpt']}" for r in map(str, cited) if r in refs) or "  (none)"
            items.append(f"Claim {i}: {c['text']}\nCited excerpts:\n{ex}")
        out, u = self.ask(SUPPORT.format(items="\n\n".join(items)), S_SUPPORT)
        usage.append(u)
        support = {r["claim"]: r["supported"] for r in (out or {}).get("results", [])}
        # During paired sampling, missing v1 decisions are unknown, never negative labels.
        claims = [dict(c, nuggets=match.get(i, None if paired else []),
                       supported=support.get(i, None if paired else False))
                  for i, c in enumerate(claims, 1)]
        return claims, usage

    def judge(self, row, gold):
        sents = [next(iter(e.values())) for e in row["sentences"]]
        refs = {str(r["reference_id"]): r for r in row["references"]}
        nuggets, events = gold["nuggets"], gold.get("conflicts", [])
        if not sents:
            if self.version == 2:
                strict.rubric(gold)
            return dict(claims=[], events=[], extra=0, usage=[],
                        counts=dict(output=0, matched=0, reference=len(nuggets), covered=0, tp=0, fp=0, fn=len(events)))
        if self.version == 2:
            claims, usage = strict.split(self.ask, sents)
            usage.extend(strict.assess(self.ask, claims, sents, refs, gold))
        else:
            numbered_sents = "\n".join(f"{i}. {s['text']}" for i, s in enumerate(sents, 1))
            out, u = self.ask(CLAIMS.format(sentences=numbered_sents), S_CLAIMS)
            usage = [u]
            claims = [c for c in (out or {}).get("claims", [])
                      if 1 <= c.get("sentence", 0) <= len(sents) and c["text"].strip()]
            if not claims:  # judge failure: fall back to one claim per sentence
                claims = [dict(sentence=i, text=s["text"]) for i, s in enumerate(sents, 1)]
            claims, calls = self.assess_v1(claims, sents, refs, gold)
            usage.extend(calls)
        tp = fp = 0
        addressed = {}
        answer = " ".join(s["text"] for s in sents)
        gold_ev = "\n".join(f"{e['id']}: {e['text']}" for e in events) or "(none: the literature shows no notable disagreement)"
        # Both protocols count omitted reference conflicts as unaddressed.
        out, u = self.ask(CONFLICT.format(question=gold["question"], gold=gold_ev, answer=answer), S_CONFLICT, 1024)
        usage.append(u)
        if out:
            ids = {e["id"] for e in events}
            addressed = {e["id"]: e["addressed"] for e in out["events"] if e["id"] in ids}
            tp, fp = sum(addressed.values()), max(0, int(out["extra"]))
        good = [c for c in claims if c["nuggets"] and c["supported"]]
        covered = {g for c in good for g in c["nuggets"]}
        counts = dict(output=len(claims), matched=len(good), reference=len(nuggets), covered=len(covered),
                      tp=tp, fp=fp, fn=len(events) - tp)
        return dict(claims=claims,
                    events=addressed, extra=fp, counts=counts, usage=usage)


def diagnostics(row, gold, trace):
    pmids = set(re.findall(r"PMID:\s*(\d+)", " ".join(r.get("record_id") or r.get("citation", "") for r in row["references"])))
    gp = set(gold.get("pmids", []))

    def frac(keys):
        return round(len(gp & set(keys)) / len(gp), 3) if gp else None

    d = dict(sentences=len(row["sentences"]), references=len(row["references"]),
             audit_issues=sum(len(w["issues"]) for w in export.audit([row])["warnings"]) if row["references"] else None,
             gold_pmid_cited=frac(pmids))
    if trace:
        events = trace["events"]
        first = next((e["top"] for e in events if e["stage"] == "retrieve"), [])
        pool = next((e["pool"] for e in reversed(events) if e["stage"] == "select" and "pool" in e), None)
        spans = trace.get("spans", {})
        d.update(gold_pmid_retrieved=frac(trace["docs"]), gold_pmid_top30=frac(k for k, _ in first),
                 gold_pmid_pool=None if pool is None else frac(pool),
                 gold_pmid_evidence=frac(spans[i]["key"] for i in trace.get("evidence", []) if i in spans),
                 **{k: v for k, v in trace.get("cost", {}).items()})
    return d


def recall_report(run_dir, gold_path, pubmed_index=None):
    """Where each gold article is lost, and whether acquisition actions put new evidence in front of the writer.

    The example PMIDs are one valid support set, not the only one: this locates losses, it does not score.
    Old traces (before per-round scores) fall back to the cumulative fused score for the initial-round rank.
    """
    from . import index as idx
    run_dir = Path(run_dir)
    gold = {g["qid"]: g for g in read_jsonl(gold_path)}
    pm = idx.pubmed(pubmed_index) if pubmed_index else None
    rows, acts = [], []
    for tpath in sorted((run_dir / "traces").glob("*.json")):
        t = json.loads(tpath.read_text())
        qid, events, spans = t["qid"], t["events"], t["spans"]
        r0 = {k: d["rounds"]["0"] for k, d in t["docs"].items() if "0" in d.get("rounds", {})}
        r0 = r0 or {k: d["rrf"] for k, d in t["docs"].items()}
        rank0 = {k: i for i, k in enumerate(sorted(r0, key=lambda k: (-r0[k], k)), 1)}
        pool = next((e["pool"] for e in reversed(events) if e["stage"] == "select" and "pool" in e), None)
        if pool is None:  # old traces: select read the global top-30 logged by the last retrieval
            pool = [k for k, _ in next((e["top"] for e in reversed(events) if e["stage"] == "retrieve"), [])]
        evidence = {spans[i]["key"] for i in t["evidence"]}
        final = {i for a in t["answer"] for i in a["spans"]}
        cited = {spans[i]["key"] for i in final}
        for pmid in gold.get(qid, {}).get("pmids", []):
            rows.append(dict(q=qid, pmid=pmid, corpus=None if pm is None else pm.get("pmid", pmid) is not None,
                             rank0=rank0.get(pmid), pool=None if pool is None else pmid in pool,
                             evidence=pmid in evidence, cited=pmid in cited))
        prev, cur_act = None, None
        for e in events:
            if e["stage"] == "action":
                cur_act = dict(q=qid, action=f"{e['action']['kind']}:{e['action']['target']}")
                acts.append(cur_act)
            elif e["stage"] == "select":
                if cur_act is not None and prev is not None and "new" not in cur_act:
                    old_keys = {spans[i]["key"] for i in prev}
                    cur_act["new"] = [i for i in e["spans"] if i not in prev]
                    cur_act["new_articles"] = [i for i in cur_act["new"] if spans[i]["key"] not in old_keys]
                prev = e["spans"]
            elif e["stage"] == "compose" and cur_act is not None and "new" in cur_act and "next" not in cur_act:
                now = {i for a in e.get("answer", []) for i in a["spans"]}
                cur_act["next"] = [i for i in cur_act["new"] if i in now]
        for a in acts:
            if a["q"] == qid:
                a["final"] = [i for i in a.get("new", []) if i in final]

    def mark(v):
        return "?" if v is None else ("yes" if v else "-")

    lines = [f"# {run_dir.name}: recall diagnostics", "",
             "Gold articles are the demo answers' example PMIDs; other articles can be valid support.", "",
             "| q | PMID | in corpus | initial-round rank | candidate pool | writer evidence | cited |",
             "|---|---|---|---|---|---|---|"]
    lines += [f"| {r['q']} | {r['pmid']} | {mark(r['corpus'])} | {r['rank0'] or '-'} | {mark(r['pool'])} | "
              f"{mark(r['evidence'])} | {mark(r['cited'])} |" for r in rows]
    n = sum(r["corpus"] is not False for r in rows)
    lines += ["", f"of {n} gold articles in the corpus: initial top-30 {sum((r['rank0'] or 999) <= 30 for r in rows)}, "
              f"candidate pool {sum(bool(r['pool']) for r in rows)}, writer evidence {sum(r['evidence'] for r in rows)}, "
              f"cited {sum(r['cited'] for r in rows)}"]
    if acts:
        lines += ["", "| q | action | new evidence spans | from articles new to the evidence | cited next answer | "
                      "cited final answer |", "|---|---|---|---|---|---|"]
        lines += [f"| {a['q']} | {a['action'][:60]} | {len(a.get('new', []))} | {len(a.get('new_articles', []))} | "
                  f"{len(a.get('next', []))} | {len(a.get('final', []))} |" for a in acts]
        lines += ["", f"{len(acts)} actions: {sum(bool(a.get('new')) for a in acts)} changed the writer's evidence, "
                      f"{sum(bool(a.get('next')) for a in acts)} had new evidence cited in the next answer, "
                      f"{sum(bool(a.get('final')) for a in acts)} in the final answer"]
    text = "\n".join(lines) + "\n"
    (run_dir / "recall.md").write_text(text)
    return text


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _canonical_judgment(directory, key, value):
    """Publish the first complete judgment atomically, even with concurrent run scoring."""
    target = directory / f"{key}.json"
    if value is not None and not target.exists():
        with tempfile.NamedTemporaryFile(mode="w", dir=directory) as temp:
            json.dump(value, temp)
            temp.flush()
            try:
                os.link(temp.name, target)
            except FileExistsError:
                pass
    result = json.loads(target.read_text())
    if result.get("key") != key:
        raise ValueError("Shared judgment key mismatch")
    return result


def judge_rows(rows, gold, judge, cache_dir, workers=6, shared=None):
    """Judge every answered gold question, reusing cached judgments keyed by answer, gold and judge model."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    if shared:
        shared = Path(shared)
        shared.mkdir(parents=True, exist_ok=True)

    def one(row):
        qid = row["metadata"]["info_need_id"]
        key = digest([row, gold[qid], judge.model, judge.fingerprint])
        path = cache_dir / f"{qid}.json"
        canonical = shared / f"{key}.json" if shared else None
        cached = json.loads(path.read_text()) if path.exists() else {}
        if canonical and canonical.exists():
            j = None
        elif cached.get("key") == key:
            j = cached
        else:
            j = dict(judge.judge(row, gold[qid]), key=key, judge=judge.model)
            if judge.version == 2:
                j.update(protocol=judge.fingerprint, answer_hash=digest(row), gold_hash=digest(gold[qid]))
        if shared:
            j = _canonical_judgment(shared, key, j)
        if j != cached:
            path.write_text(json.dumps(j, indent=1, ensure_ascii=False))
        return qid, j

    todo = [r for r in rows if r["metadata"]["info_need_id"] in gold]
    with ThreadPoolExecutor(workers) as ex:
        return dict(ex.map(one, todo))


def summarize(per_q, weights=(0, .25, .5, .75, 1)):
    counts = [{k: q[k] for k in ("q",) + tuple(pilot.FIELDS)} for q in per_q]
    return {f"empty{e}": pilot.score(counts, e, list(weights)) for e in (0, 1)}


def score_run(run_dir, judge_cfg, gold_path, workers=6, shared=None):
    run_dir = Path(run_dir)
    gold = {g["qid"]: g for g in read_jsonl(gold_path)}
    rows = read_jsonl(run_dir / "answers.jsonl")
    judge = Judge(judge_cfg)
    suffix = "_v2" if judge.version == 2 else ""
    if judge.version == 2 and any(row["metadata"]["info_need_id"] not in gold for row in rows):
        raise ValueError("Missing reference question for v2. Check --gold.")
    judged = judge_rows(rows, gold, judge, run_dir / f"judge{suffix}", workers, shared)
    per_q = []
    for row in rows:
        qid = row["metadata"]["info_need_id"]
        if qid not in judged:
            continue
        tpath = run_dir / "traces" / f"{qid}.json"
        trace = json.loads(tpath.read_text()) if tpath.exists() else None
        m = pilot.metrics(judged[qid]["counts"], 1)
        per_q.append(dict(q=qid, **judged[qid]["counts"], **{k: round(v, 4) for k, v in m.items()},
                          **diagnostics(row, gold[qid], trace)))
    result = dict(run=run_dir.name, gold=str(gold_path), judge=judge_cfg["llm"]["model"], n=len(per_q),
                  per_question=per_q, **summarize(per_q))
    if shared:
        result["shared_judgments"] = str(shared)
    if judge.version == 2:
        result.update(judge_version=2, protocol=judge.fingerprint,
                      gold_sha256=hashlib.sha256(Path(gold_path).read_bytes()).hexdigest())
    (run_dir / f"score{suffix}.json").write_text(json.dumps(result, indent=1))
    (run_dir / f"score{suffix}.md").write_text(render_score(result))
    return result


def render_score(r):
    m0, m1 = r["empty0"]["macro"], r["empty1"]["macro"]
    lines = [f"# {r['run']} -- proxy score (judge: {r['judge']}; NOT official)", "",
             f"macro GNP {m1['gnp']:.3f} | GNR {m1['gnr']:.3f} | GNF1 {m1['gnf1']:.3f} | "
             f"CCA {m1['cca']:.3f} (empty=1) / {m0['cca']:.3f} (empty=0) | "
             f"T2QS@w=.5 {m1['proxy_t2qs']['0.5']:.3f} (empty=1) / {m0['proxy_t2qs']['0.5']:.3f} (empty=0)", "",
             "| q | claims | matched | gold | covered | GNP | GNR | GNF1 | conflict tp/fp/fn | "
             "gold PMIDs retrieved/top30/evidence/cited | tokens | sec |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for q in r["per_question"]:
        toks = (q.get("prompt_tokens") or 0) + (q.get("completion_tokens") or 0)
        lines.append(f"| {q['q']} | {q['output']} | {q['matched']} | {q['reference']} | {q['covered']} | {q['gnp']:.2f} | "
                     f"{q['gnr']:.2f} | {q['gnf1']:.2f} | {q['tp']}/{q['fp']}/{q['fn']} | "
                     f"{q.get('gold_pmid_retrieved')}/{q.get('gold_pmid_top30')}/{q.get('gold_pmid_evidence')}/"
                     f"{q.get('gold_pmid_cited')} | {toks} | {q.get('seconds')} |")
    if r.get("judge_version") == 2:
        lines.insert(2, "Judge v2 · provisional strict proxy · uncalibrated. Compare only within the same rubric.\n")
    return "\n".join(lines) + "\n"


def compare(run_dirs, w=0.5, empty=1, resamples=10000, v2=False):
    """Per-question proxy T2QS for several runs; paired bootstrap CI of each run's mean delta vs the first."""
    filename = "score_v2.json" if v2 else "score.json"
    runs = [json.loads((Path(d) / filename).read_text()) for d in run_dirs]
    if v2 and len({(r["protocol"], r["gold_sha256"]) for r in runs}) != 1:
        raise ValueError("Use the same v2 judge and gold for all runs")
    per = [{q["q"]: w * (m := pilot.metrics(q, empty))["gnf1"] + (1 - w) * m["cca"] for q in r["per_question"]} for r in runs]
    qids = sorted(set.intersection(*(set(p) for p in per)))
    lines = [f"proxy T2QS (w={w}, empty={empty}) on {len(qids)} shared questions", "q\t" + "\t".join(r["run"] for r in runs)]
    lines += [f"{q}\t" + "\t".join(f"{p[q]:.3f}" for p in per) for q in qids]
    lines.append("mean\t" + "\t".join(f"{mean(p[q] for q in qids):.3f}" for p in per))
    rng = random.Random(0)
    for r, p in zip(runs[1:], per[1:]):
        diffs = [p[q] - per[0][q] for q in qids]
        boots = sorted(mean(rng.choice(diffs) for _ in diffs) for _ in range(resamples))
        lines.append(f"delta {r['run']} - {runs[0]['run']}: {mean(diffs):+.3f} "
                     f"[95% CI {boots[int(.025 * resamples)]:+.3f}, {boots[int(.975 * resamples)]:+.3f}]")
    return "\n".join(lines)
