"""Development-only W9 replay from saved baseline traces using the locked W10 reader."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import copy
import json
from pathlib import Path

from medharness.cli import git_state
from medharness.evaluate import read_jsonl
from medharness.pipeline import Harness, State
from scripts.w7_replay import write_row
from scripts.w10_run import configs, reread


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    cfg = configs()
    h = Harness({k: v for k, v in cfg["B"].items() if k not in ("dense", "rerank")})
    models = {}
    for k in "BD":
        models[k] = copy(h)
        models[k].cfg = cfg[k]
        (out / k / "traces").mkdir(parents=True)
    qids = [r["metadata"]["info_need_id"] for r in read_jsonl(args.base / "A/answers.jsonl")]
    if len(set(qids)) != len(qids) or any(Path(q).name != q for q in qids):
        raise ValueError("Invalid baseline ids")

    def one(qid):
        trace = json.loads((args.base / "A/traces" / (qid + ".json")).read_text())
        state = State(**{k: trace[k] for k in State.__dataclass_fields__})
        pair = reread(models, state)
        return {k: write_row(s, cfg[k], out / k) for k, s in zip("BD", pair, strict=True)}

    with ThreadPoolExecutor(5) as pool:
        rows = list(pool.map(one, qids))
    for k in "BD":
        (out / k / "answers.jsonl").write_text("".join(json.dumps(r[k], ensure_ascii=False) + "\n" for r in rows))
        (out / k / "manifest.json").write_text(json.dumps(dict(n=len(rows), errors=[], config=cfg[k],
                                                               git=git_state(), cohort="W9 development")))
    for k, source in [("A", "A"), ("W", "D")]:
        (out / k).symlink_to((args.base / source).resolve(), target_is_directory=True)


if __name__ == "__main__":
    main()
