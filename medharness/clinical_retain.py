"""Reopen one omitted, previously cited clinical abstract. Never restore a claim."""
import re
from decimal import Decimal
from types import SimpleNamespace

from . import (intervals, primary, question_scope, registry, relevance, report_identity,
               report_reader, report_scope, selection, study_expand)
from .pipeline import Harness

_HUMAN = re.compile(r"\b(?:patients?|participants?|individuals?|people|humans?|adults?|"
                    r"women|men|children|infants?|volunteers?)\b", re.I)
_EXCLUDE = re.compile(r"\b(?:animals?|mouse|mice|murine|rats?|rodents?|rabbits?|canine|"
                      r"in vitro|cells?|molecular|pathways?|mechanis\w*|biomarkers?)\b", re.I)
_EFFECT = re.compile(r"\b(?:outcomes?|end[- ]?points?|benefits?|harms?|risks?|"
                     r"efficacy|safety|effects?|confidence intervals?|CI)\b", re.I)
_STOP = relevance._terms(
    "hazard odds relative adjusted confidence limits efficacy safety benefit harm main endpoint findings "
    "assigned randomly adults participants women men children weeks days reported observed occurred "
    "fewer more less frequent lower higher reduced associated compared versus estimates significantly")
_INTERVAL = re.compile(r"\b(?:CI|confidence interval)\b", re.I)
_PLANNED = re.compile(r"\b(?:expected|assumed|projected|planned|hypothesized|power calculation)\b", re.I)
_ASSIGNED = re.compile(r"\b(?:randomly (?:assigned|allocated)|randomi[sz]ed)\b[^.;]*?\bto\b([^.;]+)", re.I)


def _terms(text):
    return relevance._terms(text) - _STOP


def _lines(doc):
    return report_reader.window(Harness.spans_of(None, dict(doc, passages={})))


def replay(trace, *, study_binding):
    """Rebuild both sets of numbered source lines before any model-generated reading map."""
    decision = plan(trace, study_binding=study_binding)
    windows = {}
    for key in decision["keys"]:
        lines = _lines(trace["docs"][key])
        if any(sp["view"] == "abstract" for sp in lines):
            windows[key] = lines
    return dict(decision=decision, question=trace["question"],
                control={k: windows[k] for k in decision["control"] if k in windows},
                treatment=windows)


def _observations(lines):
    """Only one labeled estimate per result line. Keep adjacent limits on that line."""
    in_results = not any(relevance._RESULTS.search(sp["text"]) for sp in lines if sp["view"] == "abstract")
    for sp in lines:
        text = sp["text"]
        if sp["view"] != "abstract":
            continue
        if relevance._RESULTS.search(text):
            in_results = True
        if not in_results or selection._SETUP.search(text) or _PLANNED.search(text):
            continue
        hits = report_scope.measures(text)
        if len(hits) != 1 or "value" not in hits[0]:
            continue
        hit, = hits
        clause = re.split(r";|\b(?:whereas|while|but)\b", text[:hit["start"]], flags=re.I)[-1]
        suffix = text[hit["end"]:].lstrip(" ,;:([")
        complete = False
        if match := intervals._CI.match(suffix):
            level, lo, hi, percent = intervals._key(match)
            complete = 0 < level < 100 and not percent and lo < Decimal(hit["value"]) < hi
        # An unlabeled pair of bounds or other trailing numbers are ambiguous.
        point_only = not _INTERVAL.search(text) and not re.search(r"\d", suffix)
        yield sp["id"], hit["kind"], _terms(clause), complete, point_only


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
    """Require the same original report in the index and the actual reader window."""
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
    return lines


