"""Join the independently saved ES5 readings, then contrast fixed information sets."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / 'local_read'


def read(name):
    return json.loads((HERE / (name + '.json')).read_text())


def sign(code):
    return 'C' if 'C' in code else 'S' if code == 'SSS' else 'U'


def verdict(k, card, reviews):
    if card is None:
        return None
    refs, grades = {}, {}
    for who, review in reviews.items():
        code, note, witness = review[card['id']]
        assert re.fullmatch('[SCU]{3}', code) and note.strip()
        assert (witness is None) == (sign(code) == 'U')
        assert all(type(i) is int and 1 <= i <= len(card['lines']) for i in (witness or []))
        grades[who] = code
        refs[who] = None if witness is None else [card['lines'][i-1] for i in witness]
    x, y = grades['a'], grades['b']
    combined = sign(x) if sign(x) == sign(y) else 'U'
    axes = ''.join(i if i == j else 'U' for i, j in zip(x, y))
    group = None if combined == 'U' else sorted(set(refs['a'] + refs['b']))
    return dict(id=card['id'], **grades, axes=axes, joint=combined, witnesses=refs, union=group)


def contrast(rows, left, right):
    pairs = [(r[left], r[right]) for r in rows.values() if r[left] and r[right]]
    return dict(n=len(pairs), joint=Counter(a['joint'] + '→' + b['joint'] for a, b in pairs),
                readers={v: Counter(sign(a[v]) + '→' + sign(b[v]) for a, b in pairs) for v in ('a', 'b')},
                axes={key: Counter(a['axes'][i] + '→' + b['axes'][i] for a, b in pairs)
                      for i, key in enumerate('IRB')})


def score():
    mapping = read('mapping')
    packets = read('packets')
    reviews = {v: read('reader_' + v) for v in ('a', 'b')}
    assert all(r.keys() == packets.keys() for r in reviews.values())
    prior = (PRIOR / 'results.json').read_bytes()
    assert sha256(prior).hexdigest() == 'fe6707a387384936b35114b4618ff5728486ea6a4235837115aa744b48f2aa53'
    old = json.loads(prior)
    rows, unique = {}, {}
    for tid, r in mapping['targets'].items():
        original = old['control'] if tid == 'swap' else old['targets'][tid]
        assert original['anchor'] == r['anchor']
        row = dict(qid=original['qid'], anchor=r['anchor'], historical=original['historical'])
        for arm, c in original['cards'].items():
            row[arm] = {key: c[key] for key in ('id', 'a', 'b', 'joint', 'axes')}
        for arm in ('E', 'F'):
            item = verdict(tid, r['cards'][arm], reviews)
            if item:
                unique[item['id']] = item
            row[arm] = item
        row['same'] = bool(row['F'] and row['E']['id'] == row['F']['id'])
        if row['E']['joint'] == 'S' and all(row[arm]['joint'] != 'S' for arm in 'BNQ'):
            base = set(original['cards']['B']['lines'])
            row['additional_E_witness'] = sorted(set(row['E']['union']) - base)
        if row['F'] and row['F']['joint'] == 'S' and row['E']['joint'] != 'S':
            row['outside_E_witness'] = sorted(set(row['F']['union']) - set(r['cards']['E']['lines']))
        rows[tid] = row
    assert unique.keys() == packets.keys() and len(rows) == 12
    agreement = {axis: sum(r['a'][i] == r['b'][i] for r in unique.values()) for i, axis in enumerate('IRB')}
    agreement.update(n=len(unique), exact=sum(r['a'] == r['b'] for r in unique.values()),
                     joint=sum(sign(r['a']) == sign(r['b']) for r in unique.values()),
                     differences={k: [r['a'], r['b']] for k, r in unique.items() if r['a'] != r['b']})
    control = rows.pop('swap')
    changed = {t: r for t, r in rows.items() if not r['same'] and r['F']}
    per_question = {}
    for tid, r in rows.items():
        per_question.setdefault(r['qid'], {})[tid] = {k: r[k]['joint'] if r[k] else None for k in 'BNQEF'}
    return dict(agreement=agreement, unchanged=[k for k, r in rows.items() if r['same']],
                unavailable=[k for k, r in rows.items() if not r['F']],
                transitions={k: contrast(rows, *k) for k in ('BE', 'NE', 'QE', 'EF')},
                changed_EF=contrast(changed, 'E', 'F'), by_question=per_question, control=control, targets=rows,
                hashes={p: sha256((HERE / p).read_bytes()).hexdigest() for p in
                        ('protocol.md', 'mapping.json', 'packets.json', 'reader_a.json', 'reader_b.json')})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    text = json.dumps(score(), indent=2, ensure_ascii=False) + '\n'
    dest = HERE / 'results.json'
    if args.check:
        if dest.read_text() != text:
            raise ValueError('ES5 score drift')
    else:
        with dest.open('x') as f:
            f.write(text)
    print(sha256(text.encode()).hexdigest())
