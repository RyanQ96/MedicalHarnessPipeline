"""Research only. Propose a literal identity link for one Study Map observation."""

import re
import unicodedata
from typing import NamedTuple


def _address(value):
    return type(value) is str and value.isprintable() and bool(re.fullmatch(r"\S+", value))


def _valid(node, spans, results, context, text):
    if (not isinstance(node, dict) or not isinstance(spans, dict)
            or not _address(node.get("key")) or type(text) is not str or not text.strip()):
        return False
    sources = node.get("sources")
    for ids in (sources, results, context):
        if type(ids) is not list or not all(map(_address, ids)) or len(set(ids)) != len(ids):
            return False
    if not results or set(results) & set(context) or not set(results + context) <= set(sources):
        return False
    # Validate even unused addresses. Otherwise a broken line could hide a rival definition.
    for sid in sources:
        sp = spans.get(sid)
        if (not isinstance(sp, dict) or sp.get("id") != sid or sp.get("key") != node["key"]
                or sp.get("view") not in ("title", "abstract", "fulltext")
                or type(sp.get("text")) is not str or not sp["text"].strip()):
            return False
        native = re.fullmatch(r"(.+)#(t|a[0-9]+)", sid)
        if native and (native[1] != node["key"]
                       or sp["view"] != ("title" if native[2] == "t" else "abstract")):
            return False
    return all(spans[sid]["view"] != "title" for sid in results)


_DASH = r"\-‐‑‒–—−"
_WORD = re.compile(rf"\w+(?:[{_DASH}]\w+)*")
_SHORT = re.compile(rf"[A-Z][A-Z0-9]*(?:[{_DASH}][A-Z0-9]+)*")
_PARENS = re.compile(r"\([ \t]*([^()\s](?:[^()\r\n]*[^()\s])?)[ \t]*\)")
_STUDY = r"(?:study|trial|cohort|sub[- ]?study|extension)"
_LEAD = {"In", "The", "At", "For", "From", "Among", "Within", "During", "By", "Of", "To", "Results"}
_JOIN = {"of", "and", "for", "on", "in", "to", "the"}
_PART = re.compile(rf"[A-Z0-9]\w*(?:[{_DASH}]\w+)*|{_STUDY}")
_MEASURE = (r"(?:scores?|scales?|indices|index|measures?|measurements?|ratings?|levels?|"
            r"rates?|values?|ratio|questionnaire|test|instrument|inventory)")
_SCOPE = (r"(?:extension|extended|sub[- ]?(?:study|cohort|group)|follow[- ]?up|phase|"
          r"version|part|pilot|ancillary|satellite|plus|v\d+)")
_PREFIX = re.compile(rf"\b{_SCOPE}(?:\s+(?:of|to|for|in))?(?:\s+the)?$", re.I)
_SUFFIX = re.compile(rf"(?:(?:study|trial|cohort)\s+)?(?:(?i:{_SCOPE}|{_MEASURE})\b|[A-Z0-9])")
_TRIAL_DESIGN = re.compile(
    r"\s+(?:(?:randomi[sz]ed|controlled|clinical|multicent(?:er|re)|prospective|"
    r"double[- ]blind|placebo[- ]controlled|open[- ]label)\s+){0,4}"
    r"(?:study|trial|cohort)\b", re.I,
)
# Only a complete statistical expression disambiguates the letters CI. Keep the
# original strings intact, including in all edge offsets and alias searches.
_BOUND = r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)%?"
_INTERVAL = re.compile(
    rf"(?<![\w.])(?:[1-9]\d?(?:\.\d+)?)\s*%\s+(?P<token>CI)\s*[,;:]?\s+"
    rf"{_BOUND}\s*(?:[{_DASH}]|\bto\b)\s*{_BOUND}(?![\w%]|\.\d)"
)


def _unclassified_labels(text):
    """Mask only the operator, never another study, in the ambiguity check."""
    return _INTERVAL.sub(
        lambda m: m[0].replace(m["token"], "  "), text,
    )


_CONFLICT = re.compile(
    rf"\b(?:[A-Z](?:[A-Z0-9]|[{_DASH}][A-Z0-9])+|[A-Z]\w+\s+(?i:{_STUDY})|"
    rf"(?i:{_SCOPE}|pooled|combined analysis|(?:another|other|two|multiple) (?:study|studies|trials?))|"
    r"(?i:study|trial) (?:of [A-Z]\w*|\d+))\b"
)


def _label(word):
    return (2 <= len(word) <= 24 and _SHORT.fullmatch(word)
            and sum(c.isalpha() for c in word) >= 2 and not re.search(r"\d{5}", word)
            and not re.fullmatch(_STUDY, word, re.I))


