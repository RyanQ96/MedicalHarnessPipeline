"""Four-arm final delivery over one completed upstream state, with caller-owned receipts.

writings uses a generation callback. In evaluate the callback must verify and replay
the corresponding write/complete receipts and submit or replay each admission
independently. No transport or persistent storage is accessed here.
"""

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from types import SimpleNamespace

from medharness import export, full_writer
from medharness._writer_contract import require

ARMS = ("B0", "B2", "P")
_REVISIONS = dict(B0="original", B2="complete_comparisons", P="preserve_comparisons")
# Rotate all three placements of B0 and reverse the two revisions' generation order.
_ADMIT = (
    ("B0", "P", "B2"),
    ("B0", "B2", "P"),
    ("P", "B0", "B2"),
    ("B2", "B0", "P"),
    ("P", "B2", "B0"),
    ("B2", "P", "B0"),
)


class _Pending(Exception):
    """Stop before a model call while reconstructing the exact production request."""

    def __init__(self, tag, raw):
        super().__init__(tag)
        self.raw = raw


class _CallbackError(Exception):
    """Do not let deliver treat a replay or budget violation as a model response."""


def _check(index, state, arms):
    require(type(index) is int and index > 0, "Invalid ordinal")
    require(arms in (ARMS, ("P",)), "Unexpected comparison")
    if state is not None:
        require(
            not any(e["stage"].startswith("full_writer") for e in state.events),
            "Upstream already contains Writer events",
        )


def _run(state, arm, backend):
    # The frozen article store is read only. No upstream events or answer lists are shared.
    s = replace(state, answer=deepcopy(state.answer), evidence=list(state.evidence), events=[])
    options = dict(enabled=True, order="uses_first", revision=_REVISIONS[arm])
    full_writer.deliver(SimpleNamespace(cfg={"full_writer": options}), s, backend=backend)
    return s


def _next(state, arm, shared=None):
    """Obtain the first write or the revision after a shared draft, without sending it."""

    def suspend(tag, raw):
        if shared is not None and tag == "write":
            require(raw == shared[0], "First request drift")
            return deepcopy(shared[1])
        raise _Pending(tag, raw)

    try:
        s = _run(state, arm, suspend)
    except _Pending as pending:
        (tag,) = pending.args
        require(tag == ("write" if shared is None else "complete"), "Unexpected generation order")
        return pending.raw
    # Empty projections and failed or unbindable drafts have no next operation.
    require(
        s.events[-1]["fallback"] and s.events[-1]["attempts"] == int(shared is not None),
        "Unexpected early exit",
    )
    if shared is not None:
        require(s.events[0]["request_sha256"] == sha256(shared[0]).hexdigest(), "First request drift")
    return None


def _paired(b2, preserve):
    if b2 is None or preserve is None:
        require(b2 is preserve, "Only one revision reached completion")
        return
    old = json.loads(b2)
    system = json.loads(preserve)["messages"][0]
    require(
        system["role"] == old["messages"][0]["role"] == "system"
        and system["content"] != old["messages"][0]["content"],
        "Missing intervention",
    )
    prior = json.dumps(old["messages"][0]["content"], ensure_ascii=False).encode()
    replacement = json.dumps(system["content"], ensure_ascii=False).encode()
    require(b2.replace(prior, replacement, 1) == preserve, "Non-system bytes changed in completion")


def _generation(index, state, arms, call):
    _check(index, state, arms)
    cache = {}
    if state is None:
        return cache
    requests = [_next(state, arm) for arm in arms]
    require(all(r == requests[0] for r in requests), "Nonidentical first drafts requested")
    if requests[0] is None:
        return cache
    label = f"{index}.shared.write"
    shared = cache[label] = (requests[0], deepcopy(call(label, requests[0])))
    order = ("B2", "P") if index % 2 else ("P", "B2")
    revisions = {arm: _next(state, arm, shared) for arm in order if arm in arms}
    if arms == ARMS:
        _paired(revisions["B2"], revisions["P"])
    for arm, raw in revisions.items():
        if raw is not None:
            label = f"{index}.{arm}.complete"
            cache[label] = (raw, deepcopy(call(label, raw)))
    return cache


