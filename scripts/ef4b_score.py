"""Offline EF4B endpoint counts. Reference annotations never enter extract or match."""
from collections import Counter
import json
from pathlib import Path

from scripts.ef4b_match import inputs, METHODS
from scripts.ef4a_run import spend, errors


def analyze(rows, matches, audit, plans):
    exposed = {t["id"] for v in audit.values() for t in v["targets"] if t["results"]}
    direct = {(q, i): t["id"] for q, v in audit.items() for t in v["targets"] for i in t["results"]}
    assert len(exposed) == 12
    available = {(b["qid"], i) for b in rows for i in b["sources"]}
    if not set(direct) <= available:
        raise ValueError("Unseen direct line")
    unique = {(b["qid"], tuple([r["result"], *r["context"]]), b["method"])
              for b in rows for r in b["rows"]}
    measured = {(r["qid"], tuple(r["ids"]), m) for r in matches for m in r["methods"]}
    if unique != measured or len(measured) != sum(len(r["methods"]) for r in matches):
        raise ValueError("Mismatch between nominations and checks")
    report = {}
    for arm in METHODS:
        subset = [r for r in rows if r["method"] == arm]
        checks = [r for r in matches if arm in r["methods"]]
        anchors, context, first, initial = set(), set(), set(), set()
        repeats = []
        hashes = {}
        for b in subset:
            q, h = b["qid"], b["request_sha256"]
            ids = [r["result"] for r in b["rows"]]
            if h in hashes:
                repeats.append(dict(qid=q, prior=hashes[h][0], event=b["event"], changed=ids != hashes[h][1]))
            else:
                hashes[h] = b["event"], ids
                first.update((q, i) for i in ids)
            if b["phase"] == "initial":
                initial.update((q, i) for i in ids)
            anchors.update((q, i) for i in ids)
            context.update((q, i) for r in b["rows"] for i in r["context"])
        def hit(candidates):
            return sorted({direct[k] for k in candidates if k in direct})
        totals = Counter()
        links = []
        for row in checks:
            q, anchor = row["qid"], row["ids"][0]
            target = direct.get((q, anchor))
            slots = {r["request"]: r for r in plans[q]}
            for edge in row["edges"]:
                rid = edge["request"]
                multi = sum(k["field"] == "study" for k in slots[rid]["slots"]) > 1
                totals["comparisons"] += 1
                totals["discontinuous"] += edge["discontinuous"]
                totals["multi_study"] += multi
                totals["single_continuous"] += not multi and not edge["discontinuous"]
                totals["incomplete"] += errors(edge["calls"])
                if edge["shadow"] == "MATCH":
                    links.append(dict(qid=q, ids=row["ids"], request=rid, anchor_target=target))
        report[arm] = dict(batches=len(subset), attempts=sum(len(r["rows"]) for r in subset),
                           direct=hit(anchors), context_only=hit(context - anchors),
                           unseen=sorted(exposed - set(hit(anchors | context))),
                           first_per_request=hit(first), initial=hit(initial), repeated=repeats,
                           distinct=len(anchors), outside_list=len(anchors - direct.keys()),
                           read_tokens=spend(subset), read_errors=errors(subset),
                           candidates=len(checks), bound=sum(r["bound"] for r in checks),
                           bound_targets=hit({(r["qid"], r["ids"][0]) for r in checks if r["bound"]}),
                           check_errors=sum(r["errors"] for r in checks),
                           check_tokens=sum(r["tokens"] for r in checks), fields=dict(totals), links=links)
    return report


def main():
    root = Path("data/ef4b")
    audit = json.loads((root / "audit.json").read_text())
    rows = list(inputs(root / "run/batches.jsonl"))
    matches = list(map(json.loads, (root / "run/matches.jsonl").read_text().splitlines()))
    plans = {r["qid"]: r["requirements"] for r in json.loads(Path("data/ef4a/shadow/history.json").read_text())}
    report = analyze(rows, matches, audit, plans)
    out = Path("docs/results/ef4b/summary.json")
    content = json.dumps(report, indent=2) + "\n"
    if out.exists() and out.read_text() != content:
        raise ValueError("Recorded summary differs")
    if not out.exists():
        out.write_text(content)
    for a, data in report.items():
        print(a, {k: v for k, v in data.items() if k not in ("repeated", "links")})
        print("Changed identical requests", [x for x in data["repeated"] if x["changed"]])
        print("Closed links", [(x["ids"][0], x["request"]) for x in data["links"]])


if __name__ == "__main__":
    main()
