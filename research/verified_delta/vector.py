"""ES7b: set accounting after external normalization, NOT a biomedical verifier."""
import re


FIELDS = {'action', 'stop', 'after', 'assessment', 'usage', 'origins'}
EXPRESSION = re.compile(r'(?:=|<=?|>=?)(?:0|[1-9][0-9]*)')


def _cost(meter):
    if not (isinstance(meter, list) and len(meter) == 2 and all(
            isinstance(x, list) and len(x) == 2 and all(type(v) is int and v >= 0 for v in x)
            for x in meter)):
        return None
    (p0, c0), (p1, c1) = meter
    return [1, p1 - p0, c1 - c0]


def _terminal(rows, reference, evidence):
    if not isinstance(rows, list):
        raise ValueError('review is not a list')
    correct, dirty, false, unsupported, denials = set(), set(), set(), set(), set()
    for row in rows:
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError('malformed assertion')
        sign, slot, value, citations = row
        if not (sign in ('+', '!') and isinstance(slot,str) and slot in reference
                and isinstance(value,str) and EXPRESSION.fullmatch(value)
                and isinstance(citations,list) and all(isinstance(i,str) and i in evidence for i in citations)):
            raise ValueError('unknown assertion or invalid citation')
        claim = sign + slot + value
        truth = (reference[slot] == value) == (sign == '+')
        # Exactly one reported value per slot, not a numeric implication or open-world negation.
        grounded = bool(citations) and all(evidence[i][0] == slot and
            ((evidence[i][1] == value) == (sign == '+')) for i in citations)
        if not truth:
            false.add(claim)
        if not grounded:
            unsupported.add(claim)
        if not truth or not grounded:
            dirty.add(slot)
        elif sign == '+':
            correct.add(slot)
        else:
            denials.add((slot,'+' + slot + value))
    return correct - dirty, false, unsupported, {key for slot,key in denials if slot not in dirty}


def compare(registry, review):
    """Both arguments are trusted environment objects, not a merged model JSON payload."""
    action = cost = None

    def result(status, science=None):
        return dict(status=status, action=action, cost=cost, science=science)

    if not isinstance(review,dict) or set(review) != FIELDS or not isinstance(review['action'],str):
        return result('invalid_envelope')
    action = registry['actions'].get(review['action'])
    if action is None or action not in registry['lines'] or action in registry['base']:
        action = None
        return result('invalid_envelope')
    cost = _cost(review['usage'])
    if review['stop'] is None or review['after'] is None:
        return result('missing_terminal')
    status = review['assessment']
    if status != 'resolved':
        return result(status if status in ('unknown','incomplete','disagreement') else 'unknown')
    origins = review['origins']
    if not (isinstance(origins,list) and len(origins) == 2 and
            all(isinstance(i,str) and i.strip() for i in origins) and len(set(origins)) == 2):
        return result('unverified_origin')
    ref, required = registry['reference'], set(registry['requirements'])
    if (not required or len(required) != len(registry['requirements']) or not required <= ref.keys()
            or ref.keys() != registry['slots'].keys()
            or not all(isinstance(v,str) and EXPRESSION.fullmatch(v) for v in ref.values())):
        return result('unknown')
    base = {i:registry['lines'][i] for i in registry['base']}
    exposed = {**base, action:registry['lines'][action]}
    try:
        old, f0, u0, _ = _terminal(review['stop'], ref, base)
        new, f1, u1, denied = _terminal(review['after'], ref, exposed)
    except ValueError:
        return result('invalid_terminal')
    available = {k for k,v in base.values() if ref.get(k) == v}
    gain, loss = (new - old) & required, (old - new) & required
    sets = dict(before=old & required, after=new & required, gain=gain, loss=loss,
                carried=gain & available, fresh=gain - available, kept=old & new, lost=old - new,
                refuted=(f0-f1) & denied, new_false=f1-f0, removed_false=f0-f1,
                new_unsupported=u1-u0, removed_unsupported=u0-u1)
    return result('verified', dict(denominator=len(required), coverage_delta=len(gain)-len(loss),
                                   **{k:sorted(v) for k,v in sets.items()}))
