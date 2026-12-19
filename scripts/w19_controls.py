"""Post hoc controls on two reviewed cases. Neither control changes a panel score."""
from argparse import ArgumentParser
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import claims, report_identity
from medharness.cli import load_config
from medharness.evaluate import _obj
from medharness.llm import LLM
from scripts.w7_eval import LABELS, SUPPORT, ask
from scripts.w12_report import load
from scripts.w19_run import config, regression
from scripts.w9_support import material


def screen(llm, trace, row):
    payload = material(trace, row)
    schema = _obj(dict(r1_contributes=dict(type="boolean"), support=dict(type="string", enum=LABELS),
                       overreach=dict(type="boolean"), reason=dict(type="string")))
    return ask(llm, SUPPORT, payload, schema)[0]


def methods(verifier, support):
    """Supply one preselected descriptor instead of asking the extractor."""
    s = regression()
    key = "21288078"
    methods = [s.spans[f"{key}#a{i}"] for i in (2, 3)]
    description = dict(unique=True, phrase="phase 3 clinical trial in adults", lines=[1, 2])
    descriptor = report_identity.validate(description, methods)
    if not descriptor:
        raise ValueError("The supplied descriptor does not pass source checks")
    rows = []
    harness = SimpleNamespace(cfg=config("I", independent=True))
    for row in s.answer[:2]:
        anchor = [s.spans[sid] for sid in row["spans"]]
        context = report_identity.binding(s, row["text"], anchor)
        if context["status"] != "match" or context["publication"]["pmid"] != key:
            raise ValueError("Expected the 2011 report")
        lead = report_identity._LEAD.match(row["text"])
        context.update(context=descriptor["sources"],
                       replacement="In the " + descriptor["phrase"] + ", " + row["text"][lead.end():])
        result, events = claims._check_one(harness, verifier, {}, row, anchor, None, context)
        rows.append(dict(input=row, proposal=context["replacement"], result=result,
                         stages=[{k: v for k, v in event.items() if k != "usage"} for event in events],
                         screen=screen(support, vars(s), result) if result else None))
    return rows


def context_check(root, support):
    """Vary the identity phrase and arm definitions independently on one A/C comparison."""
    file = "traces/W19B_EXT_03.json"
    a, i = (load(root / "run" / arm / file) for arm in "AI")
    anchor, population = i["answer"][1]["spans"]
    if anchor != "30157389#a6" or population != "30157389#a1":
        raise ValueError("Unexpected comparison")
    arms = ["30157389#a2", "30157389#a3"]
    rows = []
    for claim in (a["answer"][0], i["answer"][1]):
        for include_arms in (False, True):
            spans = [anchor, population] + (arms if include_arms else [])
            row = dict(text=claim["text"], spans=spans)
            rows.append(dict(row, screen=screen(support, i, row)))
    return dict(rows=rows, sources={sid: i["spans"][sid]["text"] for sid in [anchor, population, *arms]})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/w19/second_panel"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    support = LLM(**load_config("configs/judge_v2.toml")["llm"])
    verifier = LLM(**config("I", independent=True)["verifier"])
    controls = dict(excluded_from_totals=True, supplied_descriptor=methods(verifier, support),
                    citation_context=context_check(args.root, support))
    args.out.write_text(json.dumps(controls, ensure_ascii=False, indent=2) + "\n")
