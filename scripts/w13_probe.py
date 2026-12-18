"""Small prespecified synthetic attribution and relation counterfactuals."""
import json
from types import SimpleNamespace

from medharness import pair_grounding
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import State


CASES = {
    "opposite": ("reduced mortality", "increased mortality", "reduced mortality", "increased mortality", True),
    "swapped": ("reduced mortality", "increased mortality", "increased mortality", "reduced mortality", False),
    "endpoint": ("reduced mortality", "increased admissions", "reduced mortality", "increased mortality", False),
    "numbers": ("reduced mortality by 15%", "increased mortality", "reduced mortality by 19%",
                "increased mortality", False),
    "unproven": ("reduced mortality", "did not demonstrate reduced mortality",
                 "reduced mortality", "did not demonstrate reduced mortality", True),
    "threshold": ("reduced mortality by 5% (p=0.049)", "reduced mortality by 5% (p=0.051)",
                  "reduced mortality by 5% (p=0.049)", "reduced mortality by 5% (p=0.051)", False),
}


def probe(h):
    out = {}
    for case, (a, b, x, y, expected) in CASES.items():
        s = State("synthetic", "")
        s.spans = {k: dict(key=k, text=f"In the {k} trial in adults, X {effect} versus placebo at one year.")
                   for k, effect in zip(["RAIN", "SNOW"], [a, b])}
        sentence = (f"The findings conflicted in adults at one year versus placebo, as X {x} in RAIN "
                    f"whereas X {y} in SNOW.")
        verdict = pair_grounding.check(h, s, dict(text=sentence, spans=list(s.spans)))
        out[case] = dict(expected=expected, sentence=sentence, verdict=verdict, events=s.events)
    return out


if __name__ == "__main__":
    cfg = load_config("configs/w13_candidate.toml")
    print(json.dumps(probe(SimpleNamespace(llm=LLM(**cfg["llm"]), cfg=cfg)), indent=2))