def _intact(line, start, end):
    """Check both the immediate token boundary and spaced name continuations."""
    left, right = line[:start], line[end:]
    if left and not (left[-1].isspace() or left[-1] in '([{"“,:;'):
        return False
    if right and not (right[0].isspace() or right[0] in ')]}"”,.:;!?(%'):
        return False
    before = left.rstrip()
    prev = before.rsplit(maxsplit=1)[-1] if before else ""
    if _PREFIX.search(before) or (prev[:1].isupper() and prev[-1:].isalnum() and prev not in _LEAD):
        return False
    adjacent = before[-1:] + right.lstrip()[:1]
    if re.match(r"\.\w", right) or any(
            unicodedata.category(c) == "Pd" or c in "/+−\u00ad" for c in adjacent):
        return False
    return not _SUFFIX.match(right.lstrip().lstrip("(").lstrip())


def _piece(sid, line, start, end):
    return dict(sid=sid, start=start, end=end, text=line[start:end])


class _Definition(NamedTuple):
    name: dict
    alias: dict
    start: int
    end: int


def _definitions(sid, line):
    # Keep potential collisions, even when the other expansion is not a study.
    for pair in _PARENS.finditer(line):
        inner = _piece(sid, line, *pair.span(1))
        stop = len(line[:pair.start()].rstrip(" \t"))
        words = list(_WORD.finditer(line, line.rfind(")", 0, stop) + 1, stop))
        if _label(inner["text"]):
            # Walk back over the whole title. Lowercase connectors can only be internal.
            start = cursor = stop
            for word in reversed(words):
                if line[word.end():cursor].strip(" \t") or word[0] in _LEAD:
                    break
                cursor = word.start()
                if word[0] in _JOIN:
                    continue
                if not _PART.fullmatch(word[0]):
                    break
                start = cursor
            yield _Definition(_piece(sid, line, start, stop), inner, start, pair.end())
        elif (words and words[-1].end() == stop and _label(words[-1][0])
              and re.match(r"[^\W\d_]", inner["text"]) and "=" not in inner["text"]):
            alias = _piece(sid, line, *words[-1].span())
            yield _Definition(inner, alias, alias["start"], pair.end())


def _study_definition(line, definition):
    name, _, start, end = definition
    value = name["text"]
    words = re.split(r"[ \t]+", value)
    if (len(words) < 2 or not value[:1].isupper()
            or any(w not in _JOIN and not _PART.fullmatch(w) for w in words)
            or re.search(rf"\b{_MEASURE}\b|\b{_STUDY} and\b", value, re.I)
            or not _intact(line, start, end)):
        return False
    return (re.search(rf"\b{_STUDY}(?: (?:[IVX]+|\d+))?$", value, re.I)
            or re.match(r"(?:Study|Trial) of ", value)
            or _TRIAL_DESIGN.match(line[end:]))


def propose(node, spans, result_ids, context_ids, text):
    """Propose at most one identity link. Offsets index each original string."""
    if not _valid(node, spans, result_ids, context_ids, text):
        return []
    lines = {sid: spans[sid]["text"] for sid in node["sources"]}
    definitions = [d for sid, line in lines.items() for d in _definitions(sid, line)]
    aliases = {d.alias["text"] for d in definitions}
    hits = [(sid, w) for sid in result_ids for w in _WORD.finditer(lines[sid]) if w[0] in aliases]
    if len(hits) != 1:
        return []
    result, match = hits[0]
    candidates = [d for d in definitions if d.alias["text"] == match[0]]
    if len(candidates) != 1:
        return []
    definition = candidates[0]
    sid = definition.name["sid"]
    name = definition.name["text"]
    if (spans[sid]["view"] == "title" or not _study_definition(lines[sid], definition)
            or sum(d.name["text"] == name for d in definitions) != 1 or text.count(name) != 1):
        return []

    start = text.index(name)
    end = start + len(name)
    if not _intact(text, start, end):
        return []
    if sum(w[0] == match[0] for w in _WORD.finditer(lines[sid])) != 1:
        return []

    remaining = [text[:start], text[end:]]
    # Mask the definition once, even when it is also the result occurrence.
    for address in result_ids + context_ids:
        if spans[address]["view"] == "title":
            continue
        line = lines[address]
        if address == sid:
            line = line[:definition.start] + "|" + line[definition.end:]
        elif address == result:
            if not _intact(line, *match.span()):
                return []
            line = line[:match.start()] + "|" + line[match.end():]
        remaining.append(line)
    rest = "|".join(remaining)
    if match[0] in rest or _CONFLICT.search(_unclassified_labels(rest)):
        return []
    if any(d.name["text"] in rest and _study_definition(lines[d.name["sid"]], d)
           for d in definitions):
        return []

    role = "result" if sid in result_ids else "context" if sid in context_ids else "additional"
    return [dict(kind="identity_proposal_only", key=node["key"],
                 claim_name=_piece(None, text, start, end),
                 result_alias=_piece(result, lines[result], *match.span()),
                 definition=dict(role=role, name=definition.name, alias=definition.alias))]
