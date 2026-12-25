"""Recompute a daily clinical panel from non-text counts; never call a model or edit a run."""
import argparse
from datetime import date
import json
import math
from pathlib import Path
import re
from statistics import mean


def require(ok, label):
    if not ok:
        raise ValueError(label)


def count(n):
    return type(n) is int and n >= 0


def seconds(n):
    return type(n) in (float, int) and 0 < n < math.inf


def reading(r, targets, conflicts):
    keys = {'claims', 'matched', 'semantic', 'grounded', 'unsupported', 'tp', 'fp', 'fn', 'direct'}
    require(set(r) == keys and all(count(n) for n in r.values()), 'invalid counters')
    require(0 < r['claims'] and max(r['matched'], r['unsupported']) <= r['claims'], 'claim count')
    require(r['grounded'] <= r['semantic'] <= targets, 'target count')
    require(r['tp'] + r['fn'] == conflicts and r['direct'] <= r['tp'], 'conflict count')
    p, z = r['matched'] / r['claims'], r['grounded'] / targets
    return dict(precision=p, recall=z, f1=2 * p * z / (p + z) if p + z else 0.0,
                semantic=r['semantic'] / targets, unsupported=r['unsupported'] / r['claims'])


def average(rows):
    return {k: mean(r[k] for r in rows) for k in rows[0]} if rows else None


def compute(doc):
    cases = doc['cases']
    require(doc['schema'] == 1 and date.fromisoformat(doc['date']).isoformat() == doc['date'], 'version')
    require(cases and len(set(cases)) == len(cases), 'population')
    require(doc['baseline'] in doc['arms'], 'baseline')
    scales = dict(zip(cases, zip(doc['targets'], doc['conflicts'], strict=True), strict=True))
    require(all(count(x) and x and count(y) for x, y in scales.values()), 'denominators')
    seen, scores = {}, {}
    for arm, source in doc['arms'].items():
        require(re.fullmatch('[0-9a-f]{40}', source['revision']), 'revision')
        require([r['case'] for r in source['rows']] == cases, 'case drift')
        rows = scores[arm] = {}
        for r in source['rows']:
            key = r['case']
            require(seconds(r['seconds']) and r['clock'] in {
                'query_to_delivery', 'parent_core', 'incremental', 'to_timeout'}, 'timing')
            require(count(r['prompt']) and count(r['completion']), 'usage')
            if r['calls'] is not None or r['unknown'] is not None:
                require(count(r['calls']) and count(r['unknown']) and r['unknown'] <= r['calls'], 'attempts')
            if r['status'] == 'failed':
                require(r.get('reason') and not r['reads'] and r['answer'] is None and
                        r['agreement'] is None, 'never impute a failed delivery')
                continue
            require(r['status'] == 'delivered' and re.fullmatch('[0-9a-f]{64}', r['answer'] or ''), 'delivery')
            require(r['clock'] != 'to_timeout' and len(r['reads']) == 2, 'incomplete reading')
            a, b = [reading(v, *scales[key]) for v in r['reads']]
            agree, n = r['agreement'], scales[key][0]
            require(count(agree) and agree <= n, 'agreement')
            u, v = (z['grounded'] for z in r['reads'])
            require(abs(u - v) <= n - agree <= min(u + v, 2 * n - u - v)
                    and (n - agree - u - v) % 2 == 0, 'inconsistent agreement')
            receipt = (key, r['reads'], agree)
            require(seen.setdefault(r['answer'], receipt) == receipt, 'inconsistent observations for same bytes')
            rows[key] = dict(**average([a, b]), abs_f1=abs(a['f1'] - b['f1']))
    full = {k: average(list(rows.values())) if len(rows) == len(cases) else None
            for k, rows in scores.items()}
    common = [c for c in cases if all(c in s for s in scores.values())]
    subset = {k: average([rows[c] for c in common]) for k, rows in scores.items()}
    used = set()
    for batch in doc['batches']:
        arm = batch['arm']
        require(arm in scores and seconds(batch['wall']) and batch['slots'], 'batch')
        checks = batch['first_idle']
        require(checks and all(type(x) is bool for x in checks), 'cleanup evidence')
        for key in batch['slots']:
            require(key in cases and (arm, key) not in used, 'overlapping batches')
            used.add((arm, key))
        if batch['status'] == 'ok':
            require(all(checks) and set(batch['slots']) <= scores[arm].keys(), 'invalid success')
    for arm, source in doc['arms'].items():
        if source['mode'] == 'first_attempt_shards':
            require(all((arm, key) in used for key in cases), 'missing batch clock')
    return dict(full=full, common=common, subset=subset, by_case=scores)


def report(doc):
    a = compute(doc)
    lines = [f"# {doc['date']} · {doc['provenance']['track']}", '',
             'Two independent readings per distinct export. Each F1 is computed before averaging.',
             'A dash means no complete estimate, not zero.', '',
             '| Arm | Commit | Delivered | Semantic | GN-P | GN-R | GN-F1 | Unsupported |',
             '|---|---|---:|---:|---:|---:|---:|---:|']
    def fmt(row):
        return ' | '.join(f'{row[k]:.2%}' if row else '—' for k in
                          ('semantic', 'precision', 'recall', 'f1', 'unsupported'))
    for key, arm in doc['arms'].items():
        lines.append(f"| {key} | `{arm['revision'][:7]}` | {len(a['by_case'][key])}/{len(doc['cases'])} "
                     f"| {fmt(a['full'][key])} |")
    lines += ['', '## Common delivered cases only: ' + ', '.join(a['common']), '',
              '| Arm | Semantic | GN-P | GN-R | GN-F1 | Unsupported | Mean absolute F1 gap between reads |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for k, row in a['subset'].items():
        gap = f"{row['abs_f1']:.2%}" if row else '—'
        lines.append(f'| {k} | {fmt(row)} | {gap} |')
    lines += ['', '## Timings and conflict detection', '',
              'Do not compare incremental, original core and cold clocks as like-for-like latency.',
              'TP/FP/FN is per read, not the number of independent reference targets doubled.', '',
              '| Arm | Case | GN-F1 | TP/FP/FN (two reads) | Clock | Seconds | Unknown usage |',
              '|---|---|---:|---|---|---:|---:|']
    for k, source in doc['arms'].items():
        for row in source['rows']:
            c = row['case']
            score = a['by_case'][k].get(c)
            f = f"{score['f1']:.2%}" if score else '—'
            values = ' · '.join(f"{r['tp']}/{r['fp']}/{r['fn']}" for r in row['reads']) or '—'
            unknown = '—' if row['unknown'] is None else row['unknown']
            lines.append(f"| {k} | {c} | {f} | {values} | {row['clock']} | {row['seconds']:.2f} | {unknown} |")
    lines += ['', doc['hardware'] + ' · ' + ' / '.join(doc['models']), '']
    for batch in doc['batches']:
        lines.append(f"- {batch['arm']} {', '.join(batch['slots'])}: {batch['wall']:.2f} s, "
                     f"{batch['status']}. First idle: {batch['first_idle']}.")
    lines += ['', f"[Private report with actual final answers]({doc['report']})", '']
    return '\n'.join(lines)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record', type=Path)
    parser.add_argument('--check', action='store_true', help='compare the existing Markdown; never write')
    args = parser.parse_args()
    result = report(json.loads(args.record.read_text(encoding='utf-8')))
    if args.check:
        require(args.record.with_suffix('.md').read_bytes() == result.encode(), 'stale daily report')
    else:
        print(result, end='')
