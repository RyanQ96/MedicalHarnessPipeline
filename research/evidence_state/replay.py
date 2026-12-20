"""Fixed ES1 replay. Standard library only. Run with -B from any directory."""
import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from time import process_time

from witness import YES, NO, OPEN, act, review, probe

HERE = Path(__file__).resolve().parent
ORDER = (YES, NO, OPEN)


class Archive:
    def __init__(self, data):
        self.roots = {'archive': data, 'repo': HERE.parents[1]}
        self.hashes = {s: h for h, s in (r.split() for r in (HERE / 'inputs.sha256').read_text().splitlines())}

    def read(self, rel):
        key = ('repo/' if rel.startswith('docs/') else 'archive/') + rel
        raw = (self.roots[key.split('/')[0]] / rel).read_bytes()
        if sha256(raw).hexdigest() != self.hashes.pop(key):
            raise ValueError(f'Changed input: {key}')
        return list(map(json.loads, raw.splitlines())) if rel.endswith('.jsonl') else json.loads(raw)


def ids(rows):
    result = {r['id']: r for r in rows}
    assert len(result) == len(rows)
    return result


def decide(q, lines, edge, shadow):
    w = review(q, lines, edge)
    assert w['state'] != YES or shadow == YES
    assert w['R'] != YES or shadow == YES
    return dict(S=shadow, U=OPEN if shadow == NO else shadow, R=w.pop('R'), W=w.pop('state'), **w)


def primary(a):
    pairs = ids(a.read('ef4a/run/pairs.jsonl'))
    shadow = ids(a.read('ef4a/shadow/controls.json'))
    inputs = ids(a.read('ef4a/inputs.jsonl'))
    plans = {r['question']: r['plan'] for r in a.read('ef4a/run/plans.json')}
    assert inputs.keys() == pairs.keys() == shadow.keys() and len(inputs) == 36
    decisions = {}
    costs = Counter()
    for k, row in inputs.items():
        b, s, q = pairs[k], shadow[k], row['question']
        assert len(plans[q]['response']['requests']) == 1
        lines = {f'line{i}': t for i, t in enumerate([row['result'], *row['context']], 1)}
        edges = b['edges'] if s['reused'] else s['edges']
        assert len(edges) == int(b['bound'])
        costs['B_tokens'] += b['arms']['B']['tokens']
        costs['B_checks'] += len(b['edges'])
        if not s['reused']:
            for e in edges:
                usage = e['calls'][0]['usage']
                costs['shadow_extra_tokens'] += usage['prompt'] + usage['completion']
                costs['shadow_extra_checks'] += 1
        decisions[k] = dict(B=b['arms']['B']['state'], **decide(q, lines, edges[0] if edges else None, s['state']))
    costs['S_R_U_W_tokens_each'] = costs['B_tokens'] + costs['shadow_extra_tokens']
    return decisions, costs, inputs


def historical(a):
    plans = {r['qid']: {p['request']: p for p in r['requirements']} for r in a.read('ef4a/shadow/history.json')}
    traces = {q: a.read(f'ef3b/run/L/traces/{q}.json') for q in plans}
    candidates = a.read('ef4b/run/matches.jsonl')
    rows = {}
    for idx, c in enumerate(candidates, 1):
        q, keys = c['qid'], c['ids']
        spans = traces[q]['spans']
        assert len({spans[i]['key'] for i in keys}) == 1 and len(keys) == len(set(keys))
        lines = {i: spans[i]['text'] for i in keys}
        for edge in c['edges']:
            rid = edge['request']
            assert [f['slot'] for f in edge['fields']] == plans[q][rid]['slots']
            w = decide(traces[q]['question'], lines, edge, edge['shadow'])
            rows[idx, rid] = w
    assert len(rows) == sum(len(c['edges']) for c in candidates) <= 500
    pool = a.read('ef4c/pool.json')
    choices = {}
    for q, d in pool.items():
        assert d['question'] == traces[q]['question'] and set(d['anchors'].values()) <= set(d['initial_sources'])
        anchors = {v: (sid, traces[q]['spans'][sid]['text']) for v, sid in d['anchors'].items()}
        choices[q] = {k: act(d['question'], d['initial'], anchors, literal=k == 'H') for k in ('H', 'W')}
    return candidates, rows, choices, pool


def transitions(rows, arm):
    return Counter(r['S'] + '→' + r[arm] for r in rows)


def score_primary(decisions, labels):
    assert labels.keys() == decisions.keys()
    rows = [dict(y=labels[k]['expected'], **r) for k, r in decisions.items()]
    stats = {}
    for arm in ('B', 'S', 'U', 'R', 'W'):
        cm = [[sum(r['y'] == y and r[arm] == z for r in rows) for z in ORDER] for y in ORDER]
        assert all(sum(row) == 12 for row in cm)
        stats[arm] = dict(matrix=cm, true_close=cm[0][0], false_close=cm[1][0] + cm[2][0],
                          decided=sum(r[arm] != OPEN for r in rows),
                          wins=sum(r[arm] == r['y'] != r['S'] for r in rows),
                          losses=sum(r['S'] == r['y'] != r[arm] for r in rows))
    w = stats['W']
    passed = (w['true_close'] >= 9 and not w['false_close'] and w['matrix'][1][1] >= 8
              and w['matrix'][2][1] <= 4 and not any(r['S'] == r['y'] == YES != r['W'] for r in rows))
    return dict(order=ORDER, arms=stats, eligible=sum(r['eligible'] for r in rows), gate=passed,
                changes={k: [labels[k]['focus'], labels[k]['expected'], r['S'], r['W']]
                         for k, r in decisions.items() if r['S'] != r['W']})


