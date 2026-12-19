"""Build the optional R30 blind citation check from the frozen W19B result."""
import argparse
import json
import os

from scripts.w15_feedback import index_cases
from scripts.w15_pilot import CHOICES, ROOT, SCHEMA, TEMPLATE, digest, read, render
from scripts.w17_review import excerpts

PAGE = ROOT / "docs/w19_review/review.html"
KEY = ROOT / "data/w19/review-key.json"


def build_key():
    folder = ROOT / "docs/results/w19b"
    q, = [x for x in read(folder / "notebook.json")["questions"] if x["id"] == "W19B_EXT_03"]
    arm = q["arms"]["I"]
    row = arm["answer"][1]
    screen = read(folder / "support.json")
    code = screen["inputs"]["I"][q["id"]][1]
    result = screen["reviews"][code]["result"]["support"]
    if row["spans"] != ["30157389#a6", "30157389#a1"] or result != row["support"]:
        raise ValueError("Unexpected R30 citations or sentence verdict")

    prompt = dict(read(TEMPLATE / "rubric.json")["support"], claim=row["text"],
                  evidence=excerpts(arm, row["spans"]))
    case = dict(case_id="R30", task="support", choices=CHOICES["support"], prompt=prompt)
    case.update(case_hash=digest(case), comparators=dict(sentence_screen=result),
                source=dict(question_id=q["id"], arm="I", sentence=2, refs=row["spans"]))
    key = dict(schema=SCHEMA, cases=[case])
    key["packet_id"] = digest(key)
    index_cases(key)
    return key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    key = build_key()
    page = render(key).encode("utf8")
    if parser.parse_args().check:
        if PAGE.read_bytes() != page or (KEY.exists() and read(KEY) != key):
            raise SystemExit("Stale W19 form or private key")
        return
    PAGE.parent.mkdir(parents=True, exist_ok=True)
    PAGE.write_bytes(page)
    KEY.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(KEY, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(key, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
