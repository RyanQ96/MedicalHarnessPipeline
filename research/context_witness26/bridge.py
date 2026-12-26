"""S17. Propose pointers only, with all scientific decisions outstanding."""
from copy import deepcopy
import re

from medharness import _writer_contract as protocol
from medharness import primary, registry, report_identity, scope_appeal, study_binding as sb

from .conditions import claim_bound, competing_bound, method_bound, possible_observation
from .provenance import Evidence, INVALID, Refusal, only, project, require


_RESTRICTED = re.compile(
    r"\b(?:subgroups?|substud(?:y|ies)|subset|stratum|subpopulation|post.hoc|"
    r"restricted to|only those|among those|per.protocol|completers|extension study|"
    r"trials|studies|another (?:study|trial)|separate (?:study|trial))\b", re.I)
_DECLARATION = re.compile(
    r"(?:Trial registration:\s*)?(?P<label>" + scope_appeal._TRIAL_ID + r")"
    r"(?: [Tt]rial| [Ss]tudy)? (?:registration|ClinicalTrials\.gov (?:number|identifier))"
    r"[:,]\s*(?P<code>(?:NCT|ISRCTN)\d{8})\.?")


def _declaration(state, node):
    code, ids = only(node["registrations"].items(), "registration count")
    sid = only(ids, "declaration count")
    sp = state.spans[sid]
    text = sp["text"].strip()
    m = sb._REGISTERED.fullmatch(text) or _DECLARATION.fullmatch(text)
    require(sp["view"] == "abstract" and m and m["label"] == node["name"]
            and m["code"] == code and ("ClinicalTrials.gov" not in text or code.startswith("NCT"))
            and not re.search(r"\b(?:trial|study|analysis|cohort|prior|previous|cited)\b",
                              m.groupdict().get("sponsor") or "", re.I), "registration")
    return code, sid


def _single(text, label):
    """Veto competing identities, including suffix drift. Never infer an ID here."""
    mentions = scope_appeal._TRIAL_MENTION.findall(text) + scope_appeal._ATTRIBUTION.findall(text)
    root = re.split("[ -]", label)[0]
    versions = re.findall(r"(?<![\w-])" + re.escape(root)
                          + r"(?:-[A-Z0-9]+)*(?: (?:[IVX]+|\d+[A-Z]?))?(?![\w-])", text)
    require(not (sb._MULTI.search(text) or report_identity._MULTIPLE.search(text)
                 or _RESTRICTED.search(text)) and all(x == label for x in mentions + versions),
            "competing identity or analysis")


def _screen(state, node):
    doc, label = state.docs[node["key"]], node["name"]
    require(not primary._EXCLUDE.intersection(doc.get("pub_types", []))
            and label not in {"TRIAL", "STUDY", "RCT", "NCT"}
            and len(re.findall("[A-Z]", label)) >= 2 and not registry._CODE.search(label),
            "report type")
    # Whole local article for vetoes only. Omitted lines cannot supply a witness.
    text = doc["title"] + "\n" + doc["abstract"]
    _single(text, label)
    require(sorted(registry._CODE.findall(text.upper())) == sorted(node["registrations"]),
            "registration conflict")


def _attribution(state, node, card):
    label = node["name"]
    anchor, = node["edges"]["identity"]
    path = card["result"] + card["context"]
    if node["registrations"]:
        code, sid = _declaration(state, node)
        require(sid in card["context"], "unlinked registration")
        return sid, code
    require(anchor in path and state.spans[anchor]["view"] == "abstract", "unlinked identity")
    text = state.spans[anchor]["text"]
    require(label in scope_appeal._TRIAL_MENTION.findall(text)
            or label in scope_appeal._ATTRIBUTION.findall(text)
            or re.search(r"(?<![\w-])" + re.escape(label) + r" (?:trial|study)\b", text, re.I),
            "unattributed label")
    return anchor, None


