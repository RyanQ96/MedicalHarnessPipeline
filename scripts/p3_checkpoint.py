"""Freeze all retired W12 G paths and the original ordered, accepted comparisons."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tarfile

from medharness import export
from medharness.pipeline import State
from scripts.hybrid_checkpoint import _require, encoded
from scripts.p1_checkpoint import checked_bytes, hashes, overlap, verify
from scripts.p2_checkpoint import extract as extract_graph_control

RESULTS = Path("docs/results/w12")
PREFIX = "run/G/traces/"


def traces(root, names):
    import zstandard

    remaining = dict(names)
    with (root / "run-traces.tar.zst").open("rb") as src, \
            zstandard.ZstdDecompressor().stream_reader(src) as stream, \
            tarfile.open(fileobj=stream, mode="r|") as archive:
        for m in archive:
            if not m.name.startswith(PREFIX):
                continue
            if m.name not in remaining or not m.isfile() or m.size > 32 << 20:
                raise ValueError("Unexpected G trace")
            raw = archive.extractfile(m).read()
            _require(remaining.pop(m.name), sha256(raw).hexdigest(), m.name)
            trace = json.loads(raw)
            _require(Path(m.name).stem, trace["qid"], "trace identity")
            yield trace
    _require({}, remaining, "missing G traces")


def evidence(row, expanded=False):
    """Left and right IDs in archived endpoint order. Expand only within each PMID."""
    spans, candidates = row["spans"], row["candidates"]
    sides, pmids = [], set()
    for cid in row["pair"] or []:
        ids = list(candidates[cid]["spans"])
        key, = {spans[i]["key"] for i in ids}
        if row["docs"][key]["pmid"] != key or key in pmids:
            raise ValueError("Expected distinct, bound endpoint PMIDs")
        pmids.add(key)
        if expanded:
            for atom in row["selected"]:
                other = candidates[atom]["spans"]
                if {spans[i]["key"] for i in other} == {key}:
                    for sid in other:
                        if sid not in ids and spans[sid]["view"] != "title":
                            ids.append(sid)
        sides.append(ids)
    return sides


def pair(row, events):
    merge = events["scope_merge"]
    if merge["relation"] is None:
        return None
    _require(True, events["contrast_check"]["response"]["supported"], "accepted comparison")
    raw = events["contrast"]["response"]
    endpoints = [raw["left"], raw["right"]]
    _require(row["answer"][-1], merge["relation"], "terminal comparison")
    earlier = row["answer"][:-1]
    for cid in endpoints:
        if cid not in row["selected"] or cid not in row["eligible"] or cid in row["blocked"]:
            raise ValueError("Unselected or blocked comparison endpoint")
        atom = row["candidates"][cid]
        _require(1, earlier.count(atom), "unique endpoint")
        _require(atom, earlier[row["selected"].index(cid)], "endpoint order")
    left, right = evidence(dict(row, pair=endpoints))
    _require(dict(text=raw["text"].strip(), spans=list(dict.fromkeys(left + right))),
             row["answer"][-1], "comparison citations")
    return endpoints


def render_bytes(row, answer):
    state = State(row["qid"], row["question"], docs=row["docs"], spans=row["spans"], answer=answer)
    rendered = export.render(state, **row["export_metadata"])
    return (json.dumps(rendered, ensure_ascii=False) + "\n").encode()


def extract(trace, published_bytes, limit):
    # Both G archives have the same gate schema. Use the same historical checks.
    row = extract_graph_control(trace, limit)
    published = json.loads(published_bytes)
    verify(trace, row, published)
    metadata = {k: published["metadata"][k] for k in ("team_id", "submission_id")}
    row.update(cohort="w12", arm="G", export_metadata=metadata,
               pair=pair(row, {e["stage"]: e for e in trace["events"]}))
    _require(published_bytes, render_bytes(row, row["answer"]), "archived export bytes")
    if row["pair"]:
        left, right = evidence(row, expanded=True)
        answer = row["answer"][:-1] + [dict(row["answer"][-1], spans=left + right)]
        _require(published_bytes, render_bytes(row, answer), "unchanged export with expanded citations")
    return row


def compare(rows, name, panel):
    path = Path("data") / panel / "checkpoint/paths.jsonl"
    digest = hashes(RESULTS.parent / panel / "freeze.sha256")[str(path)]
    prior = list(map(json.loads, checked_bytes(path, digest).splitlines()))
    report = overlap(rows, prior)
    for key in ("questions", "checkpoint_articles", "titles"):
        left, right = report[key].pop("p1"), report[key].pop("p0")
        report[key].update({"p3": left, name: right})
    return dict(sha256=digest, **report)


def build(root):
    for name in ("answers.sha256", "trace-digests.sha256"):
        _require((RESULTS / name).read_bytes(), (root / name).read_bytes(), name)
    names = {k: v for k, v in hashes(RESULTS / "trace-digests.sha256").items() if k.startswith(PREFIX)}
    files = hashes(RESULTS / "answers.sha256")
    manifest = json.loads(checked_bytes(root / "run/G/manifest.json", files["run/G/manifest.json"]))
    _require(("G", 18, []), (manifest["arm"], manifest["n"], manifest["errors"]), "G manifest")
    limit = manifest["config"]["focus"]["max_sentences"]
    _require(10, limit, "sentence budget")
    questions = checked_bytes(root / "locked/questions.jsonl", manifest["inputs"])
    records = list(map(json.loads, questions.splitlines()))
    ids = [q["info_need_id"] for q in records]
    answers = checked_bytes(root / "run/G/answers.jsonl", files["run/G/answers.jsonl"]).splitlines(keepends=True)
    _require((18, 18), (len(ids), len(set(ids))), "complete cohort")
    _require(ids, [json.loads(b)["metadata"]["info_need_id"] for b in answers], "export order")
    _require({PREFIX + qid + ".json" for qid in ids}, set(names), "complete G traces")
    paths = {}
    for trace in traces(root, names):
        i = ids.index(trace["qid"])
        _require(records[i]["info_need"], trace["question"], "question")
        paths[ids[i]] = extract(trace, answers[i], limit)
    rows = [paths[qid] for qid in ids]
    data = b"".join(encoded(r) + b"\n" for r in rows)
    sources = hashes(RESULTS / "variants.sha256")
    tracked = ["medharness/" + f + ".py" for f in ("export", "pipeline", "question_scope", "report_reader",
               "scope_selection", "scope_synthesis", "study_binding")] + ["scripts/w12_run.py", "configs/w11_candidate.toml"]
    drift = {f: dict(archive=sources[f], current=sha256(Path(f).read_bytes()).hexdigest()) for f in tracked}
    additions = {}
    totals = Counter(paths=len(rows))
    for r in rows:
        totals.update({k: len(r[k]) for k in ("candidates", "eligible", "selected", "checked", "blocked", "answer")})
        if r["pair"]:
            normal, expanded = evidence(r), evidence(r, True)
            additions[r["qid"]] = [len(b) - len(a) for a, b in zip(normal, expanded, strict=True)]
            totals.update(pairs=1, checked_endpoints=sum(cid in r["checked"] for cid in r["pair"]),
                          original_ids=sum(map(len, normal)), extra_non_title=sum(additions[r["qid"]]),
                          expanded_pairs=any(additions[r["qid"]]))
    audit = dict(sha256=sha256(data).hexdigest(), mode="archived G decisions, no model replay",
                 totals=totals, additional_non_title_ids_left_right=additions,
                 source_sha256=dict(questions=manifest["inputs"], manifest=files["run/G/manifest.json"],
                                    answers=files["run/G/answers.jsonl"], traces=names),
                 source_drift={f: v for f, v in drift.items() if v["archive"] != v["current"]},
                 overlap={k: compare(rows, k, p) for k, p in (("p0", "hybrid"), ("p1", "p1"), ("p2", "p2"))})
    return data, audit


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True, help="W12 directory containing run-traces.tar.zst")
    p.add_argument("--out", type=Path, default=Path("data/p3/checkpoint"))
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
