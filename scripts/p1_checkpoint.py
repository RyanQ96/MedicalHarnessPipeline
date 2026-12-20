"""Build the P1 terminal checkpoint from the retired W16 arm A, entirely offline."""
from argparse import ArgumentParser
from collections import Counter
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import re
import tarfile
import unicodedata

from medharness import export, hybrid_preserve as policy
from medharness.pipeline import State
from scripts.hybrid_checkpoint import CONFIG, _require, encoded, reconstruct

RESULTS = Path("docs/results/w16")
P0 = Path("data/hybrid/checkpoint/paths.jsonl")


def hashes(file):
    return {name: value for value, name in (line.split() for line in file.read_text().splitlines())}


def checked_bytes(path, expected):
    raw = path.read_bytes()
    _require(expected, sha256(raw).hexdigest(), str(path))
    return raw


def traces(w16, names):
    """Read only regular A members into memory. Never extract to disk."""
    import zstandard

    remaining = dict(names)
    with (w16 / "run-traces.tar.zst").open("rb") as src, \
            zstandard.ZstdDecompressor().stream_reader(src) as reader, \
            tarfile.open(fileobj=reader, mode="r|") as archive:
        for member in archive:
            if not member.name.startswith("run/A/traces/"):
                continue
            if member.name not in remaining or not member.isfile() or member.size > 32 << 20:
                raise ValueError("Unexpected archive member")
            raw = archive.extractfile(member).read()
            _require(remaining.pop(member.name), sha256(raw).hexdigest(), member.name)
            trace = json.loads(raw)
            _require(Path(member.name).stem, trace["qid"], "trace qid")
            yield trace
    _require({}, remaining, "missing traces")


def replay(trace):
    """Only allow a current date veto in place of an archived negative contrast check.

    Verify the entire replay including the veto reason and all later events. Preserve
    the archived cost. Request digests cover the replay, excluding the skipped check.
    """
    try:
        return reconstruct(trace), False
    except ValueError as exc:
        events = list(trace["events"])
        for i, e in enumerate(events):
            if (e["stage"] == "contrast_check" and not e["error"]
                    and e["response"].get("supported") is False
                    and str(exc) == f"Replay mismatch at {trace['qid']} #{i+1} contrast_check"):
                events[i] = dict(stage="contrast_veto", seconds=e["seconds"], usage=None,
                                 reason="unresolved_report_year")
                row = reconstruct(dict(trace, events=events))
                row["cost"] = State("", "", events=trace["events"]).cost()
                return row, True
        raise


def verify(trace, row, published):
    _require(trace["answer"], row["answer"], "terminal answer")
    _require(trace["cost"], row["cost"], "archive cost")
    state = State(row["qid"], row["question"], docs=trace["docs"], spans=trace["spans"],
                  answer=row["answer"])
    meta = published["metadata"]
    _require(published, export.render(state, meta["team_id"], meta["submission_id"]), "export")
    state.answer = list(row["candidates"].values())
    _require([], export.verbatim_issues(state), "candidate excerpts")
    checked = []
    for e in trace["events"][:row["counters"]["before"]]:
        if e["stage"] not in ("report_check", "study_check") or not e["accepted"]:
            continue
        if e["error"] or e["flags"] or e["response"]["supported"] is not True:
            raise ValueError("Invalid prior acceptance")
        spans = e["candidate"]["spans"]
        _require({e["key"]}, {state.spans[i]["key"] for i in spans}, "paper")
        checked.append(e["candidate"])
    _require([cid for cid, r in row["candidates"].items() if r in checked], row["checked"],
             "prior check text and ordered spans")


def text_overlap(a, b):
    def normalize(s):
        return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", s).casefold()))

    left, right = set(map(normalize, a)), set(map(normalize, b))
    near = 0
    best = 0.0
    for x in sorted(left):
        for y in sorted(right):
            if x == y:
                continue
            u, v = set(x.split()), set(y.split())
            similarity = len(u & v) / len(u | v)
            best = max(best, similarity)
            near += similarity >= .8 or SequenceMatcher(None, x, y, autojunk=False).ratio() >= .9
    return dict(p1=len(left), p0=len(right), exact=len(a & b), normalized=len(left & right),
                near_pairs=near, max_nonidentical_jaccard=round(best, 4))


