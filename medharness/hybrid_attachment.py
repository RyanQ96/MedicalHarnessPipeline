"""Optional, post-selection veto on top of the frozen terminal policy.

A definite actor can acquire the previous sentence's subject when an isolated
quote is appended. A local predecessor only rules out this specific paper switch.
It does not prove a shared experiment, author or correct attribution.
"""
import re

from . import hybrid_preserve

_ACTOR = re.compile(
    r"^\s*(?i:(?:the|these|those)\s+(?:(?:study|trial|research)\s+)?"
    r"(?:investigators?|authors?|researchers?|trialists?|team|scientists?)\b)"
    r"(?!\s+(?:of|from|at|led by)\s+(?:the\s+)?[A-Z][A-Za-z0-9-]+)"
)


def source_set(path, row):
    return {path["spans"][sid]["key"] for sid in row["spans"]}


def apply(path, answer):
    """Keep an unchanged prefix. Veto only the new row, without a second choice."""
    previous = path["answer"]
    if answer[:len(previous)] != previous or len(answer) > len(previous) + 1:
        raise ValueError("Expected an original prefix and at most one addition")
    if len(answer) == len(previous) or not _ACTOR.match(answer[-1]["text"]):
        return answer, False
    papers = source_set(path, answer[-1])
    if not previous or len(papers) != 1 or source_set(path, previous[-1]) != papers:
        return list(previous), True
    return answer, False


def run(h, path):
    answer, decision, events = hybrid_preserve.run(h, path)
    safe, vetoed = apply(path, answer)
    if vetoed:
        decision = dict(decision, accepted=False, stage="unresolved_actor")
    return safe, decision, events
