"""Replay publication checks on the W16/W17 contrast calls and synthetic date edits.

Requires the packs built by scripts.pipeline_report. No model calls, gold labels or
question text. A passed date check does not imply support for the rest of the claim.
"""
import argparse
from base64 import b64decode
from collections import Counter
import gzip
import json
from pathlib import Path

from medharness.pipeline import State
from medharness.scope_synthesis import dates_supported, report_year_spans


def replace_years(text, spans, years):
    for (start, end), year in zip(spans, years, strict=True):
        text = text[:start] + str(year) + text[end:]
    return text


def inspect(case, arm, events, index):
    proposal = events[index]["response"]
    text = proposal["text"]
    windows = report_year_spans(text)
    if not windows:
        return None
    pool = next(e["candidates"] for e in reversed(events[:index]) if e["stage"] == "scope_pool")
    rows = [pool[proposal[side]] for side in ("left", "right")]
    s = State(case["qid"], "")
    for row in rows:
        for sid in row["spans"]:
            key, excerpt, _ = case["spans"][sid]
            title, year = case["docs"][key]
            s.spans[sid] = dict(key=key, text=excerpt)
            s.docs[key] = dict(title=title, year=year)
    years = [int(text[a:b]) for a, b in windows]
    reports = {k: d["year"] for k, d in s.docs.items()}
    accepted = dates_supported(s, rows, text)
    if accepted != dates_supported(s, rows[::-1], text):
        raise ValueError("Year binding depends on candidate order")
    wrong = next(n for n in range(1990, 2030) if n not in years and n not in reports.values())
    incorrect = replace_years(text, windows, [wrong] * len(years))
    # Only swap when the two original years match the two reports as an unordered set.
    swap = None
    if len(reports) == len(years) == 2 and len(set(years)) == 2 and set(years) == set(reports.values()):
        swap = dates_supported(s, rows, replace_years(text, windows, reversed(years)))
    following = events[index+1]
    return dict(qid=s.qid, arm=arm, proposal=text, years=years, reports=reports,
                prior_year_veto=following["stage"] == "contrast_veto",
                prior_blind_pass=following["stage"] == "contrast_check"
                and following["response"].get("supported") is True,
                date_pass=accepted, wrong_year_pass=dates_supported(s, rows, incorrect),
                swapped_years_pass=swap)


def replay(packs):
    rows, counts = [], Counter()
    for w in (16, 17):
        raw = json.loads((packs / f"pack{w}.json").read_bytes())
        if set(raw) != {f"{w}-{i}" for i in range(1, 13)}:
            raise ValueError("Incomplete cohort")
        for blob in raw.values():
            case = json.loads(gzip.decompress(b64decode(blob)))
            # The pack stores shared prefixes once. Count a call only on the path that made it.
            for arm, path in case["arms"].items():
                for i, e in enumerate(path["events"]):
                    if e["stage"] != "contrast":
                        continue
                    counts["calls"] += 1
                    if path["events"][i+1]["stage"] not in ("contrast_check", "contrast_veto"):
                        continue
                    counts["eligible_proposals"] += 1
                    row = inspect(case, arm, path["events"], i)
                    if row:
                        rows.append(row)
    counts.update(dated=len(rows), date_pass=sum(r["date_pass"] for r in rows),
                  prior_year_veto=sum(r["prior_year_veto"] for r in rows),
                  prior_blind_pass=sum(r["prior_blind_pass"] for r in rows),
                  prior_blind_pass_blocked=sum(r["prior_blind_pass"] and not r["date_pass"] for r in rows),
                  wrong_pass=sum(r["wrong_year_pass"] for r in rows),
                  swaps=sum(r["swapped_years_pass"] is not None for r in rows),
                  swap_pass=sum(r["swapped_years_pass"] is True for r in rows))
    return dict(counts=counts, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packs", type=Path, default=Path("data/pipeline"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = replay(args.packs)
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result["counts"]))
