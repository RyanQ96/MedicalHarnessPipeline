"""Conservative reuse of a checked draft sentence after an ordered rewrite."""
import re
from types import SimpleNamespace

from . import export, grounding
from .pipeline import stems


_BACKGROUND = re.compile(
    r"^(?:these|this|they|it|such|our|we)\b|\b(?:objectives?|aims?|protocol|assess(?:ed|ing)?|"
    r"designed to|investigat(?:e|ed)|ongoing|further research)\b", re.I)
_EFFECT = re.compile(
    r"\b(?:(?P<negative>no (?:significant )?|(?:did |does )?not )?"
    r"(?:(?P<up>increas\w*|higher|elevat\w*|rais\w*|worsen\w*)|"
    r"(?P<down>decreas\w*|lower\w*|reduc\w*|declin\w*)))\b", re.I)


def _terms(text):
    return {t for t in stems(grounding._normalize(text)) if len(t) > 1}


def _effects(text):
    """Map explicit effect cues to nearby outcome words, ignoring generic risk terms."""
    for clause in re.split(r"[,;.]|\b(?:but|whereas)\b", text, flags=re.I):
        for match in _EFFECT.finditer(clause):
            # In "length decreased in cold water" the outcome precedes the verb.
            phrase = re.split(r"\b(?:in|among|with|after|before|versus|during|by|at)\b",
                              clause[match.end():], maxsplit=1, flags=re.I)[0]
            after = phrase.split()[:5]
            terms = _terms(" ".join(after)) - {"risk", "rate", "odds", "level", "number"}
            if not terms or all(t.isdigit() for t in terms):
                terms = _terms(" ".join(clause[:match.start()].split()[-3:]))
            yield "null" if match["negative"] else match.lastgroup, terms


def _possibly_conflicting(text, other):
    return any(effect != sign and terms & words
               for effect, terms in _effects(text) for sign, words in _effects(other))


def _rank(s, candidate, used, limit):
    """A verifier positive is necessary. Additional lexical checks can only veto it."""
    if len(candidate["spans"]) != 1:
        return
    sid = candidate["spans"][0]
    span = s.spans.get(sid)
    if (not span or sid not in s.evidence or span.get("key") in used
            or span.get("view") not in {"abstract", "fulltext"}):
        return
    doc = s.docs.get(span.get("key"))
    if not doc or not export.record_id(doc) or not span.get("text", "").strip():
        return
    if export.verbatim_issues(SimpleNamespace(answer=[candidate], spans=s.spans, docs=s.docs)):
        return
    text = candidate["text"]
    if _BACKGROUND.search(text) or re.search(r"\[\d", text):
        return
    source = span["text"]
    words = _terms(text)
    if not words <= _terms(source) or grounding._mismatches(
            grounding._normalize(text), [grounding._normalize(source)]):
        return
    relevance = words & _terms(s.question)
    if len(relevance) < 2:
        return
    novel = words - relevance
    for a in s.answer:
        old = _terms(a["text"])
        if (len(words & old) >= limit * min(len(words), len(old))
                or _possibly_conflicting(text, a["text"])):
            return
        novel -= old
    if len(novel) >= 2:
        return len(relevance), len(novel)


def restore(s, original, cfg):
    """Append at most one omitted draft sentence. Never change the rewrite or its excerpts."""
    last = s.events[-1]
    ids = last.get("selected", [])
    if (last["stage"] != "compose" or last.get("kept_previous") or last.get("verifier_unavailable")
            or last.get("usage") is not None or len(ids) < 2 or len(ids) != len(s.answer)
            or len(ids) >= cfg["focus"]["max_sentences"]
            or any(not name.startswith("A") for name in ids)):
        return
    # Do not mix verifier results from earlier revisions with the current pass.
    checks = {}
    for event in reversed(s.events[:-1]):
        if event["stage"] != "check_sentence":
            break
        if event["verdict"]["status"] == "unavailable":
            return
        if event["action"] == "original":
            checks[event["sentence_id"]] = event
    used = {s.spans[sid]["key"] for a in s.answer for sid in a["spans"]}
    eligible = {}
    for i, draft in enumerate(original, 1):
        name = f"D{i}"
        check = checks.get(name)
        if (not check or check["candidate"] != draft or last["decisions"].get(name) != "supported"
                or {"op": "omit", "source": name} not in last["changes"]):
            continue
        verdict, usage = check["verdict"], check.get("usage") or {}
        if (verdict["status"] != "supported" or verdict.get("flags") != []
                or usage.get("finish") != "stop" or usage.get("model") != cfg["verifier"]["model"]):
            continue
        rank = _rank(s, draft, used, cfg["preserve"]["max_overlap"])
        if rank:
            eligible[name] = rank
    if not eligible:
        return
    name = max(eligible, key=eligible.get)
    s.answer = s.answer + [checks[name]["candidate"]]
    changes = [dict(c, op="keep") if c["source"] == name else c for c in last["changes"]]
    last.update(selected=ids + [name], changes=changes, answer=s.answer, sentences=len(s.answer),
                preserved=name)
