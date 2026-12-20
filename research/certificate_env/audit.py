"""ES3 finite replay. Expand observations and issue random handles before grading with keys."""
import argparse
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from time import process_time

from environment import Environment

HERE = Path(__file__).resolve().parent
MODES = 'LDSCXFP'
PANELS = ('development', 'challenge')


def digest(s):
    return sha256(json.dumps(s, sort_keys=True).encode()).hexdigest()


def snapshot(pair, side, mode):
    # These artificial receipts encode the information intervention, not independent reviews.
    k, x, y = pair['pivot']
    links = []
    for i, root in enumerate(['desk-A', 'desk-B']):
        if mode == 'L' or (mode == 'S' and i):
            continue
        for name, value in pair['common']:
            links.append(dict(key=name, value=value, via=[root, '/'.join(name)]))
        if mode != 'D':
            which = i if mode == 'X' else 1 - side if mode == 'F' else side
            links.append(dict(key=k, value=[x, y][which],
                              via=['desk-A' if mode == 'P' else root, '/'.join(k)]))
    s = {key: pair[key] for key in ('need', 'rows', 'known', 'options')}
    s['links'] = sorted(links, key=lambda r: (r['key'], r['via']))
    return deepcopy(s), 1 if mode == 'S' else 2


def actions(env):
    return [*env.view()['options'], 'STOP']


def exercise(s, q):
    env = Environment(s, q)
    view = env.view()
    ids = actions(env)
    proof = [env.grade(k) for k in ids]
    signs = [p['reward'] for p in proof]
    assert len(ids) == 3 and len(set(ids)) == 3
    copy = next((j for j, a in enumerate(s['options'])
                 if Fraction(a['fact'][-1]) == Fraction(s['rows'][a['cite']]['fact'][-1])), 2)
    fresh = Environment(s, q)
    swapped = Environment(dict(s, options=s['options'][::-1]), q)
    foreign = actions(fresh)[0]
    assert set(ids[:-1]).isdisjoint(actions(fresh)[:-1])
    invalid = [json.dumps(s['options'][0]), ids[0] + ' ', {'id': ids[0]}, foreign, 'not-issued']
    bad = [env.grade(k) for k in invalid]
    failures = sum(p['status'] != 'illegal' or p['reward'] != -1 for p in bad)
    # Both the constructor argument and the policy view are mutable Python values.
    # Neither may change a legal grade, nor may a returned receipt mutate the next grade.
    view['options'][ids[0]]['fact'][-1] = '999'
    view['links'].clear()
    s['options'].clear()
    s['rows'].clear()
    env.grade(ids[0])['reasons'].append('poison')
    failures += int([env.grade(k) for k in ids] != proof)
    for other, permutation in [(fresh, [0, 1, 2]), (swapped, [1, 0, 2])]:
        new = [other.grade(k) for k in actions(other)]
        failures += int([new[i] for i in permutation] != proof)
    failures += int(signs[:2] == [None, None] and signs[2] is not None)
    return dict(signs=signs, proof=proof, copy=copy, violations=failures)


def generate():
    rows = []
    for panel in PANELS:
        families = json.loads((HERE / (panel + '.json')).read_text())
        assert len(families) == 4
        for index, pair in enumerate(families, 1):
            for mode in MODES:
                for side in (0, 1):
                    s, q = snapshot(pair, side, mode)
                    if mode in 'LDX':
                        assert s == snapshot(pair, 1-side, mode)[0]
                    if mode == 'F':
                        assert s == snapshot(pair, 1-side, 'C')[0]
                    rows.append(dict(panel=panel, pair=index, world=side+1, mode=mode,
                                     input_sha256=digest([s, q]), **exercise(s, q)))
    return rows


def controls():
    request = ['R', 'blue', 'pain', 1, 'ITT', 'pts']
    source = dict(at=['doc', 'rev', '1'], fact=request + ['2'])
    state = dict(need=request, rows={'a': source}, options=[], known=[], links=[])
    empty = Environment(state).grade('STOP')
    state['options'] = [dict(cite='a', fact=request + ['3'])]
    invalid_claim = Environment(state)
    rejected = [invalid_claim.grade(k) for k in actions(invalid_claim)]
    state['options'][0]['fact'][-1] = '2'
    ambiguous = Environment(state)
    unknown = [ambiguous.grade(k) for k in actions(ambiguous)]
    assert empty['reward'] == 1 and [p['status'] for p in rejected] == ['refuted', 'certified']
    assert [p['status'] for p in unknown] == ['review', 'review']
    return dict(empty=empty, no_supported_choice=rejected, unresolved=unknown)


