"""B2 with a single confirmed W15 recheck, shared before W16 intervention."""
from medharness import reconsider
from medharness.cli import load_config
from medharness.pipeline import Harness
from scripts.w13_controls import arguments, batch, checked_save, preflight
from scripts.w14_run import rewrite
from scripts.w9_run import questions


def main():
    args = arguments()
    cfg = load_config("configs/w15_recheck.toml")
    preflight(cfg)
    h = Harness(cfg)
    if cfg["policy"]["max_rounds"] != 0:
        raise ValueError("Expected no additional retrieval actions")

    def one(item):
        s = h.draft(*item)
        for n in (1, 2):
            rewrite(h, s, n, False)
        h.finish_initial(*h.from_draft(s))
        reconsider.run(h, s)
        row = checked_save(args.out / "A", s, cfg)
        print("Saved", s.qid, flush=True)
        return {"A": row}

    batch(args, questions(args.questions), {"A": dict(cfg, early_recompositions=2)}, one)


if __name__ == "__main__":
    main()
