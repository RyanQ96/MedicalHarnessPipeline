"""Assemble one portable, read-only W16/W17 explorer from the original event logs."""

from base64 import b64encode
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import random
import subprocess

from scripts.w7_blind import packet
from scripts.w8_blind import score
from scripts.w9_support import material
from scripts.trace_windows import expansion_spans
from scripts.w16_page import build as w16_page
from scripts.w17_page import build as w17_page

ROOT = Path("docs/results")
WORK = Path("data/pipeline")
UI = Path("scripts/pipeline")
ARMS = {16: "ARBCD", 17: "ACDRB"}


def read(p):
    return json.loads(p.read_bytes())


def require(b, msg):
    if not b:
        raise ValueError(msg)


def pack(d):
    if not isinstance(d, str):
        d = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    return b64encode(gzip.compress(d.encode(), compresslevel=6, mtime=0)).decode()


def original(w, folder, checks, arm, qid):
    relative = f"run/{arm}/traces/{qid}.json"
    p = folder / relative
    if not p.exists():
        p = Path(f"data/w{w}") / relative
    raw = p.read_bytes()
    require(sha256(raw).hexdigest() == checks[f"data/w{w}/" + relative], relative)
    t = json.loads(raw)
    require(t["qid"] == qid, qid)
    return t


def answer_links(g, trace, arm, doc, key, votes, support):
    (alias,) = [a for a, names in key.items() if arm in names]
    remap = {sid: i for i, sid in enumerate(doc["answers"][alias], 1)}
    qid = g["qid"]
    decisions = []
    for r, digest in zip(trace["answer"], support["inputs"][arm][qid], strict=True):
        v = support["reviews"][digest]["result"]
        require(bool(r["spans"]) and all(i in trace["spans"] for i in r["spans"]), qid)
        a = material(trace, r)
        refs = list(dict.fromkeys(trace["spans"][i]["key"] for i in r["spans"]))
        require(len(refs) == len(a["excerpts"]), "Unmapped citation")
        decisions.append(
            dict(
                r,
                support=v["support"],
                reason=v["reason"],
                overreach=v["overreach"],
                contributes={k: v[f"r{i}_contributes"] for i, k in enumerate(refs, 1)},
            )
        )
    bundles = []
    for n in range(1, 5):
        v = votes[arm][str(int(qid[-2:])) + "." + str(n)]
        pairs = [
            [[remap[x] for x in group] for group in groups] for groups in v["groups"]
        ]
        require([bool(p) for p in pairs] == [v["first"], v["second"]], qid)
        bundles.append(pairs)
    return decisions, bundles


def evidence_stats(t, g):
    events = t["events"]
    first = next(e for e in events if e["stage"] == "select")
    draft = next(e for e in events if e["stage"] == "compose")
    initial = {k for k, d in t["docs"].items() if "0" in d.get("rounds", {})}
    exp = next(
        (e for e in events if e["stage"] == "retrieve" and e.get("round") == 1), {}
    )
    expanded = expansion_spans(events)
    read = {i for e in events if e["stage"] == "report_read" for i in e["sources"]}
    cited = {i for r in t["answer"] for i in r["spans"]}

    def flags(ids):
        return [set(n["source_span_ids"]) <= set(ids) for n in g["nuggets"]]

    return dict(
        start=len(initial),
        first=flags(first["spans"]),
        expanded=flags(expanded),
        expanded_size=len(expanded),
        reader=flags(read),
        cited=flags(cited),
        in_first=[n["source_pmid"] in initial for n in g["nuggets"]],
        initial_query=exp.get("queries", []),
        first_draft=[r["text"] for r in draft.get("answer", [])],
    )


def frozen_inputs(ts):
    a, r = ts["A"], ts["R"]

    def first(t):
        return [
            {k: v for k, v in e.items() if k not in ("usage", "seconds")}
            for e in t["events"][:3]
        ]

    def keys(t):
        return {k: d["rounds"]["0"] for k, d in t["docs"].items() if "0" in d["rounds"]}

    require(first(a) == first(r) and keys(a) == keys(r), "Changed initial retrieval")
    for i in a["events"][2]["spans"]:
        require(a["spans"][i] == r["spans"][i], "Initial evidence mismatch")
    require(r["answer"] == ts["B"]["answer"], "Changed audit result")


