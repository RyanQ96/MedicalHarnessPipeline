"""Extract the archived W14 B2 terminal control and its immutable source links.

Historical gate decisions are data. Only deterministic invariants are checked,
without replaying model calls or applying current date or composition policies.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tarfile

from medharness import export, scope_synthesis as ss
from medharness.pipeline import State
from scripts.hybrid_checkpoint import _article_inputs, _flagged, _require, encoded
from scripts.p1_checkpoint import checked_bytes, hashes, overlap, verify

RESULTS = Path("docs/results/w14")
PREFIX = "run/B2/traces/"


def traces(root, names):
    import zstandard

    remaining = dict(names)
    with (root / "run-traces.tar.zst").open("rb") as src, \
            zstandard.ZstdDecompressor().stream_reader(src) as reader, \
            tarfile.open(fileobj=reader, mode="r|") as archive:
        for m in archive:
            if not m.name.startswith(PREFIX):
                continue
            if m.name not in remaining or not m.isfile() or m.size > 32 << 20:
                raise ValueError("Unexpected archive member")
            raw = archive.extractfile(m).read()
            _require(remaining.pop(m.name), sha256(raw).hexdigest(), m.name)
            trace = json.loads(raw)
            _require(Path(m.name).stem, trace["qid"], "trace identity")
            yield trace
    _require({}, remaining, "missing traces")


def anchor_ids(row):
    """An answer position must resolve to one checked, selected, single-paper record."""
    result = []
    for i, sentence in enumerate(row["answer"]):
        matches = [k for k, r in row["candidates"].items() if r == sentence]
        cid = matches[0] if len(matches) == 1 else None
        if (i >= len(row["selected"]) or cid != row["selected"][i] or cid not in row["eligible"]
                or cid not in row["checked"] or cid in row["blocked"] or cid in row["prior_reviewed"]
                or len({row["spans"][s]["key"] for s in sentence["spans"]}) != 1):
            cid = None
        result.append(cid)
    return result


def extract(trace, limit):
    events = trace["events"]
    cut = next(i for i, e in enumerate(events) if e["stage"] == "scope_review")
    prior, tail = events[:cut], events[cut:]
    ev = {e["stage"]: e for e in tail}
    expected = ["scope_review", "scope_pool", "scope_pick", "scope_revision", "scope_appeal",
                "contrast", "contrast_check", "scope_merge"]
    _require([k for k in expected if k in ev], [e["stage"] for e in tail], "gate order")
    if any(e.get("error") for e in tail):
        raise ValueError("Archived gate error")
    pool, merge = ev["scope_pool"], ev["scope_merge"]
    candidates, eligible = pool["candidates"], pool["eligible"]
    origins, accepted, nodes = [], [], {}
    for e in prior:
        if e["stage"] in ("study_merge", "report_merge"):
            origins.extend(e["answer"])
        if e["stage"] in ("report_check", "study_check") and e["accepted"]:
            accepted.append(e["candidate"])
        if e["stage"] == "study_map":
            nodes[e["key"]] = e
    if not all(r in origins or r in accepted for r in candidates.values()):
        raise ValueError("Candidate lacks pre-review provenance")
    checked = [cid for cid, r in candidates.items() if r in accepted]
    selection, = [e for e in prior if e["stage"] == "scope_selection"]
    _require(selection["papers"], pool["new_reports"], "pool reports")
    review = ev["scope_review"]["response"]
    _require(pool["facets"], ss.clean_facets(review, candidates), "facet admission")
    admitted = {cid for f in pool["facets"] for cid in f["ids"]}
    _require(eligible, [cid for cid in candidates if cid in admitted], "ordered eligibility")
    proposed = ss.preserve(ev["scope_pick"]["response"]["ids"], pool["facets"], eligible, limit)
    flagged = _flagged(ev["scope_revision"]) & set(proposed)
    _require(bool(flagged), "scope_appeal" in ev, "appeal trigger")
    veto = flagged & _flagged(ev["scope_appeal"]) if flagged else set()
    selected = merge["selected"]
    _require(selected, [cid for cid in proposed if cid not in veto], "selection after appeal")
    _require(("G", False), (merge["view"], merge["fallback"]), "archived control")
    answer = [candidates[cid] for cid in selected]
    relation = None
    if "contrast_check" in ev and ev["contrast_check"]["response"]["supported"] is True:
        contrast = ev["contrast"]["response"]
        left, right = contrast["left"], contrast["right"]
        if left == right or not {left, right} <= set(selected):
            raise ValueError("Invalid contrast endpoints")
        ids = candidates[left]["spans"] + candidates[right]["spans"]
        relation = dict(text=contrast["text"].strip(), spans=list(dict.fromkeys(ids)))
        answer.append(relation)
    _require(merge["relation"], relation, "contrast")
    _require(merge["answer"], answer, "terminal merge")
    if len(answer) > limit or len(set(selected)) != len(selected):
        raise ValueError("Invalid terminal selection")
    s = State(trace["qid"], trace["question"], docs=trace["docs"], spans=trace["spans"],
              answer=answer, events=events)
    if export.verbatim_issues(s):
        raise ValueError("Invalid answer excerpt")
    docs, spans = _article_inputs(s, [*candidates.values(), *answer])
    metadata = {k: ss.metadata(s, k, nodes) for r in candidates.values() for k in ss.keys(s, r)}
    row = dict(cohort="w14", arm="B2", qid=s.qid, question=s.question, candidates=candidates,
               eligible=eligible, checked=checked, facets=review["facets"], selected=selected, answer=answer,
               blocked=[cid for cid in candidates if cid in veto], prior_reviewed=[], max_sentences=limit,
               docs=docs, spans=spans, metadata=metadata, cost=s.cost(), requests=[],
               counters=dict(before=cut, replayed=0, final_rows=len(answer), fallback=False, prior_rows=len(answer)))
    row["anchor_ids"] = anchor_ids(row)
    return row


def compare(rows, experiment, name):
    path = Path("data") / experiment / "checkpoint/paths.jsonl"
    digest = hashes(RESULTS.parent / experiment / "freeze.sha256")[str(path)]
    prior = list(map(json.loads, checked_bytes(path, digest).splitlines()))
    report = overlap(rows, prior)
    for key in ("questions", "checkpoint_articles", "titles"):
        left, right = report[key].pop("p1"), report[key].pop("p0")
        report[key].update({"p2": left, name: right})
    return dict(sha256=digest, **report)


def build(root):
    for file in ("answers.sha256", "trace-digests.sha256", "freeze.sha256"):
        _require((RESULTS / file).read_bytes(), (root / file).read_bytes(), file)
    files = {k.removeprefix("data/w14/"): v for k, v in hashes(RESULTS / "answers.sha256").items()}
    names = {k: v for k, v in hashes(RESULTS / "trace-digests.sha256").items() if k.startswith(PREFIX)}
    _require(names, {k: v for k, v in files.items() if k.startswith(PREFIX)}, "trace manifests")
    manifest = json.loads(checked_bytes(root / "run/B2/manifest.json", files["run/B2/manifest.json"]))
    _require(("B2", 18, []), (manifest["arm"], manifest["n"], manifest["errors"]), "B2 manifest")
    limit = manifest["config"]["focus"]["max_sentences"]
    _require(10, limit, "sentence budget")
    questions = checked_bytes(root / "locked/questions.jsonl", manifest["inputs"])
    answers = checked_bytes(root / "run/B2/answers.jsonl", files["run/B2/answers.jsonl"])
    records = list(map(json.loads, questions.splitlines()))
    ids = [q["info_need_id"] for q in records]
    _require(18, len(ids), "panel size")
    _require(18, len(set(ids)), "unique ids")
    published = list(map(json.loads, answers.splitlines()))
    _require(ids, [r["metadata"]["info_need_id"] for r in published], "answer order")
    _require({PREFIX + qid + ".json" for qid in ids}, set(names), "complete B2 archive")
    paths = {}
    for t in traces(root, names):
        i = ids.index(t["qid"])
        _require(records[i]["info_need"], t["question"], "question text")
        row = extract(t, limit)
        verify(t, row, published[i])
        paths[t["qid"]] = row
    rows = [paths[qid] for qid in ids]
    data = b"".join(encoded(r) + b"\n" for r in rows)
    sources = hashes(RESULTS / "freeze.sha256")
    tracked = ["medharness/" + f + ".py" for f in ("pipeline", "question_scope", "report_reader",
               "scope_selection", "scope_synthesis", "study_binding")] + ["scripts/w14_run.py", "configs/w12_candidate.toml"]
    drift = {f: dict(archive=sources[f], current=sha256(Path(f).read_bytes()).hexdigest()) for f in tracked}
    counts = Counter(sum(bool(k) for k in row["anchor_ids"]) for row in rows)
    lines = [sid for r in rows for cid in r["anchor_ids"] if cid
             for sid in r["candidates"][cid]["spans"] if r["spans"][sid]["view"] != "title"]
    totals = {key: sum(len(r[key]) for r in rows)
              for key in ("candidates", "eligible", "checked", "selected", "blocked", "answer")}
    audit = dict(sha256=sha256(data).hexdigest(), mode="archived decisions, no model replay",
                 totals=dict(paths=len(rows), **totals, anchors=sum(k*n for k, n in counts.items()),
                             anchors_per_path=counts, non_title_lines=len(lines), distinct_non_title_lines=len(set(lines))),
                 source_sha256=dict(questions=manifest["inputs"], manifest=files["run/B2/manifest.json"],
                                    answers=files["run/B2/answers.jsonl"], traces=names),
                 source_drift={f: v for f, v in drift.items() if v["archive"] != v["current"]},
                 overlap=dict(p0=compare(rows, "hybrid", "p0"), p1=compare(rows, "p1", "p1")))
    return data, audit


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True, help="W14 directory containing run-traces.tar.zst")
    p.add_argument("--out", type=Path, default=Path("data/p2/checkpoint"))
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    data, audit = build(args.archive)
    for name, content in (("paths.jsonl", data), ("audit.json", encoded(audit) + b"\n")):
        target = args.out / name
        if args.check or target.exists():
            _require(content, target.read_bytes(), name)
        else:
            args.out.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(content)
    print(json.dumps({k: audit[k] for k in ("sha256", "totals", "overlap")}))


if __name__ == "__main__":
    main()
