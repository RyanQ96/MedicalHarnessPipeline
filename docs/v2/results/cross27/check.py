"""Recompute the paired F1 contrasts from the frozen aggregate cells only."""
import hashlib
import json
import random
from pathlib import Path
from statistics import mean


def main():
    folder = Path(__file__).resolve().parent
    study = json.loads((folder / 'scores.json').read_bytes())
    assert hashlib.sha256((folder / 'DESIGN.md').read_bytes()).hexdigest() == study['pins']['DESIGN.md']
    rows = study['clinical_8']
    questions = sorted(rows['B02'])
    assert set(rows) == {'B02', 'A0', 'H1', 'H2'} and len(questions) == 8
    assert all(sorted(r) == questions for r in rows.values())
    assert len({z['sha256'] for r in rows.values() for z in r.values()}) == 32
    scores = {a: {r: [rows[a][q]['f1'][r] for q in questions] for r in 'PESI'} for a in rows}
    assert all(0 <= z <= 100 for values in scores.values() for rr in values.values() for z in rr)
    scores['H'] = {r: [mean(pair) for pair in zip(scores['H1'][r], scores['H2'][r])] for r in 'PESI'}
    for a, res in scores.items():
        print(a, *(f'{r}={mean(values):.2f}' for r, values in res.items()))

    rng = random.Random(20261227)
    draws = [rng.choices(range(8), k=8) for _ in range(20_000)]

    def paired(label, values):
        boot = sorted(sum(values[i] for i in sample) / 8 for sample in draws)
        print(f'{label:16} {mean(values):+.2f} [{boot[499]:+.2f}, {boot[19499]:+.2f}]')

    for a in ('H', 'A0'):
        b = 'B02'
        old = scores[b]
        new = scores[a]
        delta = {r: [x - y for x, y in zip(new[r], old[r])] for r in 'PESI'}
        mixed = [x - y for x, y in zip(new['P'], old['I'])]
        generation = [mean(pair) for pair in zip(delta['P'], delta['I'])]
        evaluator = [x - y for x, y in zip(mixed, generation)]
        for r, vector in delta.items():
            paired(f'{a} - {b} | {r}', vector)
        paired('mixed gap', mixed)
        paired('evaluator', evaluator)
        paired('answers', generation)
        if a == 'H':
            assert [round(mean(z), 2) for z in (mixed, evaluator, generation)] == [70.48, 69.89, 0.58]
    cells = [z['f1'] for arm in rows.values() for z in arm.values()]
    assert sum(z['P'] > z['I'] for z in cells) == 31
    assert sum(z['P'] > z['I'] == 0 for z in cells) == 22
    assert sum(z['P'] == 100 and z['I'] == 0 for z in cells) == 13


if __name__ == '__main__':
    main()
