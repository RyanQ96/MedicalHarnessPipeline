"""W16_EXT_06 only. Replay the condition writer twice per gap list on a frozen graph.

Run from the repository root with .venv/bin/python -B -m scripts.w17_gap_replay.
The output path is exclusive to prevent silently overwriting a previous replay.
"""
from functools import partial
import hashlib
import json
from pathlib import Path
import random
import re
import subprocess
from types import SimpleNamespace

from medharness import condition_graph as cg, study_binding
from medharness.cli import load_config
from medharness.llm import LLM

QID = "W16_EXT_06"
W16 = Path("data/w16")
OUT = Path("data/w17/gap")
MEMBER = f"run/A/traces/{QID}.json"
ORDER_SEED = 7


def inputs():
    trace = OUT / MEMBER
    if not trace.exists():
        subprocess.run(["tar", "--use-compress-program=zstd -q --long=27", "-xf",
                        W16 / "run-traces.tar.zst", "-C", OUT, MEMBER], check=True)
    raw = trace.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if f"{digest}  {MEMBER}" not in (W16 / "trace-digests.sha256").read_text().splitlines():
        raise ValueError("Trace checksum mismatch")
    state = SimpleNamespace(**json.loads(raw))
    graph = cg.memory(state)
    notebook = json.loads(Path("docs/results/w16/notebook.json").read_text())
    arms = next(q["arms"] for q in notebook["questions"] if q["id"] == QID)
    events = {a: {e["stage"]: e for e in arms[a]["events"]} for a in "CD"}
    if state.qid != QID or list(graph["findings"]) != ["F1", "F2", "F3", "F4"]:
        raise ValueError("Unexpected baseline")
    for a in "CD":
        for key in ("spans", "links"):
            if json.loads(json.dumps(graph[key])) != events[a]["binding_graph"][key]:
                raise ValueError(f"Archived {a} graph differs in {key}")
    base = dict(question=state.question, **cg.present(graph, "C"))
    if json.dumps(base) != json.dumps(dict(question=state.question, **cg.present(graph, "D"))):
        raise ValueError("Views differ before adding gaps")
    recorded = events["D"]["binding_coverage"]["response"]["gaps"]
    if any(g["finding"] not in base["findings"] for g in recorded):
        raise ValueError("Unexpected out-of-graph gap")
    neutral = [dict(finding=f, missing="Identify the study.") for f in base["findings"]]
    gaps = {"C": None, "D": recorded, "neutral12": neutral[:2], "neutral1234": neutral}
    tokens = {a: events[a]["binding_write"]["usage"]["prompt"] for a in "CD"}
    return digest, base, gaps, tokens


def inspect_edit(base, edit):
    finding = base["findings"].get(edit["finding"])
    links = edit["evidence"]
    known = bool(links) and all(k in base["lines"] for k in links)
    same = bool(finding) and known and all(base["lines"][k]["paper"] == finding["paper"] for k in links)
    return dict(edit, year=bool(re.search(r"\b(?:19|20)\d{2}\b", edit["phrase"])),
                insert_ok=bool(finding and cg.insert(finding["text"], edit)),
                known_links=known, same_paper=same)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    digest, base, gaps, tokens = inputs()
    cfg = load_config("configs/w15_recheck.toml")["llm"]
    if cfg["base_url"] != "http://127.0.0.1:30002" or cfg["model"] != "Qwen/Qwen3.5-35B-A3B":
        raise ValueError("Unexpected W16 writer")
    writer = LLM(**cfg)
    writer.chat = partial(writer.chat, retries=1)
    rng = random.Random(ORDER_SEED)
    result = dict(qid=QID, trace_sha256=digest, writer=cfg, max_tokens=1600,
                  base_sha256=hashlib.sha256(json.dumps(base, ensure_ascii=False).encode()).hexdigest(),
                  finding_papers={k: f["paper"] for k, f in base["findings"].items()},
                  gaps=gaps, archived_prompt_tokens=tokens, order_seed=ORDER_SEED, runs=[])
    with (OUT / "replay.json").open("x") as stream:
        for rep in (1, 2):
            for arm in rng.sample(list(gaps), len(gaps)):
                payload = base if arm == "C" else dict(base, gaps=gaps[arm])
                # Same call path as scope_synthesis._call, without the trace logger.
                out, usage, error = study_binding.ask(writer, cg._ENRICH, payload, cg._EDITS, 1600)
                row = dict(rep=rep, arm=arm, usage=usage, error=error)
                if not error:
                    edits = [inspect_edit(base, e) for e in out["edits"]]
                    row.update(n=len(edits), edits=edits)
                result["runs"].append(row)
                print(rep, arm, usage, error, row.get("n"), flush=True)
                stream.seek(0)
                json.dump(result, stream, indent=2)
                stream.truncate()
                stream.flush()
    for row in result["runs"]:
        if row["error"] or row["usage"]["finish"] != "stop":
            raise ValueError("Incomplete generation, retained in replay.json")
        if row["arm"] in tokens and row["usage"]["prompt"] != tokens[row["arm"]]:
            raise ValueError("Prompt token count differs from W16")


if __name__ == "__main__":
    main()
