"""P6 post-decode diagnostics. Uses only the supplied replay records and masked-readout metrics."""

from collections import Counter, defaultdict
from itertools import combinations

from scripts.p5_blind import qhash, require
from scripts.p6_plan import source_kind
from scripts.p6_readers import ARMS, _extract


# Left arm is the treatment for the primary pairs. Compare the other pairs once each.
ORDER = ("C_delivered", "C_raw", "B_post", "A_post", "R_post", "B", "A", "R")
PHASES = {"1": ("A.write", "B.plan", "B.write"),
          "2": tuple(f"{a}.{op}" for a in "RAB" for op in ("local", "whole")),
          "3": ("C.review", "C.patch"), "4": ("C.local", "C.whole"), "5": ("C.recheck",)}


def _usage(events):
    finishes, errors = Counter(), Counter()
    totals = dict(attempts=len(events), prompt=0, completion=0, missing=0,
                  missing_prompt=0, missing_completion=0, truncated=0, errors=0)
    for event in events:
        finish = event.get("finish") or "missing"
        finishes[finish] += 1
        totals["truncated"] += finish in ("truncated", "length")
        if event.get("error") or finish != "stop":
            errors[event.get("error") or finish] += 1
            totals["errors"] += 1
        missing = False
        for key in ("prompt", "completion"):
            n = event.get(key)
            if type(n) is int and n >= int(key == "prompt"):
                totals[key] += n
            else:
                totals["missing_" + key] += 1
                missing = True
        totals["missing"] += missing
    return dict(**totals, finishes=dict(finishes), error_types=dict(errors))


def _cost(records):
    phases, operations, arms, all_events = defaultdict(list), defaultdict(list), defaultdict(list), []
    for rec in records:
        labels = rec["replay_order"]
        require(len(set(labels)) == len(labels), "Duplicate replay event")
        seen = set()
        for label, event in zip(labels, rec["result"]["events"], strict=True):
            phase, name = label.split("-")[0], event["name"]
            require(name in PHASES.get(phase, ()) and name not in seen, "Unexpected replay schedule")
            seen.add(name)
            phases[phase].append(event)
            operations[name].append(event)
            arms[name.split(".")[0]].append(event)
            all_events.append(event)
    return dict(total=_usage(all_events), phases={p: _usage(phases[p]) for p in PHASES},
                operations={n: _usage(operations[n]) for ops in PHASES.values() for n in ops},
                arms={a: _usage(arms[a]) for a in "RABC"})


def _rendered(result):
    arms, edit = result["arms"], result["correction"]
    exports = {}
    for arm in "RAB":
        exports[arm] = arms[arm]["raw_export"]["rendered"]
        exports[arm + "_post"] = arms[arm]["post_export"]["rendered"]
    exports["C_raw"] = arms["C"]["raw_export"]["rendered"] if "C" in arms else exports["B_post"]
    exports["C_delivered"] = edit["export"]["rendered"]
    require(exports["C_delivered"] == (arms["C"]["post_export"]["rendered"]
            if edit["state"] == "delivered" else exports["B_post"]), "Export identity drift")
    return exports


def _pairs(arms, exports):
    out = {}
    for a, b in combinations(ORDER, 2):
        left, right = arms[a]["sentences"], arms[b]["sentences"]
        text = [s["text"] for s in left] != [s["text"] for s in right]
        different = left != right
        equal = exports[a] == exports[b]
        out[a + "_vs_" + b] = dict(questions=1, visible_changed=int(different),
            text_changed=int(text), links_only=int(different and not text),
            rendered_equal=int(equal), rendered_changed=int(not equal),
            visible_only=int(different and equal), export_only=int(not different and not equal))
    return out


def _pointer_audit(ids, kinds, original):
    """A candidate is not proof of an observed result. Preserve IDs for manual review."""
    ids = list(dict.fromkeys(ids))
    bound = {i: kinds.get(i, "unknown") for i in ids}
    possible = [i for i in ids if bound[i] in ("candidate", "mixed")]
    return dict(sources=bound, mixed="mixed" in bound.values(),
                missing_design="design" not in bound.values(),
                design_or_title_only=bool(ids) and all(k in ("design", "title") for k in bound.values()),
                no_result_candidate=not possible, original_result_candidates=[i for i in possible if i in original])


