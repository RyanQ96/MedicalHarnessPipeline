"""P6.D sealed comparison. No inferred semantic sufficiency or resampling."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256

from jsonschema import Draft202012Validator

from scripts import p6d_run as run
from scripts.p6d_audit import inspect
from scripts.p5_blind import require, seal, load
from scripts.p6_preflight import panel


def compare():
    run.frozen()
    records = load(run.BASE / "outputs.lock")
    require(len(records) == 48, "Incomplete manifest")
    rows = {}
    for tag, req in run.requests():
        i, kind, arm = tag.split("-")
        for suffix in (".json", ".start"):
            p = run.BASE / "outputs" / (tag + suffix)
            require(sha256(p.read_bytes()).hexdigest() == records[p.name], "Recording drift")
        doc = load(run.BASE / "outputs" / (tag + ".json"))
        meta, val = doc["meta"], doc["value"]
        require(meta["request"] == sha256(req).hexdigest(), "Mismatched request")
        rows[int(i), kind, arm] = doc
    result = []
    for i, (payload, _) in enumerate(panel(), 1):
        for kind in ("plan", "write"):
            orig = run.path_for(i, 1, 1 if kind == "write" else 2)
            old = load(orig.with_suffix(".json"))["result"]
            vals = [old]
            detail = dict(index=i, kind=kind)
            for arm in ("control", "variant"):
                doc = rows[i, kind, arm]
                val = doc["value"]
                vals.append(val)
                field_order = doc["field_order"]
                if val is not None:
                    key = "rows" if kind == "plan" else "sentences"
                    require(len(field_order) == len(val[key]), "Missing public key order")
                    val = {key: [{k: row[k] for k in order}
                                 for order, row in zip(field_order, val[key], strict=True)]}
                    require(doc["value"] == val, "Unrecognized output")
                audit = inspect(kind, payload, val)
                audit["ordered_fields"] = dict(Counter(",".join(x) for x in field_order))
                sent = load(run.BASE / "inputs" / f"{i}-{kind}-{arm}.json")
                audit["wire_valid"] = Draft202012Validator(run.schema(sent)).is_valid(val)
                audit["meta"] = doc["meta"]
                if kind == "write":
                    audit["links"] = sum(len(r["source_ids"]) for r in (val or {}).get("sentences", []))
                    audit["words"] = sum(len(r["text"].split()) for r in (val or {}).get("sentences", []))
                detail[arm] = audit
            detail["equal"] = {}
            for name, a, b in (("control_historical", vals[1], vals[0]), ("variant_control", vals[2], vals[1])):
                d = {"same_public_object": a == b if a is not None and b is not None else None}
                if kind == "write" and a and b:
                    for k in ("text", "source_ids"):
                        d["same_" + k] = [s[k] for s in a["sentences"]] == [s[k] for s in b["sentences"]]
                detail["equal"][name] = d
            result.append(detail)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    rows = compare()
    seal(run.BASE / "summary.json", rows, parser.parse_args().check)
    for kind in ("plan", "write"):
        group = [r for r in rows if r["kind"] == kind]
        for arm in ("control", "variant"):
            counts = [r[arm] for r in group]
            print(kind, arm, [r["n"] for r in counts],
                  dict(sum((Counter(r["ordered_fields"]) for r in counts), Counter())),
                  "statuses", dict(Counter(r["status"] for r in counts)))
        print("agreement (old to control, control to variant)",
              [[v["same_public_object"] for v in r["equal"].values()] for r in group])
