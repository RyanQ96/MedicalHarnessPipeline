"""P6 Writer boundary. The runner supplies transport and owns all calls."""

from functools import lru_cache
import re
from threading import Lock


def _ids(sources):
    if not isinstance(sources, dict) or not sources or any(
        not isinstance(s, str) or not re.fullmatch(r"S[1-9][0-9]*", s) for s in sources
    ):
        raise ValueError("Expected nonempty S-source mapping")
    return list(sources)


def _object(**fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


def sentence(payload):
    ids = _ids(payload.get("sources") if isinstance(payload, dict) else None)
    return _object(text=dict(type="string", minLength=1),
                   source_ids=dict(type="array", minItems=1, items=dict(type="string", enum=ids)))


def prose(payload):
    return _object(sentences=dict(type="array", minItems=1, maxItems=10, items=sentence(payload)))


def normalize(rows, sources):
    """Validate a generated answer. Only within-sentence repeated IDs may change."""
    _ids(sources)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10:
        raise ValueError("Expected one to ten sentences")
    result, repeated = [], 0
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"text", "source_ids"}:
            raise ValueError("Expected exactly text and source_ids")
        text, ids = row["text"], row["source_ids"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Blank or invalid sentence")
        if not isinstance(ids, list) or not ids or any(
            not isinstance(s, str) or s not in sources for s in ids
        ):
            raise ValueError("Missing or unknown source ID")
        unique = list(dict.fromkeys(ids))
        repeated += len(ids) - len(unique)
        result.append(dict(text=text, source_ids=unique))
    return result, repeated


# modules() temporarily patches sys.modules while checking pinned git objects.
_LOAD = Lock()


@lru_cache(maxsize=1)
def _verifier():
    from scripts.p5m_plan import modules
    return modules()[2]


def admit(payload, private, rows, ask):
    """Admit normalized rows. [] is the runner's explicit failure sentinel."""
    sources = payload["sources"]
    if rows != [] and normalize(rows, sources)[1]:
        raise ValueError("Normalize repeated citations before admission")

    def bridge(mode, folder, tag, prompt, data, schema):
        return ask(tag, prompt, data, schema, 3072)

    with _LOAD:
        verifier = _verifier()
    return verifier.admit(row=private["row"], aliases=private["aliases"], src=sources,
                          answer=rows, folder=None, ask=bridge)
