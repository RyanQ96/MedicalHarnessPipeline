"""Audit a completed proof directory. Stdout JSON only; no model or service dependencies.

Times are seconds relative to the first upstream start, not process start. Trace order
can differ from dispatch order. Never inspect requests, responses or evidence.
"""

import argparse
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from itertools import groupby
from pathlib import Path
from statistics import median


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


@dataclass(frozen=True)
class Call:
    source: str
    event: int
    stage: str
    model: str
    prompt: int
    completion: int
    start: float
    end: float
    usage_s: float


def load(root, checked_path, sha):
    report, checked = read(root / 'report.json'), read(checked_path)
    qid = report['qid']
    require(qid == checked['qid'] and re.fullmatch(r'[\w-]+', qid), 'qid mismatch')
    raw = (root / 'run' / 'traces' / f'{qid}.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest() == sha == report['trace_sha'] == checked['trace_sha'],
            'trace digest mismatch')
    events = json.loads(raw)['events']
    require(Counter(e['stage'] for e in events) == report['stages'], 'stage mismatch')
    # Meter rows have no model. Join them only to full_writer_* events, never by order.
    pending = {}
    for i, event in enumerate(events, 1):
        if not (usage := event.get('usage')):
            continue
        stage = event['stage']
        key = (None if stage.startswith('full_writer_') else usage['model'],
               usage['prompt'], usage['completion'])
        require(key not in pending, 'ambiguous usage fingerprint; cannot assign stage')
        pending[key] = (i, stage, usage)

    calls = []

    def add(path, row, start, duration):
        key = (row.get('model'), row['prompt'], row['completion'])
        require(key in pending, f'unmatched usage: {path.name}')
        i, stage, usage = pending.pop(key)
        require(row['status'] == 200 and row['finish'] == usage.get('finish', 'stop') == 'stop',
                f'incomplete request: {path.name}')
        require(math.isfinite(start) and math.isfinite(duration) and duration > 0
                and math.isfinite(usage['seconds']) and usage['seconds'] > 0,
                f'invalid timing: {path.name}')
        calls.append(Call(path.name, i, stage, usage['model'], *key[1:], start,
                          start + duration, usage['seconds']))

    upstream = root / 'upstream'
    starts = upstream / 'starts'
    pattern = '[0-9]' * 5 + '.json'
    names = sorted(p.name for p in upstream.glob(pattern))
    require(names == sorted(p.name for p in starts.glob(pattern)), 'unpaired upstream starts')
    for n, name in enumerate(names, 1):
        row, begin = read(upstream / name), read(starts / name)
        require(name == f'{n:05d}.json' and row['index'] == n
                and all(row[k] == begin[k] for k in ('start', 'model', 'index', 'ordinal')),
                f'start mismatch: {name}')
        add(upstream / name, row, begin['start'], row['elapsed'])
    meters = sorted(root.glob('writer-*.meter'))
    require(len(meters) == report['writer_attempts'], 'missing writer meters')
    for path in meters:
        row = read(path)
        add(path, row, row['time'], row['seconds'])
    calls.sort(key=lambda c: c.start)
    count = len(calls)
    require(not pending and count == report['posts'] == checked['request_count'] and count,
            'incomplete coverage')
    require(not report['non_200'] and not report['usage_unknown'] and not checked['event_errors']
            and report['finish'] == checked['finishes'] == {'stop': count}, 'run not clean')
    totals = defaultdict(Counter)
    for c in calls:
        totals[c.model].update(n=1, prompt=c.prompt, completion=c.completion)
    require(dict(totals) == checked['token_totals']
            and Counter(c.model for c in calls) == report['by_model']
            and all(sum(t[k] for t in totals.values()) == report[k] for k in ('prompt', 'completion')),
            'token or model mismatch')
    require(report['seconds'] == checked['seconds'] >= report['trace_seconds']
            >= max(c.end for c in calls) - calls[0].start, 'wall mismatch')
    meta = dict(qid=qid, sha256=sha, upstream=len(names), meters=len(meters), tokens=totals,
                wall_s=report['seconds'], trace_wall_s=report['trace_seconds'],
                cold_wall_s=checked['single_question_incl_services'], boot_s=checked['boot_seconds'],
                first_start_unix=calls[0].start,
                trace_stage_sum_s=sum(e['seconds'] for e in events),
                non_call_stage_sum_s=sum(e['seconds'] for e in events if not e.get('usage')))
    return calls, meta


def timeline(calls):
    """Integrate half-open intervals, including gaps. No assumed scheduling model."""
    changes = Counter()
    for c in calls:
        changes[c.start] += 1
        changes[c.end] -= 1
    last = min(changes)
    depth = 0
    histogram = Counter()
    for t, delta in sorted(changes.items()):
        if t > last:
            histogram[depth] += t - last
        last, depth = t, depth + delta
    union = sum(t for d, t in histogram.items() if d)
    elapsed = sum(c.end - c.start for c in calls)
    return dict(n=len(calls), prompt=sum(c.prompt for c in calls),
                completion=sum(c.completion for c in calls),
                usage_sum_s=sum(c.usage_s for c in calls), elapsed_sum_s=elapsed,
                span_s=max(changes) - min(changes), union_s=union, gaps_s=histogram[0],
                multi_s=union - histogram[1], excess_s=elapsed - union,
                depth_s=histogram, peak=max(histogram))


def grouped(calls, attr, union):
    groups = defaultdict(list)
    for c in calls:
        groups[getattr(c, attr)].append(c)
    result = {}
    for name, group in groups.items():
        rest = [c for c in calls if getattr(c, attr) != name]
        result[name] = timeline(group)
        result[name]['exclusive_s'] = union - (timeline(rest)['union_s'] if rest else 0)
    return result


