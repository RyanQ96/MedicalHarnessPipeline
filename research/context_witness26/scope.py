"""Vetoes for report scope. Only a checked result can establish overall scope."""
import re

from medharness import _writer_contract as protocol
from medharness.corpus import sentences

from .provenance import require


# These remain vetoes anywhere, including titles and text outside the reader window.
RESTRICTED = re.compile(
    r"\b(?:trials|studies|(?:another|separate) (?:study|trial)|post.hoc|extension study|"
    r"pool(?:s|ed|ing)?|combin(?:e[ds]?|ing)|merg(?:e[ds]?|ing)|mixed|cohorts|datasets|"
    r"joint analysis|aggregat(?:ed|ing) data|"
    r"sub[-‐‑\s]?(?:stud(?:y|ies)|sets?|populations?|cohorts?|samples?)|strat(?:um|a)|"
    r"restrict\w*|limited to|confined to|only|selected|nested|exclusively|"
    r"per.protocol|completers?|survivors?|respondents?|complete.cases?|available data|"
    r"(?:single|one)[ -](?:cent(?:er|re)|site|clinic|country|hospital)|site.specific)\b", re.I)
CAUTION = re.compile(r"\b(?:sub[-‐‑\s]?groups?|among\s+those)\b", re.I)

# A restriction elsewhere can change the denominator of even an 'overall' result.
_PEOPLE = re.compile(r"\b(?:participants?|patients?|adults?|subjects?|volunteers?|people)\b", re.I)
_SELECTION = re.compile(
    r"\b(?:sites?|cent(?:er|re)s?|quartiles?|tertiles?|women|men|responders?|"
    r"available|evaluable|complete|retained|adherent|(?:marker|test)[ -](?:positive|negative)|"
    r"exclu\w*|missing|attended|returned for|loss to follow.up|additional criteria|"
    r"(?:fraction|part|sample) of|risk group|(?:in|from|of|the) (?:\w+ )?region|"
    r"(?:older|younger|female|male|high.risk) " + _PEOPLE.pattern + r"|"
    r"(?:" + _PEOPLE.pattern + r"|those) (?:without|from|who|at|in|"
    r"over|under|older|younger|\w+ing)|within|"
    r"among (?!all randomi[sz]ed |the (?:overall|full|entire) )|"
    r"\d+ of (?:the )?\d+|unclear|unknown)\b", re.I)
# The W2 sentence itself is expected to contain an enrollment modifier.
_CONDITIONED = re.compile(r"(?:" + _PEOPLE.pattern + r"|\bthose) (?:aged?|with)\b", re.I)

# Recognize a complete, non-numeric description of examining subgroups. Do not
# erase the token and accept whatever else the sentence might be asserting.
_GROUPS = r"(?:(?:pre[- ]?specified|predefined|different|several|baseline|key) ){0,2}sub[- ]?groups"
_EXAMINE = r"(?:examined|assessed|evaluated|explored|analy[sz]ed|investigated)"
_OUTCOMES = r"(?:the )?(?:treatment )?(?:effects?|outcomes?|results?|efficacy|safety)"
_FACTOR = r"(?:(?:baseline|geographic) )?[a-z]+"
_BY = rf"(?:by|defined by|according to) {_FACTOR}(?:(?:, |, and | and ){_FACTOR}){{0,4}}"
_ANALYSES = r"(?:pre[- ]?specified )?subgroup analyses"
_SUBGROUP_CONTEXT = re.compile(
    rf"(?:(?:methods?|results?): )?(?:(?:we (?:also )?{_EXAMINE} {_OUTCOMES}|{_OUTCOMES} "
    rf"(?:was|were) (?:also )?{_EXAMINE}) (?:(?:overall|in the (?:overall|full) "
    rf"(?:population|cohort)) and )?(?:(?:in|across|for|within) {_GROUPS}|by subgroup)|"
    rf"we (?:also )?{_EXAMINE} (?:the overall population and )?{_GROUPS}|"
    rf"{_GROUPS} were (?:also )?{_EXAMINE}|"
    rf"we (?:also )?(?:performed|conducted) {_ANALYSES}|"
    rf"{_ANALYSES} were (?:also )?(?:performed|conducted)|"
    rf"{_OUTCOMES} were (?:consistent|similar) across {_GROUPS})"
    rf"(?: separately)?(?: {_BY})?\.?", re.I)

