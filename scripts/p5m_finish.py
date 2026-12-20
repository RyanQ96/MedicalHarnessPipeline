"""Validate the M export, tally resources and seal anonymous packets without displaying answers."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path

from scripts import p5_blind as blind
from scripts.p5m_packets import make
from scripts.p5m_run import BASE, PLAN, RUN, BUNDLES, SETTINGS, answer, source, tasks, validate_freeze
from scripts.p5m_plan import modules, request_body

load, require, seal, line = blind.load, blind.require, blind.seal, blind.line
MASK = BASE / "blind"


def account(calls):
    return dict(calls=len(calls), prompt=sum(r.get("prompt") or 0 for r in calls),
                completion=sum(r.get("completion") or 0 for r in calls),
                missing_usage=sum(r.get("completion") is None for r in calls),
                elapsed_sum_seconds=round(sum(r["elapsed"] for r in calls), 3),
                truncated=sum(bool(r.get("truncated")) for r in calls),
                errors=dict(Counter(r["error"] for r in calls if r["error"])),
                separated_reasoning=sum(bool(r.get("reasoning_chars")) for r in calls),
                zero_reasoning=sum(not r.get("reasoning_chars") for r in calls))


def key_for(i, b, rows, src):
    used = {sid: src[sid] for a in rows for sid in a["source_ids"]}
    return sha256(line([i, b, rows, used]).encode()).hexdigest()


def replay(i, b, settings, writer, verifier, mapping, called, counts, item):
    ctrl = load(PLAN / str(i) / b / "render.json")
    row, aliases = ctrl["row"], ctrl["aliases"]
    require(row["question"] == item["question"], "Question mismatch")
    src = source(i, b)
    for s in settings:
        label = f"{b}_{s}"
        first = None
        for wave in ("first", "repeat"):
            path = RUN / wave / str(i) / b / (s + ".json")
            record = load(path)
            meta = record["meta"]
            expected = sha256((PLAN / str(i) / b / path.name).read_bytes()).hexdigest()
            require(load(path.with_suffix(".start"))["request"] == meta["request"] == expected,
                    "Unplanned generation")
            calls = counts[label]
            calls[wave].append(meta)
            rows, failure = answer(i, b, s, wave, writer)
            render = load(path.with_suffix(".render"))
            require(render == dict(error=failure, export=verifier.render(row, rows, aliases)), "Export drift")
            if failure:
                calls[wave + "_failures"][failure] += 1
            if wave == "first":
                first = rows
                item["arms"][label] = dict(sentences=rows, sources=src)
            else:
                calls["both_valid"] += int(bool(first and rows))
                calls["identical_valid"] += int(bool(first) and first == rows)
                calls["identical_display"] += int(first == rows)
        if mapping is None:
            continue
        key = key_for(i, b, first, src)
        require(mapping[f"{i}/{b}/{s}"] == key, "Admission alias mismatch")
        path = RUN / "admit" / key
        seen = []

        def replay_ask(mode, folder, tag, prompt, payload, schema):
            rec = load(folder / (tag + ".json"))
            body = request_body(writer, mode, prompt, payload, schema)
            require(body == load(folder / (tag + ".body")), "Wrong admission payload")
            digest = sha256(line(body).encode()).hexdigest()
            require(rec["meta"]["request"] == digest == load(folder / (tag + ".start"))["request"],
                    "Admission request mismatch")
            seen.append(rec["meta"])
            return rec["result"]

        data = verifier.admit(row, aliases, src, first, path, ask=replay_ask)
        require(len(seen) <= 2 and data == load(path / "decision.json"), "Decision drift")
        called[key] = seen
        calls["logical_admission"].extend(seen)
        calls["initial_sentences"] += len(first)
        calls["remaining_sentences"] += len(data["post"])
        calls["initial_empty"] += int(not first)
        calls["remaining_empty"] += int(not data["post"])
        item["arms"][label + "_post"] = dict(sentences=data["post"], sources=src)


def audit():
    validate_freeze()
    _, writer, verifier = modules()
    settings = []
    for name in ("qwen", "gpt"):
        if (RUN / (name + ".json")).is_file():
            settings.extend(load(RUN / (name + ".json")))
    require(settings and settings == [s for s in SETTINGS if s in settings], "Model availability")
    admission = RUN / "admission.json"
    mapping = load(admission) if admission.exists() else None
    if mapping is not None:
        require(set(mapping) == {f"{i}/{b}/{s}" for i, b, s in tasks(settings)}, "Incomplete mapping")
    counts = {f"{b}_{s}": dict(first=[], repeat=[], logical_admission=[], first_failures=Counter(),
                                repeat_failures=Counter(), initial_sentences=0, remaining_sentences=0,
                                initial_empty=0, remaining_empty=0, both_valid=0, identical_valid=0,
                                identical_display=0) for s in settings for b in BUNDLES}
    called, items = {}, []
    for i, h in enumerate(blind.panel("M"), 1):
        item = dict(question=load(PLAN / str(i) / "B/render.json")["row"]["question"], arms={})
        require(blind.qhash(item["question"]) == h, "Unexpected question")
        for b in BUNDLES:
            replay(i, b, settings, writer, verifier, mapping, called, counts, item)
        items.append(item)
    totals = {wave: account([r for c in counts.values() for r in c[wave]])
              for wave in ("first", "repeat", "logical_admission")}
    totals["physical_admission"] = account([m for t in called.values() for m in t])
    totals["preflight"] = account([load(p)["meta"] for p in sorted((RUN / "probe").glob("*.json"))])
    for c in counts.values():
        for phase in ("first", "repeat", "logical_admission"):
            c[phase] = account(c[phase])
    return items, dict(settings=settings, admitted=mapping is not None, totals=totals, arms=counts,
                       distinct_admissions=len(called))


def finish(check):
    os.umask(0o077)
    items, costs = audit()
    arms = sorted(items[0]["arms"])
    seal(BASE / "accounting.json", costs, check)
    files = [MASK / "readers" / (s + ".jsonl") for s in blind.READERS]
    if check:
        manifest = load(MASK / "commitments.json")
        require(arms == manifest["arms"] and blind.file_hashes(files) == manifest["readers"],
                "Presentation drift")
    else:
        manifest = dict(**make(items, MASK), arms=arms)
        seal(MASK / "commitments.json", manifest)
    batches = blind.packets(files, blind.panel("M"))
    blind.stage1(MASK / "administration", batches, check, commitments=manifest["sealed"], arms=arms)
    print("Blind inventory", line(manifest))
    print("Accounting", line(costs["totals"]))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    finish(parser.parse_args().check)
