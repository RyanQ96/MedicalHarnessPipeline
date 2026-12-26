"""Local, extractive alternatives for an already disputed ratio. No client or state."""
import re
from typing import NamedTuple

from . import result_direction as rd


INSTRUCTION = """
Read the intact evidence first. Select a source_id only if its result line
unambiguously states both ratio roles. Independently read the intact claim
and select the claim_id for what it actually asserts, including a reference
alone. Windows [start,end,text] locate possible mentions, not conclusions.
Use none for missing, ambiguous, negated or conflicting evidence on either side.
Decide same_observation ignoring order: require the same endpoint, groups,
population, analysis and timing. An explicit reversal for the same observation
is still the same observation. Select both IDs even in case of a reversal;
selecting identifies a mention, it does not endorse its truth. Check the full
text, including material outside the windows. Where requested, confirm
endpoint_equivalent only if the different endpoint descriptions preserve every
component and all scientific qualifiers. A changed severity, subtype, analysis,
interval or population must not count as equivalent.
Decide orientation by meaning: match for agreeing roles, contradiction for
reversal, unresolved if uncertain. Never use list order, numbers, medians,
benefit or preference to assign roles. Do no arithmetic. Separately judge
supported and reason for the entire claim against all evidence."""


def schema(base, payload):
    def choice(options):
        return dict(type="string", enum=[*options, "none"])

    fields = dict(source_id=choice(payload["source_options"]), claim_id=choice(payload["claim_options"]),
                  same_observation={"type": "boolean"},
                  orientation=dict(type="string", enum=["match", "contradiction", "unresolved"]),
                  **base["properties"])
    if _needs_comparison(payload):
        fields['endpoint_equivalent'] = {'type': 'boolean'}
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


def _needs_comparison(payload):
    if not isinstance(payload, dict):
        return False
    try:
        return len(payload['source_options']) == 1 and any(
            s['endpoint_context'][2].casefold() != c['endpoint_context'][2].casefold()
            for s in payload['source_options'].values() for c in payload['claim_options'].values()
        )
    except (KeyError, AttributeError, TypeError, IndexError):
        return False


# Local role phrases. Consume whole labels, retaining group/arm descriptors.
_NAME = (r"(?!(?:the|group|arm|and|or|with|as|than|in|for|among|on|it|this|that|"
         r"unknown|missing|unspecified|other|either|both|former|latter)\b)[^\W\d_][\w-]{0,39}")
_LABEL = rf"(?:(?:group|arm)\s+{_NAME}|{_NAME}(?:\s+(?:group|arm))?)"
_NUM = rf"(?:the\s+)?(?P<num>{_LABEL})"
_REF = rf"(?:the\s+)?(?P<ref>{_LABEL})"
_LINK = r"(?:(?:in|for|with|among|on)\s+)?"
_DIRECTION = re.compile(rf"{rd._COMPARATIVE}\s+{_LINK}{_NUM}\s+than\s+{_LINK}{_REF}\b", re.I)
_ORDER = re.compile(rf"\b(?:for|in|with)\s+{_NUM}\s+{rd._PAIR}\s+{_REF}\b", re.I)
_REFERENCE = re.compile(rf"\b{_REF}\s+as\s+(?:the\s+)?(?:reference|referent)(?:\s+(?:group|arm))?\b", re.I)
_INTERVAL = re.compile(
    r"(?:\d+%\s*)?(?:confidence interval(?:\s*\[CI\])?|CI|interval)[,: ]+"
    r"\d+(?:[.·]\d+)?\s*(?:to|[-–,])\s*\d+(?:[.·]\d+)?", re.I)
_PUNCT = " \t\n,;:()[]"
_EVENT = re.compile(r"\b(?:events?|cases?|episodes?) of (?:the )?([^,;().]+?)\s+"
                    r"(?:occurred|were (?:recorded|observed|reported))\s*;", re.I)
_TOPIC = re.compile(r"\b(?:for|(?:recorded )?(?:outcome|endpoint) (?:was|is)) (?:the )?([^,;().]+)[,.]", re.I)
_SUBJECT = re.compile(r"\b(?:risk|rate|odds|hazard|probability|likelihood|chance|frequency|incidence)\b", re.I)


