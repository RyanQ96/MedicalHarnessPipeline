"""Read-only assessment diagnosis, no generation, grading or text rewrites."""
from hashlib import sha256
from pathlib import Path
import json

from medharness import export
from medharness.pipeline import State
from scripts.w9_support import material
from scripts.p2_run import OUT, ROOT
from medharness.adjacent_evidence import menus


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def load(file):
    return [json.loads(line) for line in file.read_bytes().splitlines()]


def render(p, answer):
    state = State(p["qid"], p["question"], answer=answer, spans=p["spans"], docs=p["docs"])
    return encoded(export.render(state, "x", "y"))


def inspect(p):
    rows = p["answer"]
    if not rows:
        return None
    last = rows[-1]
    papers = {p["spans"][i]["key"] for i in last["spans"]}
    if len(papers) < 2:
        return None
    absent = list(dict.fromkeys(i for r in rows[:-1] for i in r["spans"]
                                if i not in last["spans"] and p["spans"][i]["key"] in papers))
    base = render(p, rows)
    result = dict(qid=p["qid"], arm=p["arm"], exported_sha256=sha256(base).hexdigest(),
                  non_title=[i for i in absent if p["spans"][i]["view"] != "title"], all_extra=absent)
    for key in ("non_title", "all_extra"):
        expanded = dict(last, spans=last["spans"] + result[key])
        out = render(p, rows[:-1]+[expanded])
        local = material(p, last) != material(p, expanded)
        assert local == bool(result[key])
        assert base == out
    return result


def witnesses(paths):
    blocked = []
    for d in json.loads((OUT / "readings.json").read_bytes()):
        a = d["arms"]["STOP"]
        p = paths[d["qid"]]
        n = len(p["answer"])
        bad = {j for j, v in enumerate(a["verdicts"], 1) if v["support"] != "full"}
        for tid in sorted(set(a["credited"]) - set(a["grounded"])):
            i = int(tid.split(".n")[1])-1
            readers = {k: v["groups"][i] for k, v in a["readers"].items()}
            assert all(readers.values())
            winning = lambda missing: all(any(not (set(group) & missing) for group in groups)
                                          for groups in readers.values())
            assert not winning(bad)
            multi = inspect(p) is not None
            can_flip = multi and winning(bad - {n})
            blocked.append(dict(target=tid, groups=readers, blocked_by_final_comparison=can_flip))
    return blocked


def caps(paths):
    from tokenizers import Tokenizer
    model = (Path.home()/".cache/huggingface/hub/models--Qwen--Qwen3.5-35B-A3B/snapshots"
             /"2508b2437e382c605eb0fc52b83f5545960f6b4a/tokenizer.json")
    tokenizer = Tokenizer.from_file(str(model))
    possibilities = {i for p in paths.values() for m in menus(p).values() for i in m["options"]} | {"STOP"}
    costs = {k: len(tokenizer.encode(encoded({"choice": k}).decode(), add_special_tokens=False).ids)
             for k in sorted(possibilities)}
    passes, summary = [], {}
    for name in ("first", "repeat"):
        logs = {r["qid"]: r for r in load(ROOT / "run" / (name + ".jsonl"))}
        passes.append(logs)
        summary[name] = {}
        for arm in ("SOURCE", "CAND"):
            chosen = [e for item in logs.values() for e in item["policies"][arm]["events"]
                      if e["stage"] == "choose"]
            capped = [e for e in chosen if e["usage"]["finish"] == "length"]
            assert all(e["usage"]["completion"] == 420 and not e["response"] for e in capped)
            summary[name][arm] = dict(total=len(chosen), truncated=len(capped))
    hashes = []
    for q in paths:
        calls = [{e["stage"]: e for e in items[q]["policies"]["SOURCE"]["events"]} for items in passes]
        if "choose" not in calls[0] or "choose" not in calls[1]:
            continue
        a, b = [row["choose"] for row in calls]
        if a["sha256"] == b["sha256"]:
            hashes.append(dict(qid=q, completions=[e["usage"]["completion"] for e in (a, b)],
                               outcomes=[e["usage"]["finish"] for e in (a, b)],
                               choice=[e["response"].get("choice") for e in (a, b)]))
    return dict(observed=summary, identical_source_requests=hashes, compact_tokens=costs,
                tokenizer_sha256=sha256(model.read_bytes()).hexdigest())


def main():
    result = {}
    for folder in ("hybrid", "p1", "p2"):
        source = Path("data") / folder / "checkpoint/paths.jsonl"
        freeze = Path("docs/results") / folder / "freeze.sha256"
        files = {f: h for h, f in (s.split(maxsplit=1) for s in freeze.read_text().splitlines())}
        assert sha256(source.read_bytes()).hexdigest() == files[str(source)]
        panel = load(source)
        rows = [entry for p in panel if (entry := inspect(p))]
        result[folder] = dict(paths=len(panel), multiple=len(rows), export_changes=0,
                              local_changes=sum(bool(r["all_extra"]) for r in rows),
                              local_non_title=sum(bool(r["non_title"]) for r in rows), cases=rows)
    paths = {p["qid"]: p for p in panel}
    result["diagnosis"] = witnesses(paths)
    result["length"] = caps(paths)
    dst = Path("docs/results/p3_feasibility/audit.json")
    content = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if not dst.exists():
        with dst.open("x") as f:
            f.write(content)
    if content != dst.read_text():
        raise ValueError("Audit changed")
    for name in ("hybrid", "p1", "p2"):
        print(name, {k: v for k, v in result[name].items() if k != "cases"})
    print([x["target"] for x in result["diagnosis"] if x["blocked_by_final_comparison"]])
    print(result["length"]["compact_tokens"])
    print("Identical SOURCE choice requests", len(result["length"]["identical_source_requests"]))


if __name__ == "__main__":
    main()
