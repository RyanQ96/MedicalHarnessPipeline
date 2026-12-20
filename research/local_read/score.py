"""ES4: join two sealed packet reviews, keeping disagreements and action costs explicit."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from pack import HERE, read_inputs

# Previously audited direct target -> request indices; scoring diagnostics only.
REQUEST = {'1.2': 2, '1.4': 4, '11.2': 4, '11.3': 5, '11.4': 6,
           '3.1': 1, '3.2': 3, '3.3': 2, '3.4': 4, '6.2': 3, '6.4': 4}
ARMS = 'BNQ'


def joint(code):
    return 'C' if 'C' in code else 'S' if code == 'SSS' else 'U'


def read(name):
    return json.loads((HERE / (name + '.json')).read_text())


def reviews():
    a, b, cards = read('reader_a'), read('reader_b'), read('packets')
    assert a.keys() == b.keys() == cards.keys() and len(cards) == 35
    for rev in (a, b):
        assert all(re.fullmatch('[SCU]{3}', s) and why.strip() for s, why in rev.values())
    results = {}
    for k in cards:
        x, y = a[k][0], b[k][0]
        consensus = ''.join(i if i == j else 'U' for i, j in zip(x, y))
        # Joint disagreement is distinct from axis disagreement. Require the same joint sign.
        z = joint(x) if joint(x) == joint(y) else 'U'
        results[k] = dict(a=x, b=y, axes=consensus, joint=z, agreed_open=joint(x) == joint(y) == 'U')
    agreement = dict(packets=len(cards), **{axis: sum(r['a'][j] == r['b'][j] for r in results.values())
                      for j, axis in enumerate('IRB')}, exact=sum(r['a'] == r['b'] for r in results.values()),
                     joint=sum(joint(r['a']) == joint(r['b']) for r in results.values()),
                     disagreements={k: [r['a'], r['b']] for k, r in results.items() if r['a'] != r['b']})
    return results, agreement


def summarize(rows, arm):
    def value(t, key):
        return rows[t]['cards'][key]
    pairs = [(value(t, 'B'), value(t, arm)) for t in rows]
    review = {k: Counter(joint(x[k]) + '→' + joint(y[k]) for x, y in pairs) for k in ('a', 'b')}
    changes = Counter(x['joint'] + '→' + y['joint'] for x, y in pairs)
    transitions = {axis: Counter(x['axes'][j] + '→' + y['axes'][j] for x, y in pairs)
                   for j, axis in enumerate('IRB')}
    extra = [y['add'] for x, y in pairs if y['add']]
    return dict(joint=Counter(y['joint'] for x, y in pairs), changes=changes, reviewer_changes=review,
                axes=transitions, common_open_to_supported=[t for t in rows if value(t, 'B')['agreed_open']
                                                           and value(t, arm)['joint'] == 'S'],
                lines=len(extra), unique_lines=len(set(extra)), added_characters=sum(y['chars'] for x, y in pairs))


def score(data):
    reviews_by_id, agreement = reviews()
    matches = read_inputs(data)('archive/ef4b/run/matches.jsonl')
    targets = read('mapping')['targets']
    skipped = {k: t['excluded'] for k, t in targets.items() if 'excluded' in t}
    rows = {}
    for tid, row in targets.items():
        if tid in skipped:
            continue
        match = matches[row['match_line']-1]
        assert match['ids'] == [row['anchor'], *row['context']] and match['bound'] == row['bind']
        edge = next((e for e in match['edges'] if e['request'] == REQUEST.get(tid)), None)
        stage = ('control' if tid == 'swap' else 'unbound' if not row['bind']
                 else 'discontinuous' if edge['discontinuous'] else 'incomplete' if edge['calls'][0]['error']
                 else 'continuous')
        cards = {arm: dict(item, **reviews_by_id[item['id']]) for arm, item in row['cards'].items()}
        rows[tid] = dict(qid=row['qid'], anchor=row['anchor'], historical=stage,
                         prior_context=len(row['context']), cards=cards)
    control = rows.pop('swap')
    assert rows.keys() == REQUEST.keys() and len(skipped) == 5
    arms = {arm: summarize(rows, arm) for arm in ARMS}
    by_question = {}
    for tid, r in rows.items():
        slot = by_question.setdefault(r['qid'], dict(same=[], different=[]))
        same = r['cards']['N']['add'] == r['cards']['Q']['add']
        slot['same' if same else 'different'].append(tid)
    distinct = [t for group in by_question.values() for t in group['different']]
    possible = [t for t in distinct if rows[t]['cards']['B']['agreed_open']]
    gain = len(arms['Q']['common_open_to_supported']) - len(arms['N']['common_open_to_supported'])
    gate = dict(two_net_gains=gain >= 2, retains_supported=not any(
        r['cards']['B']['joint'] == 'S' and r['cards']['Q']['joint'] != 'S' for r in rows.values()),
        control_never_positive=not any(joint(c[v]) == 'S' for c in control['cards'].values() for v in ('a', 'b')),
        multiple_questions=sum(bool(g['different']) for g in by_question.values()) >= 2)
    return dict(agreement=agreement, excluded=skipped, baseline_context=Counter(r['prior_context'] for r in rows.values()),
                historical=Counter(r['historical'] for r in rows.values()), by_question=by_question,
                distinct_open=possible, arms=arms, net_gain=gain, gate=gate, passed=all(gate.values()),
                control=control, targets=rows,
                hashes={name: sha256((HERE / name).read_bytes()).hexdigest() for name in
                        ('mapping.json', 'packets.json', 'reader_a.json', 'reader_b.json', 'rubric.md', 'protocol.md')})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    payload = json.dumps(score(args.data), indent=2, ensure_ascii=False) + '\n'
    path = HERE / 'results.json'
    if args.check:
        if path.read_text() != payload:
            raise ValueError('Results changed')
    else:
        with path.open('x') as f:
            f.write(payload)
    print(sha256(payload.encode()).hexdigest())
