"""Offline PubMed audit of named trial lookup and registration links. No model calls."""
import argparse
import json
import re
from collections import Counter
from itertools import combinations
from math import comb
from pathlib import Path

from medharness import registry, selection, study_memory
from medharness.pipeline import Harness, State

# Convenience sample of primary reports. Only the name and topic enter the query.
CASES = [
    ("DAPA-HF", "dapagliflozin heart failure reduced ejection fraction", "31535829"),
    ("EMPEROR-REDUCED", "empagliflozin heart failure reduced ejection fraction", "32865377"),
    ("EMPEROR-PRESERVED", "empagliflozin heart failure preserved ejection fraction", "34449189"),
    ("PARADIGM-HF", "sacubitril valsartan heart failure", "25176015"),
    ("EMPA-REG OUTCOME", "empagliflozin type 2 diabetes cardiovascular", "26378978"),
    ("DECLARE-TIMI 58", "dapagliflozin type 2 diabetes cardiovascular", "30415602"),
    ("RE-LY", "dabigatran warfarin atrial fibrillation", "19717844"),
    ("KEYNOTE-024", "pembrolizumab PD-L1 lung cancer", "27718847"),
    ("KEYNOTE-042", "pembrolizumab PD-L1 lung cancer", "30955977"),
    ("KEYNOTE-189", "pembrolizumab chemotherapy nonsquamous lung cancer", "29658856"),
    ("KEYNOTE-407", "pembrolizumab chemotherapy squamous lung cancer", "30280635"),
    ("KEYNOTE-048", "pembrolizumab head neck cancer", "31679945"),
    ("SPRINT", "intensive blood pressure", "26551272"),
    ("SUSTAIN-6", "semaglutide type 2 diabetes cardiovascular", "27633186"),
    ("FOURIER", "evolocumab atherosclerosis cardiovascular", "28304224"),
    ("SELECT", "semaglutide overweight obesity cardiovascular", "37952131"),
]


def registration(doc):
    codes = set(registry._CODE.findall(doc.get("abstract", "").upper()))
    return codes.pop() if len(codes) == 1 else None