_ARM = re.compile(
    r"among those (?:in the (?:[\w-]+ arm|(?:treatment|control|intervention|placebo) group)\b|"
    r"(?:who (?:were )?)?"
    r"(?:(?:randomly )?(?:assigned|allocated|randomi[sz]ed) to|"
    r"treated with|receiv(?:ed|ing)|given|taking|on) \w)", re.I)
_COMPARE = re.compile(
    r"\b(?:than|versus|vs|compared|lower|higher|less|more|fewer|similar|better|worse)\b", re.I)
_DESIGN = re.compile(
    r"\b(?:enrol\w*|eligib\w*|inclusion|included|exclu\w*|recruit\w*|criteria|"
    r"methods|design|analysis|analy[sz]ed|secondary|baseline|screen\w*|at least|"
    r"completed|adher\w*|remained|respond\w*|doses?|follow.up|we randomi[sz]ed|"
    r"(?<!compared )(?<!treated )with|(?<!those )who)\b|[<>≤≥]", re.I)


def _trial(label):
    return r"in (?:the )?" + re.escape(label) + r"(?: trial| study)?"


def separate_context(doc, label, *, donor):
    """Classify every caution, including omitted sentences, for veto purposes only."""
    require(not CAUTION.search(doc["title"]), "ambiguous report scope")
    abstract = doc["abstract"]
    report = re.sub(r"[^\S\n]+", " ", doc["title"] + "\n" + abstract)
    if donor:
        if not CAUTION.search(report):
            return False
        require(not re.search(r"\bsecondary (?:analysis|analyses|report|study)\b", report, re.I),
                "secondary donor")
    count = 0
    for line in [doc["title"], *sentences(abstract)]:
        line = " ".join(line.split())
        mentions = list(CAUTION.finditer(line))
        if not mentions:
            if not donor:
                require(not (_SELECTION.search(line) or _CONDITIONED.search(line)), "possible selection")
            continue
        count += len(mentions)
        if donor:
            # Every occurrence must refer to an arm, outside the enrollment rule.
            require((_COMPARE.search(line) or len(mentions) > 1 and " and " in line)
                    and not _DESIGN.search(line) and all(_ARM.match(line, m.start()) for m in mentions),
                    "ambiguous arm comparison")
        else:
            line = re.sub(r"^" + _trial(label) + r", ", "", line, flags=re.I)
            require(_SUBGROUP_CONTEXT.fullmatch(line), "ambiguous subgroup context")
    require(count == len(CAUTION.findall(report)), "split scope")
    return bool(count)


_OVERALL = re.compile(
    r"(?:overall[,:]|(?:in|for|among) (?:the )?(?:overall|entire|full) "
    r"(?:(?:trial|study|randomi[sz]ed) )?(?:population|cohort|sample)[,:]|"
    r"(?:in|among|for) all randomi[sz]ed (?:participants|patients|subjects|adults)[,:]) ", re.I)
_LOCAL = re.compile(
    r"\b(?:among|within|with|without|who|whose|from|aged?|region\w*|"
    r"enrol\w*|eligible|recruited|allocated|randomly assigned|randomi[sz]ed to|not|possibly|may|might|"
    r"in (?!\d)|for (?!\d))\b|[;?]|\.\s", re.I)


def overall(text, label):
    """Require a population marker governing the observation, never 'overall survival'."""
    text = re.sub(r"^results?:\s*", "", " ".join(text.split()), flags=re.I)
    trial = _trial(label)
    text = re.sub(r"^in the overall " + re.escape(label) + r" (?=(?:trial )?population,)",
                  "In the overall ", text, flags=re.I)
    text = re.sub(r"^" + trial + r",? ", "", text, flags=re.I)
    text = re.sub(r"^overall " + trial + r", ", "Overall, ", text, flags=re.I)
    marker = _OVERALL.match(text)
    require(marker, "no explicit overall observation")
    result = re.sub(r"^" + trial + r", ", "", text[marker.end():], flags=re.I)
    result = re.sub(r" " + trial + r"\.?$", "", result, flags=re.I)
    require(protocol.numbers(result) and not _LOCAL.search(result), "unclear overall observation")
    # Do not infer whether a modifier (e.g. "older adults") applies to the whole trial.
    for people in _PEOPLE.finditer(result):
        require(re.fullmatch(r"(?:all )?(?:randomi[sz]ed )?", result[:people.start()], re.I)
                or re.search(r"\d+ $", result[:people.start()]), "qualified population")


