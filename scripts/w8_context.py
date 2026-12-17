"""Exploratory post-hoc recheck of a fixed set of answers. Not an independent holdout result."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path

from medharness.cli import git_state
from medharness.pipeline import Harness, State
from medharness.study_context import recheck
from scripts.w7_replay import write_row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    source = json.loads((args.base / "manifest.json").read_text())
    paths = sorted((args.base / "traces").glob("*.json"))
    if source["errors"] or source["n"] != len(paths) or source["config"]["compose"]["verify"] != "none":
        raise ValueError("Expected a complete W8 run without filtered Writer rows")
    cfg = source["config"]
    h = Harness({k: v for k, v in cfg.items() if k not in ("dense", "rerank")})
    (args.out / "traces").mkdir(exist_ok=False, parents=True)

    def one(path):
        data = path.read_bytes()
        t = json.loads(data)
        s = State(**{k: t[k] for k in State.__dataclass_fields__})
        if s.qid != path.stem:
            raise ValueError("Wrong source question")
        recheck(h, s)
        e = s.events[-1]
        print(s.qid, e["recovered"], e["excluded"], flush=True)
        return write_row(s, cfg, args.out), dict(source_sha256=hashlib.sha256(data).hexdigest(),
                                                recovered=e["recovered"], excluded=e["excluded"])

    with ThreadPoolExecutor(4) as pool:
        rows, details = zip(*pool.map(one, paths))
    result = dict(config=cfg, git=git_state(), n=len(rows), errors=0, indexes=source["indexes"],
                  base=str(args.base), posthoc=True, questions={f.stem: d for f, d in zip(paths, details)})
    (args.out / "answers.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in rows))
    (args.out / "manifest.json").write_text(json.dumps(result, indent=2))
    (args.out / "errors.jsonl").write_text("")


if __name__ == "__main__":
    main()
