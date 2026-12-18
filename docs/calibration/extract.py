"""Rebuild the targeted, retired W11 calibration sample from verified archives (offline)."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
from medharness.cli import load_config
from medharness.evaluate import digest
from scripts.w7_eval import SUPPORT, LABELS
from scripts.w9_support import material

# Positions in the frozen dashboard, one-based. These are diagnostics, not a random sample.
GATES = [(1, 1), (4, 1), (5, 1), (6, 2), (7, 1), (8, 2), (12, 5), (14, 2)]
CITATIONS = [(2, 2), (3, 1), (5, 3), (7, 4), (9, 1), (9, 2), (13, 2), (15, 3)]
TARGETS = [(1, 2), (2, 3), (3, 2), (5, 1), (8, 1), (12, 3), (14, 2), (15, 1)]
SCOPES = [(1, 2), (5, 3), (9, 1), (10, 4), (8, 2), (14, 1)]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def records(archive, numbers):
    index = (ROOT / "docs/results/w11/trace-digests.sha256").read_text()
    expected = {name: h for h, name in map(str.split, index.splitlines())}
    wanted = {f"run/D/traces/W11_EXT_{n:02}.json": n for n in numbers}
    with subprocess.Popen(
        ["zstd", "-dc", str(archive)], stdout=subprocess.PIPE
    ) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as bundle:
            for entry in bundle:
                if entry.name not in wanted:
                    continue
                require(entry.isfile() and entry.size < 80_000_000, entry.name)
                raw = bundle.extractfile(entry).read()
                require(sha(raw) == expected[entry.name], entry.name)
                yield wanted.pop(entry.name), json.loads(raw), sha(raw)
        proc.stdout.read()
        require(not wanted and not proc.wait(), "Missing or damaged archive")


def build(run):
    snap = (ROOT / "docs/dashboard/src/w11.json").read_bytes()
    questions = json.loads(snap)["questions"]
    support = json.loads((run / "support.json").read_text())
    cfg = load_config(str(ROOT / "configs/judge_v2.toml"))["llm"]
    require(
        len(questions) == 24
        and len(support["reviews"]) == 98
        and cfg["model"] == support["model"],
        "Wrong study",
    )
    cases = []
    numbers = {n for n, j in GATES + CITATIONS + TARGETS + SCOPES}
    for n, t, trace_sha in records(run / "run-traces.tar.zst", numbers):
        q = questions[n - 1]
        arm = q["arms"]["D"]
        require(
            t["qid"] == q["id"] and q["question"] == t["question"], "Question drift"
        )
        require(
            [{"text": x["text"], "spans": x["refs"]} for x in arm["answer"]]
            == t["answer"],
            "Answer drift",
        )

        def add(kind, ix, public, label, reason, source):
            packet = dict(task=kind, **public)
            ident = digest(["w11-pilot-v1", packet])[:24]
            cases.append(
                dict(
                    item=dict(id=ident, **packet),
                    key=dict(
                        question=q["id"],
                        arm="D",
                        position=ix,
                        source=source,
                        trace=trace_sha,
                        label=label,
                        reason=reason,
                    ),
                )
            )

        def lines(row):
            return [t["spans"][sid]["text"] for sid in row["spans"]]

        for k, j in GATES:
            if k != n:
                continue
            g = q["graph"]["claims"][j - 1]
            event = next(
                e
                for e in t["events"]
                if e["stage"] == "study_check"
                and e["candidate"] == dict(text=g["text"], spans=g["refs"])
                and e["repair"] == g["status"].startswith("Correction")
            )
            require(
                event["accepted"] == ("Verified" in g["status"]) and not event["error"],
                "Gate mismatch",
            )
            ids = event["result_ids"]
            order = [i for i in g["refs"] if i not in ids] + ids
            reason = ", ".join(event["flags"]) or event["response"]["reason"]
            gate = "Rule" if event["flags"] else event["usage"]["model"]
            add(
                "gate",
                j,
                dict(
                    text=g["text"], excerpts=[t["spans"][sid]["text"] for sid in order]
                ),
                "Accept" if event["accepted"] else "Reject",
                reason,
                gate + " · " + event["candidate_id"],
            )
        for k, j in CITATIONS:
            if k != n:
                continue
            payload = material(t, t["answer"][j - 1])
            require(len(payload["excerpts"]) == 1, "Expected one paper")
            code = digest([cfg, SUPPORT, LABELS, payload])
            require(code == support["inputs"]["D"][q["id"]][j - 1], "Judge input drift")
            result = support["reviews"][code]["result"]
            add(
                "support",
                j,
                dict(text=payload["sentence"], excerpts=payload["excerpts"]["r1"]),
                result["support"].title(),
                result["reason"],
                support["model"] + " · " + code[:12],
            )
        for k, j in TARGETS:
            if k != n:
                continue
            count = arm["votes"][j - 1]
            papers = {}
            sentences = []
            for row in t["answer"]:
                excerpts = []
                for sid in row["spans"]:
                    span = t["spans"][sid]
                    paper = papers.setdefault(span["key"], len(papers) + 1)
                    excerpts.append(f"[Paper {paper}] {span['text']}")
                sentences.append(dict(text=row["text"], excerpts=excerpts))
            add(
                "coverage",
                j,
                dict(
                    question=q["question"],
                    text=q["targets"][j - 1],
                    sentences=sentences,
                ),
                "Covered" if count == 2 else "Not covered",
                f"{count}/2 readers credited the target. Both required.",
                "Paired AI review · target",
            )
        for k, j in SCOPES:
            if k != n:
                continue
            row = t["answer"][j - 1]
            papers = {t["spans"][sid]["key"] for sid in row["spans"]}
            require(len(papers) == 1, "Mixed reports")
            pmid = papers.pop()
            doc = t["docs"][pmid]
            require(doc["year"] and doc["title"], "Missing scope metadata")
            add(
                "scope",
                j,
                dict(
                    question=q["question"],
                    text=row["text"],
                    excerpts=lines(row),
                    report=dict(title=doc["title"], year=doc["year"], pmid=pmid),
                ),
                None,
                "No independent scope verdict was recorded in W11. Do not score this as a judge disagreement.",
                "Scope annotation",
            )
    require(
        len(cases) == len({c["item"]["id"] for c in cases}) == 30,
        "Incomplete or duplicate sample",
    )
    cases.sort(
        key=lambda c: (c["item"]["task"] in {"scope", "coverage"}, c["item"]["id"])
    )
    return dict(study="W11 · clinical pilot", snapshot=sha(snap), cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Archived data/w11 directory")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    target = HERE / "pilot.json"
    content = json.dumps(build(args.run), indent=2, ensure_ascii=False) + "\n"
    if args.check:
        require(target.read_text() == content, "Pilot changed")
    else:
        target.write_text(content)
    print("Verified 30 W11 review items:", sha(content.encode()))
