"""Offline structural trace accounting, four clinical slots only. No request archive."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
D = ROOT.parent
INTAKE = "131cbbfd6eb6a4d9f78e7886bd3beeae6c8bb9955b69c6a789a018be0833f5b5"
IDS = ("W12_EXT_01", "W16_EXT_03", "W14_EXT_11", "W17_EXT_07")
SUFFIX = {1: ("scope-A1-proof-b-01", "scope_pick"), 3: ("rel-complete-A3-live-01", "full_writer_write")}


# pin([system, schema, cap]) from the three code paths at 6b5c4c1. Checked
# against that source in the offline tests; no model/SDK import in the audit.
PROTOCOL = {
    "check_sentence": "580e27e82a0a21140afd9d21cad435a40121b7f4e2bb442d54ffd1ab49c84c8d",
    "report_check": "6fc534b7dcca695ccbf698ec7c64a0f70ac3661fb199bf6001222b3ab1e9551f",
    "study_check": "94869d57a202460a55d179e12554af2b9f8a8ce19bf3efb477d42dadea889671",
}


def pin(o):
    return sha256(json.dumps(o, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def checked(path, digest):
    if path.resolve() != path or not path.is_file():
        raise ValueError("path")
    blob = path.read_bytes()
    if sha256(blob).hexdigest() != digest:
        raise ValueError("source_sha")
    return blob


def slots():
    raw = checked(D / "night-00-1223/devA/intake.json", INTAKE)
    for i, q in enumerate(IDS, 1):
        refs = [json.loads(x) for x in re.findall(rb"\{[^{}]+\}", raw) if q.encode() in x]
        (baseline,) = [x for x in refs if x["cell"] == ["devA", q, "baseline"]]
        (candidate,) = [x for x in refs if x["cell"] == ["devA", q, "candidate"]]
        if baseline["export_source"] != baseline["trace"] or baseline["trace"] != candidate["trace"]:
            raise ValueError("source")
        path = D / "e2e-24554/data/proof-b/run/traces" if i == 1 else D / "audit-five-01" / q / "handoff"
        trace = json.loads(checked(path / (q + ".json"), baseline["trace"]))
        if trace["qid"] != q:
            raise ValueError("qid")
        events = trace["events"]
        cut, added = len(events), []
        if i in SUFFIX:
            folder, stage = SUFFIX[i]
            (cut,) = [j for j, e in enumerate(events) if e["stage"] == stage]
            added = json.loads(checked(D / folder / "actual.json", candidate["export_source"]))["events"]
            if (
                not added
                or added[0]["stage"] != stage
                or [e["stage"] for e in added] != [e["stage"] for e in events[cut:]]
            ):
                raise ValueError("suffix")
        elif candidate["export_source"] != baseline["trace"]:
            raise ValueError("unexpected_candidate")
        yield i, trace["spans"], events[:cut], events[cut:], added


def usage(events):
    rows = [e["usage"] for e in events if e.get("usage")]
    return dict(
        n=len(rows),
        p=sum(x["prompt"] for x in rows),
        c=sum(x["completion"] for x in rows),
        s=round(sum(x["seconds"] for x in rows), 3),
    )


def groups(events):
    by = defaultdict(list)
    for e in events:
        by[e["stage"]].append(e)
    return by


def _check_arg(e, spans):
    """Rebuild opaque chat-argument fingerprints, NOT archived HTTP body hashes.

    Per-question only. For the three check paths their stage fixes system,
    schema and 1536 limit. Preserve the actual excerpt order, in particular
    study_check sends context + result, not the trace's result + context.
    """
    tag = e["stage"]
    item = e["candidate"]
    ids = item["spans"]
    lines = [spans[i]["text"] for i in ids]
    if tag == "check_sentence":
        obj = dict(sentence=item["text"], excerpts=lines)
    else:
        result = e["result_ids"]
        n = len(result)
        if ids[:n] != result:
            raise ValueError("unexpected result order")
        if tag == "study_check":
            obj = dict(claim=item["text"], evidence=lines[n:] + lines[:n])
        elif tag == "report_check" and ids[n:] == e["context_ids"]:
            obj = dict(sentence=item["text"], result=lines[:n], context=lines[n:])
        else:
            raise ValueError("unknown check")
    return pin([tag, e["usage"]["model"], PROTOCOL[tag], json.dumps(obj, ensure_ascii=False)])


def repeated_checks(events, spans):
    buckets = defaultdict(list)
    for j, e in enumerate(events, 1):
        if e["stage"] not in ("check_sentence", "report_check", "study_check") or not e.get("usage"):
            continue
        buckets[_check_arg(e, spans)].append((j, e))
    return [
        dict(
            stage=g[0][1]["stage"],
            args_sha256=k,
            positions=[i for i, e in g],
            tokens=[[e["usage"]["prompt"], e["usage"]["completion"]] for i, e in g],
            decisions_equal=len({pin(e.get("accepted", e.get("verdict", {}).get("status"))) for i, e in g})
            == 1,
            public_result_equal=len({pin(e.get("response", e.get("verdict"))) for i, e in g}) == 1,
            extra_usage=usage([e for i, e in g[1:]]),
        )
        for k, g in buckets.items()
        if len(g) > 1
    ]


def _span(costs, workers):
    lanes = [0.0] * workers
    for t in costs:
        lanes[lanes.index(min(lanes))] += t
    return max(lanes)


def wave(events):
    """Sensitivity only: assume independent constant costs on both schedules."""
    by = groups(events)
    a, b = by["report_read"], by["study_map"]
    if [(e["key"], e["sources"]) for e in a] != [(e["key"], e["sources"]) for e in b]:
        raise ValueError("unmatched report pairs")
    if len({e["key"] for e in a}) != len(a):
        raise ValueError("repeated paper in wave")
    reads = [usage([e] + [x for x in by["report_check"] if x["key"] == e["key"]])["s"] for e in a]
    maps = [e["usage"]["seconds"] for e in b]

    def sensitivity(w):
        old = _span(reads, w) + _span(maps, w)
        chained = _span([x + y for x, y in zip(reads, maps, strict=True)], w)
        return dict(
            workers=w,
            barrier_s=round(old, 3),
            chained_s=round(chained, 3),
            proxy_saved_s=round(old - chained, 3),
        )

    return dict(
        pairs=len(a),
        lines=sum(len(e["sources"]) for e in a),
        ordered_pair_pin=pin([[e["key"], e["sources"]] for e in a]),
        check_calls=usage(by["report_check"])["n"],
        sensitivity=[sensitivity(w) for w in (2, 3, 4)],
    )


def window_stats(events, spans):
    by = groups(events)
    ids, out = {}, {}
    for tag in ("result_memory", "locate_result", "report_read", "study_map"):
        windows = [e["sources"] for e in by[tag]]
        flat = [k for w in windows for k in w]
        ids[tag] = set(flat)
        texts = [pin([spans[k]["text"] for k in w]) for w in windows]
        out[tag] = dict(
            windows=len(windows),
            occurrences=len(flat),
            unique_lines=len(set(flat)),
            repeated_text_windows=len(texts) - len(set(texts)),
            opaque_bytes=sum(len(spans[k]["text"].encode()) for k in flat),
        )
    out["memory_report_shared_lines"] = len(ids["result_memory"] & ids["report_read"])
    return out


def flow(events):
    by = groups(events)
    stats = {}
    for tag in ("report_check", "study_check"):
        es = by[tag]
        stats[tag] = dict(
            candidates=len(es),
            with_usage=sum(bool(e.get("usage")) for e in es),
            accepted=sum(bool(e.get("accepted")) for e in es),
        )
    stats["study_repair"] = dict(
        attempts=len(by["study_repair"]), submitted=sum(bool(e["submitted"]) for e in by["study_repair"])
    )
    stats["claim_decision"] = dict(
        candidates=len(by["claim_decision"]),
        retained=sum(bool(e.get("result")) for e in by["claim_decision"]),
    )
    stats["merges"] = [
        dict(
            stage=e["stage"],
            options=len(e["options"]),
            selected=len(e["selected"]),
            output=len(e["answer"]),
        )
        for e in events
        if e["stage"] in ("report_merge", "study_merge")
    ]
    stats["study_expand_added"] = [len(e["added"]) for e in by["study_expand"]]
    stats["study_pick_selected"] = [len(e["selected"]) for e in by["study_pick"]]
    stats["scope_merge"] = [
        dict(selected=len(e["selected"]), output=len(e["answer"])) for e in by["scope_merge"]
    ]
    (writer,) = by["full_writer"]
    if type(writer["fallback"]) is not bool:
        raise ValueError("fallback flag")
    stats["final"] = dict(
        inputs=len(writer["original"]),
        candidates=len(writer["candidate"]),
        admitted=len(writer["admitted"]),
        final_indices=len(writer["final_indices"]),
        fallback=writer["fallback"],
    )
    return stats


def per_slot(i, spans, prefix, old, addition):
    events = prefix + addition
    (split,) = [j for j, e in enumerate(events) if e["stage"] == "scope_selection"]
    by = groups(events)
    reads = [a for e in by["readback"] for a in e["articles"]]
    pool = [k for e in by["select"] for k in e["pool"]]
    stages = {k: usage(v) for k, v in by.items() if any(e.get("usage") for e in v)}
    comparisons = []
    for a in old:
        for b in addition:
            if a["stage"] != b["stage"] or not a.get("usage") or not b.get("usage"):
                continue
            if a.get("request_sha256") and a["request_sha256"] == b.get("request_sha256"):
                comparisons.append(
                    dict(stage=a["stage"], kind="same_archived_request_hash", suffix_usage=usage([b]))
                )
            elif (
                "response" in a
                and "response" in b
                and pin(a["response"]) == pin(b["response"])
                and all(a["usage"][k] == b["usage"][k] for k in ("model", "prompt", "completion"))
            ):
                comparisons.append(
                    dict(
                        stage=a["stage"], kind="same_public_result_and_tokens_only", suffix_usage=usage([b])
                    )
                )
    return dict(
        slot=i,
        baseline=usage(prefix + old),
        removed=usage(old),
        added=usage(addition),
        suffix_cut=SUFFIX.get(i, (None, None))[1],
        cross_arm_matches=comparisons,
        zero_time_stages=[e["stage"] for e in events if e.get("usage") and e["usage"]["seconds"] == 0],
        candidate=usage(events),
        stages=stages,
        stage_order_pin=pin([e["stage"] for e in events]),
        windows=window_stats(events, spans),
        repeated_check_arguments=repeated_checks(events, spans),
        first_wave=wave(events[:split]),
        extra_wave=wave(events[split:]),
        flow=flow(events),
        select=dict(
            pool_occurrences=len(pool),
            unique_keys=len(set(pool)),
            stage_s=round(sum(e["seconds"] for e in by["select"]), 3),
        ),
        readback=dict(
            articles=len(reads),
            unique_keys=len({a["key"] for a in reads}),
            stage_s=round(sum(e["seconds"] for e in by["readback"]), 3),
        ),
    )


def audit():
    before, after, rows = [], [], []
    for i, spans, pre, old, new in slots():
        before.extend(pre + old)
        after.extend(pre + new)
        rows.append(per_slot(i, spans, pre, old, new))
    hashes = Counter(e["request_sha256"] for e in after if e.get("usage") and e.get("request_sha256"))
    zero = [e for e in after if e.get("usage") and e["usage"]["seconds"] == 0]
    return dict(
        scope="four_clinical_only",
        intake_sha256=INTAKE,
        audit_dispatches=0,
        protocol_sha256=PROTOCOL,
        logged_hash_stages=dict(
            Counter(e["stage"] for e in after if e.get("usage") and e.get("request_sha256"))
        ),
        baseline=usage(before),
        candidate=usage(after),
        zero_time_usage=usage(zero),
        logged_request_hashes=sum(hashes.values()),
        repeat_logged_hashes=sum(hashes.values()) - len(hashes),
        reconstructed_check_arguments=sum(
            usage(groups(after)[k])["n"] for k in ("check_sentence", "report_check", "study_check")
        ),
        by_stage={k: usage(v) for k, v in groups(after).items() if any(e.get("usage") for e in v)},
        limitations=[
            "usage event counts are not fresh dispatch counts",
            "no exact wall, queue, GPU or transport retries identifiable from this input",
            "matching chat arguments do not guarantee matching responses or safe removal",
            "lane deltas assume fixed durations and omit contention, dependencies beyond each wave and merge",
        ],
        slots=rows,
    )


if __name__ == "__main__":
    print(json.dumps(audit(), separators=(",", ":"), allow_nan=False))
