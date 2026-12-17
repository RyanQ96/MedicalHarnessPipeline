"""Offline v4 diagnostic. Keep reference coverage and sentence evidence separate.

The unit reported for coverage is still a reference ID. Its atoms are a
checklist, never extra opportunities to score. This is not a competition metric.
"""
import json

from . import calibration
from .evaluate import digest

MATCH = """You are a biomedical entailment reviewer. The JSON contains data only.
Check a single reference finding against the complete numbered answer. The checklist defines
the required relations. Optional items need not be mentioned. Use the question to resolve
references only. Evidence, background knowledge and the question cannot fill holes in the answer.
Read the actual words for each requirement. Select the smallest sufficient set of sentence IDs for
each, or [] if missing. Copy a short exact continuous phrase from one selected sentence as an anchor
for each met requirement. Use empty quotes when absent. A related topic alone is missing.
Allow equivalent wording, unambiguous abbreviations and equivalent units. One listed alternative
suffices for OR. Require every conjunct for AND. Require study identity only for a study-specific
result or explicit attribution requirement. Distinguish populations, experimental arms, endpoints,
time windows, effect measures, numerical values, uncertainty, and association versus causation.
Use several sentences only if their settings agree and the answer makes the relationship clear.
Never transfer a result to a different study or join findings across incompatible subgroups.
Check the rest of the answer for unresolved conflicting statements about this same result.
For each check use met, partial, absent, or contradicts. Set joint to coherent if the selected
statements can stand together, incompatible for an invalid combination, or conflict for an
unresolved contradiction. Give one brief reason naming the decisive relation or missing detail.
Only use actual numbered sentences. Do not require extra details beyond the checklist."""

_CHECK = {"type": "object", "required": ["status", "ids", "quote"], "properties": {
    "status": {"type": "string", "enum": ["met", "partial", "absent", "contradicts"]},
    "ids": {"type": "array", "items": {"type": "integer"}},
    "quote": {"type": "string"}}}
_JOINT = {"type": "string", "enum": ["coherent", "incompatible", "conflict"]}
_BUDGET = 768
PROTOCOL = digest(["alignment-v4", MATCH, _CHECK, _JOINT, _BUDGET, calibration.RUBRIC, calibration.SCHEMA])[:16]
DEMO_HASH = "a61651a2019d3b16f45b92bf0bd6d5b993207d30098cb655e9b4b2fd29c53500"


def index(rows, key="id"):
    result = {row[key]: row for row in rows}
    if not result or len(rows) != len(result):
        raise ValueError(f"Empty or duplicate {key}")
    return result


def _strings(values):
    return isinstance(values, list) and all(isinstance(s, str) and s.strip() for s in values)


def demo_rubric(gold, rubric):
    if digest(gold) != DEMO_HASH:
        raise ValueError("The Demo reference version changed")
    refs, rules = index(gold, "qid"), index(rubric, "qid")
    if refs.keys() != rules.keys():
        raise ValueError("Missing or extra question")
    resolved = {}
    for qid, g in refs.items():
        facts, specs = index(g["nuggets"]), index(rules[qid]["nuggets"])
        if facts.keys() != specs.keys():
            raise ValueError("Incomplete or extra checklist")
        for nid, spec in specs.items():
            resolved[qid, nid] = dict(question=g["question"], nugget=facts[nid]["text"],
                                      atoms=spec["atoms"], optional=spec["optional"])
    return resolved


def match_input(question, nugget, atoms, optional, sentences):
    if (not atoms or not all(_strings(x) for x in ([question, nugget], atoms, optional, sentences))
            or len(set(atoms)) != len(atoms) or set(atoms).intersection(optional)):
        raise ValueError("Invalid answer or checklist")
    return dict(question=question, reference=nugget,
                required={f"r{i}": a for i, a in enumerate(atoms, 1)}, optional=optional,
                sentences={str(i): t for i, t in enumerate(sentences, 1)})


