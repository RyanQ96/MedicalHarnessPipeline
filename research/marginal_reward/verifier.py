"""ES2: local, one-step certificates; no ranking, generator, labels or file access."""
from decimal import Decimal
import json
import re
import sys

WORD = r'[A-Za-z][A-Za-z0-9-]*'
TRIAL = rf'(?P<trial>{WORD})/(?P<arm>{WORD})'
TIME = r'week (?P<week>[1-9][0-9]*)'
END = rf'(?P<endpoint>{WORD})'
UNIT = rf'(?P<unit>{WORD})'
VALUE = r'(?P<value>[+-]?[0-9]+(?:\.[0-9]+)?)'
PREFIX = rf'For {TRIAL} at {TIME}, '
ASK = {
    'change': re.compile(PREFIX + rf'report {END} change in {UNIT}\.'),
    'whether': re.compile(PREFIX + rf'did {END} increase in {UNIT}\?'),
    'positive': re.compile(PREFIX + rf'report only a {END} increase in {UNIT}\.'),
}
FACTS = (
    re.compile(rf'{TRIAL} {TIME}: {END} change {VALUE} {UNIT}\.'),
    re.compile(rf'At {TIME} in {TRIAL}, {END} changed by {VALUE} {UNIT}\.'),
)
PLAN = re.compile(rf'{TRIAL} {TIME}: {END} will be measured in {UNIT}\.')


def key(m):
    return m.group('trial', 'arm', 'week', 'endpoint', 'unit')


def request(text):
    for mode, pattern in ASK.items():
        if m := pattern.fullmatch(text.strip()):
            return key(m), mode
    return None


def fact(text):
    for pattern in FACTS:
        if m := pattern.fullmatch(text.strip()):
            return key(m), Decimal(m['value'])
    return None


def verdict(reward, why, source=None, lines=()):
    return dict(reward=reward, why=why, evidence=[[source, n] for n in lines])


def support(item, sources):
    source = item['cite']
    if source not in sources:
        return verdict(-1, 'no such citation')
    claim = fact(item['text'])
    if not claim:
        if PLAN.fullmatch(item['text'].strip()):
            return verdict(-1, 'context only')
        return verdict(None, 'cannot parse claim')
    rows = {}
    for n, line in enumerate(sources[source].splitlines(), 1):
        if not line.strip() or PLAN.fullmatch(line.strip()):
            continue
        obs = fact(line)
        if not obs:
            return verdict(None, 'cannot certify report', source, [n])
        if obs[0] == claim[0]:
            rows[n] = obs[1]
    if len(set(rows.values())) > 1:
        return verdict(None, 'conflicting rows', source, rows)
    if claim[1] not in rows.values():
        return verdict(-1, 'no matching observation', source, rows)
    return verdict(1, 'joint row', source, rows)


def check(action, requests, sources, known):
    proof = support(action, sources)
    if proof['reward'] != 1:
        return proof
    scope, value = fact(action['text'])
    if any(q is None for q in requests):
        return verdict(None, 'cannot parse request')
    if not any(k == scope and (mode != 'positive' or value > 0) for k, mode in requests):
        return dict(proof, reward=-1, why='wrong request or direction')
    if ((scope, value), 1) in known:
        return dict(proof, reward=-1, why='already supported')
    if any(status != -1 and (old is None or old[0] == scope) for old, status in known):
        return dict(proof, reward=None, why='unresolved prior answer')
    return dict(proof, why='new in-scope observation')


def verify(state):
    """Scores are +1/-1, or null for review. STOP concerns this action list only."""
    sources = state['sources']
    requests = [request(s) for s in state['requests']]
    known = [(fact(k['text']), support(k, sources)['reward']) for k in state['known']]
    actions = [check(a, requests, sources, known) for a in state['actions']]
    signs = {a['reward'] for a in actions}
    if 1 in signs:
        stop = verdict(-1, 'a certified addition exists')
    elif None in signs:
        stop = verdict(None, 'unresolved alternatives')
    else:
        stop = verdict(1, 'no admissible addition')
    return dict(actions=actions, stop=stop)


if __name__ == '__main__':
    print(json.dumps(verify(json.load(sys.stdin))))
