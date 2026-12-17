"""Pair the six SPARK Demo questions across five completed Judge v2 runs, offline."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from medharness import diagnose, evaluate, pilot

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "eval/demo_gold_v2.jsonl"
PROBES = ROOT / "docs/results/2026-12-16-w4-source-probes.csv"
ARMS = {"A": "原检索窗口重写", "B": "指定论文", "C": "指定原文", "D": "核验前草稿", "E": "修复后"}
PAIRS = ("A:B", "B:C", "A:C", "C:D", "C:E", "D:E")


def scopes_for(gold, path):
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    scopes = {f"{r['qid']}/{r['id']}": r["scope"] for r in rows}
    ids = [f"{g['qid']}/{n['id']}" for g in gold for n in g["nuggets"]]
    if (len(gold) != 6 or len({g["qid"] for g in gold}) != 6
            or len(rows) != len(ids) or sorted(scopes) != sorted(ids)
            or Counter(scopes.values()) != {"direct": 21, "partial": 8, "unlocated": 11}):
        raise ValueError("Expected one scope per Demo fact (21 direct, 8 partial, 11 unlocated)")
    return scopes


def question(row, gold, judged, scopes):
    qid = gold["qid"]
    if (row["metadata"]["info_need"] != gold["question"]
            or judged["answer_hash"] != evaluate.digest(row)
            or judged["gold_hash"] != evaluate.digest(gold)
            or judged["key"] != evaluate.digest([row, gold, judged["judge"], judged["protocol"]])):
        raise ValueError(f"Stale v2 judgment for {qid}")
    claims, counts = judged["claims"], judged["counts"]
    ids = {f["id"] for f in gold["nuggets"]}
    if {c["sentence"] for c in claims} != set(range(1, len(row["sentences"]) + 1)):
        raise ValueError(f"Incomplete claim split for {qid}")
    for c in claims:
        if (type(c["supported"]) is not bool or c["supported"] != bool(c["support_refs"])
                or c["missing"].keys() != ids
                or set(c["nuggets"]) != {n for n in ids if not c["missing"][n]}):
            raise ValueError(f"Incomplete v2 claim for {qid}")
    stages = {f"{qid}/{f['id']}": diagnose.match_stage(f, claims) for f in gold["nuggets"]}
    hits = [key for key, stage in stages.items() if stage == "covered"]
    matched = sum(bool(c["nuggets"]) and c["supported"] for c in claims)
    if (counts["output"] != len(claims) or counts["matched"] != matched
            or counts["reference"] != len(ids) or counts["covered"] != len(hits)):
        raise ValueError(f"Inconsistent v2 counts for {qid}")
    direct = sum(scopes[key] == "direct" for key in hits)
    return dict(reference=len(ids), covered=len(hits), direct=direct, other=len(hits) - direct,
                output=len(claims), supported=sum(c["supported"] for c in claims), matched=matched,
                gnf1=pilot.metrics(counts, empty=1)["gnf1"], hits=hits, stages=stages,
                answer_hash=judged["answer_hash"])


def summarize(runs, probes=PROBES):
    """Require paired Demo judgments. Additional development questions never enter the denominators."""
    if runs.keys() != ARMS.keys():
        raise ValueError("Expected arms A through E")
    gold = evaluate.read_jsonl(GOLD)
    scopes = scopes_for(gold, probes)
    arms, protocols, canonical = {}, set(), {}
    for arm in ARMS:
        run = runs[arm]
        rows = evaluate.read_jsonl(run / "answers.jsonl")
        answers = {r["metadata"]["info_need_id"]: r for r in rows}
        if len(answers) != len(rows) or any(g["qid"] not in answers for g in gold):
            raise ValueError(f"Missing or duplicate answer in {arm}")
        questions = {}
        for g in gold:
            qid = g["qid"]
            j = json.loads((run / "judge_v2" / f"{qid}.json").read_text(encoding="utf-8"))
            protocols.add((j["judge"], j["protocol"]))
            if len(protocols) != 1 or not j["judge"] or not j["protocol"]:
                raise ValueError(f"Mixed or missing v2 judge/protocol in {arm} / {qid}")
            questions[qid] = question(answers[qid], g, j, scopes)
            decisions = evaluate.digest([j["claims"], j["counts"]])
            if canonical.setdefault(j["key"], decisions) != decisions:
                raise ValueError(f"Different v2 decisions on identical input in {arm} / {qid}")
        totals = {k: sum(q[k] for q in questions.values())
                  for k in ("reference", "covered", "direct", "other", "supported", "matched", "output")}
        arms[arm] = dict(**totals, macro_gnf1=mean(q["gnf1"] for q in questions.values()),
                         hits=[key for q in questions.values() for key in q["hits"]], questions=questions)
    contrasts = {}
    for pair in PAIRS:
        a, b = (arms[key] for key in pair.split(":"))
        contrasts[pair] = dict(gained=sorted(set(b["hits"]) - set(a["hits"])),
                               lost=sorted(set(a["hits"]) - set(b["hits"])),
                               delta_direct=b["direct"] - a["direct"], delta_other=b["other"] - a["other"],
                               delta_gnf1=b["macro_gnf1"] - a["macro_gnf1"])
    judge, protocol = protocols.pop()
    return dict(judge=judge, protocol=protocol, gold_hash=evaluate.digest(gold), scopes=scopes,
                arms=arms, contrasts=contrasts)


def markdown(report):
    arms = report["arms"]
    lines = [
        "# Oracle Evidence 配对结果", "",
        f"六道 Demo 共 40 条本地参考事实。Judge v2 使用 `{report['judge']}`，协议 `{report['protocol']}`。",
        "每条事实在同题内只计一次，允许其他论文支持同一结论。直接组按事先定位的原文划分，其余组含 8 条部分定位和 11 条未定位的事实。",
        "引文支持按拆分后的陈述计数，宏 GNF1 对六题等权。所有结果仅供开发诊断。", "",
        "| 实验 | 覆盖 /40 | 直接组 /21 | 其余组 /19 | 引文支持 / 陈述 | 宏 GNF1 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key, arm in arms.items():
        lines.append(f"| {key} {ARMS[key]} | {arm['covered']} | {arm['direct']} | {arm['other']} | "
                     f"{arm['supported']}/{arm['output']} | {arm['macro_gnf1']:.4f} |")
    lines += ["", "## 逐题覆盖", "", "| 题号 | 参考事实数 | A | B | C | D | E |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for qid, q in arms["A"]["questions"].items():
        values = " | ".join(str(a["questions"][qid]["covered"]) for a in arms.values())
        lines.append(f"| {qid.replace('PMT2_', 'Q')} | {q['reference']} | {values} |")
    lines += ["", "## 逐条变化", "", "箭头从对照组指向比较组，变化量为后者减前者。Q2/n3 表示第 2 题的第 3 条参考事实。", "",
              "| 比较 | 新增 | 丢失 | 直接组变化 | 其余组变化 | 宏 GNF1 变化 |", "|---|---|---|---:|---:|---:|"]
    for pair, c in report["contrasts"].items():
        gain, loss = ("、".join(c[k]).replace("PMT2_", "Q") or "—" for k in ("gained", "lost"))
        lines.append(f"| {pair.replace(':', ' → ')} | {gain} | {loss} | {c['delta_direct']:+d} | "
                     f"{c['delta_other']:+d} | {c['delta_gnf1']:+.4f} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Parent of A through E and destination for metrics.json and metrics.md")
    for arm in ARMS:
        parser.add_argument("--" + arm.lower(), type=Path, help=f"Override run directory for {arm}")
    args = parser.parse_args()
    result = summarize({arm: getattr(args, arm.lower()) or args.root / arm for arm in ARMS})
    args.root.mkdir(parents=True, exist_ok=True)
    (args.root / "metrics.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    table = markdown(result)
    (args.root / "metrics.md").write_text(table, encoding="utf-8")
    print(table, end="")
