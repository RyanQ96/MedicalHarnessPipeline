"""Reconstruct P7 inputs and POST bytes locally. Exercise exports without model services."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from tokenizers import Tokenizer

from scripts import p7_inputs, p7_writer as w, p6_io, p6_plan
from scripts.p5_blind import require, seal, signature, write
from scripts.p5m_settings import REVISIONS, QWEN, GPT

CACHE = Path("/home/qiurui96/.cache/huggingface/hub")


def tokens(tokenizer, raw):
    prompt = sum(len(tokenizer.encode(m["content"], add_special_tokens=False).ids)
                 for m in json.loads(raw)["messages"])
    return prompt


def census(p, private):
    verifier = p6_io._verifier()
    single, cross, same = Counter(), Counter(), Counter()
    links = []
    cards = p["cards"]
    for groups in (combinations(cards, 1), combinations(cards, 2)):
        for group in groups:
            for order in ([group] if len(group) == 1 else [group, group[::-1]]):
                sample = dict(text="Synthetic mapping test.", uses=[c["id"] for c in order])
                rows, trail = w.expand(p, [sample])
                out = verifier.render(private["row"], rows, private["aliases"])
                expected = list(dict.fromkeys(s for c in order for s in c["source_ids"]))
                require(out["sentence_support"][0]["spans"] == [private["aliases"][s] for s in expected],
                        "Original binding drift")
                require([r["record_id"] for r in out["rendered"]["references"]] == trail[0]["reports"],
                        "Record order drift")
                require(rows[0]["source_ids"] == expected, "Evidence order drift")
                links.append(rows[0])
                if order == group:
                    sizes = single if len(order) == 1 else cross if len(trail[0]["reports"]) > 1 else same
                    sizes[str(len(expected))] += 1
    return dict(single=dict(single), same_report=dict(same), cross_report=dict(cross),
                ordered_exports=len(links)), links


def stress(payload, links, tokenizer):
    # A size probe with artificial repeated use of the heaviest available bundle.
    # It is not a bound on arbitrary generated prose and never runs admission.
    def length(r):
        excerpts = {s: payload["sources"][s] for s in r["source_ids"]}
        return len(tokenizer.encode(w.line(excerpts), add_special_tokens=False).ids)

    sample = max(links, key=length)
    tests = {}
    v = p6_io._verifier()
    for tag, prompt, schema in (("local", v.ATOM, v.LOCAL), ("whole", v.WHOLE, v.GLOBAL)):
        cases = [dict(index=i, text=sample["text"],
                      excerpts={s: payload["sources"][s] for s in sample["source_ids"]})
                 for i in range(1, 11)]
        data = dict(cases=cases[::-1]) if tag == "local" else dict(question=payload["question"], answer=cases)
        tests[tag] = tokens(tokenizer, w.wire(tag, prompt, data, schema))
    return dict(max_bundle=len(sample["source_ids"]), estimate=tests,
                over_reserved_context=any(t + 3072 + 2048 > 32768 for t in tests.values()))


def freeze(check=False):
    rows, specs = [], {}
    for model in (QWEN, GPT):
        path = CACHE / ("models--" + model.replace("/", "--")) / "snapshots" / REVISIONS[model] / "tokenizer.json"
        specs[model] = dict(revision=REVISIONS[model], tokenizer_sha256=sha256(path.read_bytes()).hexdigest())
        if model == QWEN:
            writer = Tokenizer.from_file(str(path))
        else:
            judge = Tokenizer.from_file(str(path))
    for n, (p, private) in enumerate(p7_inputs.panel(), 1):
        root = p7_inputs.DATA / "inputs" / str(n)
        seal(root / "visible.json", p, check)
        seal(root / "render.json", private, check)
        bodies = w.paired(p)
        for arm, body in bodies.items():
            Draft202012Validator.check_schema(w.schema(p, arm))
            write(root / (arm + ".request"), body, check)
        w.verify_pair(p, {arm: (root / (arm + ".request")).read_bytes() for arm in "AB"})
        length = tokens(writer, bodies["A"])
        require(length == tokens(writer, bodies["B"]) and length + 2048 + 2048 <= 32768,
                "Mismatched or over-budget prompt")
        widths, bundles = census(p, private)
        schedule = w.schedule(n)

        def offline(name, body):
            if name.endswith(".write"):
                require(body == bodies[name[0]], "Changed request")
            return dict(value=None, finish="offline", prompt=None, completion=None)

        trial = w.execute(n, p, private, offline)
        require(all(not a["post"] for a in trial["arms"].values()) and
                all(not trial["arms"][a]["raw"] for a in "AB"), "Unexpected fallback")
        baseline = trial["arms"]["R"]["raw_export"]
        seal(root / "R_export.json", baseline, check)
        rows.append(dict(index=n, question_sha256=p7_inputs.qhash(p["question"]),
                         writer_order=schedule[0], admission_order=schedule[1],
                         writer_sha256={a: sha256(body).hexdigest() for a, body in bodies.items()},
                         control_export=signature(baseline), writer_message_tokens=length,
                         widths=widths, stress=stress(p, bundles, judge),
                         sources=dict(Counter(map(p6_plan.source_kind, p["sources"].values()))),
                         design_only_cards=sum(not all(t["potential_anchor"])
                                               for t in trial["arms"]["R"]["lineage"])))
    report = dict(panel=rows, models=specs, max_attempts=len(rows) * w.MAX_CALLS,
                  max_completion=len(rows) * w.MAX_COMPLETION, model_calls=0)
    seal(p7_inputs.PAPER / "cpu.json", report, check)
    return report


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    for r in freeze(cli.parse_args().check)["panel"]:
        print(r["index"], r["writer_order"], r["writer_message_tokens"], r["widths"], r["stress"],
              r["sources"], r["design_only_cards"])
