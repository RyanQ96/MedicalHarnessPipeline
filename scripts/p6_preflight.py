"""CPU checks for the frozen P6 input and request boundary. No model scoring."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator
from scripts import p6_writer as w, p6_inputs
from scripts.p5_blind import load, require, seal, qhash, signature
from scripts.p5m_plan import modules

PAPER = Path("docs/results/p6")


def panel():
    rows = list(p6_inputs.examples())
    records = [dict(question_sha256=qhash(p["question"]), input_sha256=signature(p),
                    render_sha256=signature(private), sources=len(p["sources"]),
                    findings=len(p["findings"]), selected=len(p["selected"])) for p, private in rows]
    require(load(PAPER / "panel.json") == dict(panel=records, inputs_sha256=signature([p for p, _ in rows])),
            "Frozen P6 question, payload or export drift")
    return rows


def replay():
    _, _, verifier = modules()
    kinds, used = Counter(), Counter()
    stamps = []
    for payload, private in panel():
        w.validate_binding(payload, private)
        types = {s: w.planning.source_kind(v) for s, v in payload["sources"].items()}
        kinds.update(types.values())
        selected = {x["id"]: x for x in payload["findings"]}
        ordered = [selected[k] for k in payload["selected"]]
        used.update(types[s] for s in {sid for row in ordered for sid in row["source_ids"]})
        schemas = [w.planning.schema(payload), w.io.prose(payload), w.audit_schema(payload),
                   w.io.sentence(payload), w.audit_schema(payload, True)]
        for schema in schemas:
            Draft202012Validator.check_schema(schema)
        for finding in selected.values():
            clean, _ = w.io.normalize([{k: finding[k] for k in ("text", "source_ids")}], payload["sources"])
            require(verifier.render(private["row"], clean, private["aliases"]) is not None, "Render drift")
        requests = []

        def unavailable(body):
            requests.append(body)
            return dict(finish="offline", value=None, prompt=None, completion=None)

        smoke = w.execute(payload, private, unavailable)
        require(not smoke["correction"]["delivered"] and smoke["correction"]["state"] == "empty_B"
                and all(e["error"] == "incomplete" for e in smoke["events"]), "Failure-open")
        out = smoke["arms"]["R"]["raw_export"]
        require(len(out["rendered"]["sentences"]) == len(ordered), "Incorrect R projection")
        stamps.append(dict(contracts=signature(schemas), no_service_requests=signature(requests),
                           selected_export=signature(out), design_only_anchors=sum(
                               all(types[s] in ("title", "design") for s in x["source_ids"]) for x in ordered)))
    return dict(records=stamps, sources=dict(kinds), selected_sources=dict(used), real_calls=0)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    report = replay()
    seal(PAPER / "cpu.json", report, parser.parse_args().check)
    print(report["sources"], report["selected_sources"],
          "blocked only", sum(x["design_only_anchors"] for x in report["records"]))
