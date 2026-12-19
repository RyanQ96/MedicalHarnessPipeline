"""Build a separate, optional blind support item with unchanged W17 packet IDs."""
import argparse
import json

from scripts.w15_feedback import index_cases
from scripts.w15_pilot import CHOICES, ROOT, SCHEMA, TEMPLATE, digest, read, render
from scripts.w17_review import excerpts

PAGE = ROOT / "docs/w18_review/review.html"
KEY = ROOT / "data/w18/review-key.json"


def build_key():
    folder = ROOT / "docs/results/w18"
    q = read(folder / "notebook.json")["questions"][1]
    arm = q["arms"]["R3"]
    row = arm["answer"][5]
    screen = read(folder / "support.json")
    code = screen["inputs"]["R3"][q["id"]][5]
    result = screen["reviews"][code]["result"]["support"]
    evidence = excerpts(arm, row["spans"])
    if (q["id"] != "W17_EXT_02" or row["support"] != result
            or {e["pmid"] for e in evidence} != {"28379796", "35660812"}):
        raise ValueError("Unexpected study pair or sentence verdict")
    prompt = dict(read(TEMPLATE / "rubric.json")["support"], claim=row["text"], evidence=evidence)
    case = dict(case_id="R29", task="support", choices=CHOICES["support"], prompt=prompt)
    case.update(case_hash=digest(case), source=dict(question_id=q["id"], arm="R3", sentence=6,
                refs=row["spans"]), comparators=dict(sentence_screen=result))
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
            raise SystemExit("Stale W18 form or private key")
    else:
        PAGE.parent.mkdir(parents=True, exist_ok=True)
        PAGE.write_bytes(page)
        KEY.parent.mkdir(parents=True, exist_ok=True)
        KEY.write_text(json.dumps(key, ensure_ascii=False, indent=2) + "\n")
        KEY.chmod(0o600)


if __name__ == "__main__":
    main()
