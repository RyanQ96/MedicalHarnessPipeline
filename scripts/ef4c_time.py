"""Diagnostic time-point trigger on already linked findings only."""
import re

_TIME = re.compile(r"\b(?:(day|week|month|year)s?\s+(\d+)|(\d+)[ -](day|week|month|year)s?)\b", re.I)


def times(text):
    return {((a or d).lower(), int(b or c)) for a, b, c, d in _TIME.findall(text)}


def probe(initial, observations):
    outcomes = []
    for n, gap in enumerate(initial, 1):
        asked = times(gap["requirement"])
        if len(asked) != 1 or not gap["ids"]:
            continue
        unit, point = next(iter(asked))
        values = {vid: sorted({v for u, v in times(observations[vid]) if u == unit}) for vid in gap["ids"]}
        if any(point in row for row in values.values()):
            status = "time mentioned"
        elif all(values.values()):
            status = "different time printed"
        else:
            status = "no comparable value"
        outcomes.append(dict(facet=n, unit=unit, requested=point, observed=values, status=status))
    return outcomes