def name_pattern(name):
    return re.compile(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", re.I)


def compare_links(h, docs, name):
    """Treat code mentions as retrieval hints, separately test strict name attribution."""
    pattern = name_pattern(name)
    mentions = {}
    strict = []
    named = 0
    for doc in docs:
        if not pattern.search(doc["title"] + " " + doc["abstract"]):
            continue
        named += 1
        code = registration(doc)
        if not code:
            continue
        key = doc["key"]
        mentions[key] = code
        spans = [sp for sp in h.spans_of(doc) if sp["view"] == "abstract" and code in sp["text"].upper()]
        line = next((sp for sp in spans if pattern.search(sp["text"])), None)
        strict.append(dict(id=key, key=key, study=name, registration=code,
                           registration_sentence=line["text"] if line else ""))
    graph = study_memory.build(strict)
    known = {r["key"]: r["study_id"] for r in graph["findings"] if r["study_id"] != "unknown"}
    pairs = {(a, b) for a, b in combinations(known, 2) if known[a] == known[b]}
    edges = {(e["source"], e["target"]) for e in graph["edges"] if e["relation"] == "same_study"}
    if pairs != edges:
        raise ValueError(f"Join and graph disagree on {name}")
    conflicts = sum(mentions[a] != mentions[b] for a, b in combinations(mentions, 2))
    return dict(named=named, mentions=mentions, different_codes=conflicts, strict=known, links=len(edges))


def reserve(ranked, candidate, slots):
    """One first slot, never a thirteenth paper."""
    return list(dict.fromkeys(([candidate] if candidate else []) + ranked))[:slots]


def vote(registrations):
    supported = [code for code, n in Counter(registrations.values()).items() if n >= 2]
    return supported[0] if len(supported) == 1 else None


def earliest(docs):
    """Hold W3's randomized-report preferences fixed in the name and code controls."""
    reports = [d for d in docs if "Randomized Controlled Trial" in d["pub_types"]
               and not registry._SECONDARY.search(d["title"])
               and re.search(r"\b(?:results|hazard ratio|risk ratio|relative risk)\b", d["abstract"], re.I)]
    if reports:
        return min(reports, key=lambda d: (d["year"] or 9999, len(d["title"]), d["key"]))["key"]
    return None


def retrieve(h, name, topic, slots):
    question = (f"In the {name} trial of {topic}, what was the primary outcome "
                "and the effect estimate with confidence interval?")

    def search(query, k):
        docs = [h._doc(hit) for hit in h.pubmed.search(query, k)]
        return [d for d in docs if h._eligible(d, None)]

    def trial_rank(docs):
        return [d["key"] for d in selection.trial_order(docs, question)[0]]

    docs = search(question, 200)
    plain = [d["key"] for d in docs]
    primary = trial_rank(docs)
    extra = {d["key"]: d for d in docs + search(topic, 64)}
    state = State("audit", question, docs={d["key"]: d for d in docs})
    registry.retrieve(h, state, dict(limit=1, min_reports=2, depth=64))
    hint = state.events[-1]["leads"][0] if state.events else {}
    candidate = hint.get("candidate")
    bundles = list(registry.bundles(h, state))
    choices = dict(bm25=plain[:slots], trial=primary[:slots], trial_topic=trial_rank(list(extra.values()))[:slots],
                   bm25_registry=reserve(plain, candidate, slots), trial_registry=reserve(primary, candidate, slots),
                   trial_bundle=reserve(primary, bundles[0] if bundles else None, slots))
    # Exploratory controls get the exact name slot of this single-trial template.
    links = compare_links(h, docs, name)
    pattern = name_pattern(name)
    by_name = earliest(d for d in docs if pattern.search(d["title"] + " " + d["abstract"]))
    code = vote(links["mentions"])
    strong = vote(links["strict"])

    def report(pool, number):
        if number:
            return earliest(d for d in pool if number in registry._CODE.findall(d["abstract"].upper()))
        return None

    by_code = report(docs, code)
    expanded = {n: report(search(n, 64), n) for n in sorted({code, strong} - {None})}
    variants = dict(exact_name=by_name, local_code=by_code, extra_code=expanded.get(code),
                    strict_code=expanded.get(strong))
    choices.update({k: reserve(plain, v, slots) for k, v in variants.items()})
    result = dict(name=name, question=question, bm25=plain, choices=choices, lead=hint, bundles=bundles,
                  links=links, variants=variants)
    return result, docs


def evaluate(h, result, docs, target):
    paper = h.pubmed.get("pmid", target)
    if not paper or not h._eligible(h._doc(paper), None) or not registration(paper):
        raise ValueError(f"Expected an eligible registered reference for PMID {target}")
    code = registration(paper)
    lead = result["lead"]
    # This ablation removes the primary paper only from the vote, never the index.
    remaining = [d for d in docs if d["key"] != target]
    other = registry.leads(result["question"], remaining)[:1]
    scoped = {k: v for k, v in result["links"]["mentions"].items() if k != target}
    plain = result["bm25"]
    result.update(target=target, title=paper["title"], code=code,
                  rank=plain.index(target) + 1 if target in plain else None,
                  other_lead=other[0] if other else {}, other_scoped_code=vote(scoped),
                  hits={k: target in v for k, v in result["choices"].items()},
                  located=lead.get("candidate") == target, bundled=target in result["bundles"])
    return result


def summarize(rows):
    hits = Counter(k for row in rows for k, hit in row["hits"].items() if hit)
    totals = Counter()
    for row in rows:
        links = row["links"]
        totals.update(eligible_pool=int(row["rank"] is not None), located=row["located"],
                      bundled=row["bundled"], other_vote=row["other_lead"].get("code") == row["code"],
                      other_scoped_vote=row["other_scoped_code"] == row["code"],
                      named=links["named"], single_code=len(links["mentions"]),
                      single_code_pairs=comb(len(links["mentions"]), 2),
                      different_codes=links["different_codes"], strict_rows=len(links["strict"]),
                      linked_questions=links["links"] > 0, same_study=links["links"])
    return dict(hits=dict(hits), **totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", default="data/index/pubmed")
    parser.add_argument("--slots", type=int, default=12)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if not 1 <= args.slots <= 200:
        parser.error("Use 1 to 200 reading slots")
    h = Harness(dict(paths=dict(pubmed_index=args.index), retrieval=dict(use_pmc=False),
                     llm=dict(base_url="", model="unused")))
    rows = [evaluate(h, *retrieve(h, name, topic, args.slots), target) for name, topic, target in CASES]
    totals = summarize(rows)
    for row in rows:
        print(row["name"], row["rank"], row["lead"].get("candidate"), row["bundled"], row["links"]["links"])
    print(totals)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(dict(slots=args.slots, totals=totals, rows=rows), indent=2) + "\n")


if __name__ == "__main__":
    main()
