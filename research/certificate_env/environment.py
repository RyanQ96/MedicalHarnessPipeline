"""Immutable server-side menu for one structured change. No policy, parser or key file."""
from copy import deepcopy
from fractions import Fraction
import json
from secrets import token_hex
import sys


class _Proof:
    def __init__(self, links, quorum):
        self.links = links
        self.quorum = quorum
        self.receipts = []
        self.unresolved = []
        self.reject = []

    def lookup(self, *key):
        records = [x for x in self.links if x['key'] == list(key)]
        roots = {x['via'][0] for x in records}
        self.receipts.extend([list(key), x['via']] for x in records)
        if len(roots) < self.quorum or any(x['value'] != records[0]['value'] for x in records):
            self.unresolved.append(list(key))
            return None
        return records[0]['value']

    def arm(self, study, left, right):
        if left != right:
            a, b = self.lookup('arm', study, left), self.lookup('arm', study, right)
            if a is not None and b is not None and a != b:
                self.reject.append('distinct arms')

    def magnitude(self, left, right):
        a, b = Fraction(left[6]), Fraction(right[6])
        if left[5] != right[5]:
            x, y = self.lookup('unit', left[5]), self.lookup('unit', right[5])
            if x is None or y is None:
                return
            if x[0] != y[0]:
                self.reject.append('incompatible dimensions')
                return
            a *= Fraction(x[1], x[2])
            b *= Fraction(y[1], y[2])
        if a != b:
            self.reject.append('different magnitude')

    def bind(self, state, item, prior=False):
        need, claim = state['need'], item['fact']
        row = state['rows'].get(item['cite'])
        if row is None:
            self.reject.append('citation outside snapshot')
            return
        observed = row['fact']
        if any(need[j] != claim[j] or claim[j] != observed[j] for j in (0, 2, 3)):
            self.reject.append('different study, endpoint or week')
            return
        if need[4] != claim[4] or (not prior and need[5] != claim[5]):
            self.reject.append('different requested condition or output unit')
            return
        doc, version, locator = row['at']
        current = self.lookup('edition', doc)
        if current is not None and current != version:
            self.reject.append('superseded edition')
        condition = observed[4] if observed[4] is not None else self.lookup('condition', doc, version, locator)
        if condition is not None and condition != claim[4]:
            self.reject.append('different analysis condition')
        self.arm(need[0], need[1], claim[1])
        self.arm(need[0], claim[1], observed[1])
        self.magnitude(claim, observed)

    def result(self):
        sign = -1 if self.reject else None if self.unresolved else 1
        return _decision(sign, self.reject, missing=self.unresolved, receipts=self.receipts)


def _decision(sign, reasons, **detail):
    return dict(status={1: 'certified', -1: 'refuted', None: 'review'}[sign], reward=sign,
                reasons=reasons, **detail)


def _validate(s, quorum):
    def require(ok):
        if not ok:
            raise ValueError('Malformed trusted snapshot')

    def word(x):
        return type(x) is str and bool(x.strip())

    def frame(f, row=False, need=False):
        require(type(f) is list and len(f) == (6 if need else 7))
        require(all(word(f[i]) for i in (0, 1, 2, 5)) and type(f[3]) is int and f[3] > 0)
        require(word(f[4]) or (row and f[4] is None))
        if not need:
            require(word(f[6]))
            Fraction(f[6])  # no float rounding

    require(type(quorum) is int and quorum in (1, 2))
    require(set(s) == {'need', 'rows', 'options', 'known', 'links'})
    frame(s['need'], need=True)
    require(type(s['rows']) is dict and all(type(s[k]) is list for k in ('options', 'known', 'links')))
    locations = set()
    for name, row in s['rows'].items():
        require(word(name) and set(row) == {'at', 'fact'} and type(row['at']) is list
                and len(row['at']) == 3 and all(map(word, row['at'])))
        require(tuple(row['at']) not in locations)
        locations.add(tuple(row['at']))
        frame(row['fact'], row=True)
    for item in s['known'] + s['options']:
        require(set(item) == {'cite', 'fact'} and word(item['cite']))
        frame(item['fact'])
    for entry in s['links']:
        require(set(entry) == {'via', 'key', 'value'})
        via, key, value = entry['via'], entry['key'], entry['value']
        require(type(via) is list and len(via) == 2 and all(map(word, via)))
        require(type(key) is list and key and all(map(word, key)))
        require(len(key) == {'edition': 2, 'condition': 4, 'unit': 2, 'arm': 3}.get(key[0]))
        if key[0] == 'unit':
            require(type(value) is list and len(value) == 3 and word(value[0])
                    and all(type(x) is int and x > 0 for x in value[1:]))
        else:
            require(word(value))


class Environment:
    """Construct on the trusted side. Only view() and grade(action) cross the boundary."""
    def __init__(self, snapshot, quorum=2):
        s = deepcopy(snapshot)
        _validate(s, quorum)
        self._view = s
        self._grades = {}

        def proof(item, prior=False):
            p = _Proof(s['links'], quorum)
            p.bind(s, item, prior)
            return p

        prior = [(proof(item, prior=True), item['fact']) for item in s['known']]
        menu = {}
        for item in s['options']:
            handle = token_hex(16)
            menu[handle] = item
            p = proof(item)
            for old, f in prior:
                if old.reject:
                    continue
                p.receipts.extend(old.receipts)
                if old.unresolved:
                    p.unresolved.extend(old.unresolved)
                else:
                    comparison = _Proof(s['links'], quorum)
                    comparison.magnitude(f, item['fact'])
                    p.receipts.extend(comparison.receipts)
                    if comparison.unresolved:
                        p.unresolved.extend(comparison.unresolved)
                    elif comparison.reject:
                        p.unresolved.append(['conflicting prior value'])
                    else:
                        p.reject.append('already supported')
            self._grades[handle] = p.result()
        s['options'] = menu
        signs = {v['reward'] for v in self._grades.values()}
        if 1 in signs:
            stop = _decision(-1, ['certified addition available'])
        elif None in signs:
            stop = _decision(None, ['unresolved menu'])
        else:
            stop = _decision(1, ['no admissible offered addition'])
        self._grades['STOP'] = stop

    def view(self):
        return deepcopy(self._view)

    def grade(self, action):
        if type(action) is not str or action not in self._grades:
            return dict(status='illegal', reward=-1, reasons=['not an issued action'])
        return deepcopy(self._grades[action])


if __name__ == '__main__':
    # Trusted offline diagnostic, NOT the policy surface. Options reported in supplied order.
    env = Environment(json.load(sys.stdin), quorum=int(sys.argv[1]) if len(sys.argv) > 1 else 2)
    print(json.dumps(dict(options=[env.grade(k) for k in env.view()['options']], stop=env.grade('STOP'))))
