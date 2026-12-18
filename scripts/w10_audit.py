"""Inspect shared calls, paper lineage and actual added cost without relabeling any targets."""
import argparse
from collections import Counter
import json
from pathlib import Path

from medharness.evaluate import read_jsonl
from medharness.report_reader import _CHECK, _MERGE, _READ
from scripts.w10_run import ARMS


def require(condition, message):
    if not condition:
        raise ValueError(message)


def group_calls(events):
    grouped = {}
    for event in events:
        if event["stage"] in {"report_read", "report_check"}:
            grouped.setdefault(event["key"], []).append(event)
    return grouped


def audit(traces):
    """Check each augmented arm against its original trace and the other augmentation."""
    base, previous = traces["A"], traces["W"]
    before = base["events"]
    end = next((i + 1 for i, event in enumerate(before) if event["stage"] == "focus_core"), len(before))
    require(before[:end] == previous["events"][:end], "Baseline and W9 prefixes differ")
    result, calls = {}, {}
    for arm in ("B", "D"):
        t = traces[arm]
        require(t["events"][:len(before)] == before, "Unexpected independent upstream generation")
        events = t["events"][len(before):]
        if not events:
            require(t["answer"] == base["answer"], "Unrecorded edits")
            calls[arm] = {}
            result[arm] = {}
            continue
        final = events[-1]
        require(final["stage"] == "report_merge" and len(final["papers"]) <= 8, "Wrong merge")
        grouped = group_calls(events)
        require(set(grouped) <= set(final["papers"]), "Extra papers")
        stats = Counter(reads=len(grouped), fallback=int(final["fallback"]), requested=len(final["papers"]))
        reread_rows = []
        allowed = list(base["answer"])
        allowed += [e["result"] for e in before if e["stage"] == "claim_decision" and
                    e["sentence_id"].startswith("D") and e.get("result")]
        for key, checks in grouped.items():
            read, *judgments = checks
            require(read["stage"] == "report_read", "Missing reader call")
            stats["successful"] += not read.get("error")
            sources = read["sources"]
            require(all(t["spans"][sid]["key"] == key for sid in sources), "Reader saw mixed reports")
            for e in judgments:
                require(e["stage"] == "report_check", "Unexpected reader event")
                row = e["candidate"]
                require(set(row["spans"]) <= set(sources), "Citation outside the read report")
                require(row["spans"] == e["result_ids"] + e["context_ids"], "Changed citations")
                stats["proposed"] += 1
                if e["accepted"]:
                    require(not e["flags"] and not e["error"] and e["response"]["supported"] is True,
                            "Missing independent support")
                    allowed.append(row)
                    reread_rows.append(row)
                    stats["accepted"] += 1
                elif e["flags"]:
                    stats["guard_rejected"] += 1
                else:
                    stats["verifier_rejected"] += 1
        require(all(row in allowed for row in final["options"].values()), "Unverified merge option")
        actual = base["answer"] if final["fallback"] else [final["options"][i] for i in final["selected"]]
        require(t["answer"] == actual == final["answer"], "Merge rewrote a claim or citation")
        stats["new_final"] = sum(row not in base["answer"] for row in actual)
        stats["from_reread"] = sum(row in reread_rows and row not in base["answer"] for row in actual)
        stats["from_draft"] = stats["new_final"] - stats["from_reread"]
        stats["unchanged_final"] = len(actual) - stats["new_final"]
        for e in events:
            stats["errors"] += bool(e.get("error"))
            if e.get("usage"):
                stats[e["stage"] + "_tokens"] += e["usage"]["prompt"] + e["usage"]["completion"]
        result[arm] = dict(stats)
        calls[arm] = grouped
    for key in set(calls["B"]) & set(calls["D"]):
        require(calls["B"][key] == calls["D"][key], "Repeated, non-identical report judgments")
    if calls["B"].keys() == calls["D"].keys():
        require(traces["B"]["answer"] == traces["D"]["answer"], "Unexplained difference")
        for name in ("prompt_tokens", "completion_tokens"):
            require(traces["B"]["cost"][name] == traces["D"]["cost"][name], "Cost mismatch")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    root = p.parse_args().root
    checks, origins = {}, {}
    for q in read_jsonl(root / "generation/questions.jsonl"):
        qid = q["info_need_id"]
        t = {k: json.loads((root / "run" / k / "traces" / f"{qid}.json").read_text()) for k in ARMS}
        checks[qid] = audit(t)
        reread = [e["candidate"] for e in t["D"]["events"] if e["stage"] == "report_check" and e["accepted"]]
        origins[qid] = ["Inherited from A" if row in t["A"]["answer"] else
                        "Verified reread" if row in reread else "Recovered draft"
                        for row in t["D"]["answer"]]
    totals = {k: dict(sum((Counter(v[k]) for v in checks.values()), Counter())) for k in "BD"}
    (root / "audit.json").write_text(json.dumps(dict(totals=totals, checks=checks), indent=2) + "\n")
    page = json.loads((root / "w10.json").read_text())
    page["prompts"] += [dict(name=k, text=v) for k, v in [
        ("W10 single-report reader", _READ), ("W10 dependency check", _CHECK), ("W10 coverage merge", _MERGE)]]
    for q in page["questions"]:
        q["origins"] = origins[q["id"]]
    if (root / "order-probe.json").exists():
        page["probes"] = json.loads((root / "order-probe.json").read_text())
    if (root / "replay/summary.json").exists():
        page["replay"] = json.loads((root / "replay/summary.json").read_text())["totals"]
    page["notes"] = json.loads((root / "notes.json").read_text()) if (root / "notes.json").exists() else []
    (root / "dashboard.json").write_text(json.dumps(page, ensure_ascii=False, indent=2) + "\n")
    print(totals)


if __name__ == "__main__":
    main()
