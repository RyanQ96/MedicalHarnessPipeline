"""S35. Optional W2 reading cues confined to the original excerpts at one position."""

from copy import deepcopy
import re

from medharness import comparison_completion, full_writer
from medharness._writer_contract import require
from medharness.pipeline import State

from . import scope_records


_GUIDE = """

condition_cues are optional reading pointers. Count excerpts from 1 within this
position. The question terms establish no facts and require no edit. Clarify a
requested condition only if the local excerpts explicitly tie it to this result.
Keep its complete alternatives and limits. If uncertain, ignore the cue. Never infer
symmetry, transfer details, add unrelated background or change a supported claim,
effect or reference group."""


def _words(text):
    return set(re.findall(r"(?<!\w)[a-z]{6,}(?!\w)", text.lower()))


def _project(state, payload, aliases):
    require(isinstance(state, State) and type(state.question) is str and state.question.strip()
            and type(state.answer) is list and type(state.events) is list
            and type(state.spans) is dict and type(state.docs) is dict, "invalid Writer state")
    for row in state.answer:
        require(type(row) is dict and row.keys() == {"text", "spans"} and type(row["text"]) is str
                and type(row["spans"]) is list and all(type(s) is str for s in row["spans"]),
                "invalid original finding")
        # project() indexes required fields directly. A defaultdict could mutate on a miss.
        for sid in row["spans"]:
            span = state.spans.get(sid)
            require(type(span) is dict and type(span.get("key")) is str and span["key"].strip()
                    and type(state.docs.get(span["key"])) is dict, "invalid source or report")
    expected, addresses, excluded = full_writer.project(state)
    require(scope_records._same(payload, expected) and scope_records._same(aliases, addresses),
            "stale Writer projection or aliases")
    # Cross-report findings do not consume a U number.
    originals = (row for i, row in enumerate(state.answer, 1) if i not in excluded)
    return {card["id"]: row for card, row in zip(expected["cards"], originals, strict=True)}


def _draft(state, payload, aliases, uses, rows):
    """Replay W1 before accepting even a position that will be skipped."""
    require(type(uses) is list and type(rows) is list and 1 <= len(rows) == len(uses) <= 10,
            "invalid draft size")
    sentences = []
    for links, row in zip(uses, rows):
        require(type(links) is list and 1 <= len(links) <= 2 and all(type(u) is str for u in links),
                "invalid card links")
        require(type(row) is dict and row.keys() == {"text", "source_ids"} and type(row["text"]) is str,
                "invalid draft row")
        ids = row["source_ids"]
        require(type(ids) is list and all(type(a) is str and a in aliases for a in ids)
                and len(ids) == len(set(ids)), "unknown or repeated source")
        # Mirror the native relation path's identical-pair normalization.
        sentences.append(dict(uses=list(dict.fromkeys(links)), text=row["text"]))
    expanded = full_writer.expand(payload, dict(sentences=sentences))

    cited, eligible, mentioned, spoken = {}, {}, {}, set()
    for i, (row, original) in enumerate(zip(rows, expanded), 1):
        ids, prefix = row["source_ids"], original["source_ids"]
        require(ids[:len(prefix)] == prefix, "changed W1 source path")
        path = [aliases[a] for a in ids]
        reports = set()
        for sid in path:
            key = state.spans[sid]["key"]
            cited.setdefault(key, set()).add(sid)
            reports.add(key)
        words = _words(row["text"])
        for key in reports:
            mentioned.setdefault(key, set()).update(words)
        if ids == prefix and len(reports) == 1:
            eligible[i] = (next(iter(reports)), sentences[i - 1]["uses"], path)
            spoken.update(words)
    for key, ids in cited.items():
        scope_records._validate_sources(state, key, ids)
    return eligible, mentioned, spoken


def _condition(events, key):
    """Native study_binding.graph assigns at most one line to this role."""
    maps = [e for e in events if isinstance(e, dict)
            and e.get("stage") == "study_map" and e.get("key") == key]
    if len(maps) != 1:
        return None
    node, = maps
    error = node.get("error", True)
    if (error is not None and error is not False) or node.get("repair", False) is not False:
        return None
    edges, sources = node.get("edges"), node.get("sources")
    links = edges.get("conditions") if type(edges) is dict else None
    if (type(links) is list and len(links) == 1 and type(links[0]) is str
            and type(sources) is list and all(type(s) is str and s for s in sources)
            and len(set(sources)) == len(sources) and links[0] in sources):
        return links[0]
    return None


def _context(events, cards, key, links, sid):
    found = False
    for uid in links:
        result, context = scope_records._roles(events, cards[uid], key)
        if result is None:
            continue
        if sid in result:
            return False
        if sid in context:
            found = True
    return found


def render(state, payload, aliases, uses, rows, native):
    """Return a detached explicit W2 request and a positive-only address audit."""
    try:
        cards = _project(state, payload, aliases)
        eligible, mentioned, spoken = _draft(state, payload, aliases, uses, rows)
        expected = comparison_completion.request(state.question, payload["sources"], rows, explicit=True)
        require(scope_records._same(native, expected), "stale native W2 request")
        system, data, schema = expected
        # Native positions can share a source dict. Isolate repeated occurrences too.
        data["positions"] = [deepcopy(p) for p in data["positions"]]

        requested = _words(state.question) & spoken
        seen, audit = set(), []
        for i, (key, links, path) in eligible.items():
            # Removing *all* mentions for this report leaves only distinct-report triggers.
            missing = requested - mentioned[key]
            if not missing:
                continue
            sid = _condition(state.events, key)
            if sid not in path or (key, sid) in seen:
                continue
            if not _context(state.events, cards, key, links, sid):
                continue
            position = data["positions"][i - 1]
            index = path.index(sid) + 1
            excerpt = position["excerpts"][index - 1]
            if excerpt["view"] == "title":
                continue
            terms = sorted(missing & _words(excerpt["text"]))
            if terms:
                position["condition_cues"] = [dict(excerpt=index, terms=terms)]
                audit.append(dict(position=i, excerpt=index, sid=sid, terms=terms.copy()))
                seen.add((key, sid))
        return (system + _GUIDE if audit else system, data, schema), audit
    except (LookupError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError("malformed Writer input or source") from exc
