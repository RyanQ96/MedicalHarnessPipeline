"""Run W13 on an immutable control, preserving nested decision paths."""
import hashlib
import json
from types import SimpleNamespace

from medharness import evidence_policy
from medharness.cli import load_config
from medharness.llm import LLM
from scripts.w12_run import load_control, questions
from scripts.w13_controls import arguments, batch, checked_save, preflight

ARMS = "ABVCDE"
CAPS = {0: "V", 1: "C", 2: "D", 4: "E"}


def main():
    args = arguments()
    cfg = load_config("configs/w13_candidate.toml")
    base = load_config("configs/w12_candidate.toml")
    if cfg != dict(base, name=cfg["name"], evidence_policy=dict(max_rounds=2)):
        raise ValueError("Experiment requires identical upstream settings")
    manifest = json.loads((args.out / "A/manifest.json").read_text())
    if manifest["inputs"] != hashlib.sha256(args.questions.read_bytes()).hexdigest() or manifest["config"] != base:
        raise ValueError("Mismatched control inputs or configuration")
    preflight(cfg)
    h = SimpleNamespace(cfg=cfg, llm=LLM(**cfg["llm"]))
    configs = {arm: dict(cfg, evidence_policy=dict(max_rounds=n)) for n, arm in CAPS.items()}

    def one(item):
        state = load_control(args.out / "A", *item)
        rows = {}
        for n, s in evidence_policy.checkpoints(h, state, max(CAPS)):
            if n in CAPS:
                arm = CAPS[n]
                rows[arm] = checked_save(args.out / arm, s, configs[arm])
        print("saved", state.qid, flush=True)
        return rows

    batch(args, questions(args.questions), configs, one)


if __name__ == "__main__":
    main()
