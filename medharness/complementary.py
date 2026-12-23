"""One opt-in, matched reading-slot exchange. A reading lead has no answer credit."""
import re
from . import primary, question_scope as qs, registry, relevance, study_expand as se
from .pipeline import Harness

# Restrict publication cues to report names or events that explicitly denote publication.
# A year in a named study citation is a lead, never an observation date.
_CITATION = re.compile(rf"\b(?:trial|study|program(?:me)?|report|paper|publication)\s*\(({qs._Y})\)", re.I)
_SERIES = re.compile(rf"(?P<dates>{qs._LIST})\s+(?:[a-z][\w-]*\s+){{0,3}}?"
                     r"(?:trials?|stud(?:y|ies)|reports?|papers?|publications?|experiments?)\b", re.I)
_HISTORY = re.compile(rf"\b(?:{qs._OPEN}|between|during|in|enrolled|recruited|treated|"
                      rf"{qs._Y}\s*(?:to|through|[-–]))\s*$", re.I)
_NON_REPORT = re.compile(r"\b(?:enrollment|enrolment|recruitment|baseline|patients?|participants?|"
                         r"people|subjects?|cases|through|observations?|visits?|endpoints?)\b", re.I)
_OBSERVATION = re.compile(r"\bwe (?:found|observed|show\w*|demonstrat\w*|identified)\b", re.I)


def needs(question):
    """Distinct report handles only. A plan cannot introduce a report identity."""
    if se._FOLLOWUP.search(question) or se._LATER.search(question):
        return []
    years = {m[1] for m in _CITATION.finditer(question)}
    for m in _SERIES.finditer(question):
        prior = question[:m.start()]
        if (_HISTORY.search(prior) or qs._CLINICAL.search(prior) or _NON_REPORT.search(m[0])
                or re.search(r"\b(?:or|vs)\b", m['dates'], re.I)):
            continue
        years.update(re.findall(qs._Y, m["dates"]))
    for m in qs._EXACT.finditer(question):
        if m[1] and not re.search(r"\bor\b", m[1], re.I):
            years.update(re.findall(qs._Y, m[1]))
    # Do not mix name-only and year-only gaps in a question that binds each date to a study.
    if years:
        return [('year', year) for year in sorted(years)]
    names = {m[0] for m in primary._NAME.finditer(question) if se._TRIAL.match(question, m.end())}
    names.update(registry._CODE.findall(question))
    return [('study', name) for name in sorted(names)]


def visible(key, d):
    # Match report_reader.read's actual abstract budget before considering a replacement.
    lines, left = [], 7200
    for sp in Harness.spans_of(None, dict(key=key, title=d["title"], abstract=d["abstract"])):
        if not sp["text"] or len(sp["text"]) > min(left, 1600):
            continue
        if sp["view"] == "abstract":
            lines.append(sp["text"])
        left -= len(sp["text"])
    return " ".join(lines)


def identifies(handle, d):
    kind, value = handle
    if kind == 'year':
        return str(d.get('year')) == value
    a = d['abstract']
    methods = relevance._RESULTS.split(a, 1)[0]
    return bool(se._anchor(value, d['title'], methods, a, set(registry._CODE.findall(a.upper())), True))


def lead(key, d, topic, facets):
    if (not relevance._original(d) or se._FOLLOWUP.search(d['title'])
            or registry._SECONDARY.search(d['title'])):
        return None
    title = topic & relevance._terms(d['title'])
    if len(title) < 2:
        return None
    text = visible(key, d)
    parts = relevance._RESULTS.split(text, 1)
    if not text or se._LATER.search(parts[0]):
        return None
    if len(parts) > 1:
        result = parts[1]
    else:
        found = _OBSERVATION.search(text)
        if not found:
            return None
        result = text[found.end():]
    evidence = topic & relevance._terms(result)
    if not evidence or len(evidence | title) < 3:
        return None
    # Planned facets are only a tie to surface requirements also present in the question.
    links = [i for i,f in enumerate(facets) if len(f & (title|evidence)) >= 2 and f & evidence]
    if not links:
        return None
    return dict(title=sorted(title),result=sorted(evidence),facets=links)


