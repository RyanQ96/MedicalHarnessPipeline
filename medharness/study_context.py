"""Optional audit after claim verification. Only same-abstract registration/methods can rescue a claim."""
import re
import time

from . import claims, grounding, registry, result_memory
from .llm import LLM


_AUTHOR = re.compile(r"\b([A-Z][a-z]+) et al\b")
_PAIR = re.compile(r"\b([A-Z][a-z]+) and ([A-Z][a-z]+)(?: \(?\d{4}\)?)?"
                   r"\s+(?:study|reported|demonstrated|showed|used|found|observed|described|reprogrammed)\b")
_METHODS = re.compile(r"\b(?:randomly assigned|randomi[sz]ed|we enrolled|we assigned)\b", re.I)


_LABEL = re.compile(r"(?<![\w-])[A-Z][A-Z0-9]{2,}(?:-[A-Z0-9]+)*(?![\w-])")
_REGISTERED = re.compile(r"(?<![\w-])([A-Z][A-Z0-9]{2,}(?:-[A-Z0-9]+)*)"
                         r"(?: [IVX]+(?: and [IVX]+)?)?\s+(?:trial\s+)?"
                         r"(?:registration|ClinicalTrials\.gov|Current Controlled Trials)\b")


def _registration(sp, labels):
    text = sp["text"]
    return bool(registry._CODE.search(text) and labels.intersection(_REGISTERED.findall(text)))


def _method(sp):
    # A stopping rule can describe events occurring without reporting an effect.
    text = sp["text"]
    return bool(re.match(r"^(?:methods|design|patients and methods):", text, re.I)
                and _METHODS.search(text)
                and not re.search(r"\b(?:results:|significantly|95% CI|p\s*[<=>]\s*\d)", text, re.I))


def unlinked_authors(s, row):
    """Treat a name as unlinked unless a cited report or its cited text identifies it.

    Literal occurrence is a necessary check only. A review can discuss several studies.
    """
    names = [(m[1],) for m in _AUTHOR.finditer(row["text"])]
    names.extend(m.groups() for m in _PAIR.finditer(row["text"])
                 if m[1] + " and " + m[2] in s.question)
    for group in names:
        for sid in row["spans"]:
            sp = s.spans[sid]
            authors = (s.docs[sp["key"]].get("authors") or [])
            if (all(name in [a.split()[0] for a in authors if a.strip()] for name in group)
                    or all(re.search(r"\b" + re.escape(name) + r"\b", sp["text"]) for name in group)):
                break
        else:
            return True
    return False


def enrich(h, s, row):
    """Find a trial name mentioned in the draft and in a registration line of that same report."""
    lines = [s.spans[i] for i in row["spans"]]
    if not lines or len({sp["key"] for sp in lines}) != 1 or any(sp["view"] != "abstract" for sp in lines):
        return None
    key = lines[0]["key"]
    labels = set(_LABEL.findall(row["text"]))
    if not labels:
        return None
    abstract = [sp for sp in h.spans_of(s.docs[key]) if sp["view"] == "abstract"]
    # Never add a list of registrations that does not name the study in question.
    matches = [sp for sp in abstract if _registration(sp, labels)]
    methods = [sp for sp in abstract if _method(sp)]
    if len(matches) != 1 or len(methods) != 1:
        return None
    extra = [sp for sp in [*methods, *matches] if sp["id"] not in row["spans"]]
    if not extra:
        return None
    for sp in extra:
        if sp["id"] in s.spans and sp != s.spans[sp["id"]]:
            raise ValueError("Changed source span")
        s.spans[sp["id"]] = sp
    return dict(text=row["text"], spans=list(dict.fromkeys(row["spans"] + [sp["id"] for sp in extra])))


def verify_context(h, s, attempts):
    """Keep the explicit registry line if the locator picked the result but omitted its study ID."""
    if not attempts:
        return {}
    for row in attempts.values():
        spans = [s.spans[sid] for sid in row["spans"]]
        if len({sp["key"] for sp in spans}) != 1 or any(sp["view"] != "abstract" for sp in spans):
            raise ValueError("Expected an abstract from one paper")
    memory = result_memory.prepare(h, s, [sid for v in attempts.values() for sid in v["spans"]])
    verifier = LLM(**h.cfg["verifier"])
    checked = {}
    for k, row in attempts.items():
        start = time.time()
        lines = [s.spans[i] for i in row["spans"]]
        out, chosen, usage, error = claims._locate(h.llm, row["text"], lines, memory)
        s.log("context_locator", start, usage, sentence_id=k, response=out, error=error,
              witness=[sp["id"] for sp in chosen])
        if error or out.get("status") != "supported" or not chosen or chosen[0] != lines[0]:
            continue
        # Only the explicitly linked registration line can be retained without selection.
        labels = set(_LABEL.findall(row["text"]))
        if (not any(_method(sp) for sp in chosen) or not any(_registration(sp, labels) for sp in lines)
                or any(sp not in chosen and not _registration(sp, labels) for sp in lines)):
            continue
        if (claims._guard(row["text"], lines) or
                claims._wrong_expansion(row["text"], lines[0]["text"], claims._defined_names(lines))):
            continue
        start = time.time()
        verdict, usage = grounding.verify(verifier, row["text"], [sp["text"] for sp in lines])
        s.log("context_verifier", start, usage, sentence_id=k, verdict=verdict, candidate=row)
        if verdict["status"] == "supported":
            checked[k] = row
    return checked


def recheck(h, s):
    """Post hoc rescue only for previously narrowed rows. Never restore a rejected contradiction."""
    final = s.events[-1]
    if final["stage"] != "compose" or final.get("answer") != s.answer:
        raise ValueError("Expected final reconciliation")
    selected = final["selected"]
    prior = dict(zip(selected, s.answer, strict=True))
    proposal, = [v["answer"] for v in s.events if v["stage"] == "focus_write"]
    decisions = {e["sentence_id"]: e for e in s.events if e["stage"] == "claim_decision"}
    start = time.time()
    attempts = {}
    for k in selected:
        if k.startswith("A") and decisions[k]["action"] == "narrow":
            candidate = enrich(h, s, proposal[int(k[1:])-1])
            if candidate:
                attempts["T" + k[1:]] = candidate
    s.log("study_context", start, attempts=attempts)
    checked = verify_context(h, s, attempts)
    start = time.time()
    accepted, excluded = [], []
    for k, result in checked.items():
        if result and result["text"] == attempts[k]["text"] and not unlinked_authors(s, result):
            old = "A" + k[1:]
            prior[old] = result
            accepted.append(old)
    kept = []
    for k, row in prior.items():
        if unlinked_authors(s, row):
            excluded.append(k)
        elif row not in kept:
            kept.append(row)
    s.evidence = list(dict.fromkeys(s.evidence + [sid for row in kept for sid in row["spans"]]))
    s.answer = kept
    s.log("attribution_audit", start, recovered=accepted, excluded=excluded, answer=kept, sentences=len(kept))
    return s


def audit_focus(h, s):
    """Only recheck reconciled focus proposals with stable claim identifiers."""
    final = s.events[-1] if s.events else {}
    if (s.answer and final.get("stage") == "compose" and "selected" in final
            and any(e["stage"] == "focus_write" and e["answer"] for e in s.events)):
        recheck(h, s)
    return s
