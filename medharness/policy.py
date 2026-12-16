"""Evidence-acquisition actions, policies (S0/S1), and counterfactual branch rollouts.

A policy maps (harness, state, candidates) -> one candidate. S2 learned policies register in POLICIES
and reuse the same candidates and executor, so only the ranking/stopping decision changes.
"""
import copy
import hashlib
import json
import time

STOP = dict(kind="STOP", target=None)


def signature(a):
    return json.dumps({"kind": a["kind"], "target": a["target"]}, sort_keys=True)


def _stems(text):
    from .pipeline import stems  # local import: pipeline imports this module
    return set(stems(text))


def propose(h, s, max_candidates=5):
    """Feasible next actions. Each names the facet or article it serves; executed ones are excluded."""
    out = []
    qs = _stems(s.question)
    cited = _stems(" ".join(s.spans[i]["text"] for a in s.answer for i in a["spans"]))
    anchor = s.plan["queries"][0] if s.plan.get("queries") else s.question
    for f in s.plan.get("facets", []):
        fs = (_stems(f) - qs) or _stems(f)
        if fs and len(fs & cited) / len(fs) < 0.5:
            out.append(dict(kind="SEARCH_FACET", target=f, query=f"{f} {anchor}"))
    if h.pmc:
        cited_keys = [s.spans[i]["key"] for a in s.answer for i in a["spans"]]
        for key in dict.fromkeys(cited_keys):
            d = s.docs[key]
            if d.get("pmcid") and h.pmc.get("pmcid", d["pmcid"]):
                out.append(dict(kind="READ_FULLTEXT", target=d["pmcid"], key=key))
    out.append(dict(kind="SEARCH_COUNTER", target="counterevidence",
                    query=f"{anchor} adverse harm risk no benefit conflicting controversy limitations"))
    done = set(s.done)
    return [a for a in out if signature(a) not in done][:max_candidates]


def execute(h, s, a):
    t0 = time.time()
    if a["kind"] in ("SEARCH_FACET", "SEARCH_COUNTER"):
        h.retrieve(s, [a["query"]], tag=a["kind"])
    elif a["kind"] == "READ_FULLTEXT":
        doc = s.docs[a["key"]]
        q = " ".join([s.question] + s.plan.get("facets", []))
        for p in h.pmc.search(q, h.cfg["policy"].get("fulltext_passages", 8), must=[h.pmc.term("pmcid", a["target"])]):
            doc["passages"][p["pid"]] = dict(section=p.get("section", ""), kind=p.get("kind"), text=p["text"])
        doc["read"] = True  # lets select take more of this article's sentences (select.read_extra)
    else:
        raise ValueError(f"unknown action {a['kind']}")
    s.done.append(signature(a))
    s.log("action", t0, action=a)


def s0(h, s, candidates):
    return STOP


def s1(h, s, candidates):
    """Fixed priority: missing facet > full-text reread of a cited article > counterevidence > stop."""
    for kind in ("SEARCH_FACET", "READ_FULLTEXT", "SEARCH_COUNTER"):
        for a in candidates:
            if a["kind"] == kind:
                return a
    return STOP


POLICIES = {"s0": s0, "s1": s1}


def checkpoint(h, qid, question):
    """The shared pre-action state: plan, initial retrieval, first composed answer."""
    from .pipeline import State
    s = State(qid, question)
    h.plan(s)
    h.retrieve(s, s.plan["queries"] + [question], tag="initial")
    h.select(s)
    h.compose(s)
    return s


def state_hash(s):
    blob = json.dumps(dict(q=s.question, plan=s.plan, evidence=s.evidence, answer=s.answer), sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def rollouts(h, base):
    """Execute STOP and every candidate from identical copies of `base`, finishing each the same way."""
    out = []
    for a in [STOP] + propose(h, base):
        s = copy.deepcopy(base)
        before = s.cost()
        if a["kind"] != "STOP":
            execute(h, s, a)
            h.select(s)
            h.compose(s)
        h.verify(s)
        after = s.cost()
        out.append((a, s, {k: round(after[k] - before[k], 3) for k in after}))
    return out
