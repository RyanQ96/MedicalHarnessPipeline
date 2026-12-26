"""Inventory checked observations at the Writer boundary. No semantic judgments or edits."""
from copy import deepcopy
import re

from medharness import intervals, primary, reader, registry, report_identity
from medharness import result_direction, scope_appeal, study_binding as sb
from research.context_witness26.provenance import INVALID, Refusal, _row, only, project, require
from research.estimand_guard26.review import _observation

from .provenance import checked, prefix


# A whole abstract line, with balanced parentheses checked separately.
_DECLARATION = re.compile(
    r"(?:(?:Funded|Supported) by (?P<sponsor>[^;()\n]{1,180}); )?"
    r"(?:(?:Clinical )?Trial registration(?: number)?\s*:\s*"
    r"(?:ClinicalTrials\.gov(?: (?:number|identifier))?[:,]?\s+)?|"
    r"ClinicalTrials\.gov (?:number|identifier|registry)[:,]?\s+|"
    r"This (?:study|trial) (?:is|was) registered (?:with|at) ClinicalTrials\.gov,? "
    r"(?:number|identifier)[:,]?\s+)"
    r"(?P<code>(?:NCT|ISRCTN)[0-9]{8}) *\.?", re.I)
_MULTIPLE = re.compile(
    r"\b(?:trials|studies|cohorts|pooling|meta[- ]?analys[ei]s|joint analysis|"
    r"(?:another|prior|second|separate|independent|other|previous) (?:\w+ ){0,2}(?:trial|study|cohort)|"
    r"(?:trial|study|cohort) (?:[0-9]+|I{1,2}|(?-i:[A-Z])))\b", re.I)


def _identity(state, node, card, claim):
    """Use uncited material for exclusions and the anonymous gate only."""
    doc = state.docs[node["key"]]
    paper = doc["title"] + ".\n" + doc["abstract"]
    name, codes = node["name"], node["registrations"]
    if not name:
        # Other available passages can veto an anonymous report, never supply its registration.
        paper += "".join(".\n" + p["text"] for p in doc.get("passages", {}).values())
    require(not primary._EXCLUDE.intersection(doc.get("pub_types", []))
            and len(codes) <= 1 and set(registry._CODE.findall(paper.upper())) == codes.keys(),
            "report type or registration conflict")
    for text in (paper, card, claim):
        text = " ".join(text.split())
        names = scope_appeal._TRIAL_MENTION.findall(text) + scope_appeal._ATTRIBUTION.findall(text)
        require(not (sb._MULTI.search(text) or report_identity._MULTIPLE.search(text)
                     or _MULTIPLE.search(text))
                and all(label == name for label in names + sb._TRIAL.findall(text))
                and set(registry._CODE.findall(text.upper())) <= codes.keys(), "competing studies")
    if name:
        require(name.upper() not in {"TRIAL", "STUDY", "UNKNOWN", "RCT", "NCT"}
                and not registry._CODE.search(name), "ambiguous name")
        return "named_map"

    code, refs = only(codes.items(), "anonymous registration")
    line = state.spans[only(refs, "registration count")]
    text = line["text"].removesuffix(".")
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    match = _DECLARATION.fullmatch(text)
    require(line["view"] == "abstract" and registry._CODE.findall(paper.upper()) == [code]
            and match and match["code"] == code
            and ("clinicaltrials.gov" not in text.lower() or code.startswith("NCT"))
            and not re.search(r"\b(?:trial|study|cohort|analysis|prior|previous|cited|other)\b",
                              match["sponsor"] or "", re.I), "anonymous declaration")
    return "unknown"


def _estimate(text):
    obs = _observation(text)
    # Do not silently downgrade a partially parsed interval to a point alone.
    markers = re.findall(r"\b(?:CI|confidence interval(?:\s*(?:\(CI\)|\[CI\]))?)(?!\w)", text, re.I)
    if not obs or len(markers) != int(bool(obs["interval"])):
        return None
    if obs["measure"] and obs["interval"]:
        # The point immediately before the interval must belong to this ratio.
        start = result_direction._RATIO.search(text).end()
        stop = intervals._CI.search(text).start()
        if reader.QUANTITY.findall(text, start, stop) != [obs["point"]]:
            return None
    return obs


def _bind(state, history, cards, uses, candidate):
    card = cards[only(uses, "multiple cards")]
    row = card["row"]
    proof, node, result, context = checked(state, *history, row)
    identity = _identity(state, node, row["text"], candidate["text"])
    obs = _estimate(candidate["text"])
    require(obs and obs == _estimate(row["text"]), "no common observation")
    effect = only([sp for sp in result + context if _estimate(sp["text"]) == obs], "no unique effect")
    require(effect in result, "effect only in context")

    def excerpts(lines):
        return [dict(id=s["id"], view=s["view"], text=s["text"]) for s in lines]

    return dict(**proof, identity=identity, original_position=card["position"], card=row["text"],
                observation=obs, effect_id=effect["id"],
                result=excerpts(result), context=excerpts(context))


def prepare(state, summary):
    """Return all positions in order after a complete Writer projection replay."""
    try:
        cards, expanded, _, _ = project(state, summary)
        history = prefix(state.events)
        draft = summary.get("first_draft")
        if "first_draft" in summary:
            require(type(draft) is list and len(draft) == len(expanded), "draft length")
        positions = []
        for i, candidate in enumerate(summary["candidate"]):
            uses = summary["uses"][i]
            item = dict(position=i+1, uses=uses, candidate=candidate, flags=summary["flags"][i])
            if draft is not None:
                _row(draft[i])
                require(draft[i]["spans"] == candidate["spans"], "draft path")
                item["first_draft"] = draft[i]
            try:
                item["proof"] = _bind(state, history, cards, uses, candidate)
            except INVALID as exc:
                item["reason"] = str(exc) if isinstance(exc, Refusal) else "incomplete proof"
            positions.append(item)
        status = "ready" if any("proof" in item for item in positions) else "abstain"
        return dict(status=status, positions=deepcopy(positions))
    except INVALID as exc:
        reason = str(exc) if isinstance(exc, Refusal) else "malformed input"
        return dict(status="invalid_input", positions=[], reason=reason)
