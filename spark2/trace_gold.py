"""First-error-stage attribution for gold nuggets (uses gold source_pmid/source_span; diagnostics only).

  python -m spark2.trace_gold --run runs/X --gold eval/v2_dev14_gold.jsonl [--scores runs/X/eval/scores.json]

For every gold nugget with a source paper: was the paper a candidate, read, did a card cite the source
sentence (or contain its numbers), did the evidence map use that card, and did the final answer cite it.
"""
import argparse
import json
import re
from pathlib import Path

from .text import numbers


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--gold", nargs="+", required=True)
    a = ap.parse_args()
    run = Path(a.run)
    gold = {}
    for p in a.gold:
        for line in open(p):
            if line.strip():
                g = json.loads(line)
                gold[g["qid"]] = g
    stages = {}
    for f in sorted((run / "traces").glob("*.json")):
        tr = json.loads(f.read_text())
        qid = tr["qid"]
        if qid not in gold:
            continue
        cands = [c["key"] for c in tr["candidates"]]
        reads = {r["key"]: r for r in tr["reads"]}
        for r in tr.get("followup", {}).get("reads", []):
            reads[r["key"]] = r
        packets = {pk["key"]: pk for pk in tr["packets"]}
        cards = tr["cards"]
        used = set()
        for kp in tr["map"].get("key_points", []):
            used |= set(kp["cards"])
        final_cards = set(c for s in tr["final"] for c in s["cards"])
        print(f"===== {qid}")
        for n in gold[qid]["nuggets"]:
            pmid = n.get("source_pmid")
            span = n.get("source_span") or ""
            nums = numbers(n["text"]) - {"95"}

            def covers(text):
                if not nums:
                    return False
                return len(nums & numbers(text)) >= max(1, round(0.67 * len(nums)))
            st = "no_source"
            detail = ""
            if pmid:
                if pmid not in cands and pmid not in reads:
                    st = "1_not_retrieved"
                elif pmid not in reads:
                    rank = cands.index(pmid) + 1
                    st, detail = "2_not_read", f"cand_rank={rank}"
                else:
                    pk = packets.get(pmid)
                    in_packet = pk and (any(norm(span)[:60] in norm(u["text"]) for u in pk["units"]) or
                                        covers(" ".join(u["text"] for u in pk["units"])))
                    if not in_packet:
                        st = "3_span_not_in_packet"
                    else:
                        cc = [c for c in cards if c["paper_key"] == pmid and covers(c["claim"] + " " + c.get("effect", ""))]
                        if not cc:  # same result may have been carried by another paper's card
                            cc = [c for c in cards if covers(c["claim"] + " " + c.get("effect", ""))]
                        if not cc:
                            st = "4_no_card"
                        elif not any(c["id"] in used for c in cc):
                            st, detail = "5_card_not_in_map", ",".join(c["id"] for c in cc)
                        elif not any(c["id"] in final_cards for c in cc):
                            st, detail = "6_not_in_final", ",".join(c["id"] for c in cc)
                        else:
                            st, detail = "7_cited_in_final", ",".join(c["id"] for c in cc if c["id"] in final_cards)
            stages.setdefault(st, 0)
            stages[st] += 1
            print(f"  {n['id']} [{st}] {detail} | {n['text'][:110]}")
    print("\nSTAGE COUNTS:", json.dumps(dict(sorted(stages.items()))))


if __name__ == "__main__":
    main()
