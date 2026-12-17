"""Compare pre- and post-verifier answers and exact probe citations in matched W4 windows."""
import argparse
import json
from pathlib import Path
from statistics import mean

from medharness import evaluate, index
from scripts import demo_funnel, oracle_metrics
from scripts.oracle_experiment import window_hash
from medharness.pipeline import State


def read(path):
    return json.loads(path.read_text())


def exact_lines(s, targets):
    """Distinct same-paper text, irrespective of duplicate PMC and abstract identifiers."""
    cited = {(s.spans[i]["key"], s.spans[i]["text"]) for row in s.answer for i in row["spans"]}
    return len(cited), len(cited & targets)


def describe(path, pubmed, pmc, windows, gold, scopes, targets):
    funnel = demo_funnel.summarize(path, oracle_metrics.GOLD, oracle_metrics.PROBES, pubmed, pmc)
    direct = funnel["together"]["direct"]
    questions = {}
    for row in evaluate.read_jsonl(path / "answers.jsonl"):
        qid = row["metadata"]["info_need_id"]
        t = read(path / "traces" / f"{qid}.json")
        s = State(**{k: t[k] for k in State.__dataclass_fields__})
        key = window_hash("paired", s)
        if windows.setdefault(qid, key) != key:
            raise ValueError(f"Unpaired evidence in {path} / {qid}")
        j = read(path / "judge_v2" / f"{qid}.json")
        metrics = oracle_metrics.question(row, gold[qid], j, scopes)
        cites = [sid for x in s.answer for sid in x["spans"]]
        if not set(cites) <= set(s.evidence):
            raise ValueError(f"Out-of-window citations in {path} / {qid}")
        distinct, exact = exact_lines(s, targets[qid])
        metrics.update(sentences=len(s.answer), citations=len(cites), distinct=distinct, exact=exact)
        questions[qid] = metrics
    if questions.keys() != gold.keys():
        raise ValueError("Unexpected question set")
    totals = {k: sum(q[k] for q in questions.values()) for k in
              ("sentences", "citations", "distinct", "exact", "covered", "supported", "output", "direct")}
    totals.update(visible=direct["visible"], cited=direct["cited"],
                  gnf1=mean(q["gnf1"] for q in questions.values()), questions=questions)
    return tuple(funnel["judge"]), totals


def summary(root):
    pubmed, pmc = index.pubmed("data/index/pubmed"), index.pmc("data/index/pmc")
    rows = evaluate.read_jsonl(oracle_metrics.GOLD)
    gold = {g["qid"]: g for g in rows}
    scopes = oracle_metrics.scopes_for(rows, oracle_metrics.PROBES)
    from scripts.oracle_inputs import load_inputs
    sources, _ = load_inputs(pubmed, pmc)
    targets = {qid: {(x["key"], x["text"]) for x in source["spans"]} for qid, source in sources.items()}
    runs, protocols = {}, set()
    for arm in "AGC":
        windows = {}
        for stage in ("raw", "verified"):
            for name in ("model", "base1", "base2"):
                key = f"{arm}-{name}-{stage}"
                protocol, r = describe(root / key, pubmed, pmc, windows, gold, scopes, targets)
                protocols.add(protocol)
                runs[key] = r
    if len(protocols) != 1:
        raise ValueError("Mixed judging protocols")
    return dict(judge=protocols.pop(), runs=runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    result = summary(args.root)
    print(result["judge"])
    for key, r in result["runs"].items():
        print(key, f'{r["cited"]}/{r["visible"]}', r["citations"], r["exact"], r["distinct"],
              f'{r["supported"]}/{r["output"]}', round(r["gnf1"], 4), r["covered"], r["direct"],
              " ".join(hit.replace("PMT2_", "") for q in r["questions"].values() for hit in q["hits"]))
    (args.root / "comparison.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