def join(rows, keys):
    for r in rows:
        choice = keys[r['panel']][r['pair']-1]['choices'][r['world']-1]
        assert set(choice) <= {1, 2}
        r['truth'] = [1 if pos in (choice or [3]) else -1 for pos in (1, 2, 3)]


def counts(examples):
    table = Counter(examples)
    tp, fp, fn, tn = [table[y, z] for y, z in ((1, 1), (-1, 1), (1, -1), (-1, -1))]
    u, v = table[1, None], table[-1, None]
    return dict(n=sum(table.values()), graded=tp+fp+fn+tn, good=tp+fn+u, bad=tn+fp+v,
                tp=tp, fp=fp, fn=fn, tn=tn, review_good=u, review_bad=v)


def stats(rows):
    assert len(rows) == 8
    out = {}
    for key, indexes in [('append', (0, 1)), ('stop', (2,))]:
        m = counts((r['truth'][i], r['signs'][i]) for r in rows for i in indexes)
        flips = []
        for a, b in zip(rows[::2], rows[1::2]):
            assert a['pair'] == b['pair'] and (a['world'], b['world']) == (1, 2)
            for i in indexes:
                if a['truth'][i] != b['truth'][i]:
                    flips.append([None if r['signs'][i] is None else r['truth'][i] == r['signs'][i] for r in (a, b)])
        m.update(flips=len(flips), both_correct=flips.count([True, True]),
                 any_graded=sum(f != [None, None] for f in flips), both_wrong=flips.count([False, False]))
        out[key] = m
    probes = {}
    for label, j in [('first', 0), ('always_stop', 2), ('copy_number', None)]:
        pairs = [(r['truth'][i], r['signs'][i]) for r in rows for i in [r['copy'] if j is None else j]]
        probes[label] = dict(utility=sum(y for y, _ in pairs), **counts(pairs))
    missing = [set(tuple(k) for v in r['proof'][:2] if v['reward'] is None for k in v['missing']) for r in rows]
    return dict(**out, probes=probes, all_unresolved=sum(r['signs'][:2] == [None, None] for r in rows),
                review_states=sum(None in r['signs'] for r in rows), missing_key_instances=sum(map(len, missing)))


def report(records):
    info = {mode: stats([r for r in records if r['mode'] == mode]) for mode in MODES}
    axes = ('append', 'stop')
    clean = all(x['graded'] >= .8 * x['n'] and x['fp'] + x['fn'] == 0
                and x['both_correct'] > info['D'][k]['both_correct'] for k in axes for x in [info['C'][k]])
    mechanical = (not any(r['violations'] for r in records)
                  and not any(info[m][k]['any_graded'] for k in axes for m in ('D', 'P')))
    robust = {m: not any(info[m][k]['fp'] + info[m][k]['fn'] for k in axes) for m in ('X', 'F')}
    return dict(modes=info, mechanical=mechanical, conditional=clean, pollution=robust,
                passed=mechanical and clean and all(robust.values()))


def run():
    rows = generate()
    out = dict(controls=controls())
    join(rows, json.loads((HERE / 'keys.json').read_text()))
    for panel in PANELS:
        out[panel] = report([r for r in rows if r['panel'] == panel])
    out['passed'] = all(out[p]['passed'] for p in PANELS)
    out['snapshots'] = len(rows)
    out['malformed_attempts'] = 5 * len(rows)
    out['violations'] = sum(r['violations'] for r in rows)
    inputs = ['environment.py', 'interface.md', 'protocol.md', 'development.json', 'challenge.json', 'keys.json', 'audit.py']
    out['hashes'] = {p: sha256((HERE / p).read_bytes()).hexdigest() for p in inputs}
    return {'results.json': json.dumps(out, indent=2) + '\n',
            'traces.jsonl': ''.join(json.dumps(r) + '\n' for r in rows)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    start = process_time()
    for name, text in run().items():
        if args.check:
            if (HERE / name).read_text() != text:
                raise ValueError(f'Changed result: {name}')
        else:
            with (HERE / name).open('x') as f:
                f.write(text)
        print(name, sha256(text.encode()).hexdigest())
    print(f'CPU seconds after imports: {process_time()-start:.4f}')
