"""Opt-in per-run CPU span reuse for the original 6b5c4c1 Harness.

No changes to Harness, configuration, State, retrieval, selection or dispatch.
Only the calling context participates; workers that do not inherit it simply
use the original implementation. Never cache index results or model replies.
"""

from collections import OrderedDict
from contextvars import ContextVar
from threading import get_ident

from medharness.pipeline import Harness


_ACTIVE = ContextVar("full_span_cache_04", default=None)


def _signature(doc):
    """All fields read by Harness.spans_of in original passage order, no digest."""
    if type(doc) is not dict or type(doc.get("key")) is not str:
        return None
    passages = doc.get("passages", {})
    if type(passages) is not dict or len(passages) > 96:
        return None
    key, title, abstract = doc["key"], doc.get("title"), doc.get("abstract")
    if len(key) > 128 or any(v is not None and type(v) is not str for v in (title, abstract)):
        return None
    size = len(key) + len(title or "") + len(abstract or "")
    parts = []
    for pid, p in passages.items():
        if (
            type(p) is not dict
            or type(pid) is not str
            or len(pid) > 256
            or type(p.get("section")) is not str
            or type(p.get("text")) is not str
        ):
            return None
        size += len(pid) + len(p["section"]) + len(p["text"])
        parts.append((pid, p["section"], p["text"]))
    if size > 32768:
        return None
    return key, title, abstract, tuple(parts)


class CachedHarness(Harness):
    """Explicitly substitute CachedHarness for Harness only in an opt-in run."""

    def run(self, qid, question, plan=None, *, shared_write=None):
        cache = OrderedDict()
        token = _ACTIVE.set((self, get_ident(), cache))
        try:
            return super().run(qid, question, plan, shared_write=shared_write)
        finally:
            cache.clear()
            _ACTIVE.reset(token)

    def spans_of(self, doc):
        active = _ACTIVE.get()
        if active is None or active[0] is not self or active[1] != get_ident():
            return super().spans_of(doc)
        sig = _signature(doc)
        if sig is None:
            return super().spans_of(doc)
        cache = active[2]
        if sig in cache:
            cache.move_to_end(sig)
            return [row.copy() for row in cache[sig]]
        rows = super().spans_of(doc)
        # Base rows have only string values. No mutable object escapes the cache.
        if len(rows) <= 512:
            cache[sig] = tuple(row.copy() for row in rows)
            if len(cache) > 64:
                cache.popitem(last=False)
        return rows