def choose(question, planned, docs, prior, before, papers, scores, matches, terms):
    """Never move a paper already read, add a new slot or overrule base eligibility."""
    handles = needs(question)
    covered = set(prior) | set(before) | set(papers)
    topic = terms(question)
    facets = [terms(f) & topic for f in planned]
    hits = {h: sorted(k for k in covered if identifies(h,docs[k])
                      and len(topic & terms(docs[k]['title']+' '+docs[k]['abstract'])) >= 2)
            for h in handles}
    audit = dict(control=list(papers),seen=sorted(prior),requirements=[
        dict(kind=h[0], value=h[1], represented=hits[h]) for h in handles],leads=[])
    def stay(reason):
        return list(papers),dict(audit,reason=reason)
    missing = [h for h in handles if not hits[h]]
    if not missing:
        return stay('no_distinct_unrepresented_report')
    if len(missing) > 1:
        return stay('multiple_unresolved_handles')
    handle = missing[0]
    protected = set(prior) | set(before)
    for group in hits.values():
        if len(group)==1:
            protected.add(group[0])
    # Do not trade away the only literal trial/registration in the reading window.
    for name in set(primary._NAME.findall(question)) | set(registry._CODE.findall(question)):
        group = [k for k in covered if identifies(('study',name),docs[k])]
        if len(group)==1:
            protected.update(group)
    audit['protected']=sorted(protected)
    # Only allow the question to request a trial. Metadata/abstract must corroborate it.
    require_trial = bool(re.search(r"\b(?:trials?|RCTs?|randomi[sz]ed)\b",question,re.I))
    # A planned facet is usable as a date-specific discriminator only if the question
    # itself names that year and supplies at least two of its nonnumeric terms.
    dated_facets = {i for i,f in enumerate(planned)
                    if handle[0]=="year" and len(facets[i])>=2
                    and set(re.findall(r"\b"+qs._Y+r"\b",f))=={handle[1]}}
    audit.update(require_trial=require_trial,dated_facets=sorted(dated_facets),screened=[])
    candidates = []
    for k in scores:
        if k in covered or not identifies(handle,docs[k]):
            continue
        signal = lead(k,docs[k],topic,facets)
        if signal:
            d = docs[k]
            reasons = []
            if require_trial and not ("Randomized Controlled Trial" in d["pub_types"]
                    or primary._TRIAL.search(visible(k,d))):
                reasons.append("trial_design_unresolved")
            if dated_facets and not dated_facets.intersection(signal["facets"]):
                reasons.append("no_topic_match_in_requested_report")
            row = dict(key=k,score=round(scores[k],6),**signal)
            if reasons:
                audit["screened"].append(dict(row, reasons=reasons))
            else:
                candidates.append(row)
    audit['leads'] = sorted(candidates,key=lambda x:(-x['score'],x['key']))
    # An unambiguous fresh report in the base pool, not the best of multiple guesses.
    if len(candidates)!=1:
        return stay('ambiguous_or_weak')
    take = candidates[0]['key']
    if any(docs[take]['pmid']==docs[k]['pmid'] for k in covered):
        return stay('duplicate_report')
    def envelope(keys):
        return [max(col) for col in zip(*(matches[k] for k in keys))]
    old = envelope(papers)
    audit['alternatives']=[]
    for index in reversed(range(len(papers))):
        out = papers[index]
        if out in protected or not visible(out,docs[out]):
            continue
        changed = list(papers)
        changed[index]=take
        new = envelope(changed)
        loss=[j for j,(a,b) in enumerate(zip(old,new)) if b<a]
        audit['alternatives'].append(dict(drop=out,facet_loss=loss))
        if loss:
            continue
        return changed,dict(audit,reason='one_new_report',slot=index,drop=out,take=take,
                            drop_score=round(scores[out],6),take_score=round(scores[take],6))
    return stay('no_redundant_fresh_slot')
