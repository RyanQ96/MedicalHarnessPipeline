"""Development-only post-freeze replay of proposed additional reports.

Count decisions without reranking, replacing papers or estimating answer quality.
An existing anchor must cover the full apparent name. Capitalized adjacent
modifiers can cause false abstentions and lowercase suffixes can be missed.
Publication years are a necessary set constraint only. This cannot resolve
which of several dates belongs to each trial or validate a primary endpoint.
"""
from collections import Counter
import json
from pathlib import Path
import re

_YEAR = r"\b(?:19|20)\d{2}\b"
_LIST = rf"{_YEAR}(?:\s*(?:,|/|and\b|or\b)\s*(?:and\s+)?{_YEAR})*"
_DATES = re.compile(
    rf"({_LIST})\s+(?:(?:original|primary|trial|main|final)\s+)*"
    rf"(?:reports?|papers?|publications?)\b|"
    rf"({_LIST})\s+(?:[\w-]+\s+){{0,2}}(?:trials?|studies|study)\b|"
    rf"\b(?:published|reported|reports?|papers?|publications?)\s+(?:(?:in|from|of)\s+)?({_LIST})",
    re.I,
)
# Only treat an adjacent capitalized word or short version as part of a name.
_SUFFIX = re.compile(r"\s+(?!(?i:trial|study|and|or|versus|vs)\b)"
                     r"(?:[A-Z][\w-]*|\d{1,3}[a-zA-Z]?(?::\d+)?)\b")


def report_years(question):
    return {year for m in _DATES.finditer(question) for year in re.findall(_YEAR, m.group())}


def rollback(before, after):
    """Flag changes adding evidence outside an explicit year constraint.

    A study's dates and publication date can differ. This is only a shadow test.
    """
    years = report_years(after["question"])
    if not years:
        return False

    def sources(trace):
        return {trace["spans"][sid]["key"] for row in trace["answer"] for sid in row["spans"]}

    return any(after["docs"][key].get("year") and str(after["docs"][key]["year"]) not in years
               for key in sources(after) - sources(before))


def decision(question, reason, report):
    """Veto a partial retrieval anchor even if a longer name occurs elsewhere."""
    name = reason["name"].strip()
    mentions = list(re.finditer(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", question))
    if not name or not mentions:
        return "missing_name"
    if any(_SUFFIX.match(question, m.end()) for m in mentions):
        return "partial_name"
    years = report_years(question)
    if years and str(report.get("year")) not in years:
        return "report_year"
    return "keep"


def replay(trace):
    for event in trace["events"]:
        if event["stage"] == "study_expand":
            for key in event["added"]:
                reason = event["reasons"][key]
                report = trace["docs"][key]
                yield dict(qid=trace["qid"], key=key, name=reason["name"], year=report.get("year"),
                           decision=decision(trace["question"], reason, report))


def main():
    paths = sorted(Path("data/w11/run/D/traces").glob("*.json"))
    if not paths:
        raise SystemExit("No D traces found")
    counts = Counter()
    flags = []
    for path in paths:
        after = json.loads(path.read_text())
        baseline_path = path.parents[2] / "G/traces" / path.name
        before = json.loads(baseline_path.read_text())
        if rollback(before, after):
            flags.append(after["qid"])
        for row in replay(after):
            print(json.dumps(row))
            counts[row["decision"]] += 1
    print(json.dumps(dict(traces=len(paths), additions=counts.total(), counts=counts, rollback=flags)))


if __name__ == "__main__":
    main()
