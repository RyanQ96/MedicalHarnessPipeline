"""Build the offline expert pilot from retired W14 development examples.

Only review.html goes to a reviewer. The private key records selection and
comparators, not expert labels. Run with --check to verify a previous build.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/results/w14"
TEMPLATE = ROOT / "docs/w15_review"
OUTPUT = ROOT / "data/w15"
SCHEMA = "w15-pilot-v1"
CHOICES = {
    "support": ["full", "partial", "none", "contradiction"],
    "scope": ["in_scope", "out_of_scope"],
    "coverage": ["covered", "not_covered"],
    "conflict": ["consistent", "mixed", "conflict", "not_comparable"],
    "preference": ["A", "B", "tie", "both_poor"],
}
for labels in CHOICES.values():
    labels.extend(["unsure", "skip"])

# W14 run/<arm>/traces/<question_id>.json -> docs[pmid].year. Frozen here
# so a checkout can reproduce the packet without the ignored trace archives.
YEARS = {
    "31786121": 2020, "39555823": 2025,
    "30145929": 2018, "37888916": 2023, "39213194": 2025,
    "20713478": 2010, "24690625": 2014, "22981952": 2013,
    "19164186": 2009, "29373235": 2018, "28057360": 2017, "28057361": 2017,
    "15014492": 2004, "23630252": 2013,
    "10636366": 1999, "17606778": 2007, "25187584": 2014,
}


def digest(obj):
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf8")).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def public(case):
    return {field: case[field] for field in ("case_id", "task", "choices", "prompt")}


def build_key(run=None):
    questions = {q["id"]: q for q in read(SOURCE / "w14.json")["questions"]}
    removed = read(SOURCE / "removed.json")
    votes = read(SOURCE / "votes.json")
    screen = read(SOURCE / "support.json")
    rubric = read(TEMPLATE / "rubric.json")
    cases = []

    def add(task, index, *, source, comparators=None, **content):
        qid = f"W14_EXT_{index:02d}"
        if task != "support":
            content["question"] = questions[qid]["question"]
        case = dict(case_id=f"R{len(cases) + 1:02d}", task=task, choices=CHOICES[task],
                    prompt={**rubric[task], **content})
        case.update(case_hash=digest(case), source=dict(question_id=qid, **source),
                    comparators=comparators or {})
        cases.append(case)

    def arm(index, name):
        return questions[f"W14_EXT_{index:02d}"]["arms"][name]

    def evidence(rows, *, support=False):
        # Keep quoted text verbatim. Support reveals only cited lines, never
        # extra title text, dates from metadata, or the research question.
        items = []
        for row in rows:
            pmid = row["url"].rstrip("/").split("/")[-1]
            if not pmid.isdigit() or row["url"] != f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/":
                raise ValueError("Expected a PubMed reference")
            item = dict(pmid=pmid, excerpt=row["excerpt"])
            if not support:
                item.update(year=YEARS[pmid], title=row["title"])
            items.append(item)
        return items

    # The first three use exactly the text and reference sets audited by
    # the sentence screen. The final two both require cross-report reasoning.
    for index, name, position in [(18, "B2", 8), (1, "D2", 7), (13, "B2", 4)]:
        a = arm(index, name)
        line = a["answer"][position]
        qid = f"W14_EXT_{index:02d}"
        review_id = screen["inputs"][name][qid][position]
        if line["support"] != screen["reviews"][review_id]["result"]["support"]:
            raise ValueError(f"Sentence screen mismatch for {qid} {name} sentence {position + 1}")
        add("support", index, source=dict(arm=name, sentence=position + 1, refs=line["refs"]),
            comparators=dict(sentence_screen=line["support"]), claim=line["text"],
            evidence=evidence([a["refs"][ref] for ref in line["refs"]], support=True))

    # The two CLEAR removals test different scope decisions. Preserve the
    # original question verbatim, including the absence of a year cutoff.
    replay = SOURCE.parent / "w15"
    limits = read(replay / "limits.json")
    for index, code in [(6, "C13"), (1, "C10"), (6, "C12")]:
        rows = removed[f"W14_EXT_{index:02d}"]["C1"]
        row, = [r for r in rows if r["code"] == code]
        filename = f"C1-W14_EXT_{index:02d}.json"
        branch = read(replay / "replay" / filename)["actions"]["RECHECK_VERIFIER"]
        verdict, = [e for e in branch["events"] if e["stage"] == "reconsider_verdict" and e["cid"] == code]
        if verdict["row"]["text"] != row["text"]:
            raise ValueError("Scope candidate changed")
        comparisons = dict(scope_filter="out_of_scope")
        # An incomplete model response blocks insertion but supplies no comparison label.
        scope = next(e for e in reversed(branch["events"][:branch["events"].index(verdict)])
                     if e["stage"] == "recheck_scope")
        if not scope.get("error"):
            comparisons["linked"] = "in_scope" if verdict["scope"] else "out_of_scope"
        if verdict["accept"]:
            pos = [a["row"] for a in branch["additions"]].index(verdict["row"])
            kept = limits[filename]["RECHECK_VERIFIER"]["keep"][pos]
            comparisons["confirmation"] = "in_scope" if kept else "out_of_scope"
        add("scope", index, source=dict(arm="C1", candidate=code), claim=row["text"],
            comparators=comparisons, evidence=evidence(row["sources"]))

    def answers(index, mapping):
        # Keep *all* sentences and their own citations. Deduplicate excerpts
        # without accidentally lending one sentence the citations of another.
        refs, groups = {}, []
        for side, name in mapping.items():
            a = arm(index, name)
            lines = []
            for line in a["answer"]:
                for ref in line["refs"]:
                    if refs.setdefault(ref, a["refs"][ref]) != a["refs"][ref]:
                        raise ValueError(f"Inconsistent source {ref}")
                lines.append(dict(text=line["text"], citations=[list(refs).index(ref) + 1 for ref in line["refs"]]))
            groups.append(dict(side=side, lines=lines))
        return dict(answers=groups, evidence=evidence(refs.values()))

    # One split judgment and one definition that is supplied by the paper.
    # A questionable reference is a separate reviewer flag on either target.
    for index, target in [(5, 2), (9, 4)]:
        v = votes["A"][f"{index}.{target}"]
        if int(v["first"]) + int(v["second"]) != arm(index, "A")["votes"][target - 1]:
            raise ValueError("Coverage vote mismatch")
        comparisons = {name: "covered" if v[key] else "not_covered" for name, key in
                       [("reader_1", "first"), ("reader_2", "second"), ("consensus", "both")]}
        add("coverage", index, source=dict(arm="A", target=target), comparators=comparisons,
            target=questions[f"W14_EXT_{index:02d}"]["targets"][target - 1], **answers(index, {"": "A"}))

    # W14's contrast field combines different kinds of disagreement. It
    # cannot supply a four-way reference label for the pilot.
    for index, name, focus, refs in [
        (8, "B2", "Effect on length of stay or readiness for discharge",
         ["19164186#a2", "19164186#a3", "19164186#a6", "29373235#a1",
          "29373235#a2", "29373235#a11", "29373235#a12"]),
        (7, "A", "Direction of the week 16 skin clearance effect",
         ["28057360#a4", "28057361#a6"]),
        (15, "D2", "Need for follicle renewal in adult female mice",
         ["15014492#a1", "23630252#a1", "23630252#a2", "23630252#a3"]),
    ]:
        q = questions[f"W14_EXT_{index:02d}"]
        add("conflict", index, focus=focus, evidence=evidence([arm(index, name)["refs"][r] for r in refs]),
            source=dict(arm=name, refs=refs, w14_contrast=bool(q["conflicts"])))

    # Full final answers with the same question and linked excerpts.
    sides = {"A": "E2", "B": "B2"}
    add("preference", 12, source=dict(arms=sides), **answers(12, sides))
    if run:
        for case in cases:
            source = case["source"]
            names = source["arms"].values() if "arms" in source else [source["arm"]]
            for name in names:
                path = run / name / "traces" / (source["question_id"] + ".json")
                docs = read(path)["docs"]
                for item in case["prompt"]["evidence"]:
                    if "year" in item and item["year"] != docs[item["pmid"]]["year"]:
                        raise ValueError(f"Publication year mismatch in {path}")
    key = dict(schema=SCHEMA, cases=cases)
    key["packet_id"] = digest(key)
    return key


def render(key):
    packet = dict(schema=key["schema"], packet_id=key["packet_id"],
                  cases=[dict(**public(c), case_hash=c["case_hash"]) for c in key["cases"]])
    # This is a script data block. Treat every source excerpt as untrusted.
    payload = json.dumps(packet, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    shell = (TEMPLATE / "shell.html").read_text(encoding="utf8")
    return shell.replace("/* stylesheet */", (TEMPLATE / "review.css").read_text(encoding="utf8")).replace(
        "/* application */", (TEMPLATE / "review.js").read_text(encoding="utf8")).replace("{{packet}}", payload)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--run", type=Path, help="Optionally verify years against the archived W14 run directory.")
    args = parser.parse_args(argv)
    key = build_key(args.run)
    outputs = {"review.html": render(key), "review-key.json": json.dumps(key, ensure_ascii=False, indent=2) + "\n"}
    if not args.check:
        args.out.mkdir(parents=True, exist_ok=True)
    for name, content in outputs.items():
        path = args.out / name
        if args.check:
            if not path.is_file() or path.read_bytes() != content.encode("utf8"):
                raise SystemExit(f"Missing or stale {path}")
        else:
            path.write_text(content, encoding="utf8")
    print(f"{len(key['cases'])} cases · {key['packet_id']}")


if __name__ == "__main__":
    main()
