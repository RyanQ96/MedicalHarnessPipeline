"""S39 research only. Split native Writer local checks at the ask boundary."""

from copy import deepcopy

from medharness import _writer_contract as wc

__all__ = ["admit", "local_inputs"]


def _verdict(reply, index):
    """Check the closed LOCAL shape and bind the vote to this request."""
    if type(reply) is not dict or reply.keys() != {"sentences"}:
        return None
    votes = reply["sentences"]
    if type(votes) is not list or len(votes) != 1:
        return None
    vote = votes[0]
    if (
        type(vote) is not dict
        or vote.keys() != {"index", "supported", "defect"}
        or type(vote["index"]) is not int
        or vote["index"] != index
        or type(vote["supported"]) is not bool
        or type(vote["defect"]) is not str
    ):
        return None
    return vote.copy()


def admit(src, answer, question, ask):
    """Run native admission with one local request per statically valid case."""
    def isolated(tag, system, payload, schema):
        if tag != "local":
            return ask(tag, system, deepcopy(payload), schema)

        cases = payload["cases"]
        votes = []
        for case in cases:
            # Excerpts can be shared by several cases and the subsequent Whole.
            reply = ask(tag, system, {"cases": [deepcopy(case)]}, schema)
            vote = _verdict(reply, case["index"])
            if vote is not None:
                votes.append(vote)

        # Finish every request, but never pass a partial batch to the gate.
        return {"sentences": votes} if len(votes) == len(cases) else None

    return wc.admit(src, answer, question, isolated)


def local_inputs(src, answer, question):
    """Collect the exact singleton payloads in request order without a backend."""
    payloads = []

    def collect(tag, system, payload, schema):
        payloads.append(payload)
        return None  # Unresolved local votes prevent a Whole request.

    admit(src, answer, question, collect)
    return payloads
