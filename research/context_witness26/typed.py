"""S18. Constrain *proposed source roles* before semantic review, not the answer.

Never make a role compulsory: unknown and the three full status sets remain.
This is not a test of independent localization. There is no client or admission.
"""
from copy import deepcopy

from medharness import _writer_contract as protocol

from . import review
from .provenance import INVALID


def _build(state, summary, position):
    p, original = review._build(state, summary, position)
    system, data, schema = original
    identity = p['identity']
    allowed = {
        'observation': set(p['observations']),
        'attribution': {identity['result_anchor']},
        'registration': {identity['registration']},
        'enrollment': {p['condition']['method']},
        'analyzed_population': set(p['population_sources']),
    }
    typed = deepcopy(schema)
    for field, ids in allowed.items():
        menu = schema['properties'][field]['enum']
        protocol.require(ids and ids <= data['excerpts'].keys() and 'unknown' not in ids
                         and set(menu) == set(data['excerpts']) | {'unknown'}, 'role menu')
        # The original schema reuses one pointer dict across roles. Replace entire
        # properties rather than mutating the aliased list. Preserve relative order.
        typed['properties'][field] = dict(schema['properties'][field],
                                          enum=[s for s in menu if s == 'unknown' or s in ids])
    return (system, data, typed), original, allowed


def request(state, summary, position):
    try:
        return _build(state, summary, position)[0]
    except INVALID:
        return None


def validate(state, summary, position, sent, reply):
    try:
        expected, original, allowed = _build(state, summary, position)
        protocol.require(sent == expected and protocol.line(sent) == protocol.line(expected),
                         'typed request drift')
        protocol.require(type(reply) is dict and all(reply[k] == 'unknown' or reply[k] in choices
                                                     for k, choices in allowed.items()), 'wrong role')
        # No modification to model output. Original full eligibility check still applies.
        return review.validate(state, summary, position, original, reply)
    except INVALID:
        return dict(status='abstain', admission='not_run')
