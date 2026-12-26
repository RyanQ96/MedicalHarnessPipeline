"""Keep every negative decision negative, even with an unused outcome field.

No changes to the Reader or Writer wires. Do not coerce malformed JSON objects,
invalid strings, or any part of a positive row. Record only affected menu keys.
"""

from . import comparison_matrix as matrix

__all__ = ["review", "prepare", "expand"]
review = matrix.review


def _isolate(payload, roles, value):
    request = review(payload, roles)
    if not request or not matrix.adapter._matches(request[2], value):
        return value, []
    unused = []
    for key in request[2]["required"]:
        row = value[key]
        try:
            row["outcome"].encode()
        except UnicodeEncodeError:
            return value, []
        if row["comparison"] in matrix.cu._ABSTAIN and row["outcome"]:
            unused.append(key)
    if not unused:
        return value, []
    clean = value.copy()
    for key in unused:
        clean[key] = dict(value[key], outcome="")
    return clean, unused


def prepare(payload, roles, value):
    clean, unused = _isolate(payload, roles, value)
    request, audit = matrix.prepare(payload, roles, clean)
    return request, dict(audit, unused_negative_outcomes=unused)


def expand(payload, roles, value, draft):
    clean, unused = _isolate(payload, roles, value)
    native, audit = matrix.expand(payload, roles, clean, draft)
    return native, dict(audit, unused_negative_outcomes=unused)
