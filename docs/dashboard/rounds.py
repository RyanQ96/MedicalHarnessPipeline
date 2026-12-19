"""Check the archived per-question rows and prepare the W12–W19 dashboard."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "docs/results"


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _paired(w, source):
    cohort = 17 if w == 18 else w
    gold = ROOT / f"eval/w{cohort}_extension_gold.jsonl"
    questions = [
        json.loads(line) for line in gold.read_text(encoding="utf8").splitlines()
    ]
    n = 18 if w < 15 else 12
    totals, rows = source["totals"], source["rows"]
    _check(len(rows) == len(questions) == n, f"W{w} question count")
    score = "hits" if w < 15 else "both"
    fields = [score, "supported", "sentences", "tokens", "split", "overreach"]
    if w < 15:
        fields.extend(("tp", "fp", "fn"))
    if w == 18:
        _check(set(totals) == {"A1", "A3", "R1", "R3"}, "W18 comparison arms")
        fields.append("empty")
    if w >= 14:
        fields.extend(("multi_supported", "multi_sentences"))
    for arm, total in totals.items():
        for key in fields:
            _check(
                sum(row[arm][key] for row in rows) == total[key],
                f"W{w} {arm} {key} mismatch",
            )
    snapshot = []
    for i, (q, row) in enumerate(zip(questions, rows), 1):
        qid = f"W{cohort}_EXT_{i:02}"
        _check(q["qid"] == row["qid"] == qid and len(q["nuggets"]) == 4, qid)
        item = {
            "question": q["question"],
            "targets": [
                dict(text=t["text"], pmid=t["source_pmid"], quote=t["source_span"])
                for t in q["nuggets"]
            ],
        }
        if w < 15:
            item["positive"] = row["positive"]
            item["reason"] = q["contrast_reason"]
        for arm in totals:
            r = row[arm]
            ids = [f"{i}.{j}" for j in range(1, 5)]
            credited = [j for j, key in enumerate(ids, 1) if key in r["credited"]]
            _check(len(credited) == len(r["credited"]) == r[score], f"{qid} {arm}")
            item[arm] = {
                "credit": credited,
                "full": r["supported"],
                "sentences": r["sentences"],
                "tokens": r["tokens"],
                "relation": r.get("relation"),
            }
        snapshot.append(item)
    return dict(n=n, facts=n * 4, totals=totals, rows=snapshot, pairs=source["pairs"])


def _replay(totals):
    # W15 counts additional targets and new sentences on the W14 cohort.
    fields = (
        "changed",
        "added",
        "full",
        "gain",
        "useful",
        "outside",
        "unsupported",
        "other",
        "tokens",
    )
    groups = {}
    with (RESULTS / "w15/paired.csv").open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = "-".join(row[k] for k in ("base", "stage", "selector"))
            rows = groups.setdefault(key, {})
            q = int(row["question"].split("_")[-1])
            _check(q not in rows and 1 <= q <= 18, f"W15 {key} {q}")
            targets = list(map(int, row["targets"].split()))
            _check(len(targets) == int(row["gain"]), f"W15 {key} {q} gain")
            rows[q] = dict(
                action=row["action"],
                targets=targets,
                **{k: int(row[k]) for k in fields},
            )
    _check(len(groups) == len(totals) == 24, "W15 policy count")
    for t in totals:
        key = "-".join(t[k] for k in ("base", "stage", "selector"))
        rows = groups[key]
        _check(len(rows) == t["n"] == 18, f"W15 {key} question count")
        for field in fields:
            _check(
                sum(r[field] for r in rows.values()) == t[field],
                f"W15 {key} {field} mismatch",
            )
    return dict(n=18, totals=totals, rows=groups)


def aggregate():
    """Return the internal scorecards. The blinded clinician page is built separately."""
    if __package__:
        from . import verification
    else:
        import verification

    result = {}
    for w in range(12, 19):
        source = json.loads((RESULTS / f"w{w}/summary.json").read_text(encoding="utf8"))
        result[str(w)] = _replay(source) if w == 15 else _paired(w, source)
    result.update(verification.scorecards())
    return result