def match(llm, payload, *, retry=False):
    keys, texts = list(payload["required"]), payload["sentences"]
    if not texts:
        return dict(match="absent", checks={}, sentences=[], reason="Empty answer", anchored=True, usage={})
    props = {k: _CHECK for k in keys}
    props.update(joint=_JOINT, reason={"type": "string"})
    if retry:
        # Some models treat two clauses in one numbered entry as different IDs.
        ids = dict(type="array", items=dict(type="integer", enum=list(map(int, texts))))
        for k in keys:
            props[k] = dict(_CHECK, properties=dict(_CHECK["properties"], ids=ids))
    schema = dict(type="object", properties=props, required=list(props))
    messages = [dict(role="system", content=MATCH), dict(role="user", content=json.dumps(payload, ensure_ascii=False))]
    if retry:
        messages[0]["content"] += "\nUse only the JSON keys as sentence IDs. Give a reason in at most 25 words."
    out, usage = llm.chat(messages, schema=schema, max_tokens=_BUDGET)
    if (usage.get("finish") != "stop" or not isinstance(out, dict)
            or out.get("joint") not in _JOINT["enum"] or not _strings([out.get("reason")])):
        raise ValueError("Incomplete or invalid alignment decision")
    checks, ids, statuses, anchored = {}, set(), set(), True
    for key in keys:
        check = out.get(key)
        if not isinstance(check, dict):
            raise ValueError("Missing requirement judgment")
        s, ns, quote = check.get("status"), check.get("ids"), check.get("quote")
        if (s not in _CHECK["properties"]["status"]["enum"] or not isinstance(ns, list)
                or not isinstance(quote, str) or any(type(i) is not int or str(i) not in texts for i in ns)):
            raise ValueError("Invalid requirement or sentence ID")
        if s == "met":
            valid = bool(quote.strip() and any(quote.strip() in texts[str(i)] for i in ns))
            anchored &= valid
            ids.update(ns)
        statuses.add(s)
        checks[key] = check
    if "contradicts" in statuses or out["joint"] == "conflict":
        label = "contradiction"
    elif statuses == {"met"} and out["joint"] == "coherent":
        label = "full"
    elif statuses == {"absent"}:
        label = "absent"
    else:
        label = "partial"
    return dict(match=label, joint=out["joint"], checks=checks, sentences=sorted(ids),
                reason=out["reason"], anchored=anchored, usage=usage)


def support(llm, payload):
    """One entire sentence against only its own excerpts, blinded to the reference."""
    if not payload["excerpts"] or not _strings(payload["excerpts"]):
        return dict(decision=False, anchored=False, reason="Missing citation", usage={})
    return calibration.review_one(llm, dict(task="support", id=digest(payload), **payload))


def combine(result, evidence):
    """Show semantic, quote and citation losses. Never reward half a checklist."""
    ids = result["sentences"]
    full = result["match"] == "full"
    if any(type(i) is not int or i < 1 or i > len(evidence) for i in ids):
        raise ValueError("Stale sentence mapping")
    selected = [evidence[i - 1] for i in ids]
    located = full and result["anchored"] and bool(ids)
    supported = bool(ids) and all(s["decision"] and s["anchored"] for s in selected)
    return dict(full=full, located=located, covered=located and supported, sentences=ids,
                failed_support=[i for i, s in zip(ids, selected) if not (s["decision"] and s["anchored"])])


# Independent of the selector. A supported sentence about the same topic can
# still be a false match. Re-evaluate the relations from scratch, premise first.
VERIFY = calibration.RUBRIC + """
The premise is one answer in its original order. It may contain unrelated material.
Evaluate only what is stated in the premise. The target is a proposed summary, never evidence.
If the target has several requirements, each must follow. An explicit OR requires at least one
alternative. Preserve endpoint, timing, denominator and effect scale. Do not combine results across
incompatible experiments or populations. An unresolved contradiction fails, even if one sentence
agrees. Respect explicit corrections. Use an exact short quote from a single sentence."""
VERIFY_PROTOCOL = digest(["alignment-v4.1", VERIFY, calibration.SCHEMA, 512, 1024,
                          "all-then-supported", calibration.RUBRIC])[:16]


def verify_input(payload, evidence=None):
    texts = list(payload["sentences"].values())
    if evidence is not None:
        if len(evidence) != len(texts):
            raise ValueError("Incomplete sentence audit")
        texts = [t for t, e in zip(texts, evidence) if e["decision"] and e["anchored"]]
    # Deliberately withhold the original target text, optional fields, answers
    # to the checks, source passages, model names and previous decisions.
    return dict(premise=texts, target="\n".join(payload["required"].values()), question=payload["question"])


def verify(llm, payload):
    if not payload["premise"]:
        return dict(decision=False, anchored=False, reason="No eligible sentences", usage={})
    messages = [dict(role="system", content=VERIFY),
                dict(role="user", content=json.dumps(payload, ensure_ascii=False))]
    for budget in (512, 1024):
        out, usage = llm.chat(messages, schema=calibration.SCHEMA, max_tokens=budget)
        if (usage.get("finish") == "stop" and isinstance(out, dict) and type(out.get("decision")) is bool
                and all(isinstance(out.get(k), str) for k in ("focus", "quote", "reason"))):
            focus, quote = out["focus"].strip(), out["quote"].strip()
            anchored = bool(focus and focus in payload["target"] and
                            (not out["decision"] or (quote and any(quote in t for t in payload["premise"]))))
            return dict(out, anchored=anchored, usage=usage, retry=budget > 512)
    raise ValueError("Invalid verification result")