def _correction(payload, c):
    state = c["state"]
    review, edit = c.get("review") or {}, c.get("edit")
    nominated = review.get("action") in ("insert", "replace")
    target = review.get("target")
    original = next((f["source_ids"] for f in payload["findings"] if f["id"] == target), [])
    kinds = {k: source_kind(s) for k, s in payload["sources"].items()}
    links = {}
    if nominated:
        links["nomination"] = review["evidence"]
    if edit:
        links["patch"] = edit["source_ids"]
    if state == "delivered":
        links["delivery"] = edit["source_ids"]
    return dict(state=state, target=target, action=review.get("action"),
                triggered=c["triggered"], proposed=c["changed"], fallback=c["fallback"],
                other_deleted=c.get("other_deleted", []),
                audit={name: _pointer_audit(ids, kinds, original) for name, ids in links.items()})


def _correction_summary(details):
    audit = {}
    for name in ("nomination", "patch", "delivery"):
        group = [d["audit"][name] for d in details if name in d["audit"]]
        counts = {k: sum(x[k] for x in group) for k in
                  ("mixed", "missing_design", "design_or_title_only", "no_result_candidate")}
        audit[name] = dict(total=len(group), **counts,
                           no_original_candidate=sum(not x["original_result_candidates"] for x in group))
    states = Counter(d["state"] for d in details)
    return dict(states=dict(states), keep=states["keep"], invalid_trigger=states["invalid_nomination"],
                triggered=sum(d["triggered"] for d in details), patch_returned=audit["patch"]["total"],
                proposed=sum(d["proposed"] for d in details), fallback=sum(d["fallback"] for d in details),
                triggered_unchanged=sum(d["triggered"] and not d["proposed"] for d in details),
                delivered=states["delivered"], other_deleted=sum(len(d["other_deleted"]) for d in details),
                delivered_other_deleted=sum(len(d["other_deleted"]) for d in details if d["state"] == "delivered"),
                audit=audit)


def _retention(arms):
    original = set(arms["R_post"]["grounded"])
    out = {}
    for label in ARMS:
        current = set(arms[label]["grounded"])
        out[label] = dict(at_risk=len(original), retained=len(current & original),
                          lost=len(original - current), new=len(current - original), grounded=len(current))
    return out


def stats(records, metrics):
    """Count R_post retention within questions, local vs export changes and physical calls.

    Input is the six finalized P6 replay records and the decoded P5-style readout.
    Costs include each Ledger event once. Missing usage is excluded from token sums.
    C proposal means a different valid patch. Attempted collateral deletions can be
    reverted. Counts of repeated IDs refer to extra citations removed within a sentence.
    """
    scored = {x["question_sha256"]: x["arms"] for x in metrics["items"]}
    require(len(records) == len(metrics["items"]) == len(scored) == 6, "Require six distinct scored questions")
    items = []
    for record in records:
        p, result = record["input"], record["result"]
        question = qhash(p["question"])
        require(question in scored and set(scored[question]) == set(ARMS), "Missing or duplicate evaluation")
        answers = _extract(p, result)["arms"]
        c = result["correction"]
        duplicates = {k: result["arms"][k]["repeated_ids"] for k in "RAB"}
        # The C admission already receives a normalized proposal. Count its edit only once.
        duplicates["C"] = c.get("repeated_ids", 0)
        items.append(dict(question_sha256=question, retention=_retention(scored.pop(question)),
                          pairs=_pairs(answers, _rendered(result)), correction=_correction(p, c),
                          duplicates=duplicates))

    def totals(key):
        return {arm: {metric: sum(item[key][arm][metric] for item in items) for metric in counts}
                for arm, counts in items[0][key].items()}

    duplicates = {a: sum(item["duplicates"][a] for item in items) for a in "RABC"}
    return dict(questions=len(items), retention=totals("retention"), pairs=totals("pairs"),
                cost=_cost(records), correction=_correction_summary([i["correction"] for i in items]),
                duplicates=dict(**duplicates, total=sum(duplicates.values())), items=items)
