"""Freeze the W11 trial with both two- and three-report questions."""
import argparse
import json
from pathlib import Path

from medharness import index
from scripts.w9_seal import InvalidBatch, ROOT, seal

STRATA = {"named": {"clinical_named": 8}, "open": {"clinical_open": 8}, "basic": {"basic_open": 8}}
QIDS = {f"W11_EXT_{i:02d}" for i in range(1, 25)}
THREE = {f"W11_EXT_{i:02d}" for i in (7, 8, 15, 16, 23, 24)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        manifest = seal(args.source, args.out, index.pubmed(ROOT / "data/index/pubmed"), ROOT / "eval",
                        qids=QIDS, strata=STRATA, three=THREE)
    except InvalidBatch as exc:
        parser.error(str(exc))
    print(json.dumps(manifest))


if __name__ == "__main__":
    main()