def controls(inputs, labels):
    # Scoring-only transformations. No archived model reply can be used on a new question.
    # Human wording interventions, not automatic new question plans. Preserve the endpoint.
    rewrites = {'direction': ('direction', 'Did the mean pain score decrease from baseline to day 14?'),
                'uncertainty': ('CI level', 'What was the reported confidence level and interval for the hazard ratio for relapse?')}
    pairs = {}
    for k, lab in labels.items():
        if lab['focus'] not in rewrites:
            continue
        name, variant = rewrites[lab['focus']]
        line = inputs[k]['result']
        def inspect(question):
            return next(w for w in probe(question, question, {'line1': line}) if w.field == name)
        fixed, free = inspect(inputs[k]['question']), inspect(variant)
        ok = (fixed.role == 'constraint' and free.role == 'answer' and fixed.state == lab['expected']
              and free.state == (OPEN if lab['expected'] == OPEN else YES))
        pairs[k] = dict(fixed=fixed, free=free, ok=ok)
    assert len(pairs) == 6
    # Adversarial scope checks: intended *local* statuses manually specified, not annotated study cases.
    traps = [('Did pain increase?', 'Fatigue rose; pain was not assessed.', OPEN),
             ('Did pain increase?', 'Fatigue rose; pain was unmeasured.', OPEN),
             ('At week 8?', 'In an 8-week trial the score was 2 at enrollment.', OPEN),
             ('What confidence level was used for change?', 'Baseline: 90% CI 1 to 2. Change: 3.', OPEN),
             ('At week 8?', 'Week 4: -0.4 (SE 0.1). Week 8: -0.4 (SE 0.2).', OPEN),
             ('Did the group with an increase improve?', 'Only the group with a decrease improved.', NO)]
    stress = []
    for q, text, target in traps:
        w, = probe(q, q, {'s': text})
        stress.append(dict(question=q, text=text, target=target, actual=w, ok=w.state == target))
    return dict(pairs=pairs, passed=all(p['ok'] for p in pairs.values()), scope_stress=stress)


# Predeclared manual mapping, for grading only. Index within each archived target list.
ALIGN = {'W17_EXT_01': [(1,), (2,), (3,), (4,)], 'W17_EXT_11': [(2, 3), (4,), (5,), (6,)],
         'EF2_EXT_03': [(1,), (3,), (2,), (4,)], 'EF2_EXT_06': [(1,), (3,), (2,), (4,)]}


def score_real(candidates, edges, audit):
    details, direct = {}, []
    arms = ('S', 'U', 'R', 'W')
    for q, reqs in ALIGN.items():
        for t, request_ids in zip(audit[q]['targets'], reqs, strict=True):
            versions = []
            for i, c in enumerate(candidates, 1):
                if c['qid'] != q or c['ids'][0] not in t['results']:
                    continue
                for rid in request_ids:
                    row = edges.get((i, rid))
                    v = dict(line=i, request=rid, methods=c['methods'], bound=c['bound'],
                             eligible=bool(row and row['eligible']), states={k: row[k] for k in arms} if row else None)
                    versions.append(v)
                    direct.append(v)
            usable = [v['states'] for v in versions if v['eligible']]
            collapsed = {k: next((s for s in (YES, OPEN, NO) if any(r[k] == s for r in usable)), None)
                         for k in arms}
            details[t['id']] = dict(visible=bool(t['results']), versions=versions, collapsed=collapsed)
    valid = [v['states'] for v in direct if v['eligible']]
    def counts(rows):
        return {k: Counter(r[k] or 'NA' for r in rows) for k in arms}
    closed = {f'{i}:{rid}': w for (i, rid), w in edges.items() if w['S'] == YES}
    return dict(candidates=len(candidates), bound=sum(c['bound'] for c in candidates),
                tokens=sum(c['tokens'] for c in candidates), edges=len(edges),
                incomplete=sum('incomplete' in r['reasons'] for r in edges.values()),
                eligible=sum(r['eligible'] for r in edges.values()),
                transitions={k: transitions(edges.values(), k) for k in ('R', 'W')},
                closed=closed, visible=sum(t['visible'] for t in details.values()),
                nominated=sum(bool(t['versions']) for t in details.values()),
                versions=len(direct), bound_direct=sum(v['bound'] for v in direct), eligible_direct=len(valid),
                method_weighted=sum(len(v['methods']) for v in direct), versions_by_state=counts(valid),
                unique_by_state=counts([t['collapsed'] for t in details.values()]),
                role_rescues=sum(v['S'] == NO and v['R'] == OPEN for v in valid),
                direct_changes={k: transitions(valid, k) for k in ('R', 'W')}, targets=details)