def overlap(rows, prior):
    docs, earlier = ({k: d for r in panel for k, d in r["docs"].items()} for panel in (rows, prior))
    common = {}
    for field in ("pmid", "pmcid", "doi"):
        a, b = ({str(d[field]).casefold().strip() for d in panel.values() if d.get(field)}
                for panel in (docs, earlier))
        common[field] = len(a & b)
    return dict(qids=len({r["qid"] for r in rows} & {r["qid"] for r in prior}),
                questions=text_overlap({r["question"] for r in rows}, {r["question"] for r in prior}),
                checkpoint_articles=dict(p1=len(docs), p0=len(earlier), keys=len(docs.keys() & earlier.keys()),
                                         **common),
                titles=text_overlap({d["title"] for d in docs.values()}, {d["title"] for d in earlier.values()}),
                near_rule="NFKC casefold word tokens, distinct normalized texts, token Jaccard >= .80 "
                          "or character SequenceMatcher >= .90")


def build(w16):
    p0_hash = hashes(RESULTS.parent / "hybrid/freeze.sha256")[str(P0)]
    prior = list(map(json.loads, checked_bytes(P0, p0_hash).splitlines()))
    for manifest in ("traces.sha256", "answers.sha256"):
        _require((RESULTS / manifest).read_bytes(), (w16 / manifest).read_bytes(), manifest)
    config_hash = hashes(RESULTS / "baseline.sha256")[CONFIG]
    checked_bytes(Path(CONFIG), config_hash)
    q_hash = json.loads((RESULTS / "cohort.json").read_bytes())["sha256"]["questions.jsonl"]
    a_hash = hashes(RESULTS / "answers.sha256")["data/w16/run/A/answers.jsonl"]
    questions = list(map(json.loads, checked_bytes(w16 / "locked/questions.jsonl", q_hash).splitlines()))
    published = list(map(json.loads, checked_bytes(w16 / "run/A/answers.jsonl", a_hash).splitlines()))
    ids = [q["info_need_id"] for q in questions]
    _require(12, len(set(ids)), "cohort size")
    _require(ids, [a["metadata"]["info_need_id"] for a in published], "published order")
    names = {k.removeprefix("data/w16/"): v for k, v in hashes(RESULTS / "traces.sha256").items()
             if k.startswith("data/w16/run/A/traces/")}
    _require({f"run/A/traces/{qid}.json" for qid in ids}, set(names), "complete A panel")
    rows, changes = {}, []
    for trace in traces(w16, names):
        qid = trace["qid"]
        i = ids.index(qid)
        _require(questions[i]["info_need"], trace["question"], "question")
        row, changed = replay(trace)
        verify(trace, row, published[i])
        if changed:
            changes.append(qid)
        rows[qid] = dict(cohort="w16", arm="A", **row)
    panel = [rows[qid] for qid in ids]
    data = b"".join(encoded(r) + b"\n" for r in panel)
    menus = [policy.inspect(r)[0] for r in panel]
    totals = {key: sum(len(r[key]) for r in panel)
              for key in ("candidates", "checked", "eligible", "selected", "blocked", "prior_reviewed", "answer")}
    provenance = Counter(policy.provenance(r, cid) for r, menu in zip(panel, menus, strict=True) for cid in menu)
    audit = dict(sha256=sha256(data).hexdigest(), totals=dict(paths=len(panel), **totals),
                 options=dict(total=sum(map(len, menus)), histogram=Counter(map(len, menus)), provenance=provenance),
                 archived_negative_contrast_check_replayed_as_date_veto=sorted(changes),
                 source_sha256=dict(config=config_hash, questions=q_hash, answers=a_hash, traces=names, p0=p0_hash),
                 overlap=overlap(panel, prior))
    return data, audit


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True, help="W16 directory containing run-traces.tar.zst")
    p.add_argument("--out", type=Path, default=Path("data/p1/checkpoint"))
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
    print(json.dumps(audit))


if __name__ == "__main__":
    main()