def proxies(calls, origin):
    """Split [start,end) at latest prior end on this model, clipping nested calls."""
    frontier = defaultdict(lambda: -math.inf)
    rows, stats = [], {}
    for c in calls:
        last = frontier[c.model]
        cut = min(c.end, max(last, c.start))
        frontier[c.model] = max(c.end, last)
        rows.append(dict(asdict(c), start=c.start - origin, end=c.end - origin,
                         elapsed_s=c.end - c.start, prior_overlap_s=cut - c.start,
                         added_union_s=c.end - cut, overtook_prior=c.end < last))
    for model in frontier:
        own = [r for r in rows if r['model'] == model]
        overlaps = [r['prior_overlap_s'] for r in own if r['prior_overlap_s'] > 0]
        stats[model] = dict(arrived_behind=len(overlaps), prior_overlap_sum_s=sum(overlaps),
                            median_if_behind_s=median(overlaps) if overlaps else None,
                            overtakes=sum(r['overtook_prior'] for r in own))
        for behind in (False, True):
            # Descriptive cross-check, not decode speed. Short outputs amplify fixed costs.
            cohort = [r for r in own if bool(r['prior_overlap_s']) == behind and r['completion'] >= 70]
            stats[model]['behind' if behind else 'clear'] = dict(
                n_ge70=len(cohort), median_added_s_per_completion=median(
                    r['added_union_s'] / r['completion'] for r in cohort) if cohort else None)
    return rows, stats


def replay(wave, lanes, stretch, window=3):
    """Toy FIFO replay: preserve dispatch slack after a rolling window frees up.

    Marginal union is a *hypothetical* serialized cost. Simulate several slowdowns
    rather than assuming parallel workers preserve that cost. No cross-wave overlap.
    """
    free = [0.0] * lanes
    ends = []
    release = 0.0
    origin = wave[0]['start']
    for i, r in enumerate(wave):
        require(not r['overtook_prior'] and r['added_union_s'] > 0, 'not FIFO-compatible')
        old_gate = wave[i - 1]['start'] if i else origin
        if i >= window:
            old_gate = max(old_gate, wave[i - window]['end'])
            release = max(release, ends[i - window])
        slack = r['start'] - old_gate
        require(slack >= 0, 'incompatible dispatch window')
        release += slack
        lane = free.index(min(free))
        free[lane] = max(release, free[lane]) + stretch * r['added_union_s']
        ends.append(free[lane])
    return max(ends)


def experiment(rows, wall, stretches):
    waves = [list(g) for stage, g in groupby(rows, key=lambda r: r['stage']) if stage == 'study_map']
    if not waves:
        return None
    for wave in waves:
        start, end = wave[0]['start'], max(r['end'] for r in wave)
        if len({r['model'] for r in wave}) != 1 or any(
                r['stage'] != 'study_map' and r['start'] < end and r['end'] > start for r in rows):
            return {'skipped': 'mixed or overlapping waves'}
    try:
        base = [replay(w, 1, 1) for w in waves]
        require(all(math.isclose(t, max(r['end'] for r in w) - w[0]['start'], abs_tol=1e-6)
                    for t, w in zip(base, waves)), 'one-lane reconstruction failed')
    except ValueError as exc:
        return {'skipped': str(exc)}
    costs = [[r['added_union_s'] for r in w] for w in waves]
    floor = sum(max(max(c), sum(c) / 2) for c in costs)
    scenarios = []
    for stretch in stretches:
        require(math.isfinite(stretch) and stretch >= 1, 'stretch must be finite and >= 1')
        seconds = sum(replay(w, 2, stretch) for w in waves)
        saving = sum(base) - seconds
        scenarios.append(dict(stretch=stretch, map_s=seconds, saved_s=saving, wall_s=wall - saving))
    return dict(assumptions='FIFO marginal costs, window=3, independent lanes, unchanged non-map time',
                wave_counts=list(map(len, waves)), one_lane_reconstruction_s=base,
                two_lane_no_faster_jobs_floor_s=floor, scenarios=scenarios)


def writer_suffix(calls, wall):
    """Only a timing budget: no claim that a compatible checkpoint exists."""
    writer = [c for c in calls if c.stage.startswith('full_writer_')]
    if not writer or calls[-len(writer):] != writer or any(
            c.end > writer[0].start for c in calls[:-len(writer)]):
        return None
    span = timeline(writer)['span_s']
    prefix = writer[0].start - calls[0].start
    return dict(calls=len(writer), observed_meter_span_s=span, observed_prefix_span_s=prefix,
                assumptions='Identical frozen prefix; unchanged suffix and all outside-span time; zero resume cost',
                hypothetical_wall_s=wall - prefix)


def analyze(calls, meta, stretches):
    all_calls = timeline(calls)
    models = grouped(calls, 'model', all_calls['union_s'])
    stages = grouped(calls, 'stage', all_calls['union_s'])
    rows, proxy = proxies(calls, meta['first_start_unix'])
    return dict(observed=dict(run=meta, overall=all_calls, models=models, stages=stages,
                              wall_outside_calls_s=meta['wall_s'] - all_calls['union_s'],
                              cross_model_excess_s=sum(x['union_s'] for x in models.values())
                              - all_calls['union_s']),
                timeline=rows, same_model_overlap_proxy=proxy,
                hypothetical_writer_resume=writer_suffix(calls, meta['wall_s']),
                hypothetical_study_map=experiment(rows, meta['wall_s'], stretches))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('checked', type=Path)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--stretch', nargs='+', type=float, default=[1, 1.25, 1.5, 2])
    args = parser.parse_args()
    print(json.dumps(analyze(*load(args.root, args.checked, args.sha256), args.stretch),
                     allow_nan=False, indent=2))