def _lead(s, key, bound, comparisons):
    lines = _original(s, key, bound)
    if not lines:
        return
    # Find a subject independently of the endpoint. Exclude assignment terms from
    # the endpoint so a repeated treatment alone cannot connect unrelated outcomes.
    topic = _terms(s.question)
    design = " ".join(sp["text"] for sp in lines if sp["view"] == "abstract"
                      and primary._TRIAL.search(sp["text"]))
    setup = _terms(design)
    # A disease in both titles is insufficient when the assigned treatments differ.
    assigned = _ASSIGNED.findall(design)
    subjects = topic & _terms(s.docs[key]["title"]) & (_terms(" ".join(assigned)) if assigned else setup)
    if not subjects:
        return
    wanted = {m["kind"] for m in report_scope.measures(s.question)}
    for sid, kind, words, complete, _ in _observations(lines):
        if sid not in bound or not complete or (wanted and kind not in wanted):
            continue
        # Preserve unmatched qualifiers. Intersecting each phrase with the
        # question first could collapse two different specific outcomes.
        endpoints = words - setup
        if not endpoints or not endpoints <= topic:
            continue
        gaps = []
        for title, other, measure, tokens, point_only in comparisons:
            shared = (subjects & title) - endpoints
            if not shared or measure != kind or endpoints != tokens - setup:
                continue
            if not point_only:
                return
            gaps.append(other)
        if gaps:
            return dict(key=key, result=sid, measure=kind, endpoints=sorted(endpoints), point_only=gaps,
                        sources=[sp["id"] for sp in lines], chars=sum(len(sp["text"]) for sp in lines))


def plan(trace, *, study_binding):
    """Replay the original pre-read prefix using only source records and event-local IDs.

    Pass the original study_binding setting. No final answer, final evidence, model,
    index, precomputed retention decision or later report verdict is needed.
    """
    events = []
    for event in trace["events"]:
        if event["stage"] in ("clinical_retain", "report_links", "report_read", "report_merge"):
            break
        events.append(event)
    s = SimpleNamespace(question=trace["question"], events=events, docs=trace["docs"])
    control = report_reader.slate(s)
    if events and events[-1]["stage"] == "relevance_selection":
        if events[-1]["before"] != control:
            raise ValueError("Inconsistent pre-read ranking")
        control = list(events[-1]["keys"])

    def stay(reason):
        return dict(control=control, keys=list(control), reason=reason, added=[])

    short = next((i for i, e in enumerate(events) if e["stage"] == "focus_papers"), None)
    selected = next((e for e in reversed(events) if e["stage"] == "select"), {})
    if (short is None or events[short]["kind"] not in ("clinical", "comparison")
            or not selected.get("retained_for_verification") or _EXCLUDE.search(s.question)
            or not (_HUMAN.search(s.question) or study_expand._STUDY.search(s.question))
            or not (_EFFECT.search(s.question) or report_scope.measures(s.question))):
        return stay("outside_scope")
    if not control or len(control) >= report_reader.PAPER_LIMIT:
        return stay("no_slot")
    groups = _bindings(events, short, selected)
    missing = (groups.keys() & set(events[short]["pool"])) - set(selected["pool"]) - set(control)
    if not missing:
        return stay("no_omission")
    # Archived span dictionaries can contain lines first opened after this cut.
    # Only compare stored excerpts already exposed by a prefix window.
    s.spans = {i: trace["spans"][i] for e in events if e["stage"] == "select"
               for i in e["spans"] if i.partition("#")[0] in missing and i in trace["spans"]}
    comparisons = []
    for k in control:
        doc = s.docs[k]
        if not _EXCLUDE.search(doc["title"] + " " + doc["abstract"]):
            title = _terms(doc["title"])
            for sid, kind, words, _, point_only in _observations(_lines(doc)):
                comparisons.append((title, sid, kind, words, point_only))
    leads = [lead for k in sorted(missing) if (lead := _lead(s, k, groups[k], comparisons))]
    if len(leads) != 1:
        return stay("ambiguous" if leads else "no_visible_gap")
    lead, = leads
    doc = s.docs[lead["key"]]
    if any(doc.get(field) and doc[field] == s.docs[k].get(field)
           for k in control for field in ("pmid", "pmcid", "doi")):
        return stay("duplicate_publication")
    keys = control + [lead["key"]]
    if study_binding and list(study_expand.additions(s, control)) != list(study_expand.additions(s, keys)):
        return stay("changes_study_supplement")
    return dict(control=control, keys=keys, reason="missing_interval", added=[lead])
