"""ES1. No IDs, labels, search or model client required by the decision rules.

A typed witness tests one local condition. MATCH here is not clinical entailment.
Only `review` can return an edge state, and can never add an authorization.
"""
import re
from dataclasses import dataclass

YES, NO, OPEN = 'MATCH', 'MISMATCH', 'UNKNOWN'
VISIT = r'\b(?:(day|week|month)s?\s+(\d+)|(\d+)[ -](day|week|month)s?)\b'
DOSE = r'\b(\d+(?:\.\d+)?)\s*mg\b'
LEVEL = r'\b(\d+(?:\.\d+)?)\s*%\s*(?:confidence intervals?|CI)\b'
SIGN = r'\b(increase[ds]?|rose|decrease[ds]?|fell)\b'


@dataclass(frozen=True)
class Witness:
    field: str
    role: str
    expected: str
    state: str
    reason: str
    spans: tuple  # (source ID, start, exclusive end); zero or more, never first-hit guessing


def values(pattern, text):
    for m in re.finditer(pattern, text, re.I):
        if pattern == VISIT:
            a, b, c, d = m.groups()
            value = (a or d).lower() + ':' + (b or c)
        elif pattern == SIGN:
            value = 'up' if m[0].lower().startswith(('inc', 'rose')) else 'down'
        else:
            value = m[1].lower()
        yield value, m.start(), m.end()


def polar(question, request):
    # Keep interrogative scope local. A separate question must not relax a fixed decrease.
    terms = {m[0].lower() for m in re.finditer(SIGN, request, re.I)}
    clauses = [s for s in re.split(r'[?.!;]', question) if any(
        m[0].lower() in terms for m in re.finditer(SIGN, s, re.I))]
    return bool(clauses) and all(re.search(r'\b(did|does|do|whether)\b', s, re.I)
                                 and not re.search(r'\b(how|what|which)\b', s, re.I) for s in clauses)


def probe(question, request, lines, *, facet=False, literal=False):
    """Ordered mapping: first line = result. Other lines are context only."""
    sid, result = next(iter(lines.items()))
    anchor = {sid: result}
    out = []

    def check(name, wanted, hits, *, ambiguous=False, variable=False):
        hits = list(hits)
        got = {v for v, *_ in hits}
        state, why = OPEN, 'absent'
        if ambiguous or len(got) > 1:
            why = 'ambiguous assignment'
        elif got:
            state = YES if variable or wanted in got else NO
            why = 'observed value' if variable else ('compatible' if state == YES else 'different value')
        out.append(Witness(name, 'answer' if variable else 'constraint', '*' if variable else wanted,
                           state, why, tuple((k, a, b) for _, k, a, b in hits)))

    def scan(pattern, sources):
        return [(v, k, a, b) for k, text in sources.items() for v, a, b in values(pattern, text)]

    def asked(pattern):
        return {v for v, *_ in values(pattern, request)}

    visits, doses = asked(VISIT), asked(DOSE)
    if len(visits) > 1 or len(doses) > 1:
        check('schedule', 'single', [], ambiguous=True)
    elif visits and doses:
        # Do not take a dose from an unordered list in context, or a visit from another arm.
        dose, visit = next(iter(doses)), next(iter(visits))
        pairs, spans = [], []
        for piece in re.finditer(r'[^;]+?(?=;|\band\b|$)', result, re.I):
            ds, ts = list(values(DOSE, piece[0])), list(values(VISIT, piece[0]))
            if len(ds) == len(ts) == 1:
                pairs.append((ds[0][0], ts[0][0]))
                spans.append((sid, piece.start(), piece.end()))
        aligned = [t for d, t in pairs if d == dose]
        unpaired = len(pairs) != len(list(values(VISIT, result))) or len(pairs) != len(list(values(DOSE, result)))
        check('dose@visit', dose + '@' + visit,
              [(dose + '@' + t, *s) for (d, t), s in zip(pairs, spans) if d == dose],
              ambiguous=unpaired or len(aligned) != 1)
    elif visits:
        visit = next(iter(visits))
        check('visit', visit, [h for h in scan(VISIT, anchor) if h[0].split(':')[0] == visit.split(':')[0]])
    elif doses:
        check('dose', next(iter(doses)), scan(DOSE, lines))

    levels = asked(LEVEL)
    if levels or re.search(r'\bconfidence (?:level|interval)', request, re.I):
        # A planner's numeric default cannot override an open question.
        variable = not levels or (not literal and not asked_in_question(LEVEL, question)
                                  and re.search(r'confidence level', question, re.I) is not None)
        hits = scan(LEVEL, anchor)
        check('CI level', min(levels, default='*'), hits, variable=variable,
              ambiguous=len(levels) > 1 or len(hits) > 1)
    if facet:
        return out
    signs = asked(SIGN)
    if signs:
        negated = re.search(r'\b(?:no|not|never|without|absence of)\b', result, re.I)
        check('direction', min(signs), scan(SIGN, anchor), variable=polar(question, request),
              ambiguous=len(signs) > 1 or bool(negated))
    for field, pattern in [('analysis', r'\b(per-protocol|intention-to-treat)\b'),
                           ('formulation', r'\b(patch|tablet|capsule|injection)\b')]:
        want = asked(pattern)
        if want:
            check(field, min(want), scan(pattern, lines), ambiguous=len(want) > 1)
    if re.search(r'\bplacebo\b', request, re.I):
        hits = scan(r'\b(placebo|active comparator)\b', anchor)
        if not hits and re.search(r'\bcontrol\b', result, re.I):
            hits = scan(r'\b(placebo|active comparator)\b', {k: t for k, t in lines.items()
                        if re.search(r'\bcontrol\b', t, re.I)})
        check('comparator', 'placebo', hits)
    return out