def _pair(state, index, cards, target, item, value, bound):
    key = state.spans[cards[target]["row"]["spans"][0]]["key"]
    report = index.report(key)
    node = report[2]
    _screen(state, node)
    origin = index.card(target, cards[target], report)
    label = node["name"]
    for text in (item["text"], cards[target]["row"]["text"]):
        _single(text, label)
    anchor, target_code = _attribution(state, node, origin)
    # A checked enrollment fact is not itself an outcome observation.
    observations = [i for i in origin["result"] if possible_observation(state.spans[i])]
    require(observations, "missing observation")
    population_sources = set(observations)
    for role in ("population", "conditions"):
        population_sources.update(set(node["edges"].get(role, ())).intersection(origin["context"]))
    if target_code:
        population_sources.discard(anchor)

    # Enumerate reports before looking at the gap. A different number or a
    # failed check in a competing report cannot select the winning identity.
    others = {}
    for uid, card in cards.items():
        path = card["row"]["spans"]
        k = state.spans[path[0]]["key"]
        if k != key:
            others.setdefault(k, []).append(uid)
    named = re.compile(r"(?<![\w-])" + re.escape(label) + r"(?![\w-])")
    candidates = [k for k, uids in others.items() if any(
        named.search(state.spans[s]["text"]) and state.spans[s]["view"] == "abstract"
        for u in uids for s in cards[u]["row"]["spans"])]
    other = only(candidates, "competing reports" if candidates else "no named report")
    donor_report = index.report(other)
    donor = donor_report[2]
    require(donor["name"] == label, "different study label")
    _screen(state, donor)
    for field in ("pmcid", "doi"):
        a, b = state.docs[key].get(field), state.docs[other].get(field)
        require(not a or not b or a.casefold() != b.casefold(), "duplicate record")
    code, registration = _declaration(state, donor)
    require(target_code in (None, code) and
            set(registry._CODE.findall(item["text"].upper())) <= {target_code}, "code drift")
    for k, uids in others.items():
        if k != other:
            require(not any(code in state.spans[s]["text"].upper()
                            for u in uids for s in cards[u]["row"]["spans"]), "other registration")

    # Keep identity and enrollment on ONE checked path. Graph roles are
    # pointers into that path, never a license to use the rest of a report.
    roles = {r: ids[0] for r, ids in donor["edges"].items() if r in ("population", "conditions")}
    require(registration not in roles.values(), "registration role")
    methods = {s for s in roles.values() if value in protocol.numbers(state.spans[s]["text"])}
    method = only(methods, "method role count")
    measurement = method_bound(state.spans[method], value, bound)
    lines = (state.spans[i] for article in (node, donor) for i in article["sources"])
    require(not competing_bound(lines, method, measurement), "other threshold")
    covering = [u for u in others[other]
                if {method, registration} <= set(cards[u]["row"]["spans"])]
    require(covering, "split or invisible path")
    proofs = []
    for uid in covering:
        proof = index.card(uid, cards[uid], donor_report)
        require(registration in proof["context"], "registration presented as result")
        _single(cards[uid]["row"]["text"], label)
        proofs.append(proof)
    return dict(origin=origin, observations=observations, donors=proofs,
                population_sources=sorted(population_sources),
                identity=dict(label=label, result_anchor=anchor, registration=registration,
                              code=code, basis="two_declarations" if target_code else "one_declaration"),
                condition=dict(value=value, claim=bound, method=method, excerpt=measurement,
                               roles=sorted(r for r, s in roles.items() if s == method)))


def _offer(state, index, cards, aliases, sources, position, row, uses, item):
    target = only(uses, "original card count")
    value, bound = claim_bound(item, sources)
    proof = _pair(state, index, cards, target, item, value, bound)
    additions = [proof["identity"]["registration"], proof["condition"]["method"]]
    path = row["spans"] + additions
    # A counterfactual lexical check, never Writer admission.
    require(not protocol.issues(dict(text=row["text"], source_ids=[aliases[i] for i in path]),
                                sources), "still flagged")
    require(sum(len(state.spans[i]["text"]) for i in path) <= 12000, "excerpt budget")
    return deepcopy(dict(position=position, candidate=row, uses=uses, flags=["unlocated_number"],
                         additions=additions, aliases={i: aliases[i] for i in path},
                         status="pending_semantic_review", identity_review="unknown",
                         field_review="unknown", population_review="unknown", **proof))


def propose(state, summary):
    """A bounded audit of W2. Return no altered rows or executable merge instructions."""
    try:
        cards, expanded, sources, aliases = project(state, summary)
        index = Evidence(state)
    except INVALID as exc:
        reason = str(exc) if isinstance(exc, Refusal) else "malformed input"
        return dict(status="invalid_input", reason=reason, proposals=[], abstained=[])
    proposals, abstained = [], []
    for pos, item in enumerate(expanded, 1):
        if summary["flags"][pos-1] != ["unlocated_number"]:
            continue
        try:
            proposals.append(_offer(state, index, cards, aliases, sources, pos,
                                    summary["candidate"][pos-1], summary["uses"][pos-1], item))
        except INVALID as exc:
            reason = str(exc) if isinstance(exc, Refusal) else "incomplete proof"
            abstained.append(dict(position=pos, reason=reason))
    return dict(status="pending_semantic_review" if proposals else "abstain",
                proposals=proposals, abstained=abstained)
