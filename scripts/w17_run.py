"""Resume exactly before A's first composition and fork the audited answer after R."""
from copy import copy
import hashlib
import json

from medharness import dependency_audit
from medharness.cli import load_config
from medharness.pipeline import Harness, State
from scripts.w9_run import questions
from scripts.w13_controls import arguments, batch, checked_save, preflight
from scripts.w14_run import share_checks
from scripts.w15_replay import fork
from scripts.w17_control import generate


def main():
    args = arguments()
    cfg = load_config("configs/w17_candidate.toml")
    early = dict(cfg, question_graph=dict(cfg["question_graph"], audit=False))
    original = load_config("configs/w15_recheck.toml")
    a = json.loads((args.out / "A/manifest.json").read_text())
    if (a["config"] != dict(original, early_recompositions=2)
            or cfg != dict(original, name=cfg["name"], question_graph=dict(early_recompositions=2, audit=True))
            or a["inputs"] != hashlib.sha256(args.questions.read_bytes()).hexdigest()):
        raise ValueError("Different upstream configuration")
    preflight(cfg)
    h = Harness(early)
    joint = copy(h)
    joint.cfg = cfg

    def one(item):
        qid, question = item
        s = State(**json.loads((args.out / "input" / (qid+".json")).read_text()))
        if (s.qid, s.question) != item or s.answer or any(e["stage"] == "compose" for e in s.events):
            raise ValueError("Expected a matching pre-composition checkpoint")
        generate(h, s)
        r = checked_save(args.out / "R", s, early)
        audited = fork(s)
        dependency_audit.audit(joint, audited)
        b = checked_save(args.out / "B", audited, cfg)
        print("Saved", qid, flush=True)
        return dict(R=r, B=b)

    with share_checks():
        batch(args, questions(args.questions), dict(R=early, B=cfg), one)


if __name__ == "__main__":
    main()
