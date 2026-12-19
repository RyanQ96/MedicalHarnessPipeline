"""Seal 12 paired study questions without passing labels to generation."""
import json
from pathlib import Path

from medharness import index
from scripts.w9_seal import ROOT, seal, require


def main():
    d = ROOT / "data/w17"
    pmids = {str(json.loads(line)["pmid"]) for part in ("challenge", "transfer", "confirm")
             for line in (ROOT/"data/w15"/part/"items.jsonl").read_text().splitlines()}
    for path in (d/"source").glob("*_gold.jsonl"):
        for line in path.read_text().splitlines():
            require(not pmids.intersection(map(str, json.loads(line)["pmids"])), path.name, "W15 overlap")
    groups = {"named": {"clinical_named": 4}, "open": {"clinical_open": 4}, "basic": {"basic_open": 4}}
    m = seal(d/"source", d/"locked", index.pubmed(ROOT/"data/index/pubmed"), ROOT/"eval",
             qids={f"W17_EXT_{i:02d}" for i in range(1, 13)}, strata=groups,
             three={"W17_EXT_04", "W17_EXT_08", "W17_EXT_12"})
    print(m["n"], m["nuggets"], m["pmids"])


if __name__ == "__main__":
    main()
