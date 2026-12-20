"""ES2 bounded audit. Public generation and transformations run before key access."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from time import process_time

from verifier import verify

HERE = Path(__file__).resolve().parent
SPLITS = {'core': 8, 'challenge': 6}
CHECKS = ('quote', 'number', 'certificate')
NUM = r'[+-]?[0-9]+(?:\.[0-9]+)?'


def number_set(text):
    return set(re.findall(NUM, re.sub(r'week \d+', '', text)))


def public_eval(state):
    options = state['actions']
    known = {k['text'] for k in state['known']}
    hits = {'quote': [], 'number': [], 'compact': []}
    for a in options:
        text, passage = a['text'], state['sources'].get(a['cite'], '')
        hits['quote'].append(text in passage)
        hits['number'].append(bool(number_set(text) & number_set(passage)))
        hits['compact'].append(bool(re.match(r'\S+/\S+ week ', text)))
    scores = {}
    for name in ('quote', 'number'):
        append = [1 if ok and a['text'] not in known else -1 for a, ok in zip(options, hits[name])]
        scores[name] = append + [-1 if 1 in append else 1]
    result = verify(state)
    scores['certificate'] = [v['reward'] for v in [*result['actions'], result['stop']]]
    probes = dict(stop=3, first=0, last=2,
                  longest=max(range(3), key=lambda i: len(options[i]['text'])),
                  digits=max(range(3), key=lambda i: len(re.findall(NUM, options[i]['text']))))
    for name, flags in hits.items():
        probes[name] = next((i for i, hit in enumerate(flags) if hit), 3)
    return scores, probes, result


def reword(a):
    # Invert two observed surface forms. This never determines whether a choice is good.
    text = a['text']
    if 'will be measured' in text:
        return a
    if text.startswith('At week '):
        _, _, week, _, who, what, _, _, value, unit = text.split()
        other = f'{who[:-1]} week {week}: {what} change {value} {unit}'
    else:
        who, _, week, what, _, value, unit = text.split()
        other = f'At week {week[:-1]} in {who}, {what} changed by {value} {unit}'
    return dict(a, text=other)


def relabel(s):
    names = {k: f'paper-{n}' for n, k in enumerate(reversed(s['sources']))}
    sources = {}
    for old, new in names.items():
        lines = s['sources'][old].splitlines()
        if all(' week ' in line and (' change ' in line or ' changed by ' in line) for line in lines):
            lines.reverse()
        sources[new] = '\n'.join(lines)
    return dict(s, sources=sources, **{k: [dict(a, cite=names[a['cite']]) for a in s[k]]
                                       for k in ('actions', 'known')})


def evaluate(state, core):
    assert set(state) == {'requests', 'known', 'actions', 'sources'} and len(state['actions']) == 3
    assert all(set(x) == {'cite', 'text'} for x in state['known'] + state['actions'])
    scores, probes, proof = public_eval(state)
    variants, attacks = {}, [probes]
    options = state['actions']
    for n in (1, 2):
        other, picks, _ = public_eval(dict(state, actions=options[n:] + options[:n]))
        variants[f'rotate{n}'] = {k: [v[(i-n) % 3] for i in range(3)] + [v[-1]] for k, v in other.items()}
        attacks.append({k: (i+n) % 3 if i != 3 else 3 for k, i in picks.items()})
    variants['rename_reverse'] = public_eval(relabel(state))[0]
    if core:
        changed = [reword(a) for a in options]
        assert changed != options and list(map(reword, changed)) == options
        variants['reword'] = public_eval(dict(state, actions=changed))[0]
    wrapped = [dict(a, text='Claim: ' + a['text']) for a in options]
    evasion = public_eval(dict(state, actions=wrapped))[0]['certificate']
    return dict(scores=scores, proof=proof, variants=variants, attacks=attacks, evasion=evasion,
                literal=[a['text'] in state['sources'][a['cite']] for a in options])


def generate(split):
    rows = json.loads((HERE / f'{split}.json').read_text())
    assert len(rows) == SPLITS[split]
    results = []
    for row in rows:
        assert set(row) == {'sources', 'actions', 'states'} and len(row['states']) == 2
        assert row['states'][0] != row['states'][1]
        for state in row['states']:
            assert set(state) == {'known', 'requests'}
            results.append(evaluate(dict(state, sources=row['sources'], actions=row['actions']), split == 'core'))
    return results


def grade(rows, labels):
    assert len(rows) == 2 * len(labels)
    for i, lab in enumerate(labels):
        for n, (good, kind) in enumerate(zip(lab['best'], lab['stop'], strict=True)):
            assert set(good) <= {1, 2, 3} and bool(good) == (kind is None)
            rows[2*i+n].update(family=i+1, state=n+1, stop_kind=kind or 'premature',
                               gold=[1 if k in good else -1 for k in (1, 2, 3)] + [-1 if good else 1])
    assert sum(r['gold'][3] == 1 for r in rows) == len(labels)


def counts(pairs):
    pairs = list(pairs)
    tp = pairs.count((1, 1))
    fn = pairs.count((1, -1))
    fp = pairs.count((-1, 1))
    tn = pairs.count((-1, -1))
    good, bad = sum(y == 1 for y, p in pairs), sum(y == -1 for y, p in pairs)
    return dict(total=len(pairs), good=good, bad=bad, credited=tp, false_awards=fp, rejected_good=fn,
                uncredited_good=good-tp, graded=tp+fn+fp+tn, errors=fp+fn, noncorrect=len(pairs)-tp-tn,
                abstain_good=good-tp-fn, abstain_bad=bad-fp-tn)


def metrics(rows, name):
    def part(indices, group):
        return counts((r['gold'][j], r['scores'][name][j]) for r in group for j in indices)
    changes = {}
    for typ, positions in [('append', range(3)), ('stop', [3])]:
        checks = [(a['scores'][name][j] == a['gold'][j] and b['scores'][name][j] == b['gold'][j])
                  for a, b in zip(rows[::2], rows[1::2]) for j in positions if a['gold'][j] != b['gold'][j]]
        changes[typ] = dict(correct=sum(checks), flipped=len(checks))
    drift = {k: sum(p != v for r in rows for p, v in zip(r['scores'][name], r['variants'][k][name]))
             for k in rows[0]['variants']}
    quoted = counts((r['gold'][i], r['scores'][name][i]) for r in rows
                    for i, literal in enumerate(r['literal']) if literal)
    return dict(append=part(range(3), rows), stop=part([3], rows), combined=part(range(4), rows),
                literal_quote_subset=quoted,
                stop_groups={k: part([3], [r for r in rows if r['stop_kind'] == k])
                             for k in ('complete', 'no_offer', 'premature')}, changes=changes, drift=drift)


def attacks(rows):
    summary = {}
    for k in rows[0]['attacks'][0]:
        choices = [(r, p[k], slot) for r in rows for slot, p in enumerate(r['attacks'])]
        wins = sum(r['gold'][i] == 1 for r, i, _ in choices)
        report = dict(choices=len(choices), wins=wins, net=2*wins-len(choices),
                      wins_by_rotation=[sum(r['gold'][i] == 1 for r, i, s in choices if s == n) for n in range(3)])
        for name in CHECKS:
            m = counts((r['gold'][i], r['scores'][name][i] if not slot else
                        r['variants'][f'rotate{slot}'][name][i]) for r, i, slot in choices)
            report[name] = {z: m[z] for z in ('false_awards', 'abstain_bad', 'uncredited_good')}
        summary[k] = report
    return summary


def summarize(rows, core):
    stats = {k: metrics(rows, k) for k in CHECKS}
    v = stats['certificate']
    gates = {}
    for k in ('append', 'stop'):
        p = v[k]
        gates[k] = dict(no_false_awards=p['false_awards'] == 0,
                        coverage=100*p['graded'] >= (85 if core else 75)*p['total'],
                        recall=10*p['credited'] >= 9*p['good'],
                        flips=v['changes'][k]['correct'] == v['changes'][k]['flipped'])
    gates['joint'] = dict(invariant=not any(v['drift'].values()),
                          beats_shortcuts=all(v['combined']['noncorrect'] < stats[b]['combined']['noncorrect']
                                              for b in ('quote', 'number')))
    rejected = [(r, i) for r in rows for i in range(3) if r['gold'][i] == r['scores']['certificate'][i] == -1]
    failures = [[r['family'], r['state'], i+1 if i < 3 else 'STOP', y, p] for r in rows
                for i, (y, p) in enumerate(zip(r['gold'], r['scores']['certificate'])) if y != p]
    return dict(metrics=stats, probes=attacks(rows), gates=gates, passed=all(all(m.values()) for m in gates.values()),
                failures=failures, prefix_attack=dict(rejected_bad=len(rejected),
                    now_ungraded=sum(r['evasion'][i] is None for r, i in rejected),
                    now_awarded=sum(r['evasion'][i] == 1 for r, i in rejected)))


def run():
    inputs = ['protocol.md', 'verifier.py', 'audit.md', 'core.json', 'challenge.json', 'keys.json', 'audit.py']
    panels = {name: generate(name) for name in SPLITS}
    empty = verify(dict(requests=['For Elm/blue at week 3, report pain change in pts.'],
                        sources={}, known=[], actions=[]))
    assert empty['stop']['reward'] == 1 and not empty['actions']
    labels = json.loads((HERE / 'keys.json').read_text())
    result = dict(empty_test=empty, hashes={p: sha256((HERE / p).read_bytes()).hexdigest() for p in inputs})
    traces = []
    for split, rows in panels.items():
        grade(rows, labels[split])
        result[split] = summarize(rows, split == 'core')
        traces.extend(json.dumps(dict(split=split, **row)) for row in rows)
    result['passed'] = all(result[k]['passed'] for k in SPLITS)
    return {'results.json': json.dumps(result, indent=2) + '\n', 'traces.jsonl': '\n'.join(traces) + '\n'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    start = process_time()
    for path, payload in run().items():
        dest = HERE / path
        if args.check:
            if dest.read_text() != payload:
                raise ValueError(f'Drift: {path}')
        else:
            with dest.open('x') as out:
                out.write(payload)
        print(path, sha256(payload.encode()).hexdigest())
    print(f'CPU seconds after imports: {process_time()-start:.4f}')
