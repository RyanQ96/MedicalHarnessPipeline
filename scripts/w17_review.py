"""Build the eight-item follow-up packet from the frozen W16 and W17 notebooks.

Use the same JSONL schema and interface as the first pilot. Packet hashes and
disjoint case IDs distinguish the releases. Only the blind HTML goes in docs.
"""

import argparse
import base64
import gzip
import json
from pathlib import Path

from scripts.w15_feedback import index_cases
from scripts.w15_pilot import CHOICES, ROOT, SCHEMA, TEMPLATE, digest, read, render


PAGE = ROOT / "docs/w17_review/review.html"
KEY = ROOT / "data/w17/review-key.json"
# Publication identifiers for full-text spans in the two selected answers.
PMC_TO_PMID = {"PMC8163764": "34050173", "PMC8681040": "34925958"}


def build_key(packs=None):
    """Optionally verify every displayed line against the full pipeline replay."""
    results = ROOT / "docs/results"
    questions = {}
    votes = {}
    for w in (16, 17):
        folder = results / f"w{w}"
        for q in read(folder / "notebook.json")["questions"]:
            questions[q["id"]] = q
        votes[w] = read(folder / "votes.json")
    support = read(results / "w17/support.json")
    rubric = read(TEMPLATE / "rubric.json")
    records = []
    if packs:
        packed = {w: read(packs / f"pack{w}.json") for w in (16, 17)}

    def question(w, number):
        q = questions[f"W{w}_EXT_{number:02d}"]
        if packs:
            raw = packed[w][f"{w}-{number}"]
            replay = json.loads(gzip.decompress(base64.b64decode(raw)))
            verify(q, replay)
        return q

    def add(q, task, source, comparators=None, **fields):
        if task != "support":
            fields["question"] = q["question"]
        case = dict(
            case_id=f"R{21+len(records)}",
            task=task,
            choices=CHOICES[task],
            prompt={**rubric[task], **fields},
        )
        case.update(
            case_hash=digest(case),
            source={"question_id": q["id"], **source},
            comparators=comparators or {},
        )
        records.append(case)

    # No extra title, year or question is added to citation checks.
    for number, sentence, event in [(11, 2, 79), (8, 4, 168)]:
        q = question(17, number)
        arm = q["arms"]["R"]
        row = arm["answer"][sentence - 1]
        rid = support["inputs"]["R"][q["id"]][sentence - 1]
        result = support["reviews"][rid]["result"]["support"]
        if row["support"] != result:
            raise ValueError("Support record differs")
        add(
            q,
            "support",
            dict(arm="R", sentence=sentence, event=event, refs=row["spans"]),
            dict(sentence_screen=result, generation_check="full"),
            claim=row["text"],
            evidence=excerpts(arm, row["spans"]),
        )

    # R's historical C1 exactly matches the released A sentence and excerpt IDs.
    # Its two checks are archived as events 171 and 177. R submitted no answer.
    q = question(17, 5)
    arm = q["arms"]["A"]
    row = arm["answer"][0]
    add(
        q,
        "scope",
        dict(arm="R", candidate="C1", events=[171, 177], refs=row["spans"]),
        dict(recheck_scope="in_scope", final_limits="out_of_scope"),
        claim=row["text"],
        evidence=[dict(e, year=2014) for e in excerpts(arm, row["spans"])],
    )

    # Show all sentences, with precisely the cited lines that accompany each.
    for w, number, arm, target in [(16, 6, "C", 4), (17, 3, "R", 2), (17, 9, "A", 3)]:
        q = question(w, number)
        vote = votes[w][arm][f"{number}.{target}"]
        if vote["first"] + vote["second"] != q["arms"][arm]["votes"][target - 1]:
            raise ValueError("Vote record differs")
        labels = {
            name: "covered" if vote[field] else "not_covered"
            for name, field in [
                ("reader_1", "first"),
                ("reader_2", "second"),
                ("consensus", "both"),
            ]
        }
        add(
            q,
            "coverage",
            dict(arm=arm, target=target),
            labels,
            target=q["targets"][target - 1],
            **answers(q, {"": arm}),
        )

    q = question(16, 12)
    refs = ["22101429#a4", "22101429#a6", "28414329#a4", "28414329#a6"]
    add(
        q,
        "conflict",
        dict(arm="A", refs=refs),
        focus="Effect of IL-4 administration on energy expenditure in mice",
        evidence=excerpts(q["arms"]["A"], refs),
    )

    q = question(17, 4)
    sides = {"A": "R", "B": "A"}
    add(q, "preference", dict(arms=sides), **answers(q, sides))
    key = dict(schema=SCHEMA, cases=records)
    key["packet_id"] = digest(key)
    index_cases(key)
    return key


