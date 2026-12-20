"""Aggregate identifiability audit. No candidate, label or training-row export."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCKS = {
    'local_read': 'fe6707a387384936b35114b4618ff5728486ea6a4235837115aa744b48f2aa53',
    'information_ceiling': 'f3851976968c8dc32c82e6e3b7309ba3771786e8757fba5b1083d2c972756c7b',
    'methods_transfer': '97a768cc4ff256151e220fd5ccf7913d2beb687830e0519a2be215e973a81911',
}


def sign(code):
    return 'C' if 'C' in code else 'S' if code == 'SSS' else 'U'


def load(folder):
    def checked(filename, digest):
        buf = (HERE.parent/folder/filename).read_bytes()
        if sha256(buf).hexdigest() != digest:
            raise ValueError('Archive drift: ' + folder + '/' + filename)
        return json.loads(buf)
    hashes = checked('results.json', LOCKS[folder])['hashes']
    mapping, a, b = [checked(k, hashes[k]) for k in ('mapping.json', 'reader_a.json', 'reader_b.json')]
    assert a.keys() == b.keys()
    def status(k):
        x, y = sign(a[k][0]), sign(b[k][0])
        return x if x == y else 'X'
    return mapping, status


def menus():
    m4, v4 = load('local_read')
    m5, v5 = load('information_ceiling')
    m6, v6 = load('methods_transfer')
    panels = {'ES4': [], 'ES5': [], 'shared_state_ES4_ES5': [], 'ES6': []}
    control = {}
    for tid, t in m5['targets'].items():
        h = m4['targets'][tid]
        assert t['anchor'] == h['anchor'] and h['anchor'].split('#')[0] == t['source']
        carried = set(h['context'])
        assert carried == set(h['cards']['B']['lines'])
        base = v4(h['cards']['B']['id'])
        short, full = [], []
        for k in 'NQ':
            c = h['cards'][k]
            assert set(c['lines']) == carried | {c['add']} and c['add'] not in carried
            short.append((frozenset([c['add']]), v4(c['id']), c['chars'], False))
        for k in 'EF':
            c = t['cards'][k]
            assert carried <= set(c['lines'])
            extra = frozenset(c['lines']) - carried
            assert len(extra) > 1
            full.append((extra, v5(c['id']), None, False))
        if tid == 'swap':
            control = dict(zip('BNQEF', [base] + [r[1] for r in short + full]))
            continue
        info = h['qid'], (t['source'],), base
        for name, menu in [('ES4',short), ('ES5',full), ('shared_state_ES4_ES5',short + full)]:
            panels[name].append((*info, menu))
    for r in m6['reports']:
        if r['status'] != 'included':
            continue
        assert r['original_context']  # all retained states were stripped
        menu = []
        for k in 'NQM':
            c = r['cards'][k]
            assert c['in_old'] == (c['add'] in r['original_context'])
            menu.append((frozenset([c['add']]), v6(c['id']), c['chars'], c['in_old']))
        panels['ES6'].append((r['qid'],tuple(r['cluster']),v6(r['cards']['B']['id']),menu))
    return panels, control


def summary(rows):
    counts = Counter()
    signs, pairs, novelty, costs = Counter(), Counter(), Counter(), Counter()
    sets = defaultdict(set)
    for i,(q,cluster,base,menu) in enumerate(rows):
        sets['questions'].add(q)
        sets['clusters'].add(cluster)
        counts['raw_slots'] += len(menu)
        for left,right in combinations(menu, 2):
            counts['raw_pairs'] += 1
            counts['identical_actions'] += left[0] == right[0]
        distinct = {}
        for bundle,y,chars,prior in menu:
            assert distinct.setdefault(bundle, (y,chars,prior)) == (y,chars,prior)
        for bundle,(y,chars,prior) in distinct.items():
            signs[y] += 1
            costs[len(bundle)] += 1
            counts['in_prior'] += prior
            sets['distinct_bundles_across_states'].add(bundle)
            sets['underlying_source_lines'].update(bundle)
            if y == 'S':
                counts['positive_when_already_supported'] += base == 'S'
                counts['positive_when_already_carried'] += prior
                sets['positive_states'].add(i)
                if base == 'U':
                    sets['positive_from_U_states'].add(i)
                    sets['positive_from_U_clusters'].add(cluster)
                    sets['positive_from_U_questions'].add(q)
        for left,right in combinations(distinct, 2):
            counts['distinct_pairs'] += 1
            if len(left) != len(right):
                counts['unequal_budget'] += 1
                continue
            counts['equal_budget'] += 1
            x, cx, old_x = distinct[left]
            y, cy, old_y = distinct[right]
            key = ''.join(sorted([x,y],key='SCUX'.index))
            pairs[key] += 1
            sets['compared_states'].add(i)
            sets['compared_questions'].add(q)
            sets['compared_clusters'].add(cluster)
            counts['same_chars'] += cx is not None and cx == cy
            counts['both_outside_prior'] += not (old_x or old_y)
            if key in ('SC','SU'):
                sets[key+'_states'].add(i)
                sets[key+'_questions'].add(q)
                sets[key+'_clusters'].add(cluster)
                assert base == 'U'
                positive_old, other_old = (old_x,old_y) if x == 'S' else (old_y,old_x)
                novelty[key + (' both prior' if positive_old and other_old else ' S prior' if positive_old
                               else ' other prior' if other_old else ' neither prior')] += 1
                if not (positive_old or other_old):
                    sets[key+'_both_novel_clusters'].add(cluster)
                    sets[key+'_both_novel_questions'].add(q)
    counts['repeated_contrasts'] = counts['raw_pairs'] - counts['identical_actions'] - counts['distinct_pairs']
    return dict(states=len(rows), baseline=Counter(r[2] for r in rows), counts=counts,
                distinct_status=signs, extra_line_histogram=dict(sorted(costs.items())),
                matched_status=pairs, strict_candidates=pairs['SC'], prior_overlap=novelty,
                dedup={k:len(v) for k,v in sets.items()})


def audit():
    panels, control = menus()
    result = {k:summary(v) for k,v in panels.items()}
    result['all_one_line'] = summary(panels['ES4']+panels['ES6'])
    result['all_information_sets'] = summary(panels['shared_state_ES4_ES5']+panels['ES6'])
    return dict(inputs=LOCKS, separate_control=control, panels=result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    text = json.dumps(audit(), indent=2, sort_keys=True) + '\n'
    dest = HERE / 'counts.json'
    if args.check:
        if dest.read_text() != text:
            raise ValueError('Aggregate drift')
    else:
        with dest.open('x') as f:
            f.write(text)
    print(sha256(text.encode()).hexdigest())