def grade_action(d, ref, name, stage):
    scenario = next((s for s in d['scenarios'] if s['name'] == name), None)
    stored = next((s for s in ref['scenarios'] if s['name'] == name), None)
    if not scenario or not stored or stage not in ('final', 'reread'):
        return None
    assert scenario['reread'] == stored['same'] and scenario['reranked'] == stored['opened']
    assert scenario['reopened'] == stored['reopened']
    papers = stored['same'] + (stored['opened'] if stage == 'final' else [])
    costs = stored['incremental_by_paper']
    raw, filtered = sum(costs[k] for k in papers), sum(costs[k] for k in papers if k not in stored['skipped'])
    if stage == 'final':
        assert (raw, filtered) == (stored['additional'], stored['additional_after'])
    new = set(stored[stage]['bundles']) - set(ref['first']['bundles'])
    return dict(scenario=name, stage=stage, papers=papers, raw=raw, filtered=filtered,
                direct=stored[stage]['direct'], groups=stored[stage]['bundles'], gained=sorted(new))


def score_actions(choices, pool, summaries):
    full = {}
    for q, d in pool.items():
        ref = summaries[q]
        assert ref['prior'] == d['anchors'] and ref['requirements'] == [x['requirement'] for x in d['initial']]
        names = {s['name'] for s in d['scenarios']}
        policies = {k: (k if k in names else 'observed', 'final') for k in ('observed', 'reopen_all', 'time_probe')}
        policies.update({k: r[:2] for k, r in choices[q].items()})
        row = {k: grade_action(d, ref, *p) for k, p in policies.items()}
        # Post-decision identifiability check only: upper envelope over recorded, allowed packages.
        possible = [row['observed']]
        if all(g['ids'] for g in d['initial']):
            possible += [grade_action(d, ref, name, stage) for name in sorted(names) if name[7:].isdigit()
                         and name.startswith('reopen_') for stage in ('final', 'reread')]
        row['envelope'] = min(possible, key=lambda x: (-len(x['groups']), x['filtered']))
        full[q] = row
    totals = {}
    for k in next(iter(full.values())):
        rows = [r[k] for r in full.values() if r[k]]
        totals[k] = dict(support=len(rows), triggered=sum(bool(r['papers']) for r in rows),
                         no_gain_reads=sum(bool(r['papers']) and not r['gained'] for r in rows),
                         **{key: sum(len(r[key]) for r in rows) for key in ('direct', 'groups')},
                         **{key: sum(r[key] for r in rows) for key in ('raw', 'filtered')})
    w, t, b = (totals[k] for k in ('W', 'time_probe', 'observed'))
    passed = (w['support'] == 4 and w['groups'] > b['groups'] and w['groups'] >= t['groups']
              and w['filtered'] <= t['filtered'] and (w['filtered'] < t['filtered'] or w['groups'] > t['groups'])
              and all(set(r[x]['groups']) <= set(r['W']['groups']) for x in ('observed', 'time_probe') for r in full.values()))
    return dict(totals=totals, rows=full, gate=passed,
                changed_vs_time=[q for q, r in full.items() if r['W'] and r['W']['papers'] != r['time_probe']['papers']])


def run(data):
    a = Archive(data)
    decisions, cost, inputs = primary(a)
    candidates, edges, choices, pool = historical(a)
    # All decisions exist before any scoring data are opened.
    labels = ids(a.read('ef4a/labels.jsonl'))
    main = score_primary(decisions, labels)
    role = controls(inputs, labels)
    real = score_real(candidates, edges, a.read('docs/results/ef4b/audit.json'))
    actions = score_actions(choices, pool, a.read('docs/results/ef4c/summary.json')['rows'])
    assert not a.hashes
    summary = dict(primary=main, cost=cost, real=real, actions=actions,
                   role_gate=bool(role['passed'] and real['role_rescues']), controls=role)
    # Traces are locators into immutable archives. Keep every changed real decision auditable.
    evidence = dict(controls=decisions, actions=choices,
                    real={f'{i}:{rid}': r for (i, rid), r in edges.items() if r['S'] != r['W'] or r['R'] != r['S']})
    return {'results.json': summary, 'witnesses.json': evidence}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data', type=Path, help='Read-only archive data/ directory')
    parser.add_argument('--check', action='store_true', help='Compare only; never overwrite')
    args = parser.parse_args()
    start = process_time()
    outputs = run(args.data)
    for name, value in outputs.items():
        text = json.dumps(value, default=asdict, ensure_ascii=False, indent=2 if name == 'results.json' else None) + '\n'
        path = HERE / name
        if args.check:
            if path.read_text() != text:
                raise ValueError(f'Drift in {name}')
        else:
            with path.open('x') as f:
                f.write(text)
        print(name, sha256(text.encode()).hexdigest())
    print(f'CPU seconds after imports: {process_time() - start:.4f}')