def pmid(sid):
    value = (
        PMC_TO_PMID[sid.split(":")[0]] if sid.startswith("PMC") else sid.split("#")[0]
    )
    if not value.isdigit():
        raise ValueError("Cannot identify paper")
    return value


def excerpts(arm, ids):
    return [dict(pmid=pmid(s), excerpt=arm["refs"][s]["excerpt"]) for s in ids]


def answers(q, sides):
    blocks, refs = [], {}
    for side, label in sides.items():
        arm = q["arms"][label]
        lines = []
        for row in arm["answer"]:
            citations = []
            for sid, e in zip(row["spans"], excerpts(arm, row["spans"]), strict=True):
                index, saved = refs.setdefault(sid, (len(refs) + 1, e))
                if saved != e:
                    raise ValueError("Citation differs between answers")
                citations.append(index)
            lines.append(dict(text=row["text"], citations=citations))
        blocks.append(dict(side=side, lines=lines))
    return dict(answers=blocks, evidence=[e for _, e in refs.values()])


def verify(q, replay):
    """Cross-check the source notebooks, including decisions absent from final answers."""

    def require(condition):
        if not condition:
            raise ValueError(f"Replay mismatch for {q['id']}")

    def same(row, candidate):
        return all(row[k] == candidate[k] for k in ("text", "spans"))

    require(q["id"] == replay["qid"] and q["question"] == replay["question"])
    require(q["targets"] == [t["text"] for t in replay["targets"]])
    for name, arm in q["arms"].items():
        saved = replay["arms"][name]
        for row, final in zip(arm["answer"], saved["final"], strict=True):
            require(same(row, final) and row["support"] == final["support"])
            for sid in row["spans"]:
                require(
                    replay["spans"][sid][:2] == [pmid(sid), arm["refs"][sid]["excerpt"]]
                )
    r = replay["arms"]["R"]
    events = r["events"]
    if q["id"] == "W17_EXT_05":
        verdict, limits = events[170], events[176]
        require(verdict["stage"] == "reconsider_verdict" and verdict["cid"] == "C1")
        require(same(q["arms"]["A"]["answer"][0], verdict["row"]))
        require(verdict["scope"] and verdict["accept"] and not r["final"])
        require(
            limits["stage"] == "recheck_limits" and not limits["response"]["compatible"]
        )
        require(replay["docs"]["24678939"][1] == 2014)
    if q["id"] == "W17_EXT_11":
        check = events[78]
        require(
            check["stage"] == "check_sentence"
            and same(r["final"][1], check["candidate"])
        )
        require(check["verdict"]["status"] == "supported")
    if q["id"] == "W17_EXT_08":
        require(
            events[167]["stage"] == "contrast_check"
            and events[167]["response"]["supported"]
        )
        require(same(r["final"][3], events[168]["relation"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Check HTML and any existing private key."
    )
    parser.add_argument(
        "--packs",
        type=Path,
        help="Directory with pack16.json and pack17.json from scripts.pipeline_report.",
    )
    args = parser.parse_args()
    key = build_key(args.packs)
    page = render(key).encode("utf8")
    if args.check:
        if PAGE.read_bytes() != page or (KEY.exists() and read(KEY) != key):
            raise SystemExit("Stale reviewer page or private key")
    else:
        PAGE.parent.mkdir(parents=True, exist_ok=True)
        PAGE.write_bytes(page)
        KEY.parent.mkdir(parents=True, exist_ok=True)
        KEY.write_text(
            json.dumps(key, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
        KEY.chmod(0o600)
    print(f"{len(key['cases'])} items · {key['packet_id']}")


if __name__ == "__main__":
    main()
