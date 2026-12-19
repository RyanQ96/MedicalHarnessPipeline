"""Audit the narrow-route handoff. No question targets, reference labels or votes."""
import argparse
import json
from pathlib import Path

from medharness.pipeline import State
from medharness.retention import protect
from scripts.trace_windows import expansion_spans


def exposure(t, arm):
    events = t["events"]
    first = events[2]
    start, = [i for i, e in enumerate(events) if e["stage"] == "expand"]
    route, = [e for e in events if e["stage"] == "route"]
    selection, = [e for e in events if e["stage"] == "select" and "retained" in e]
    merge, = [e for e in events if e["stage"] == "report_merge"]
    if first["stage"] != "select" or route["kind"] != "focused":
        raise ValueError("Expected a bounded question from the fixed panel")
    if arm != "A":
        mark, = [e for e in events if e["stage"] == "draft_ablation"]
        if (mark["arm"] != "C" or mark["draft_sentences"] or mark["retained"]
                or any(e["stage"] == "compose" for e in events[:start])
                or any(e.get("sentence_id", "").startswith("D") or e.get("kept_previous") for e in events)):
            raise ValueError("Early material leaked into a draft-free run")
    if arm in "WD":
        # Use only the original selection and planner facets.
        initial = first["spans"]
        s = State(t["qid"], t["question"], plan=events[0]["plan"], evidence=initial,
                  spans={k: t["spans"][k] for k in initial},
                  docs={t["spans"][k]["key"]: {} for k in initial})
        replay = protect(s, "requirements" if arm == "D" else "relevance", 6)
        if replay != selection["retention_plan"] or [r["sid"] for r in replay["choices"]] != selection["retained"]:
            raise ValueError("Retention cannot be reproduced")
    selected = expansion_spans(events)
    fallback = [e for e in events if e["stage"] == "draft_fallback"]
    ids = fallback[0]["spans"] if fallback else selected
    prompt = next(e for e in events[start:] if e["stage"] == "compose" and e.get("usage"))
    reads = [e["key"] for e in events if e["stage"] == "report_read"]
    return dict(retained=selection["retained"], expansion=selected, writer=ids, fallback=bool(fallback),
                characters=sum(len(t["spans"][i]["text"]) for i in ids),
                writer_prompt_tokens=prompt["usage"]["prompt"], papers=merge["papers"], read=reads,
                post_slate=[r for r in reads if r not in merge["papers"]],
                plan=selection.get("retention_plan"), leads=events[start]["leads"],
                errors=[dict(stage=e["stage"], error=e.get("error")) for e in events
                        if e.get("error") or (e.get("usage") or {}).get("finish") == "length"])


def audit(run):
    result = []
    for name in sorted((run / "A/traces").glob("*.json")):
        paths = {a: exposure(json.loads((run / a / "traces" / name.name).read_bytes()), a) for a in "ACWD"}
        w, d = paths["W"], paths["D"]
        if len(w["retained"]) != len(d["retained"]) or len(w["expansion"]) != len(d["expansion"]):
            raise ValueError("Unequal slot counts")
        changes = {k: dict(same_order=w[k] == d[k], same_set=set(w[k]) == set(d[k]),
                           overlap=len(set(w[k]) & set(d[k])))
                   for k in ("retained", "writer", "papers", "read", "post_slate")}
        result.append(dict(qid=name.stem, arms=paths, comparison=changes,
                           same_leads=all(paths[a]["leads"] == w["leads"] for a in paths)))
    if len(result) != 6:
        raise ValueError("Incomplete second panel")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path, default=Path("data/ef2/run"))
    p.add_argument("--out", type=Path, default=Path("docs/results/ef2/exposure.json"))
    args = p.parse_args()
    rows = audit(args.run)
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    for r in rows:
        print(r["qid"], r["same_leads"], [x["overlap"] for x in r["comparison"].values()],
              [(v["characters"], v["writer_prompt_tokens"], len(v["errors"])) for v in r["arms"].values()])
