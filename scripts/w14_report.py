"""Compile paired W14 fact, conflict, citation support and generation cost measurements.

E2-A is the primary comparison. Costs include every call in each logical path.
False alarms count negative questions with an explicit, incorrect relation.
"""
import argparse
from itertools import combinations
from pathlib import Path

from medharness import prompts, result_memory
from scripts import w12_report, w13_report
from scripts.w14_run import ARMS

PAIRS = (
    ("E2", "A"),
    *((arm, "A") for arm in ARMS if arm not in ("A", "E2")),
    *((b + n, a + n) for n in "12" for a, b in combinations("BCDE", 2)),
    *((arm + "2", arm + "1") for arm in "BCDE"),
)
STEP_FIELDS = ("round", "action", "target", "new_docs", "new_spans", "hints", "prompt", "changed", "draft")


def extra_prompts():
    """Include the baseline composition guides, including conditional trial instructions."""
    for key in ("PRECISE", "FOCUSED", "INTERVALS", "TRIALS", "REGISTERED_TRIALS"):
        yield dict(name=f"prompts.{key}", text=getattr(prompts, key))
    # W9's baseline prompt list already includes the result extraction template.
    yield dict(name="result_memory._VIEW_GUIDE", text=result_memory._VIEW_GUIDE)
    for template in w13_report.extra_prompts():
        if template["name"].startswith(("report_reader.", "study_binding.", "scope_synthesis.")):
            yield template


def panel_details(trace, stats):
    first = next((e for e in trace.events if e["stage"] == "compose"), {})
    rounds = [{key: e[key] for key in STEP_FIELDS} for e in trace.events if e["stage"] == "w14_step"]
    cross = [len({trace.spans[s]["key"] for s in row["spans"]}) > 1 for row in trace.answer]
    return dict(calls=stats["calls"], overreach=stats["overreach"], cross=cross,
                initial=[row["text"] for row in first.get("answer", [])], rounds=rounds)


def attach_support(panel, stats, codes, reviews):
    """Classify sentences by distinct cited papers, independent of the support verdict."""
    for row, cross, code in zip(panel["answer"], panel.pop("cross"), codes, strict=True):
        result = reviews[code]["result"]
        row.update(cross=cross, support=result["support"], reason=result.get("reason", ""),
                   overreach=result["overreach"])
    stats["empty"] = int(not panel["answer"])
    for name, cross in (("single", False), ("multi", True)):
        group = [row for row in panel["answer"] if row["cross"] == cross]
        stats[name + "_sentences"] = len(group)
        stats[name + "_supported"] = sum(row["support"] == "full" for row in group)
        stats[name + "_overreach"] = sum(row["overreach"] for row in group)


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def compile_report(root):
    page, summary = w12_report.compile_report(
        root, arms=ARMS, comparisons=PAIRS, panel_details=panel_details, allow_empty=True
    )
    support = w12_report.load(root / "support.json")
    for question, row in zip(page["questions"], summary["rows"], strict=True):
        for arm, panel in question["arms"].items():
            codes = support["inputs"][arm][question["id"]]
            attach_support(panel, row[arm], codes, support["reviews"])
            row[arm]["false_alarms"] = 0 if row["positive"] else row[arm]["fp"]

    totals = summary["totals"] = w12_report.summarize(summary["rows"], ARMS)
    for t in totals.values():
        for prefix in ("", "single_", "multi_"):
            t[prefix + "support_rate"] = ratio(t[prefix + "supported"], t[prefix + "sentences"])
        t["f1"] = 2 * t["tp"] / (2 * t["tp"] + t["fp"] + t["fn"])
    for name, pair in summary["pairs"].items():
        new, base = (totals[arm] for arm in name.split("-"))
        rates = new["support_rate"], base["support_rate"]
        pair.update(cost_ratio=ratio(new["tokens"], base["tokens"]),
                    call_ratio=ratio(new["calls"], base["calls"]),
                    f1_delta=new["f1"] - base["f1"],
                    support_delta=None if None in rates else rates[0] - rates[1])

    page["prompts"].extend(extra_prompts())
    page.update(totals=totals, pairs=summary["pairs"], strata=summary["strata"])
    return page, summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root
    w12_report.write_report(root, "w14.json", ARMS, *compile_report(root))


if __name__ == "__main__":
    main()
