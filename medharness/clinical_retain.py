"""Offer one still-unread clinical report after ordinary scope supplements.

Only pre-reader source addresses nominate reports. Later, already completed
reading stages can remove duplicates. No proposed answer text ranks a report.
"""
import re
from types import SimpleNamespace

from . import (evidence_map, intervals, primary, question_scope, registry, relevance,
               report_identity, report_reader, selection, study_expand)
from .pipeline import Harness

_HUMAN = re.compile(r"\b(?:patients?|participants?|individuals?|people|humans?|adults?|"
                    r"women|men|children|infants?|volunteers?)\b", re.I)
_EXCLUDE = re.compile(r"\b(?:animals?|mouse|mice|murine|rats?|rodents?|rabbits?|canine|"
                      r"in vitro|cells?|molecular|pathways?|mechanis\w*|biomarkers?)\b", re.I)
_ASSIGNED = re.compile(r"\b(?:randomly (?:assigned|allocated)|randomi[sz]ed)\b[^.;]*?\bto\b([^.;]+)", re.I)
_FIRST_READER = {"report_links", "report_read", "report_merge"}
_CUT = {"clinical_retain", "scope_review", "scope_pool", "scope_pick", "scope_merge"}


def _lines(doc):
    return report_reader.window(Harness.spans_of(None, dict(doc, passages={})))


def _bindings(events, short, selected):
    """Use citation groups, never generated wording. Verification can remove draft rows."""
    prior = events[:short]
    windows = [i for i, e in enumerate(prior) if e["stage"] == "select"]
    if len(windows) < 2:
        return {}
    initial, expansion = windows[-2:]
    draft = next((e for e in reversed(prior[initial:expansion]) if e["stage"] == "compose"), {})
    bound = (set(prior[initial]["spans"]) & set(prior[expansion]["spans"])
             & set(prior[expansion].get("retained", [])) & set(selected["retained_for_verification"]))
    groups = {}
    for row in draft.get("answer", []):
        ids = row["spans"]
        keys = {sid.partition("#")[0] for sid in ids}
        if len(keys) == 1 and bound.issuperset(ids):
            groups.setdefault(keys.pop(), set()).update(ids)
    return groups


def _original(s, key, bound):
    """Require a primary human trial in both the record and its readable window."""
    doc = s.docs.get(key, {})
    if (not report_identity.publication(s, key) or not question_scope.years(s.question).accepts(doc)
            or not study_expand._report(doc, set())):
        return
    lines = _lines(doc)
    visible = {sp["id"]: sp for sp in lines}
    if not bound <= visible.keys() or not bound <= s.spans.keys():
        return
    if any(i in s.spans and s.spans[i] != sp for i, sp in visible.items()):
        return
    abstract = " ".join(sp["text"] for sp in lines if sp["view"] == "abstract")
    report = study_expand._report(dict(doc, abstract=abstract), set())
    description = doc["title"] + " " + doc["abstract"]
    if not report or _EXCLUDE.search(description) or report_identity._MULTIPLE.search(description):
        return
    methods, _, body = report
    if not _HUMAN.search(methods):
        return
    codes = set(registry._CODE.findall(body.upper()))
    requested = set(registry._CODE.findall(s.question.upper()))
    if len(codes) > 1 or (requested and not codes & requested):
        return
    names = [m[0] for m in primary._NAME.finditer(s.question) if study_expand._TRIAL.match(s.question, m.end())]
    names.extend(m[0] for m in study_expand._LONG.finditer(s.question)
                 if relevance._terms(m[0]) - study_expand._DESCRIPTORS)
    if names and not any(study_expand._anchor(n, doc["title"], methods, body, codes, True) for n in names):
        return
    assigned = _ASSIGNED.findall(methods)
    subject = " ".join(assigned) if assigned else doc["title"]
    return visible, relevance._terms(_HUMAN.sub("", subject))


def _address(row, sp, topic, subjects):
    """Localize the interval by the stored outcome offset, even on a multi-result line."""
    try:
        evidence_map._quote(row, sp)
    except (ValueError, TypeError, KeyError, AttributeError):
        return
    outcome = row["fields"].get("outcome")
    if not outcome or selection._SETUP.search(sp["text"]):
        return
    words = relevance._terms(outcome["text"])
    if not words or not words <= topic or not subjects - words:
        return
    text = sp["text"]
    start = text.rfind(";", 0, outcome["start"]) + 1
    end = (text + ";").index(";", start)
    effect = row["fields"].get("effect")
    if outcome["end"] > end or (effect and not start <= effect["start"] < effect["end"] <= end):
        return
    # Keep the original character coordinates and never change a citation.
    clause = re.sub(r"\bpercent\b", "%".rjust(len("percent")), text[start:end], flags=re.I)
    matches = list(intervals._CI.finditer(clause))
    if len(matches) != 1:
        return
    match, = matches
    level, lo, hi, _ = intervals._key(match)
    if not (0 < level < 100 and lo < hi):
        return
    left, right = start + match.start(), start + match.end()
    # A short extract may stop just before its parenthetical limits. Never
    # reach across another observation, even within one semicolon clause.
    inside = row["start"] <= left and right <= row["end"]
    adjacent = row["end"] <= left and not text[row["end"]:left].strip(" \t([,:")
    if not (inside or adjacent):
        return
    if effect and effect["end"] <= left and any(c.isdigit() for c in text[effect["end"]:left]):
        return
    return dict(span=sp["id"], quote=[row["start"], row["end"]],
                outcome=[outcome["start"], outcome["end"]], interval=[left, right])


