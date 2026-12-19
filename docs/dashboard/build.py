"""Build or verify the offline SPARK dashboard, using only the Python standard library.

The checked-in HTML carries the last validated snapshot. No local run tree is
required to edit the UI. To replace just the recorded W6 traces, supply --run.
A new experiment must get a new evaluation and evidence audit first.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

if __package__:
    from . import notebooks, rounds
else:
    import notebooks
    import rounds

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
PAGE = HERE / "index.html"
START = '<script type="application/json" id="data">'
STUDIES = ("w9", "w10", "w11")
JS = (
    "overview",
    "examples",
    "diagram",
    "work",
    "audit",
    "run",
    "execution",
    "paired",
    *STUDIES,
    "rounds",
    "notebooks",
    "library",
    "routes",
)


def require(ok, why):
    if not ok:
        raise ValueError(why)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def embedded(path=PAGE):
    html = path.read_text(encoding="utf-8")
    return json.loads(html.split(START, 1)[1].split("</script>", 1)[0])


def group_events(events):
    """Each log entry belongs to one row. Reranker time is nested, never added twice."""
    picks = Counter()
    result = {}
    after_write = after_readback = False
    for i, event in enumerate(events):
        stage = event["stage"]
        picks[stage] += 1
        after_write |= stage == "focus_write"
        after_readback |= stage == "readback"
        if stage == "retrieve":
            key = ("initial", "hybrid", "focus")[event["round"]]
        elif stage == "select":
            key = ("first", "protected", "window")[picks[stage] - 1]
        elif stage == "compose":
            key = "final" if "selected" in event else "draft"
        elif stage == "intervals":
            key = "interval2" if after_write else "interval1"
        elif stage == "action":
            key = "expand"
        elif stage == "result_memory":
            key = "supplement" if after_write else "memory"
        elif stage in ("locate_result", "check_sentence"):
            key = ("locate" if stage == "locate_result" else "verify") + (
                "2" if after_readback else "1"
            )
        else:
            key = stage
        result.setdefault(key, []).append(i)
    return result


def pack_question(run, q, exported, score):
    qid = q["qid"]
    trace = run / "traces" / f"{qid}.json"
    judgment = run / "judge_v2" / f"{qid}.json"
    t, j = load(trace), load(judgment)
    ev = t["events"]
    require(
        t["qid"] == qid and t["question"] == q["question"], "Question mismatch " + qid
    )
    require(
        j["claims"] == q["claims"] and j["counts"] == q["counts"], "Stale judge " + qid
    )
    require(
        t["plan"] == q["run"]["plan"] and ev[-1]["selected"] == q["selected"],
        "Stale run " + qid,
    )
    require(exported["metadata"]["info_need_id"] == qid, "Bad export ID")
    require(
        [v["text"] for v in t["answer"]]
        == [next(iter(s.values()))["text"] for s in exported["sentences"]],
        "Answer mismatch",
    )
    require(all(score[k] == v for k, v in t["cost"].items()), "Cost mismatch " + qid)
    used = [e["usage"] for e in ev if e.get("usage")]
    require(
        len(used) == score["llm_calls"]
        and sum(u["prompt"] for u in used) == score["prompt_tokens"]
        and sum(u["completion"] for u in used) == score["completion_tokens"],
        "Usage mismatch",
    )
    require(
        abs(sum(e["seconds"] for e in ev) - score["seconds"]) <= 0.0051,
        "Duration mismatch",
    )
    require(
        not any("raw" in (e.get("usage") or {}) for e in ev),
        "Unexpected raw model text",
    )
    # Only titles, dates and round scores for retrieved papers. No corpus dump.
    titles = {k: [d["title"], d.get("year")] for k, d in t["docs"].items()}
    ranks = []
    for e in (x for x in ev if x["stage"] == "retrieve"):
        r = str(e["round"])
        rows = [(k, d["rounds"][r]) for k, d in t["docs"].items() if r in d["rounds"]]
        rows.sort(key=lambda p: (-p[1], p[0]))
        require(
            [k for k, _ in rows[:30]] == [k for k, _ in e["top"]], "Ranking mismatch"
        )
        rr = e.get("rerank")
        if rr:
            require(
                len(rr["keys"]) == len(rr["logits"]) and rr["seconds"] <= e["seconds"],
                "Invalid rerank",
            )
        ranks.append([[k, round(v, 10)] for k, v in rows])
    require(
        len(ranks) == 3
        and len(titles) == len(set(k for rows in ranks for k, _ in rows)),
        "Invalid rounds",
    )
    groups = group_events(ev)
    for e in ev:
        if e["stage"] == "claim_decision":
            c = q["candidates"][e["sentence_id"]]
            require(
                e["action"] == c["action"] and bool(e["result"]) == bool(c["updated"]),
                "Changed claim decision",
            )
        if e["stage"] == "select":
            require(all(k in t["spans"] for k in e["spans"]), "Missing evidence line")
    require(len(groups["claim_decision"]) == len(q["candidates"]), "Missing candidate")
    require(
        len(q["selected"]) == score["sentences"]
        and len(exported["references"]) == score["references"],
        "Bad export counts",
    )
    # Score usage has no per-substep identity. Keep it separate from generation.
    return dict(
        events=ev,
        groups=groups,
        titles=titles,
        ranks=ranks,
        spans=t["spans"],
        issues=t["verbatim_issues"],
        metadata=exported["metadata"],
        judge={
            k: j[k]
            for k in (
                "events",
                "extra",
                "usage",
                "judge",
                "protocol",
                "gold_hash",
                "answer_hash",
            )
        },
        hashes={"trace": sha(trace), "judge": sha(judgment)},
    )


def read_run(data, run):
    require(
        sha(run / "answers.jsonl") == data["versions"]["w6"]["sha"],
        "Different answers; refresh the entire audit first",
    )
    scores = load(run / "score_v2.json")
    require(
        scores["protocol"] == data["versions"]["w6"]["protocol"]
        and scores["gold_sha256"] == data["versions"]["w6"]["gold_sha256"],
        "Gold/protocol mismatch",
    )
    output = [
        json.loads(line)
        for line in (run / "answers.jsonl").read_text().splitlines()
        if line
    ]
    exports = {z["metadata"]["info_need_id"]: z for z in output}
    for q in data["qs"]:
        qid = q["qid"]
        score = next(x for x in scores["per_question"] if x["q"] == qid)
        require(
            score == next(x for x in data["versions"]["w6"]["score"] if x["q"] == qid),
            "Score mismatch",
        )
        q["execution"] = pack_question(run, q, exports[qid], score)
    return data


def validate_study(study, name, keys, counts=(3, 3, 6)):
    kinds = ("clinical_named", "clinical_open", "basic_open")
    questions = study["questions"]
    require(
        Counter(q["kind"] for q in questions) == dict(zip(kinds, counts, strict=True)),
        f"{name} cohort mismatch",
    )
    require(
        len({str(q["id"]) for q in questions}) == len(questions), f"Duplicate {name} ID"
    )
    for q in questions:
        require(len(q["targets"]) == 4 and all(q["targets"]), f"Missing {name} target")
        require(set(q["arms"]) == set(keys), f"Unpaired {name} question")
        for key, arm in q["arms"].items():
            where = f'{name} {q["id"]} arm {key}'
            require(
                len(arm["votes"]) == len(q["targets"])
                and all(type(v) is int and 0 <= v <= 2 for v in arm["votes"]),
                f"Invalid reader votes in {where}",
            )
            supported, total = arm["supported"], arm["total"]
            require(
                (supported is None and total is None)
                or (
                    type(supported) is int
                    and type(total) is int
                    and 0 <= supported <= total
                ),
                f"Invalid sentence counts in {where}",
            )
            for sentence in arm["answer"]:
                for ref_id in sentence["refs"]:
                    ref = arm["refs"].get(str(ref_id))
                    require(
                        ref and ref.get("excerpt"),
                        f"Missing citation {ref_id} in {where}",
                    )


def validate_w9(study):
    validate_study(study, "W9", "ABRCD")


def validate_primary(study, name):
    notes = study.get("notes", [])
    require(
        isinstance(notes, list) and all(isinstance(note, str) for note in notes),
        f"{name} notes must be a list of strings",
    )
    # Verify the paired result against the exact target votes shown in the UI.
    changes = [
        [
            int(d == 2) - int(a == 2)
            for a, d in zip(q["arms"]["A"]["votes"], q["arms"]["D"]["votes"])
        ]
        for q in study["questions"]
    ]
    primary = study["primary"]
    require(
        primary["gained"] == sum(row.count(1) for row in changes)
        and primary["lost"] == sum(row.count(-1) for row in changes),
        f"{name} paired target counts disagree with votes",
    )
    net = primary["gained"] - primary["lost"]
    omitted = [net - sum(row) for row in changes]
    require(
        primary["leave_one_out"] == [min(omitted), max(omitted)],
        f"{name} leave-one-out range disagrees with votes",
    )
    require(
        type(primary["p"]) in (float, int) and 0 <= primary["p"] <= 1,
        f"Invalid {name} sign test",
    )


def validate_w10(study):
    validate_study(study, "W10", "AWBD")
    validate_primary(study, "W10")


def validate_w11(study):
    validate_study(study, "W11", "ABGD", (8, 8, 8))
    validate_primary(study, "W11")
    counts = [q.get("papers") for q in study["questions"]]
    require(
        all(type(n) is int for n in counts) and Counter(counts) == {2: 18, 3: 6},
        "W11 source paper counts disagree with the cohort",
    )
    for q in study["questions"]:
        graph = q.get("graph")
        if graph is None:
            continue
        where = f'W11 graph for {q["id"]}'
        lines = graph["lines"]
        require(
            isinstance(graph["title"], str)
            and isinstance(graph["identity"], str)
            and isinstance(lines, dict)
            and all(isinstance(v, str) and v.strip() for v in lines.values()),
            f"Invalid report in {where}",
        )
        for field, key, labels in [
            ("edges", "ids", ("role",)),
            ("claims", "refs", ("text", "status")),
        ]:
            require(isinstance(graph[field], list), f"Invalid {field} in {where}")
            for node in graph[field]:
                require(
                    all(isinstance(node[label], str) for label in labels)
                    and isinstance(node[key], list)
                    and all(ref in lines for ref in node[key]),
                    f"Invalid {field} or missing source line in {where}",
                )


def validate(data):
    if "w9" in data:
        validate_w9(data["w9"])
    if "w10" in data:
        validate_w10(data["w10"])
    if "w11" in data:
        validate_w11(data["w11"])
    require(len(data["qs"]) == 6, "Expected six demos")
    for q in data["qs"]:
        x = q["execution"]
        require(
            sorted(i for indices in x["groups"].values() for i in indices)
            == list(range(len(x["events"]))),
            "Missing or duplicated event",
        )
        scored = next(s for s in data["versions"]["w6"]["score"] if s["q"] == q["qid"])
        require(
            sum(
                (e.get("usage") or {}).get("prompt", 0)
                + (e.get("usage") or {}).get("completion", 0)
                for e in x["events"]
            )
            == scored["prompt_tokens"] + scored["completion_tokens"],
            "Token mismatch",
        )
        require(
            len(q["candidates"]) == len(x["groups"]["claim_decision"]),
            "Candidate mismatch",
        )
        require(
            len(x["titles"]) == x["events"][x["groups"]["focus"][0]]["total_docs"],
            "Article count",
        )
        require(
            q["counts"]["covered"] == sum(bool(f["matched"]) for f in q["facts"]),
            "Coverage mismatch",
        )
    require(
        sum(len(q["execution"]["groups"]["readback"]) for q in data["qs"]) == 46,
        "Stale architecture figures",
    )


def render(data):
    validate(data)
    data["rounds"] = rounds.aggregate()
    notebooks.verify(data.get("books", {}), data["rounds"])

    # Separate lines make Git diffs local to a question when future data changes.
    def dump(d):
        return (
            json.dumps(d, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            .replace("<", "\\u003c")
            .replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029")
        )

    fields = []
    for k, v in data.items():
        if k == "qs":
            value = "[\n" + ",\n".join(dump(q) for q in v) + "\n]"
        else:
            value = dump(v)
        fields.append(dump(k) + ":" + value)
    payload = "{\n" + ",\n".join(fields) + "\n}"
    app = "\n".join((SRC / (n + ".js")).read_text() for n in JS)
    html = (SRC / "index.html").read_text()
    for key, text in [
        ("/*SHEET*/", (SRC / "design.css").read_text()),
        (
            "/*DIAGRAM*/",
            (SRC / "diagram.css").read_text() + "\n" + (SRC / "run.css").read_text(),
        ),
        (
            "/*STUDIES*/",
            (SRC / "rounds.css").read_text()
            + "\n"
            + (SRC / "notebooks.css").read_text()
            + "\n"
            + (SRC / "library.css").read_text(),
        ),
        ("/*APP*/", app),
        ("@@DATA@@", payload),
    ]:
        require(html.count(key) == 1, "Template mismatch: " + key)
        html = html.replace(key, text)
    require(
        not re.search(
            r"/home/|/tmp/|127\.0\.0\.1|file:///|<script src=|internalmeta\.com", html
        ),
        "Unexpected private path or script",
    )
    return html


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", type=Path, help="Local path to the matching W6 archive"
    )
    for version in STUDIES:
        parser.add_argument(
            "--" + version,
            type=Path,
            help=f"Paired {version.upper()} results JSON (defaults to src/{version}.json if present)",
        )
    parser.add_argument(
        "--snapshot",
        type=Path,
        help="Read a different frozen report HTML as data source",
    )
    parser.add_argument(
        "--check", action="store_true", help="Check for stale HTML without writing"
    )
    parser.add_argument(
        "--refresh-books",
        action="store_true",
        help="Rebuild notebooks using the project virtualenv",
    )
    args = parser.parse_args()
    data = embedded(args.snapshot or PAGE)
    for version in STUDIES:
        path = getattr(args, version)
        if path or (SRC / f"{version}.json").is_file():
            data[version] = load(path or SRC / f"{version}.json")
    if args.refresh_books:
        data["books"] = notebooks.rebuild()
    if args.run:
        read_run(data, args.run)
    result = render(data)
    if args.check:
        require(PAGE.read_text() == result, "index.html is stale; rebuild it")
    else:
        tmp = PAGE.with_suffix(".html.tmp")
        tmp.write_text(result, encoding="utf-8")
        tmp.replace(PAGE)
    for version in STUDIES:
        if version in data:
            count = len(data[version]["questions"])
            print(f"Verified {count} paired {version.upper()} questions")
    print(
        "Verified",
        len(data["qs"]),
        "questions,",
        sum(len(q["execution"]["events"]) for q in data["qs"]),
        "events,",
        PAGE.stat().st_size,
        "bytes, SHA-256",
        sha(PAGE),
    )


if __name__ == "__main__":
    main()