class _Option(NamedTuple):
    """Only window is shown. The rest is derived locally from the same text."""
    window: dict
    numerator: str
    reference: str
    listing: str


def _span(text, start, end):
    return [start, end, text[start:end]]


def _prior_topic(text):
    """Separate a paired value-for-arm listing from an earlier endpoint.

    Only the two prepositions are masked for topic detection; keep the
    original labels for the full listing/arm and semantic checks. A period
    inside the second number is not the end of the first 'for' phrase.
    """
    value = r"\b\d+(?:[.·]\d+)?(?:%| [a-z]+)?"
    arm = rf"(?:the )?{_NAME} (?:group|arm)"
    pair = re.search(rf"{value} (for) {arm} and {value} (for) {arm}(?=,)", text, re.I)
    if pair:
        for group in (1, 2):
            text = text[:pair.start(group)] + '   ' + text[pair.end(group):]
    return _TOPIC.search(text)


def _context(text, before, after, directional, middle=""):
    """Isolate one full endpoint and leave any tally for a separate arm check."""
    # A trailing endpoint can follow uncertainty, before the reference marker.
    after = after.strip(_PUNCT)
    interval = _INTERVAL.match(after)
    if interval:
        after = after[interval.end():].strip(_PUNCT)
        if directional and re.fullmatch(r'p\s*[=<>≤≥]\s*(?:\d+\.)?\d+', after, re.I):
            after = ''
    if middle:
        # Exactly one endpoint slot. Never splice across an earlier topic or
        # a second post-estimate phrase; the latter may only contain uncertainty.
        if after or _EVENT.search(before) or _prior_topic(before):
            return None
        after = middle
    if after:
        topic = re.fullmatch(r"for (?:the )?([^,;().]+)", after, re.I)
        if not topic:
            return None
        endpoint = topic[1]
    else:
        topics = [*_EVENT.finditer(before), *_TOPIC.finditer(before)]
        if len(topics) == 1:
            topic, = topics
            endpoint = topic[1]
            if topic.re is _EVENT and ';' in before[topic.end():]:
                return None  # never bridge a second observation after an event tally
            boundary = ";" if topic.re is _EVENT else " "
            before = before[:topic.start()] + boundary + before[topic.end():]
        elif not topics and not directional:
            # A nominal modifier immediately preceding the measure.
            endpoint = re.sub(r"^the ", "", before.strip(), flags=re.I)
            before = ""
        else:
            return None
    if (len(endpoint) > 120 or not re.fullmatch(r"[^\W\d_][\w-]*(?: [\w-]+){0,11}", endpoint)
            or re.search(r"\b(?:was|were|is|had|arm|group|for|with|using|than)\b", endpoint, re.I)
            or endpoint.casefold() in ("outcome", "endpoint", "it", "this", "that", "the")):
        return None
    if directional:
        # Keep the effect clause separate from counts and introductory labels.
        before, _, subject = before.rpartition(";")
        subject = _SUBJECT.sub("", subject, count=1)
        subject = re.sub(r"\d+(?:[.·]\d+)?%", "", subject, count=1)
        if not re.fullmatch(r"(?:\s|\b(?:the|it|this|that|was|were|is|by)\b)*", subject, re.I):
            return None
    hit = rd._one(rd._literal(endpoint), text)
    if hit:
        return _span(text, *hit.span()), before


