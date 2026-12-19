"""Build the Q&A library from frozen records, preserving the authorship of every layer."""

import argparse
from base64 import b64decode, b64encode
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "docs/dashboard"
SRC = HERE / "src"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def registered():
    output = {}
    for p in sorted((ROOT / "eval").glob("*_questions.jsonl")):
        for line in p.read_text().splitlines():
            row = json.loads(line)
            key = row["info_need_id"]
            check(key not in output, key)
            output[key] = row["info_need"]
    return output


def official_rows(d):
    for q in d["qs"]:
        key = q["qid"]
        official = q["sample"]
        targets = []
        for fact in q["facts"]:
            refs = [
                dict(id=line, text=z["text"]) for line, z in fact["sources"].items()
            ]
            targets.append(dict(text=fact["target"], refs=refs))
        answers = []
        for variant, rows in d["answers"].items():
            if key not in rows:
                continue
            answer = rows[key]
            label = d["versions"][variant]["label"]
            group, _, title = label.partition(" · ")
            refs = {
                str(z["reference_id"]): dict(id=z["record_id"], text=z["ref_excerpt"])
                for z in answer["refs"]
            }
            sentences = []
            for s in answer["s"]:
                citation = [refs[str(ref)] for ref in s["supported_citations"]]
                if s.get("quotes"):
                    citation = [dict(id=x["id"], text=x["text"]) for x in s["quotes"]]
                sentences.append(dict(text=s["text"], refs=citation))
            answers.append(
                dict(
                    round=group,
                    name=title or label,
                    sentences=sentences,
                    note=(
                        "Exact sentence excerpts."
                        if variant == "w6"
                        else "The export may pool excerpts by article."
                    ),
                )
            )
        yield dict(
            id=key,
            cohort="SPARK",
            origin="SPARK Task 2 · competition sample",
            question=q["question"],
            official=official["response_str"],
            officialRefs=[
                dict(id=z["record_id"], text=z["ref_excerpt"])
                for z in official["references"]
            ],
            targets=targets,
            answers=answers,
            note="SPARK provided the example response and reference identifiers. The excerpt fields in the sample are placeholders. MedHarness prepared the local fact checklist and traced passages separately.",
        )


def collect(d):
    from catalog_early import build as early
    import catalog_late

    rows = list(official_rows(d))
    by_id = {q["id"]: q for q in rows}
    for item in early():
        if item["id"] in by_id:
            row = by_id[item["id"]]
            check(item["question"] == row["question"], "Different competition question")
            row["answers"].extend(item["answers"])
        else:
            rows.append(item)
    rows.extend(catalog_late.build())
    rows.extend(catalog_late.components())
    for item in catalog_late.checks():
        rows.append(dict(item, control=True))
    return rows


def compact(row):
    # Identical text and references share storage. Keep even identical runs addressable.
    refids, refs = {}, []

    def numbered(entry):
        result = []
        for r in entry["refs"]:
            key = (r["id"], r["text"], r.get("title", ""))
            if key not in refids:
                refids[key] = len(refs)
                refs.append(r)
            result.append(refids[key])
        return dict(entry, refs=result)

    result = dict(
        row,
        targets=[numbered(t) for t in row["targets"]],
        answers=[
            dict(a, sentences=[numbered(s) for s in a["sentences"]])
            for a in row["answers"]
        ],
        references=refs,
    )
    raw = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
    return dict(
        id=row["id"],
        cohort=row["cohort"],
        question=row["question"],
        origin=row["origin"],
        control=bool(row.get("control")),
        **({"component": True} if row.get("component") else {}),
        total=len(row["answers"]),
        rounds=list(dict.fromkeys(a["round"] for a in row["answers"])),
        digest=sha256(raw).hexdigest(),
        data=b64encode(gzip.compress(raw, mtime=0, compresslevel=7)).decode(),
    )


def expand(item):
    raw = gzip.decompress(b64decode(item["data"], validate=True))
    check(sha256(raw).hexdigest() == item["digest"], "Library snapshot mismatch")
    row = json.loads(raw)
    refs = row.pop("references")
    for field in ("id", "cohort", "question", "origin"):
        check(row[field] == item[field], field)
    check(
        item["total"] == len(row["answers"])
        and item["control"] == bool(row.get("control"))
        and bool(item.get("component")) == bool(row.get("component")),
        row["id"],
    )
    check(
        item["rounds"] == list(dict.fromkeys(a["round"] for a in row["answers"])),
        row["id"],
    )
    for s in row["targets"] + [s for a in row["answers"] for s in a["sentences"]]:
        s["refs"] = [refs[i] for i in s["refs"]]
    return row


