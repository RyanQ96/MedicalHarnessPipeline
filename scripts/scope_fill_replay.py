"""CPU-only scope selection replay. No generated comparison or subsequent receipt is used.

Pass --trace SHA256 PATH for each immutable input. Output contains IDs and hashes, not prose.
The observations do not store original prompt bytes; compare reconstructed requests across arms.
"""
import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from medharness import scope_synthesis as synth
from medharness.pipeline import State


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False).encode()).hexdigest()


def replay(trace, limit):
    events = trace["events"]
    end = next(i for i, e in enumerate(events) if e["stage"] == "scope_merge")
    observed = events[end]
    start, = [i for i, e in enumerate(events[:end]) if e["stage"] == "scope_pool"]
    boundary = events[start]
    pool = {cid: boundary["candidates"][cid] for cid in boundary["eligible"]}
    nodes = {e["key"]: e for e in events[:start] if e["stage"] == "study_map"}
    previous = next(e["answer"] for e in reversed(events[:start]) if e["stage"] == "study_merge")
    stages = ("scope_pick", "scope_revision", "scope_appeal")
    receipts = [e for e in events[start+1:end] if e["stage"] in stages]
    shared = pool, nodes, boundary["facets"]

    def arm(enabled):
        cfg = {"focus": {"max_sentences": limit}, "scope_synthesis": {}, "verifier": {}}
        if enabled:
            cfg["scope_synthesis"]["guard_challenged_fills"] = True
        h = SimpleNamespace(cfg=cfg, llm=None)
        s = State(trace["qid"], trace["question"], docs=trace["docs"], spans=trace["spans"],
                  answer=list(previous))
        requests = {}
        proposals = []

        def recorded(state, client, stage, system, data, schema, budget):
            pos = len(requests)
            if stage in requests or pos >= len(receipts) or receipts[pos]["stage"] != stage:
                raise ValueError(f"No matching receipt for {stage}")
            event = receipts[pos]
            requests[stage] = digest([system, data, schema, budget])
            if stage == "scope_revision":
                proposals.extend(data["proposals"])
            return {} if event.get("error") else event["response"]

        # Exercise finish() including its real preserve and fallback. Suppress contrast
        # entirely, even when IDs are unchanged. Never expose old relation text to either arm.
        with patch.object(synth, "LLM", return_value=None), patch.object(synth, "_call", recorded), \
                patch.object(synth, "compare", return_value=None) as compare:
            synth.finish(h, s, shared, observed["view"])
        if len(requests) != len(receipts):
            raise ValueError("Unused upstream receipt")
        merge, = s.events
        ids = merge["selected"]
        if compare.called and list(compare.call_args.args[2]) != ids:
            raise ValueError("Contrast did not receive the retained records")
        if not merge["fallback"] and s.answer != [pool[k] for k in ids]:
            raise ValueError("Selected records mutated")
        return requests, proposals, merge

    requests, proposals, off = arm(False)
    guarded_requests, guarded_proposals, on = arm(True)
    if requests != guarded_requests or proposals != guarded_proposals:
        raise ValueError("Changed upstream request; downstream receipt reuse is invalid")
    if off["selected"] != observed["selected"] or off["fallback"] != observed["fallback"]:
        raise ValueError("Cannot reproduce recorded selection")
    atomic_count = len(observed["answer"]) - int(observed.get("relation") is not None)
    if off["answer"] != observed["answer"][:atomic_count]:
        raise ValueError("Archived atomic rows differ from replay")
    replies = {e["stage"]: {} if e.get("error") else e["response"] for e in receipts}
    picks = list(dict.fromkeys(k for k in replies.get("scope_pick", {}).get("ids", []) if k in pool))

    def flagged(stage):
        reasons = replies.get(stage, {}).get("violations", [])
        return [k for k in proposals if any(x["id"] == k and x["reason"].strip() for x in reasons)]

    challenged = flagged("scope_revision")
    withheld = [k for k in off["selected"] if k not in picks and k in challenged]
    if on.get("withheld_fills", []) != withheld or on["selected"] != [k for k in off["selected"] if k not in withheld]:
        raise ValueError("Unexpected selection delta")
    return dict(qid=trace["qid"], pool_event=start+1, merge_event=end+1, view=observed["view"],
                common_requests=requests, picked=picks, preserved=proposals, revision=challenged,
                appeal=flagged("scope_appeal"), off=off["selected"], on=on["selected"], withheld=withheld,
                fallback=[off["fallback"], on["fallback"]], selection_changed=off["answer"] != on["answer"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", action="append", nargs=2, metavar=("SHA256", "PATH"), required=True)
    parser.add_argument("--limit", type=int, required=True, help="Original focus.max_sentences")
    args = parser.parse_args()
    results = []
    for expected, path in args.trace:
        data = Path(path).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Unexpected trace digest: {path}")
        results.append(dict(sha256=expected, **replay(json.loads(data), args.limit)))
    print(json.dumps(dict(limit=args.limit, boundary="atomic selection only", results=results), indent=2))


if __name__ == "__main__":
    main()