def _option(text, *, source, between=False):
    """Find at most one local role window. Never consult the other side."""
    measure = rd._one(rd._RATIO, text)
    if not measure or rd._NEGATIVE.search(text):
        return None
    point = rd._NUMBER.search(text, measure.end())
    if not point or len(point[0]) > 24:
        return None
    cues = [*rd._ROLE.finditer(text), *rd._CONTRAST.finditer(text),
            *re.finditer(rd._COMPARATIVE, text, re.I)]
    if len(cues) != 1:
        return None
    # Exclude the local role from the measure-to-point gap or the surrounding
    # endpoint context, depending on which side of the point it occupies.
    start, end = measure.start(), len(text.rstrip().removesuffix("."))
    gap, tail = measure.end(), point.end()
    if rd._ROLE.search(text):
        role = rd._one(_REFERENCE, text, point.end())
        if source or not role or text[role.end():end].strip(_PUNCT):
            return None
        end = role.start()
        connector = re.search(r"\b(?:using|with)\s+$", text[:end], re.I)
        if connector:
            end = connector.start()
        elif not re.search(r"[,;(]\s*$", text[:end]):
            return None
    elif rd._CONTRAST.search(text):
        role = rd._one(_ORDER, text, measure.end())
        if not role:
            return None
        if role.end() <= point.start() and not text[gap:role.start()].strip():
            gap = role.end()
        elif role.start() >= point.end() and not text[tail:role.start()].strip():
            tail = role.end()
        else:
            return None
    else:
        role = rd._one(_DIRECTION, text)
        if not role or role.end() > start or text[role.end():start].strip(" ("):
            return None
        start = role.start()
    middle = ""
    if between and gap == measure.end():
        topic = re.fullmatch(r"\s+(for [^,;().]+?)\s+(?:was|is|of)\s+", text[gap:point.start()], re.I)
        if topic:
            middle = topic[1]
            gap += topic.end(1)
    if len(role[0]) > 160 or not re.fullmatch(r"[\s,:=]*(?:(?:was|is|of)\s+)?", text[gap:point.start()], re.I):
        return None
    # A parenthesized contrast has a local right boundary. Keep the entire
    # line for the semantic judgment and the global uniqueness checks above;
    # later descriptive summaries cannot supply fields for this effect.
    if start < measure.start() and '(' in text[role.end():measure.start()]:
        close = text.find(')', tail)
        if close != -1 and not text[close + 1:].lstrip().startswith((',', 'for ', 'in ', 'among ')):
            suffix = text[close + 1:].strip(' .')
            if not suffix or suffix.startswith(';'):
                end = close
    context = _context(text, text[:start], text[tail:end], start < measure.start(), middle)
    if not context:
        return None
    endpoint, listing = context
    window = dict(role=_span(text, *role.span()), endpoint_context=endpoint,
                  measure=_span(text, *measure.span()), estimate=_span(text, *point.span()))
    return _Option(window, role.groupdict().get("num", ""), role["ref"], listing)


def _options(payload, *, between=False):
    sources, claims = {}, {}
    for line in payload["result_lines"]:
        option = _option(payload["evidence"][line - 1], source=True, between=between)
        if option:
            option.window["line"] = line
            sources[f"S{line}"] = option
    claim = _option(payload["claim"], source=False, between=between)
    if claim:
        claims["C1"] = claim
    return sources, claims


def _windows(options):
    return {k: v.window for k, v in options.items()}


def prepare(payload):
    sources, claims = _options(payload)
    return dict(payload, source_options=_windows(sources), claim_options=_windows(claims))


def _listing(text, names):
    """A listing may corroborate names but never supply either role."""
    # Group/arm in a descriptive tally can be expressed differently from
    # the role mention. Never abbreviate an asserted role or infer one from
    # this tally. Explicit named arms in the lead-in must form the same pair.
    if all(re.fullmatch(r"[\w-]+ (?:group|arm)", name) for name in names):
        labels = re.findall(r"(?<![\w-])([\w-]+) (?:group|arm)\b", text, re.I)
        if labels:
            return (sorted(x.casefold() for x in labels) == sorted(n.split()[0] for n in names)
                    and len(re.findall(r"\b(?:group|arm)\b", text, re.I)) == 2
                    and not re.search(r"\b(?:group|arm)\s+(?:alone|only|excluding|except|subgroup)\b", text, re.I))
    seen = []
    for name in names:
        text, count = re.subn(rd._literal(name), " ", text, flags=re.I)
        seen.append(count)
    if seen not in ([0, 0], [1, 1]):
        return False
    if seen == [1, 1]:
        # A count may have an introductory time and a reporting subject.
        text = re.sub(r"\bat \w+,", "", text, count=1, flags=re.I)
        text = re.sub(r"\bthe \w+ (?:logged|recorded|reported)\s+(?=\d)", "", text, count=1, flags=re.I)
    words = set(re.findall(r"[^\W\d_]+", text.casefold()))
    return words <= set("the a and in among of with had was were is respectively "
                        "units participants subjects observations rates".split())


