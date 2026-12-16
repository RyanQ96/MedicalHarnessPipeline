"""A per-question evidence table and its derived, reviewable pairwise links.

Only a single explicit registration in the study field or a validated same-
sentence registration identifies a study. Links do not adjudicate claims.
Edges are undirected except duplicate_of, which points back to the first row.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import combinations
import re


SCOPE = ("population", "intervention", "comparator", "outcome", "design", "follow_up")
_REGISTRATION = re.compile(r"\b(NCT|ISRCTN)[ -]?([0-9]{8})\b", re.I)
_UNKNOWN = {"", "unknown", "n/a", "na", "not reported", "not specified", "unspecified", "none", "null"}


def _value(row, key):
    # Retain case, units, signs and punctuation in biomedical fields.
    value = " ".join((row.get(key) or "").split())
    return "" if value.casefold() in _UNKNOWN else value


def _registrations(text):
    return {prefix.upper() + digits for prefix, digits in _REGISTRATION.findall(text)}


def _named_registration(row, name):
    """Check the reader's optional verbatim study anchor, without alias propagation."""
    value = _value(row, "registration")
    sentence = _value(row, "registration_sentence")
    if not name or not _REGISTRATION.fullmatch(value):
        return set()
    if len(_REGISTRATION.findall(sentence)) != 1 or _registrations(sentence) != _registrations(value):
        return set()
    # A retrieved span can contain more than one sentence, or pool several trials.
    if re.search(r"[.!?]\d*\s|\b(pooled|pooling|meta[- ]analys\w+|trials|studies)\b", sentence, re.I):
        return set()
    token = rf"(?<![\w-]){re.escape(name)}(?![\w-]|\s+(?:\d+|I{{1,3}}|IV|V)\b)"
    rest, hits = re.subn(token, "", _REGISTRATION.sub("", sentence), flags=re.I)
    rest = re.sub(r"^(?:BACKGROUND|OBJECTIVE|DESIGN|METHODS|RESULTS|CONCLUSIONS?|TRIAL REGISTRATION):", "", rest)
    # Err on the side of abstaining if another acronym could name a second trial.
    if not hits or any(sum(c.isupper() for c in token) >= 3 for token in re.findall(r"[\w-]+", rest)):
        return set()
    return _registrations(value)


def _identity(row):
    study = _value(row, "study")
    ids = _registrations(study)
    # Result text may veto an ambiguous attribution but never supplies an ID.
    other_ids = set()
    for field in ("claim", "registration", "registration_sentence"):
        other_ids.update(_registrations(_value(row, field)))
    if len(ids | other_ids) > 1:
        return "unknown", "", True
    # Restrict name-only leads to explicit acronyms. Generic study descriptions
    # and registration labels carry too little information to link reports.
    name = _REGISTRATION.sub("", study).strip(" ,:;()[]")
    name = re.sub(r"(?i)^the | (?:trial|study)$", "", name).strip()
    # Include styled acronyms and numbered trials such as ARTESiA and NOAH-AFNET 6.
    if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{3,}(?: (?:[0-9]+|I{1,3}|IV|V))?", name)
            or sum(c.isupper() for c in name) < 3
            or name.upper().startswith(("NCT", "ISRCTN"))
            or name.upper() in {"CONSORT", "PRISMA"}):
        name = ""
    if not ids and row.get("registration"):
        ids = _named_registration(row, name)
    return next(iter(ids), "unknown"), name.upper(), False


def _duplicate_keys(row):
    """The same extraction can recur even when its study cannot be identified."""
    fields = tuple(_value(row, key) for key in (*SCOPE, "direction", "magnitude", "claim"))
    if not fields[-1]:
        return
    spans = tuple(sorted(set(row.get("spans") or ())))
    if _value(row, "key") and spans and all(spans):
        yield ("extraction", row["key"], spans, _value(row, "study"), row["study_id"],
               _value(row, "registration"), fields)
    if row["study_id"] != "unknown" and all(fields):
        yield ("registered", row["study_id"], fields)


def _comparison(left, right):
    # Compare opposing directions only for the same named endpoint and
    # intervention. Failure to detect a difference is not an opposite effect.
    if {left.get("direction"), right.get("direction")} != {"increase", "decrease"}:
        return None
    values = {k: (_value(left, k), _value(right, k)) for k in SCOPE}
    for key in ("outcome", "intervention"):
        a, b = values[key]
        if not a or a != b:
            return None
    different = [k for k, (a, b) in values.items() if a and b and a != b]
    missing = [k for k, (a, b) in values.items() if not a or not b]
    if different:
        return dict(relation="scope_mismatch", fields=different, missing=missing)
    if missing:
        return dict(relation="insufficient_scope", missing=missing)
    return dict(relation="possible_conflict")


def build(findings):
    """Annotate a small ordered bank, retaining every source and span in order."""
    rows = deepcopy(list(findings))
    ids = [row.get("id") for row in rows]
    if not all(isinstance(i, str) and i.strip() for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Each finding needs a unique nonempty string id")
    names = {}
    registrations = defaultdict(set)
    ambiguous = 0
    first = {}
    edges = []
    for row in rows:
        fid = row["id"]
        study_id, name, multiple = _identity(row)
        row["study_id"] = study_id
        row.pop("duplicate_of", None)
        ambiguous += multiple
        if name:
            names[fid] = name
            if study_id != "unknown":
                registrations[name].add(study_id)
        keys = list(_duplicate_keys(row))
        for key in keys:
            if key in first:
                row["duplicate_of"] = first[key]
                edges.append(dict(source=fid, target=first[key], relation="duplicate_of", basis=key[0]))
                break
        for key in keys:
            first[key] = row.get("duplicate_of", fid)

    for a, b in combinations(rows, 2):
        pair = dict(source=a["id"], target=b["id"])
        x, y = a["study_id"], b["study_id"]
        name = names.get(a["id"])
        if _value(a, "key") and a["key"] == b.get("key"):
            edges.append(dict(pair, relation="same_document"))
        same_name = name and name == names.get(b["id"])
        if x == y != "unknown":
            edge = dict(pair, relation="same_study", study_id=x)
            if same_name:
                edge["name"] = name
            edges.append(edge)
        elif same_name:
            if "unknown" not in (x, y):
                edges.append(dict(pair, relation="name_registration_mismatch", name=name))
            elif len(registrations[name]) <= 1:
                edges.append(dict(pair, relation="possible_same_study", name=name))
        if "duplicate_of" not in a and "duplicate_of" not in b:
            comparison = _comparison(a, b)
            if comparison:
                edges.append(dict(pair, **comparison))

    known = [r["study_id"] for r in rows if r["study_id"] != "unknown"]
    summary = dict(findings=len(rows), registered_findings=len(known), registrations=len(set(known)),
                   multiple_registrations=ambiguous, relations=dict(Counter(e["relation"] for e in edges)))
    return dict(findings=rows, edges=edges, summary=summary)
