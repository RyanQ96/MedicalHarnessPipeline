"""Compile W13 paired fact, support, conflict and generation-cost measurements.

D-V isolates the first two post-verification rounds. D-A includes static
verification too. Ratios use the full token or call totals of each path.
"""
import argparse
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path

from scripts import w12_report

ARMS = "ABVCDE"
PAIRS = ("DV", "DA", "VA", "BA", "CV", "DC", "ED")


def extra_prompts():
    """Record the additional generation templates available in this checkout."""
    for name in ("report_reader", "study_binding", "scope_synthesis", "pair_grounding", "evidence_policy"):
        path = f"medharness.{name}"
        if find_spec(path) is None:
            continue
        for key, text in vars(import_module(path)).items():
            if key.isupper() and isinstance(text, str) and key != "_MERGE_TEMPLATE":
                yield dict(name=f"{name}.{key}", text=text)


def panel_details(trace, stats):
    """Keep decisions and edit outcomes in order without exposing raw model responses."""
    actions = []
    for event in trace.events:
        stage = event["stage"]
        if stage == "policy":
            # S1 predates the post-verification decision format.
            choice = event["chosen"]
            actions.append(dict(stage="policy_decision", round=len(actions) + 1, action=choice["kind"],
                                reason="", target=choice.get("target")))
        elif stage == "policy_decision":
            actions.append(dict(stage=stage, round=event["round"], action=event["action"],
                                reason=event.get("reason", ""), target=event.get("target", "")))
        elif stage == "policy_edit":
            actions.append(dict(stage=stage, round=event["round"], accepted=event["accepted"],
                                reason=event.get("reason", "")))
    return dict(calls=stats["calls"], overreach=stats["overreach"], actions=actions)


def compile_report(root):
    page, summary = w12_report.compile_report(root, arms=ARMS, comparisons=PAIRS, panel_details=panel_details, allow_empty=True)
    totals = summary["totals"]
    for t in totals.values():
        t["support_rate"] = t["supported"] / t["sentences"]
        t["f1"] = 2 * t["tp"] / (2 * t["tp"] + t["fp"] + t["fn"])
    for name, pair in summary["pairs"].items():
        new, base = (totals[arm] for arm in name.split("-"))
        pair.update(cost_ratio=new["tokens"] / base["tokens"] if base["tokens"] else None,
                    call_ratio=new["calls"] / base["calls"] if base["calls"] else None,
                    f1_delta=new["f1"] - base["f1"],
                    support_delta=new["support_rate"] - base["support_rate"])
    audit_path = root / "audit.json"
    if audit_path.exists():
        audit = w12_report.load(audit_path)
        page["source_counts"] = audit["totals"]
        page["rounds"] = audit["rounds"]
        for q in page["questions"]:
            entry = audit["questions"][q["id"]]
            for arm, panel in q["arms"].items():
                for row, label in zip(panel["answer"], entry["answers"][arm], strict=True):
                    row.update(label)
                if arm in "VCDE":
                    panel["audits"] = entry["audits"]
    page["prompts"].extend(extra_prompts())
    page.update(totals=totals, pairs=summary["pairs"], strata=summary["strata"])
    return page, summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root
    w12_report.write_report(root, "w13.json", ARMS, *compile_report(root))


if __name__ == "__main__":
    main()