def writings(index, state, arms, call):
    """Invoke call once per required generation label. Return ordered request digests."""
    cache = _generation(index, state, arms, call)
    return {label: sha256(raw).hexdigest() for label, (raw, _) in cache.items()}


def _outcome(last, events):
    out = {k: v for k, v in last.items() if k not in ("elapsed", "seconds", "usage")}
    usage = [e["usage"] for e in events if e["usage"] is not None]
    out["logical_cost"] = dict(
        attempts=len(events),
        prompt_tokens=sum(u["prompt"] for u in usage),
        completion_tokens=sum(u["completion"] for u in usage),
        missing_usage=len(events) - len(usage),
    )
    return out


def _candidate(index, state, original, arm, cache, call, render):
    if state is None:
        failure = dict(reason="upstream_failed", fallback=True, attempts=0, candidate=[], admitted=[])
        return dict(delivered=original, bindings=[], outcome=_outcome(failure, []), events=[])
    sent = []

    def backend(tag, raw):
        try:
            require(tag not in sent and tag in ("write", "complete", "local", "whole"), "Unexpected call")
            sent.append(tag)
            if tag in ("write", "complete"):
                key = "shared" if tag == "write" else arm
                expected, reply = cache[f"{index}.{key}.{tag}"]
                require(expected == raw, "Generation bytes changed")
                return deepcopy(reply)
            return call(f"{index}.{arm}.{tag}", raw)
        except Exception as exc:
            raise _CallbackError from exc

    try:
        s = _run(state, arm, backend)
    except _CallbackError as exc:
        raise exc.__cause__ from None
    last = s.events[-1]
    require(
        last["stage"] == "full_writer"
        and last["original"] == state.answer
        and last["prior_evidence"] == state.evidence,
        "Changed baseline",
    )
    require(
        ("write" in sent) == bool(cache) and ("complete" in sent) == (f"{index}.{arm}.complete" in cache),
        "Skipped archived call",
    )
    if arm != "B0" and last["candidate"]:
        require(
            [r["spans"] for r in last["candidate"]] == [r["spans"] for r in last["first_draft"]],
            "Revision changed fixed evidence",
        )
    rendered = render(s)
    if last["fallback"]:
        require(
            s.answer == state.answer and s.evidence == state.evidence and rendered == original,
            "Non-atomic fallback",
        )
    else:
        require(last["admitted"] == s.answer and not export.verbatim_issues(s), "Unbound delivery")
    events = []
    for event in s.events[:-1]:
        item = {k: v for k, v in event.items() if k not in ("usage", "seconds")}
        usage = event.get("usage")
        item["usage"] = None if usage is None else {k: usage[k] for k in ("model", "prompt", "completion")}
        events.append(item)
    require(len(events) == len(sent) == last["attempts"], "Unaccounted call")
    return dict(delivered=rendered, bindings=s.answer, outcome=_outcome(last, events), events=events)


def evaluate(index, state, original, arms, call, *, citation_field="record_id"):
    """Render the complete control and each candidate, with one logical cost per arm."""
    meta = original["metadata"]
    team, submission = meta["team_id"], meta["submission_id"]

    def render(s):
        return export.render(s, team, submission, citation_field)

    expected = (
        export.empty_row(meta["info_need_id"], meta["info_need"], team, submission)
        if state is None
        else render(state)
    )
    require(expected == original, "Original and upstream state disagree")
    cache = _generation(index, state, arms, call)
    order = _ADMIT[(index - 1) % len(_ADMIT)] if arms == ARMS else arms
    candidates = {a: _candidate(index, state, original, a, cache, call, render) for a in order}
    if arms == ARMS:
        draft = candidates["B0"]["outcome"]["candidate"]
        for arm in ("B2", "P"):
            require(candidates[arm]["outcome"].get("first_draft", []) == draft, "Draft binding drift")
    return dict(
        original=original,
        bindings=state.answer if state is not None else [],
        candidates={a: candidates[a] for a in arms},
    )
