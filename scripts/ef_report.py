"""Build the branch-only, offline report for either evidence-first study."""
from argparse import ArgumentParser
from itertools import combinations
import json
from pathlib import Path


TEMPLATE = Path(__file__).resolve().parents[1] / "docs/results/ef/src/study.html"
PANELS = {"W17": ("ABC", 12), "EF2": ("ACWD", 6)}


def read(path):
    return json.loads(path.read_bytes())


def timing_sample(folder, cases):
    if not folder.exists():
        return []
    sample = []
    for i, q in enumerate(cases[:2]):
        for r in range(2):
            seconds = {}
            for arm in "AC":
                file = folder / f"{arm}{r + 1}" / f"{q['id']}.json"
                seconds[arm] = read(file)["seconds"]
            sample.append(dict(q=i + 1, repeat=r + 1, order="CA" if (i + r) % 2 else "AC", **seconds))
    return sample


def assemble(results, maps, timing):
    summary = read(results / "summary.json")
    inputs = read(results / "inputs.json")["questions"]
    book = read(results / "notebook.json")["questions"]
    changes = read(results / "paired.json")
    panel = book[0]["id"].partition("_")[0] if book else ""
    if panel not in PANELS:
        raise ValueError("Unknown question panel")
    arms, count = PANELS[panel]
    expected = {f"{b}-{a}" for a, b in combinations(arms, 2)}
    if (len(book) != count or len(changes) != count * len(expected)
            or set(summary["totals"]) != set(arms) or set(summary["pairs"]) != expected):
        raise ValueError(f"Expected all {count} matched {arms} cases")
    cases = []
    for n, (q, g, row) in enumerate(zip(book, inputs, summary["rows"], strict=True), 1):
        qid = f"{panel}_EXT_{n:02}"
        pairs = {x["pair"]: x for x in changes if x["qid"] == qid}
        if (qid != q["id"] or qid != row["qid"] or qid != g["id"] or q["question"] != g["question"]
                or set(pairs) != expected or len(g["targets"]) != 4 or set(q["arms"]) != set(arms)):
            raise ValueError(f"Mismatched case {qid}")
        for a, arm in q["arms"].items():
            m = read(maps / a / (qid + ".json"))
            if m["qid"] != qid or m["question"] != q["question"]:
                raise ValueError(f"Mismatched shadow map {qid}/{a}")
            counts = row[a]
            targets = arm["targets"]
            answers = arm["answer"]
            if (set(targets) != {t["id"] for t in g["targets"]}
                    or sum(v["grounded"] for v in targets.values()) != counts["grounded"]
                    or sum(v["credited"] for v in targets.values()) != counts["both"]
                    or len(answers) != counts["sentences"]
                    or sum(r["support"] == "full" for r in answers) != counts["supported"]
                    or any(not arm["refs"][s]["excerpt"] for r in answers for s in r["spans"])):
                raise ValueError(f"Inconsistent notebook {qid}/{a}")
            arm.update(stats=counts, shadow=m)
        cases.append(dict(**g, arms=q["arms"], pairs=pairs))
    for a, total in summary["totals"].items():
        for k in ("grounded", "both", "supported", "sentences", "multi_supported", "multi_sentences",
                  "overreach", "empty", "tokens", "fallback", "readbacks", "draft_check_tokens"):
            if total[k] != sum(c["arms"][a]["stats"][k] for c in cases):
                raise ValueError(f"Stale total {a}/{k}")
    return dict(panel=panel, cases=cases, totals=summary["totals"], pairs=summary["pairs"],
                timing=timing_sample(timing, cases) if panel == "W17" else [])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("docs/results/ef"))
    parser.add_argument("--maps", type=Path, default=Path("data/ef/maps"))
    parser.add_argument("--timing", type=Path, default=Path("data/ef/timing"))
    parser.add_argument("--out", type=Path, default=Path("data/ef/study.html"))
    args = parser.parse_args()
    data = assemble(args.results, args.maps, args.timing)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    # Embedded JSON is a raw-text script element, even when it is non-executable.
    html = TEMPLATE.read_text().replace("__REPORT_DATA__", payload.replace("<", "\\u003c"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(html, encoding="utf-8")
    print(f"{args.out} · {len(data['cases'])} questions · {len(data['timing'])} timing pairs")


if __name__ == "__main__":
    main()