def verify(data):
    rows = [expand(item) for item in data["library"]]
    check(len(rows) == len({q["id"] for q in rows}), "Duplicate question")
    real = {q["id"]: q for q in rows if not q.get("control") and not q.get("component")}
    expected = registered()
    check(
        real.keys() == expected.keys(),
        ("Registered questions differ", real.keys() ^ expected.keys()),
    )
    for key, q in real.items():
        check(q["question"] == expected[key], key + " wording")
        check(
            bool(q.get("official"))
            == key.startswith("PMT2_")
            == (q["cohort"] == "SPARK"),
            key + " attribution",
        )
    if __package__:
        from .catalog_late import components, draft_answers
    else:
        from catalog_late import components, draft_answers

    check(
        [r for r in rows if r.get("component")] == list(components()),
        "Stale W19 inputs, outputs or citations",
    )
    for qid, answers in draft_answers():
        q = real[qid]
        check(
            q["cohort"] == "W17"
            and [a for a in q["answers"] if a["round"] == "W18"] == answers,
            qid + " W18 replay",
        )
    for q in official_rows(data):
        found = real[q["id"]]
        for k in ("official", "officialRefs", "targets"):
            check(q[k] == found[k], q["id"] + " " + k)
        check(
            found["answers"][: len(q["answers"])] == q["answers"],
            q["id"] + " archived samples",
        )
    for q in rows:
        check(bool(re.fullmatch(r"[A-Za-z0-9_.-]+", q["id"])), q["id"])
        for a in q["answers"]:
            check(bool(a["name"]) and bool(a["round"]), q["id"] + " no variant")
    return rows


def standalone(data):
    # Only the library crosses into this document. No system labels, scores or reader votes.
    payload = json.dumps(
        dict(library=data["library"]), ensure_ascii=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    html = (SRC / "library.html").read_text()
    for tag, value in [
        (
            "/*STYLE*/",
            (SRC / "design.css").read_text() + "\n" + (SRC / "library.css").read_text(),
        ),
        ("/*LIBRARY*/", (SRC / "library.js").read_text()),
        ("@@DATA@@", payload),
    ]:
        check(html.count(tag) == 1, tag)
        html = html.replace(tag, value)
    return html


def main():
    import build, catalog_md

    ap = argparse.ArgumentParser(description=__doc__)
    opts = ap.add_mutually_exclusive_group()
    opts.add_argument(
        "--refresh", action="store_true", help="Requires the original early exports"
    )
    opts.add_argument("--check", action="store_true")
    ap.add_argument(
        "--expert-copy",
        type=Path,
        help="Write a standalone reading copy without scores",
    )
    args = ap.parse_args()
    data = build.embedded()
    if args.refresh:
        rows = collect(data)
        # Avoid losing archived answers when someone rebuilds on a clean clone.
        before = {it["id"]: it["total"] for it in data.get("library", [])}
        for r in rows:
            check(
                len(r["answers"]) >= before.get(r["id"], 0),
                "Missing source runs for " + r["id"],
            )
        data["library"] = [compact(r) for r in rows]
        check([expand(i) for i in data["library"]] == rows, "Compression altered text")
    rows = verify(data)
    if args.refresh:
        out = build.PAGE.with_suffix(".tmp")
        out.write_text(build.render(data))
        out.replace(build.PAGE)
    catalog_md.write(rows, check=args.check)
    reading = ROOT / "docs/questions/reading.html"
    page = standalone(data)
    if args.check:
        check(reading.read_text() == page, "Stale expert reading copy")
    else:
        reading.write_text(page)
    if args.expert_copy:
        args.expert_copy.parent.mkdir(exist_ok=True, parents=True)
        args.expert_copy.write_text(page)
    print(
        "Registered",
        len(registered()),
        "component questions",
        sum(bool(q.get("component")) for q in rows),
        "controls",
        sum(bool(q.get("control")) for q in rows),
        "answers",
        sum(len(q["answers"]) for q in rows if not q.get("control") and not q.get("component")),
    )
    print(Counter(q["cohort"] for q in rows))


if __name__ == "__main__":
    main()