def asked_in_question(pattern, question):
    return any(values(pattern, question))


def unique(proof, lines):
    if not proof or proof['source'] not in lines:
        return False
    text, quote = lines[proof['source']], proof['quote']
    return (bool(quote.strip()) and text[proof['start']:proof['end']] == quote
            and text.find(quote) == text.rfind(quote))


def identity(fields, lines):
    for f in fields:
        if f['slot']['field'] != 'study':
            continue
        name = f['slot']['phrase'].removesuffix(' trial')
        if not re.fullmatch(r'[A-Z][\w-]*(?: (?:[A-Z][\w-]*|\d+))*', name):
            continue
        # The study proof itself must identify the study, not a different line in a review.
        p = f['proof']
        ok = unique(p, lines) and re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', p['quote'], re.I)
        state, why, spans = OPEN, 'name not established by study proof', ()
        if ok:
            state, why = YES, 'literal name'
            spans = ((p['source'], p['start'], p['end']),)
        elif re.fullmatch(r'[A-Z]+-\d+', name) and 'trial' in f['slot']['phrase']:
            ids = [(m[0], k, m.start(), m.end()) for k, text in lines.items()
                   for m in re.finditer(r'\b[A-Z]+-\d+\b', text) if re.search(r'\btrial\b', text, re.I)]
            if len(ids) == 1 and ids[0][0] != name:
                state, why, spans = NO, 'different trial identifier', (ids[0][1:],)
        yield Witness('study', 'constraint', name, state, why, spans)


def review(question, lines, edge):
    """Only actual stored edges. Issues are review leads, not new verifier outputs."""
    fields = edge['fields'] if edge else []
    request = ' ; '.join(dict.fromkeys(f['slot']['phrase'] for f in fields))
    reason = []
    if not edge:
        reason.append('unavailable')
    elif (edge['calls'][0]['error'] or edge['calls'][0]['usage']['finish'] == 'length'
          or not fields or 'joint' not in edge['calls'][0]['response']):
        reason.append('incomplete')
    elif edge.get('discontinuous') or sum(f['slot']['field'] == 'study' for f in fields) > 1:
        reason.append('unsupported scope')
    old = edge.get('shadow', edge['B']) if edge else OPEN
    role, state, checks = old, OPEN, []
    eligible = not reason
    if eligible:
        checks = probe(question, request, lines) + list(identity(fields, lines))
        changed = polar(question, request)
        vetoes = [f['slot']['field'] for f in fields if f['status'] == NO]
        if changed and (old == YES or (vetoes and set(vetoes) == {'direction'})):
            role = OPEN
        if changed or any(w.role == 'answer' and re.search(LEVEL, request, re.I) and
                          w.field == 'CI level' for w in checks):
            reason.append('recheck changed semantics')
        if not unique(edge['anchor'], lines):
            reason.append('missing or ambiguous anchor')
        for f in fields:
            if f['status'] != YES or not unique(f['proof'], lines):
                reason.append('recheck ' + f['slot']['field'])
        if old != YES or edge['calls'][0]['response']['joint'] != YES:
            reason.append('no joint authorization')
        if any(w.state == NO for w in checks):
            state = NO
        elif not reason and all(w.state == YES for w in checks):
            state = YES
    return dict(state=state, R=role, eligible=eligible, reasons=reason, witnesses=checks,
                sources=list(lines), action={YES: 'protect', NO: 'check another attribution',
                                             OPEN: 'reread context'}[state])


def act(question, initial, anchors, *, literal=False):
    """Return (scenario, stage, reasons) without seeing the archived action outcomes."""
    if any(not row['ids'] for row in initial):
        return 'observed', 'final', ['existing gap']
    choices = []
    for n, row in enumerate(initial, 1):
        checks = [probe(question, row['requirement'], dict([anchors[v]]), facet=True, literal=literal)
                  for v in row['ids']]
        if not any(checks):
            continue
        if all(any(w.state == NO for w in group) for group in checks):
            choices.append((0, n, 'final', checks))
        elif any(w.state != YES for group in checks for w in group):
            choices.append((1, n, 'reread', checks))
    if not choices:
        return 'observed', 'final', ['no typed gap']
    _, n, stage, reasons = min(choices)
    return f'reopen_{n}', stage, reasons