_ENTRY = re.compile(
    r"\b(?:enroll?(?:ed|ment)|recruited|eligible|eligibility|inclusion criteria|"
    r"randomly assigned|(?:we|were|was) randomi[sz]ed|assigned at random)\b", re.I)


POST_HOC = re.compile(r"\bpost[ -]hoc\b", re.I)


def visible_secondary(state, origin):
    """S17c: an explicitly identified secondary analysis is a question, not an answer.

    Never route when the analysis description itself would be hidden from the reviewer.
    Preserve vetoes for a selected sample even if the result has an overall prefix.
    """
    doc = state.docs[origin['report']]
    context = [state.spans[s]['text'] for s in origin['context']]
    caution = [text for text in context if POST_HOC.search(text)]
    if not caution:
        return False
    require(len(caution) == len(POST_HOC.findall(doc['title'] + ' ' + doc['abstract'])) == 1
            and CAUTION.search(caution[0]) and not protocol.numbers(caution[0])
            and not _SELECTION.search(caution[0])
            and not _CONDITIONED.search(caution[0]), 'ambiguous secondary methods')
    # Results for other strata and demographics in other rows cannot prove the scope
    # of this result. Screen titles and analysis definitions, not other estimates.
    require(not (_SELECTION.search(doc['title']) or _CONDITIONED.search(doc['title'])
                 or CAUTION.search(doc['title'])), 'selected report')
    for text in sentences(doc['abstract']):
        if not protocol.numbers(text) and _SELECTION.search(text):
            require(False, 'possible restricted analysis')
        if re.search(r'\b(?:sites?|centres?|centers?|attended|evaluable|retained|missing|'
                     r'exclu\w*|available|complete cases|additional criteria|within)\b', text, re.I):
            require(False, 'possible restricted analysis')
    return True


def direct_scope(text, sentence, bound):
    """Only a direct overall observation; the added fact must explicitly concern enrollment."""
    marker = _OVERALL.match(text)
    require(marker and not _SELECTION.search(text[marker.end():])
            and not _CONDITIONED.search(text[marker.end():]) and not CAUTION.search(text)
            and not _PEOPLE.search(text[marker.end():]) and not POST_HOC.search(text),
            'no independent overall result')
    prefix = sentence[:bound['start']]
    entry = _ENTRY.search(prefix)
    require(entry and not _SELECTION.search(prefix[:entry.start()])
            and not _SELECTION.search(sentence[bound['end']:]), 'not an explicit trial entry clause')
    # A quantity noun right before the measured limit may also mean a share of people.
    # Only defer that single modifier, not a selection elsewhere in the entry clause.
    for cue in _SELECTION.finditer(prefix, entry.end()):
        require(cue.end() == len(prefix.rstrip()) and cue.group().endswith(' of'),
                'possible selection in entry')


def check_primary(doc):
    require('Randomized Controlled Trial' in doc['pub_types']
            and not CAUTION.search(doc['title']) and not POST_HOC.search(doc['abstract']),
            'not a registered primary trial')
    for line in sentences(doc['abstract']):
        if CAUTION.search(line):
            # Arm comparison only; e.g. a discussion of those who received each treatment.
            mentions = list(CAUTION.finditer(line))
            require(len(mentions) == 2 and _COMPARE.search(line)
                    and all(_ARM.match(line, m.start()) for m in mentions)
                    and not _ENTRY.search(line), 'not a separate arm comparison')


def check_extension(method, sentence, finding, value, observation, *, secondary=False):
    """Neither an analysis criterion nor an incidental number can fill a gap."""
    require(_ENTRY.search(method) and not CAUTION.search(method)
            and not re.search(r"\b(?:secondary|final|previously)\b", method, re.I), "unclear enrollment")
    require(not ((not secondary and _SELECTION.search(sentence)) or _SELECTION.search(finding)
                 or _CONDITIONED.search(finding)), "qualified claim")
    numbers = protocol.numbers(sentence) - {value}
    observed = protocol.numbers(observation)
    require(numbers and numbers <= observed and protocol.numbers(finding) <= observed,
            "numbers outside observation")
