"""Read-only analysis of retired STOP paths. No generation, rescoring or network calls."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts import p1_blind, p1_checkpoint, p2_blind, p2_checkpoint, p3_blind, p3_checkpoint


OUT = Path("docs/results/stop_audit")
PANELS = [(p1_checkpoint, p1_blind), (p2_checkpoint, p2_blind), (p3_checkpoint, p3_blind)]


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify(path, digest):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == digest, str(path))
    return raw


def frames(k, ckpt, review):
    src = Path(f"docs/results/p{k}")
    root = Path(f"data/p{k}/checkpoint")
    hashes = {**p1_checkpoint.hashes(src / "freeze.sha256"), **p1_checkpoint.hashes(src / "score.sha256")}
    audit = json.loads(verify(root / "audit.json", hashes[str(root / "audit.json")]))
    paths = verify(root / "paths.jsonl", audit["sha256"])
    check(sha256(paths).hexdigest() == hashes[str(root / "paths.jsonl")], "checkpoint")
    rows = {p["qid"]: p for p in map(json.loads, paths.splitlines())}
    votes = json.loads(verify(src / "readings.json", hashes[str(src / "readings.json")]))
    scores = {r["qid"]: r["arms"]["STOP"] for r in votes}
    gold = {g["qid"]: g for g in map(json.loads, verify(review.GOLD, review.GOLD_SHA).splitlines())}
    check(set(gold) == set(rows) == set(scores) == set(review.QIDS), "panel")
    for t in ckpt.traces(review.GOLD.parent.parent, audit["source_sha256"]["traces"]):
        q = t["qid"]
        p = rows.pop(q)
        check(t["answer"] == p["answer"] and p["question"] == gold[q]["question"], q)
        yield p, scores[q], gold[q], t
    check(not rows, "incomplete")


def annotations():
    notes = {}
    for line in (OUT / "notes.txt").read_text().splitlines():
        idx, kind, field, anchor, spans, note = line.split(" ", 5)
        check(idx not in notes and len(idx) == 4, idx)
        notes[idx] = dict(kind=kind, field=field, anchor=None if anchor == "-" else int(anchor),
                          context=spans.split(","), note=note)
    return notes


def locations(path, trace):
    selected = set(s for r in path["answer"] for s in r["spans"])
    pool = set(path["spans"])
    check(selected | {i for c in path["candidates"].values() for i in c["spans"]} == pool, path["qid"])
    exposed = {i for e in trace["events"] if e["stage"] in ("report_read", "study_map") and not e.get("error")
               for i in e["sources"]}
    return selected, pool, exposed


def counts(rows, key):
    return dict(sorted(Counter(r[key] for r in rows).items()))


def reference_location(ids, pmid, selected, pool, exposed, trace):
    if ids <= selected:
        return "selected"
    if ids <= pool:
        return "candidate"
    if ids <= exposed | pool:
        return "reader"
    if ids <= trace["spans"].keys():
        return "trace"
    if pmid in trace["docs"]:
        return "document"
    return "absent"


def credit_groups(score, index):
    groups = [r["groups"][index] for r in score["readers"].values()]
    full = {j for j, v in enumerate(score["verdicts"], 1) if v["support"] == "full"}
    good = [[g for g in reader if set(g) <= full] for reader in groups]
    return groups, good


def lineage(trace, answer_row, reference_ids, context_ids):
    """Equality gives compatible origins. It cannot prove which duplicate won."""
    matches, seen, proposals = [], [], []
    refs = reference_ids & set(answer_row["spans"])
    for n, e in enumerate(trace["events"], 1):
        stage = e["stage"]
        if stage in ("report_read", "study_map") and not e.get("error"):
            if refs.intersection(e["sources"]) and set(context_ids).issubset(e["sources"]):
                seen.append(dict(n=n, stage=stage, tokens=sum(e["usage"][s] for s in ("prompt", "completion"))))
        if stage == "claim_decision":
            if e.get("result") == answer_row:
                matches.append(dict(n=n, stage=stage, action=e["action"]))
            continue
        if stage not in ("study_check", "report_check"):
            continue
        proposal = e.get("candidate") or {}
        if proposal == answer_row and e.get("accepted"):
            matches.append(dict(n=n, stage=stage, action="accepted"))
        if refs.intersection(e.get("result_ids", [])):
            proposals.append(dict(n=n, stage=stage, accepted=e["accepted"], text=proposal.get("text"),
                                  flags=e.get("flags") or [], result_ids=e.get("result_ids"),
                                  context_in_citations=set(context_ids).issubset(proposal.get("spans", []))))
    return dict(matches=matches, calls=seen, proposals=proposals)


def question_links():
    links = {}
    for line in (OUT / "requirements.txt").read_text().splitlines():
        idx, event, tag, quote = line.split(" ", 3)
        check(idx not in links and tag in {"direct", "mixed", "extra"}, idx)
        links[idx] = (event, tag, quote)
    return links


def inspect_link(idx, trace, path, item, links):
    event, tag, quote = links.pop(idx)
    check(quote in path["question"], idx)
    item.update(prompt=tag, quote=quote, example=None, prior="unresolved")
    if event == "-":
        return
    matches = [p for p in item["history"]["proposals"] if p["n"] == int(event)]
    check(len(matches) == 1 and matches[0]["context_in_citations"], idx)
    sample = matches[0]
    original = trace["events"][int(event) - 1]["candidate"]
    check(matches[0]["accepted"] or not any(p["accepted"] and p["text"] == original["text"]
                                          for p in item["history"]["proposals"]), idx)
    equivalent = [c for c, record in path["candidates"].items() if original == record]
    item["prior"] = "accepted" if sample["accepted"] else "rejected"
    check(original["text"] not in [r["text"] for r in path["answer"]], idx)
    item["example"] = dict(event=int(event), equivalent=equivalent,
                           eligible=sorted(set(equivalent).intersection(path["eligible"])),
                           spans=original["spans"])


def exposure(path, earned, touched, direct):
    # No edits. Sentence-level exposure is distinct from joint exposure to a set.
    broad = {j for j, a in enumerate(path["answer"], 1)
             if len({path["spans"][s]["key"] for s in a["spans"]}) == 1
             and sum(path["spans"][s]["view"] != "title" for s in a["spans"]) >= 2}
    required = {k: set.union(*(set.intersection(*map(set, gs)) for gs in readers))
                for k, readers in earned.items()}
    need = set().union(*required.values())
    return dict(broad=sorted(broad), broad_local=sorted(broad & touched),
                broad_direct=sorted(broad & direct), broad_required=sorted(broad & need),
                broad_targets=[key for key, ids in required.items() if ids & broad],
                overlap=sorted(broad & touched & need), direct=sorted(direct),
                direct_required=sorted(direct & need), required_by_target={k: sorted(v) for k, v in required.items()})


def inspect(k, path, score, gold, trace, notes, links):
    q = path["qid"]
    selected, pool, exposed = locations(path, trace)
    misses, earned = [], {}
    check(len(path["answer"]) == len(score["verdicts"]), q)
    for j, fact in enumerate(gold["nuggets"]):
        key = q + "." + fact["id"]
        idx = str(k) + q[-2:] + str(j + 1)
        groups, good = credit_groups(score, j)
        check(all(groups) == (key in score["credited"]) and all(good) == (key in score["grounded"]), key)
        if all(good):
            earned[key] = good
            continue
        label = notes.pop(idx)
        kind = label["kind"]
        tier = "support" if all(groups) else "split" if any(groups) else "neither"
        check((tier == "support") == (kind == "screen"), key)
        pmid = fact["source_pmid"]
        refs = set(fact["source_span_ids"])
        check(refs and all(s.startswith(pmid + "#") for s in refs), key)
        pos = label["anchor"]
        atom = path["answer"][pos - 1] if pos else None
        ids = [pmid + "#" + suffix for suffix in label.pop("context")]
        source = {sid: trace["spans"][sid]["text"] if sid in trace["spans"] else None for sid in ids}
        own = set(atom["spans"]) if atom else set()
        where = reference_location(set(ids), pmid, selected, pool, exposed, trace)
        if set(ids) <= own:
            where = "own"
        if kind in {"local", "adjacent", "selected", "candidate"}:
            check(where == {"local": "own", "adjacent": "own"}.get(kind, kind), (key, where))
        if kind == "outside":
            check(where not in {"own", "selected", "candidate"}, key)
        if kind == "local":
            check(tier == "neither" and own and all(s.startswith(pmid + "#") for s in own), key)
            check(all(not s.endswith("#t") for s in ids), key)
        candidates = {cid: {"selected": cid in path["selected"], "eligible": cid in path["eligible"],
                            "blocked": cid in path["blocked"]}
                      for cid, c in path["candidates"].items() if set(ids) & set(c["spans"])}
        reasons = [r["reasons"][j] for r in score["readers"].values()]
        flags = sorted({i for reader in groups for group in reader for i in group
                        if score["verdicts"][i - 1]["support"] != "full"})
        misses.append(dict(id=key, tier=tier, pmid=pmid, target=fact["text"], **label, material=where,
                           reference_stage=reference_location(refs, pmid, selected, pool, exposed, trace),
                           reference_ids=sorted(refs), witnesses=source, candidates=candidates,
                           witness_in_reader=all(i in exposed for i in ids),
                           result_line_in_anchor=bool(own & refs), full_anchor=bool(
                               pos and score["verdicts"][pos - 1]["support"] == "full"),
                           reader_reasons=reasons, reader_groups=groups, failed_sentences=flags,
                           history=lineage(trace, atom, refs, ids) if kind == "local" else None))
        if kind == "local":
            inspect_link(idx, trace, path, misses[-1], links)
    direct = {m["anchor"] for m in misses if m.get("prompt") == "direct"}
    touched = {m["anchor"] for m in misses if m["kind"] == "local"}
    dependent = [key for key, groups in earned.items()
                 if any(all(touched.intersection(g) for g in reader) for reader in groups)]
    linked = [key for key, groups in earned.items()
              if any(touched.intersection(g) for reader in groups for g in reader)]
    for m in misses:
        if m["kind"] == "local":
            check({e["stage"] for e in m["history"]["calls"]} == {"report_read", "study_map"}, m["id"])
    stages = {}
    for stage in ("report_read", "study_map", "report_check", "study_check"):
        calls = [e["usage"] for e in trace["events"] if e["stage"] == stage and e.get("usage")]
        stages[stage] = dict(calls=len(calls), tokens=sum(c["prompt"] + c["completion"] for c in calls))
    refs = {sid: path["spans"][sid]["text"] for sid in sorted(selected)}
    targets = {q + "." + n["id"]: n["text"] for n in gold["nuggets"]}
    papers = {pid: d["title"] for pid, d in path["docs"].items() if pid in {s.split("#")[0] for s in refs}}
    return dict(panel=k, qid=q, question=path["question"], targets=targets, excerpts=refs,
                papers=papers, earned=list(earned), misses=misses,
                affected=linked, required=dependent, touched=sorted(touched), stages=stages,
                exposure=exposure(path, earned, touched, direct),
                answer=path["answer"], verdicts=score["verdicts"], cost=path["cost"])


def summarize(questions):
    missed = [m for q in questions for m in q["misses"]]
    local = [m for m in missed if m["kind"] == "local"]
    other = [m for m in missed if m["kind"] == "outside"]
    earned = sum(len(q["earned"]) for q in questions)
    check(earned + len(missed) == len(questions) * 4, "denominator")
    screened = [m for m in missed if m["tier"] == "support"]
    stages = {name: {key: sum(q["stages"][name][key] for q in questions)
                     for key in ("calls", "tokens")} for name in questions[0]["stages"]}
    origins = Counter()
    exposed = Counter()
    touched_calls = {}
    for m in local:
        h = m["history"]
        origins["+".join(sorted({e["stage"] for e in h["matches"]})) or "other"] += 1
        exposed["+".join(sorted({e["stage"] for e in h["calls"]})) or "other"] += 1
        for c in h["calls"]:
            touched_calls[(m["id"].split(".")[0], c["n"])] = c["tokens"]
    exposure_sum = {key: sum(len(q["exposure"][key]) for q in questions)
                    for key in questions[0]["exposure"] if key != "required_by_target"}
    direct = [m for m in local if m["prompt"] == "direct"]
    return dict(exposure=exposure_sum, request=counts(local, "prompt"), prior=counts(local, "prior"),
                direct_prior=counts(direct, "prior"), direct_questions=sum(bool(q["exposure"]["direct"]) for q in questions),
                questions=len(questions), origins=dict(origins), co_exposure=dict(exposed),
                matching_reader_calls=len(touched_calls), matching_reader_tokens=sum(touched_calls.values()), targets=4 * len(questions), grounded=earned,
                missed=len(missed), tier=counts(missed, "tier"), kinds=counts(missed, "kind"),
                reference_stage=counts(missed, "reference_stage"),
                outside=counts(other, "material"), screen=counts(screened, "field"),
                screen_unique_questions=len({m["id"].split(".")[0] for m in screened}),
                local_fields=counts(local, "field"), local_full=sum(m["full_anchor"] for m in local),
                local_result_overlap=sum(m["result_line_in_anchor"] for m in local),
                local_questions=sum(bool(q["touched"]) for q in questions),
                local_sentences=sum(len(q["touched"]) for q in questions),
                answer_sentences=sum(len(q["answer"]) for q in questions),
                dependent=sum(len(q["required"]) for q in questions),
                linked=sum(len(q["affected"]) for q in questions),
                single_report=sum(len({i.split("#")[0] for i in a["spans"]}) == 1
                                  for q in questions for a in q["answer"]),
                tokens=sum(q["cost"]["prompt_tokens"] + q["cost"]["completion_tokens"] for q in questions),
                archived_stages=stages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    notes, links = annotations(), question_links()
    questions = sorted([inspect(k, *frame, notes, links) for k, panel in enumerate(PANELS, 1)
                        for frame in frames(k, *panel)], key=lambda q: (q["panel"], q["qid"]))
    check(not notes and not links and len(questions) == 48, "unused notes or incomplete set")
    summary = {f"P{k}": summarize([q for q in questions if q["panel"] == k]) for k in range(1, 4)}
    summary["all"] = summarize(questions)
    for name, value in (("summary", summary), ("questions", questions)):
        path = OUT / (name + ".json")
        raw = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
        if args.check:
            check(path.read_bytes() == raw, name)
        else:
            path.write_bytes(raw)
    print(json.dumps(summary["all"], ensure_ascii=False))


if __name__ == "__main__":
    main()
