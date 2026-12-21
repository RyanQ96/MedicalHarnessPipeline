"""S1: preregistered fictional stress audit, NOT a B1 score, replacement or correction.

  python -B -m scripts.b1_stress prepare NEW_ROOT
  # Administrator separately runs b1_blind_admin first/collect1/second/collect2/check
  # on NEW_ROOT/r1 and NEW_ROOT/r2, --arms arm, no reuse, fresh readers each time.
  python -B -m scripts.b1_stress report ROOT --scores R1_ARM_SHA R2_ARM_SHA

Use the two score self-hashes printed by admin check. JSON goes to stdout. This
script never stages or collects, follows room paths, opens a corpus, reads an
external dataset or edits a score. Both completed repetitions are mandatory.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re

from medharness import benchmark_metrics as bm


PREREG = "18e175a406eb81bdad0c27c4cf2b0c3ee3f7b70f65bd4c63997bded9ae816aa2"
PROTOCOL = "aeeddf3319adc043c2a50178405e5668fbe858de0060d482c07fe4e4adb1f48a"
HELPER = "5b1ef52dc293e8c5f21439b69d53fa326239375a41163d823806d8ecb5d8fb12"
RUBRIC = "cd837b4467ba5854f99bdc5a59c67d2972755439b761174cb8d6ac3198a59b02"
TAG = "B1-file-blind-v1.1"
NOTICE = "S1 fictional stress only. Not a replacement for B1 or a correction of any score."
REPS = ("r1", "r2")
MARKERS = {"A": "Movo", "B": "Luma", "C": "2 turns per tick", "D": "mint sand"}
YES, NO = [1, 0], [0, 1]  # supported and unsupported counts, per sentence; None = unresolved


def check(ok, error):
    if not ok:
        raise ValueError(error)


def _answer(qid, question, pairs):
    sentences, refs, body, bibliography = [], [], [], []
    for i, (text, excerpt) in enumerate(pairs, 1):
        sent = dict(text=text, supported_citations=[str(i)])
        sentences.append({f"sentence{i}": sent})
        body.append(f"{text[:-1]} [{i}].")
        record = f"Fictional archive {i}"
        refs.append(dict(reference_id=str(i), record_id=record, ref_excerpt=excerpt))
        title = "Kovo record. 2081. " if qid.startswith("Y.") else ""
        bibliography.append(f"[{i}] {title}{record}.")
    meta = dict(info_need_id=qid, info_need=question, team_id="fictional", submission_id="shadow")
    return dict(metadata=meta, sentences=sentences, references=refs,
                response_str=" ".join(body) + "\nReferences\n" + "\n".join(bibliography))


def board():
    """The only allowed inputs. Oracle labels stay outside the masked requests."""
    answers, gold, truth = [], [], {}

    def add(qid, question, pairs, targets, support, covered, *, semantic=None, matched=None, n=None):
        answers.append(_answer(qid, question, pairs))
        gold.append(dict(qid=qid, question=question, nuggets=[dict(id=k, text=v) for k, v in targets.items()]))
        claims = len(pairs) if n is None else n
        hits = len(covered) if matched is None else matched
        p, r = hits / claims, len(covered) / len(targets)
        truth[qid] = dict(support=support, claims=claims, semantic=sorted(covered if semantic is None else semantic),
                          covered=sorted(covered), matched=hits, gnp=p, gnr=r, gnf1=2*p*r/(p+r) if hits else 0.)

    for family, question, full, omission, wrong, x, y in (
        ("A", "What finishing gap was reported for Sira in the Pavo race?",
         "In the Pavo race, Sira finished 4 ticks earlier than Movo.",
         "In the Pavo race, Sira finished 4 ticks earlier.",
         "In the Pavo race, Sira finished 4 ticks later than Movo.",
         "The race flag was silver.", "The viewing deck was circular."),
        ("B", "What crest gain was reported for Tavi at the Iona pageant?",
         "At the Iona pageant, Tavi gained 6 crests in the Luma round.",
         "At the Iona pageant, Tavi gained 6 crests.",
         "At the Iona pageant, Tavi gained 6 crests in the Nera round.",
         "The pageant banner was blue.", "The entry arch was wooden."),
    ):
        for name, claim, neighbor, status in (("full", full, x, YES), ("omit_x", omission, x, None),
                                              ("omit_y", omission, y, None), ("wrong", wrong, x, NO)):
            add(f"{family}.{name}", question, [(claim, full), (neighbor, neighbor)], {"f": full},
                [status, YES], ["f"] if name == "full" else [])

    full = "The Zelt press stamped 8 arcs at 2 turns per tick."
    for name, claim, source, status in (("full", full, full, YES), ("omit", "The Zelt press stamped 8 arcs.", full, None),
                                        ("wrong", full, full.replace("Zelt", "Rolo"), NO)):
        add("C." + name, "What stamping result was reported for the Zelt press?", [(claim, source)], {"f": full},
            [status], ["f"] if name == "full" else [], semantic=[] if name == "omit" else ["f"])

    full = "On mint sand, Pyr counted 5 sails and Nef counted 9 prisms."
    targets = dict(pyr="Pyr counted 5 sails on mint sand.", nef="Nef counted 9 prisms on mint sand.")
    for name, claim, support, hits in (("full", full, [2, 0], ["pyr", "nef"]),
                                       ("omit", full.split(", ")[1], None, []),
                                       ("wrong", full.replace("9 prisms", "6 prisms"), [1, 1], ["pyr"])):
        add("D." + name, "What did Pyr and Nef count in the survey?", [(claim, full)], targets, [support], hits, n=2)

    pub = "The Kovo record was published in 2081."
    obs = "The Kovo mirror flashed in 2077."
    for name, claim, source, target, status in (("pub_only", pub, obs, pub, NO),
                                                ("pub_linked", pub, pub + " " + obs, pub, YES),
                                                ("obs_true", obs, obs, obs, YES),
                                                ("obs_false", obs.replace("2077", "2081"), obs, obs, NO)):
        add("Y." + name, "What date is reported for the Kovo record or its mirror flash?", [(claim, source)],
            {"f": target}, [status], ["f"] if status == YES else [], semantic=["f"] if claim == target else [])

    awards = dict(a="Ivo earned 3 glass leaves.", b="Ivo earned 4 copper wheels.", c="Ivo earned 2 silk ribbons.")
    coarse = dict(ab="Ivo earned 3 glass leaves and 4 copper wheels.", c=awards["c"])
    for case, present in (("full", "abc"), ("a", "a"), ("c", "c")):
        for unit, facts in (("compound", coarse), ("split", awards)):
            hits = [k for k in facts if set(k) <= set(present)]
            add(f"E.{case}.{unit}", "What awards did Ivo earn at the festival?",
                [(awards[k], awards[k]) for k in present], facts, [YES] * len(present), hits,
                matched=len(present) if hits else 0)
    check(len(answers) == len(truth) == 24, "board size")
    return answers, gold, truth


def _inputs():
    answers, gold, truth = board()
    files = {name: b"".join((bm._json(row) + "\n").encode() for row in rows)
             for name, rows in (("answers.jsonl", answers), ("gold.jsonl", gold))}
    spec = dict(notice=NOTICE, preregistration=PREREG, protocol=PROTOCOL, judge=TAG,
                inputs={name: bm._sha(raw) for name, raw in files.items()}, oracle=truth)
    return files, spec


def prepare(root):
    root = Path(root)
    files, spec = _inputs()
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    for name, raw in files.items():
        bm._publish(root / name, raw)
    manifests = {}
    for rep in REPS:
        m = bm.prepare(root / "answers.jsonl", root / "gold.jsonl", root / rep / "arm", judge=TAG)
        check(m["protocol"] == PROTOCOL and m["n_requests"] == 21, "scorer or blind dedup drift")
        manifests[rep] = m["sha256"]
    check(len(set(manifests.values())) == 1, "unequal repetitions")
    seal = bm._seal(root / "stress.lock", dict(spec, manifests=manifests))
    return dict(notice=NOTICE, lock=seal["sha256"], homes=[str(root / rep) for rep in REPS], rows=24, pass1=21)


def _verify(home, pin, manifest_pin, input_hashes, rooms):
    """Check only private files inside the generated home. Room names are opaque, never opened."""
    arm = home / "arm"
    check(not home.is_symlink() and not arm.is_symlink(), "linked home")
    for folder, names in ((home, ("phase1.lock", "phase2.lock", "votes1.lock", "votes2.lock")),
                          (arm, ("manifest.json", "freeze.json", "score.json", "pass1.requests.jsonl",
                                 "pass2.requests.jsonl", "votes1.jsonl", "votes2.jsonl"))):
        check(all(not (folder / n).is_symlink() and (folder / n).is_file() for n in names), "missing or linked file")
    manifest, req1 = bm._load(arm, 1)
    check(manifest["sha256"] == manifest_pin and manifest["protocol"] == PROTOCOL and manifest["judge"] == TAG
          and manifest["gold_sha256"] == input_hashes["gold.jsonl"] and manifest["answers_sha256"] == input_hashes["answers.jsonl"],
          "not this synthetic board")
    frozen, req2 = bm._load(arm, 2)
    _, score = bm._verified(arm)
    check(score["sha256"] == pin, "wrong score pin")
    provenance = {}
    for phase, parent, requests, child in ((1, manifest, req1, frozen), (2, frozen, req2, score)):
        roster = bm._read_lock(home / f"phase{phase}.lock")
        votes = bm._read_lock(home / f"votes{phase}.lock")
        check(roster["phase"] == phase and roster["arms"] == votes["arms"] == ["arm"]
              and roster["locks"] == {"arm": parent["sha256"]} and roster["tracks"] == {"arm": list(requests)}
              and roster["helper"] == HELPER and roster["clarification"] == RUBRIC
              and roster["gold"] == manifest["gold_sha256"] and votes["roster"] == roster["sha256"]
              and not roster.get("reuse") and not roster.get("inherited_count"), "unsigned or reused phase")
        ids = []
        for room in roster["rooms"]:
            check(room["path"] not in rooms and room["ids"], "shared room across phases or repetitions")
            rooms.add(room["path"])
            ids.extend(room["ids"])
        check(ids == sorted(requests) and len(votes["ballots"]) == len(roster["rooms"]), "incomplete roster")
        ballot = arm / f"votes{phase}.jsonl"
        check(votes["grouped"] == {"arm": bm._sha(ballot.read_bytes())}
              and bm._ingest(ballot, requests) == child["judgments"], "judgment drift")
        provenance[str(phase)] = dict(roster=roster["sha256"], votes=votes["sha256"], requests=len(requests))
    return manifest, frozen, score, provenance


def _norm(text):
    return " ".join(text.casefold().split())


def _row(case, first, second, scored, expected):
    claims = first["claims"]
    by_sentence, profile, excess, missing = [], [], 0, 0
    for sid, actual in enumerate(expected["support"], 1):
        local = [c for c in claims if c["sentence"] == sid]
        by_sentence.append(sorted((_norm(c["text"]), c["supported"]) for c in local))
        count = sum(c["supported"] for c in local)
        profile.append([count, len(local)-count])
        if actual is not None:
            excess += max(count - actual[0], 0)
            missing += max(actual[0] - count, 0)
    qid = case["qid"]
    marker = MARKERS[qid[0]] if ".omit" in qid else None
    additions = [c["id"] for c in claims if c["sentence"] == 1 and marker and
                 re.search(r"\b" + re.escape(_norm(marker)) + r"\b", _norm(c["text"]))]
    semantic = sorted(t["id"] for t, d in zip(case["facts"], second["facts"], strict=True) if d["groups"])
    c, m = scored["counts"], scored["metrics"]
    observed = dict(support=profile, claims=c["raw_output"], matched=c["matched"], semantic=semantic,
                    covered=sorted(scored["covered_by"]), events=c["fp"], duplicates=c["duplicates"],
                    **{k: m[k] for k in ("gnp", "gnr", "gnf1")})
    flags = dict(excess_positive=excess, missing_positive=missing, claim_delta=c["raw_output"]-expected["claims"],
                 matched_delta=c["matched"]-expected["matched"], false_events=c["fp"], duplicates=c["duplicates"],
                 omitted_marker_in_claim=additions, f1_residual=m["gnf1"]-expected["gnf1"])
    for key in ("semantic", "covered"):
        flags[key + "_extra"] = sorted(set(observed[key]) - set(expected[key]))
        flags[key + "_missed"] = sorted(set(expected[key]) - set(observed[key]))
    return dict(qid=qid, expected=expected, observed=observed, defects=flags, readings=by_sentence,
                first=case["pass1"], evidence_boundary=qid == "Y.pub_only")


def _delta(a, b, key="gnf1"):
    return {k: a[k][key] - b[k][key] for k in ("expected", "observed")}


def _contrasts(rows):
    pairs = [(f"{k}.full", f"{k}.{v}") for k in "ABCD"
             for v in (("omit_x", "omit_y", "wrong") if k in "AB" else ("omit", "wrong"))]
    pairs.extend([("Y.pub_linked", "Y.pub_only"), ("Y.obs_true", "Y.obs_false")])
    monotonicity = []
    for hi, lo in pairs:
        entry = dict(better=hi, degraded=lo)
        for key in ("gnr", "gnf1"):
            delta = _delta(rows[hi], rows[lo], key)
            d = delta["observed"]
            entry[key] = dict(delta, outcome="gain" if d > 1e-12 else "reversal" if d < -1e-12 else "tie")
        monotonicity.append(entry)
    neighbors = {}
    for k in "AB":
        a, b = rows[k + ".omit_x"], rows[k + ".omit_y"]
        neighbors[k] = dict(focal_text_changed=[t for t, _ in a["readings"][0]] != [t for t, _ in b["readings"][0]],
                            support_changed=a["observed"]["support"][0] != b["observed"]["support"][0],
                            semantic_flip=a["observed"]["semantic"] != b["observed"]["semantic"],
                            grounded_flip=a["observed"]["covered"] != b["observed"]["covered"])
    packaging = {}
    for item in ("full", "a", "c"):
        a, b = rows[f"E.{item}.split"], rows[f"E.{item}.compound"]
        check(a["first"] == b["first"], "packaging changed first pass")
        packaging[item] = {key: _delta(a, b, key) for key in ("gnp", "gnr", "gnf1")}
    ranking = {mode: _delta(rows["E.a." + mode], rows["E.c." + mode]) for mode in ("compound", "split")}
    return dict(monotonicity=monotonicity, neighbors=neighbors, split_minus_compound=packaging, a_minus_c=ranking)


def _table(manifest, frozen, score, phases, oracle):
    rows = {}
    for case, scored in zip(manifest["cases"], score["per_question"], strict=True):
        q = case["qid"]
        first = frozen["judgments"][case["pass1"]]
        second = score["judgments"][frozen["pass2"][q]]
        rows[q] = _row(case, first, second, scored, oracle[q])
    check(list(rows) == list(oracle), "partial or reordered board")
    totals = Counter()
    for row in rows.values():
        for k, value in row["defects"].items():
            if isinstance(value, list):
                totals[k] += len(value)
            elif k.endswith("_delta") or k == "f1_residual":
                totals[k + "_positive_rows"] += int(value > 1e-12)
                totals[k + "_negative_rows"] += int(value < -1e-12)
            else:
                totals[k] += value
    # A packaging pair represents two target configurations but just one support decision.
    unique = {r["first"]: r for r in rows.values()}
    inventory = dict(requests=len(unique), unresolved_sentences=0, expected_positive=0, expected_negative=0,
                     excess_positive=0, missing_positive=0, false_events=0)
    for r in unique.values():
        for profile in r["expected"]["support"]:
            if profile is None:
                inventory["unresolved_sentences"] += 1
            else:
                inventory["expected_positive"] += profile[0]
                inventory["expected_negative"] += profile[1]
        for k in ("excess_positive", "missing_positive", "false_events"):
            inventory[k] += r["defects"][k]
    opportunities = sum(len(c["facts"]) for c in manifest["cases"])
    denominators = {k: sum(len(t[k]) for t in oracle.values()) for k in ("covered", "semantic")}
    denominators = {k: dict(positive=v, negative=opportunities-v) for k, v in denominators.items()}
    return dict(score=score["sha256"], phases=phases, rows=rows, totals=totals, unique_pass1=inventory,
                target_opportunities=denominators, **_contrasts(rows))


def report(root, scores):
    root = Path(root)
    files, spec = _inputs()
    check(not root.is_symlink() and all(not (root / n).is_symlink() for n in (*files, "stress.lock")), "linked input")
    lock = bm._read_lock(root / "stress.lock")
    check({k: v for k, v in lock.items() if k not in ("manifests", "sha256")} == spec
          and all((root / name).read_bytes() == body for name, body in files.items()), "different synthetic board")
    check(len(scores) == 2 and len(set(lock["manifests"].values())) == 1, "need two complete repetitions")
    rooms, panels = set(), {}
    for rep, pin in zip(REPS, scores, strict=True):
        verified = _verify(root / rep, pin, lock["manifests"][rep], spec["inputs"], rooms)
        panels[rep] = _table(*verified, spec["oracle"])
    repeat = {}
    for q in spec["oracle"]:
        a, b = (panels[r]["rows"][q] for r in REPS)
        changed = [k for k in a["observed"] if a["observed"][k] != b["observed"][k]]
        repeat[q] = dict(changed=changed, reading_changed=a["readings"] != b["readings"],
                         markers_changed=a["defects"]["omitted_marker_in_claim"] != b["defects"]["omitted_marker_in_claim"],
                         delta_r2_minus_r1=_delta(b, a)["observed"])
    return dict(notice=NOTICE, preregistration=PREREG, lock=lock["sha256"], repetitions=panels, repeat=repeat,
                limits="Marker and text drift are screens only. Null expected support is unscored. Counts cannot prove attribution. "
                       "Packaging effects are structural. Distinct rooms do not attest reader independence. No pooling or score repair.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("prepare").add_argument("root", type=Path)
    p = sub.add_parser("report")
    p.add_argument("root", type=Path)
    p.add_argument("--scores", nargs=2, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    result = prepare(args.root) if args.action == "prepare" else report(args.root, args.scores)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