def case(w, i, g, ts, doc, key, votes, support, panels):
    if w == 17:
        frozen_inputs(ts)
    arms, spans, docs = {}, {}, {}
    for a, t in ts.items():
        ans, targets = answer_links(g, t, a, doc, key, votes, support)
        for k, sp in t["spans"].items():
            row = [sp["key"], sp["text"], sp["view"]]
            require(spans.setdefault(k, row) == row, "Different excerpts for " + k)
        for k, d in t["docs"].items():
            row = [d.get("title", ""), d.get("year")]
            if k not in docs or not docs[k][0]:
                docs[k] = row
        # Store exact event payloads once per shared prefix. Counts are logical totals per arm.
        parent = (
            ("R" if a == "B" else None)
            if w == 17 and a in "RB"
            else ("A" if a != "A" else None)
        )
        prefix = len(ts[parent]["events"]) if parent else 0
        if prefix:
            require(t["events"][:prefix] == ts[parent]["events"], g["qid"] + " " + a)
        arms[a] = dict(
            base=parent,
            events=t["events"][prefix:],
            final=ans,
            groups=targets,
            stats=evidence_stats(t, g),
            cost=t["cost"],
            rounds=[e["tag"] for e in t["rounds"]],
        )
    return dict(
        qid=g["qid"],
        question=g["question"],
        arms=arms,
        docs=docs,
        spans=spans,
        targets=[
            dict(
                text=n["text"],
                source=n["source_span"],
                lines=n["source_span_ids"],
                pmid=n["source_pmid"],
                reasons=[p[str(i)][j]["why"] for p in panels],
            )
            for j, n in enumerate(g["nuggets"])
        ],
        blind=doc["sentences"],
    )


def extract(w):
    folder = WORK / f"w{w}"
    folder.mkdir(parents=True, exist_ok=True)
    first = f"run/A/traces/W{w}_EXT_01.json"
    if not (folder / first).exists() and not (Path(f"data/w{w}") / first).exists():
        archive = Path(f"data/w{w}/run-traces.tar.zst")
        subprocess.run(
            [
                "tar",
                "--use-compress-program=zstd -q --long=27",
                "-xf",
                archive,
                "-C",
                folder,
                "--wildcards",
                "run/*/traces/*.json",
            ],
            check=True,
        )
    return folder


def prepare(w):
    d = ROOT / f"w{w}"
    folder = extract(w)
    checks = {
        p: k
        for k, p in (
            r.split()
            for r in (d / ("traces.sha256" if w == 16 else "outputs.sha256"))
            .read_text()
            .splitlines()
        )
    }
    gold = list(
        map(
            json.loads, Path(f"eval/w{w}_extension_gold.jsonl").read_text().splitlines()
        )
    )
    rng = random.Random(781342)
    panels = [read(d / (name + ".json")) for name in ("first", "second")]
    key, votes, support, summary = [
        read(d / (k + ".json")) for k in ("key", "votes", "support", "summary")
    ]
    packets, counts, combined = {}, Counter(), {}
    for i, g in enumerate(gold, 1):
        ts = {a: original(w, folder, checks, a, g["qid"]) for a in ARMS[w]}
        doc, mapping = packet(g, ts, rng, allow_empty=True)
        require(mapping == key[str(i)], "Blind mapping differs")
        packets[str(i)] = doc, mapping
        data = case(w, i, g, ts, doc, mapping, votes, support, panels)
        for a, t in ts.items():
            measured = next(row[a] for row in summary["rows"] if row["qid"] == g["qid"])
            arm = data["arms"][a]
            n = sum(all(x) for x in arm["groups"])
            good = sum(r["support"] == "full" for r in arm["final"])
            require(
                (n, good, len(arm["final"]))
                == (measured["both"], measured["supported"], measured["sentences"]),
                g["qid"],
            )
            counts.update(r["stage"] for r in t["events"])
        combined[f"{w}-{i}"] = pack(data)
    require(score(gold, packets, *panels) == votes, "Stale votes")
    print(
        w,
        len(combined),
        sum(counts.values()),
        sum(map(len, combined.values())),
        flush=True,
    )
    (WORK / f"pack{w}.json").write_text(json.dumps(combined))


def assemble():
    from scripts.pipeline_prompts import library

    text = (UI / "index.html").read_text()
    text = text.replace("<!--STYLE-->", (UI / "style.css").read_text())
    js = "\n".join(
        (UI / f"{name}.js").read_text()
        for name in ("app", "details", "synthesis", "story", "overview", "explore")
    )
    require("</script" not in js.lower(), "Unexpected inline script delimiter")
    text = text.replace("<!--APP-->", js)
    content = {**read(WORK / "pack16.json"), **read(WORK / "pack17.json")}
    content.update(
        old16=pack(w16_page()), old17=pack(w17_page()), prompts=pack(library())
    )
    require(len(content) == 27, "Missing questions")
    text = text.replace("<!--DATA-->", json.dumps(content, separators=(",", ":")))
    out = WORK / "MedHarness-W16-W17.html"
    out.write_text(text)
    print(out, len(text))


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=["all", "data", "ui"], default="all")
    args = p.parse_args()
    if args.mode != "ui":
        for version in (16, 17):
            prepare(version)
    if args.mode != "data":
        assemble()