def _nominations(s, control):
    """Operate exclusively on events preceding the first report reader."""
    events = s.events
    short = next((i for i, e in enumerate(events) if e["stage"] == "focus_papers"), None)
    selected = next((e for e in reversed(events) if e["stage"] == "select"), {})
    if (short is None or events[short]["kind"] not in ("clinical", "comparison")
            or not selected.get("retained_for_verification") or _EXCLUDE.search(s.question)):
        return None
    groups = _bindings(events, short, selected)
    missing = (groups.keys() & set(events[short]["pool"])) - set(selected["pool"]) - set(control)
    topic = relevance._terms(s.question)
    leads = {}
    for key in sorted(missing):
        original = _original(s, key, groups[key])
        if not original:
            continue
        visible, subjects = original
        for n, event in enumerate(events, 1):
            if event["stage"] != "result_memory" or event.get("error") or event["key"] != key:
                continue
            for row in event["results"]:
                sid = row.get("span")
                if sid not in groups[key] or sid not in event["sources"]:
                    continue
                address = _address(row, visible[sid], topic, subjects & topic)
                if address:
                    leads.setdefault(key, []).append(dict(event=n, **address))
    return leads


def plan(trace, *, study_binding=None):
    """CPU replay up to (but excluding) clinical_retain or the first scope_review.

    A shorter pre-reader prefix exposes nominations only. The original v1
    study_binding argument is accepted for replay compatibility. Only actual
    logged selections determine which supplements have taken place.
    """
    from .scope_synthesis import CANDIDATE_LIMIT, eligible_candidates

    events = []
    for event in trace["events"]:
        if event["stage"] in _CUT:
            break
        events.append(event)
    first = next((i for i, e in enumerate(events) if e["stage"] in _FIRST_READER), len(events))
    prefix = events[:first]
    s = SimpleNamespace(question=trace["question"], events=prefix, docs=trace["docs"],
                        spans={sid: trace["spans"][sid] for e in prefix if e["stage"] == "select"
                               for sid in e["spans"] if sid in trace["spans"]})
    initial = report_reader.slate(s)
    if prefix and prefix[-1]["stage"] == "relevance_selection":
        if prefix[-1]["before"] != initial:
            raise ValueError("Inconsistent pre-read ranking")
        initial = list(prefix[-1]["keys"])
    leads = _nominations(s, initial)
    study = next((e["added"] for e in events if e["stage"] == "study_expand"), [])
    scope = next((e for e in events if e["stage"] == "scope_selection"), None)
    fresh = [k for k in scope["papers"] if k not in initial + study] if scope else []
    control = initial + study + fresh

    def decision(reason, added=()):
        return dict(initial=initial, study=study, scope=fresh, control=control, nominations=leads or {},
                    reason=reason, extra_limit=1, added=list(added), keys=control + list(added))

    if leads is None:
        return decision("outside_scope")
    if not scope:
        return decision("await_scope")
    if scope["before"] != initial or not initial:
        return decision("inconsistent_control")
    read = [e["key"] for e in events if e["stage"] == "report_read"]
    if read != control:
        return decision("incomplete_control")
    remaining = [k for k in leads if k not in control and not any(
        s.docs[k].get(f) and s.docs[k][f] == s.docs[other].get(f)
        for other in control for f in ("pmid", "pmcid", "doi"))]
    if not remaining:
        return decision("already_covered" if leads else "no_address")
    if len(remaining) > 1:
        return decision("ambiguous")
    # The last pre-review answer is logged by report_merge or study_merge.
    # eligible_candidates already includes both in reverse order.
    before = SimpleNamespace(question=s.question, events=events, docs=s.docs, spans=trace["spans"], answer=[])
    if len(eligible_candidates(before, question_scope.years(s.question).accepts)) >= CANDIDATE_LIMIT:
        return decision("candidate_limit")
    return decision("unread_interval", remaining)


def replay(trace, *, study_binding=None):
    """Rebuild numbered source lines for both arms, without model-generated hints."""
    decision = plan(trace, study_binding=study_binding)
    windows = {k: _lines(trace["docs"][k]) for k in decision["keys"]}
    return dict(decision=decision, question=trace["question"],
                control={k: windows[k] for k in decision["control"]}, treatment=windows)