def _intact(menu, options):
    if menu != _windows(options):
        return False
    # JSON booleans and floats can compare equal to integer coordinates.
    return all(type(window.get("line", 0)) is int and all(
        type(n) is int for k, span in window.items() if k != "line" for n in span[:2])
        for window in menu.values())


def _source_proven(source, evidence):
    """Reject ambiguous definitions or tallies before consulting the claim."""
    arms = (source.numerator.casefold(), source.reference.casefold())
    endpoint = source.window["endpoint_context"][2].casefold()
    citations = "\n".join(evidence)
    definitions = [rd._names(name, citations) for name in (*arms, endpoint)]
    descriptors = [[word if word in ("arm", "group") else None for word in name.split()] for name in arms]
    return (all(definitions) and not definitions[0] & definitions[1] and endpoint not in arms
            and descriptors[0] == descriptors[1] and _listing(source.listing, arms))


def validate(payload, response):
    """Rebuild pointers from the original request. Return orientation only."""
    compare_endpoint = _needs_comparison(payload)
    if compare_endpoint and isinstance(response, dict):
        response = response.copy()
        if response.pop('endpoint_equivalent', None) is not True:
            return 'unresolved'
    if (not isinstance(payload, dict) or set(payload) != {
            "evidence", "claim", "result_lines", "source_options", "claim_options"}
            or not isinstance(response, dict) or set(response) != {
                "source_id", "claim_id", "same_observation", "orientation", "supported", "reason"}
            or response["same_observation"] is not True or type(response["supported"]) is not bool
            or not all(isinstance(response[k], str) for k in ("source_id", "claim_id", "reason"))
            or response["orientation"] not in ("match", "contradiction", "unresolved")):
        return "unresolved"
    evidence, lines = payload["evidence"], payload["result_lines"]
    if (not isinstance(evidence, list) or not all(isinstance(s, str) for s in evidence)
            or not isinstance(payload["claim"], str) or not isinstance(lines, list)
            or not 1 <= len(lines) <= min(4, len(evidence))
            or any(type(n) is not int or n != i for i, n in enumerate(lines, 1))):
        return "unresolved"
    sources, claims = _options(payload)
    source, claim = sources.get(response["source_id"]), claims.get(response["claim_id"])
    if (not source or not claim or not _intact(payload["source_options"], sources)
            or not _intact(payload["claim_options"], claims)):
        return "unresolved"
    bound = _compare(sources, source, claim, evidence, compare_endpoint)
    return response["orientation"] if bound == "match" else bound


def _compare(sources, source, claim, evidence, compare_endpoint):
    """Compare locally bound roles only after the caller's semantic checks."""
    src, num, ref, _ = source
    cand, other, asserted, earlier = claim
    arms = (num.casefold(), ref.casefold())
    endpoint = src["endpoint_context"][2].casefold()
    target = cand['endpoint_context'][2].casefold()
    if endpoint != target:
        # One leading descriptor on a compound event may be redundant. Do
        # not drop a component, an operator or reorder events. The separate
        # semantic decision above must certify the full endpoint, too.
        left, sep, suffix = endpoint.partition(' ')
        if (not compare_endpoint or not sep or not left.isalpha() or suffix != target
                or not re.fullmatch(r'\w[\w -]* (?:and|or) \w[\w -]*', target)
                or left in {'severe', 'moderate', 'mild', 'first', 'new', 'recurrent',
                            'fatal', 'nonfatal', 'confirmed', 'suspected', 'early', 'late'}):
            return 'unresolved'
    if (sum(o.window["endpoint_context"][2].casefold() == endpoint for o in sources.values()) != 1
            or any(src[k][2].casefold() != cand[k][2].casefold()
                   for k in ("measure", "estimate"))):
        return "unresolved"

    if (not _source_proven(source, evidence) or asserted.casefold() not in arms
            or (other and (other.casefold() not in arms or other.casefold() == asserted.casefold()))
            or not _listing(earlier, arms)):
        return "unresolved"
    return "contradiction" if asserted.casefold() == arms[0] else "match"
