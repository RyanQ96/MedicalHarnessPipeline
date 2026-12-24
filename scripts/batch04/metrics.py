"""Recompute performance from the local ledger. No answer text, prompts or votes needed."""
from collections import Counter
from hashlib import sha256
import json
import math

from .dispatch import QWEN, GPT, Ticket, check, encode, public_only


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def quantiles(values):
    ordered = sorted(values)
    return {name: ordered[math.ceil(p * len(ordered)) - 1] if ordered else None
            for name, p in [('p50_s', .50), ('p95_s', .95)]}


def summarize(meta, questions, events):
    ids = meta['ids']
    check([q['qid'] for q in questions] == ids and len(set(ids)) == len(ids), 'order_mismatch')
    valid = {q['qid'] for q in questions if not q['error']}
    models = {m: dict(attempts=0, dispatched=0, success=0, prompt=0, completion=0,
                      unknown_usage=0, peak=0, rejected=0) for m in (QWEN, GPT)}
    active, counts = Counter(), Counter()
    queues = {m: [] for m in models}
    pending = {}
    prev = 0
    for row in events:
        ticket = Ticket(**{k: row[k] for k in Ticket.__annotations__})
        q, m, i = ticket.qid, ticket.model, ticket.index
        check(ticket.batch == meta['batch'] and q in ids and m in models, 'unknown_binding')
        check(prev <= row['at'] <= meta['batch_wall_s'], 'clock_mismatch')
        prev = row['at']
        totals = models[m]
        if row['event'] == 'submit':
            check(i == sum(counts.values()) + 1 and ticket.ordinal == counts[q] + 1
                  and ticket.ordinal <= meta['limits']['budget'], 'bad_sequence')
            counts[q] += 1
            totals['attempts'] += 1
            pending[i] = [ticket, row['at'], None]
            continue
        check(i in pending and ticket == pending[i][0], 'ticket_mismatch')
        _, submit, dispatch = pending[i]
        if row['event'] == 'dispatch':
            check(dispatch is None, 'duplicate_dispatch')
            active[m] += 1
            check(active[m] <= meta['limits'][m], 'over_capacity')
            totals['peak'] = max(totals['peak'], active[m])
            totals['dispatched'] += 1
            pending[i][2] = row['at']
            queues[m].append(row['at'] - submit)
        else:
            check(row['event'] == 'finish', 'unknown_event')
            del pending[i]
            if row['error']:
                check(q not in valid, 'invalid_success')
            elif row.get('incomplete'):
                check(dispatch is not None and ticket.tag.startswith('fast_') and row['status'] == 200,
                      'invalid_partial')
                totals['incomplete'] = totals.get('incomplete', 0) + 1
            else:
                check(dispatch is not None and row['status'] == 200 and row['finish'] == 'stop'
                      and 'prompt' in row and 'completion' in row, 'missing_usage')
                totals['success'] += 1
            if dispatch is None:
                totals['rejected'] += 1
            else:
                active[m] -= 1
                totals['unknown_usage'] += int('prompt' not in row or 'completion' not in row)
                totals['prompt'] += row.get('prompt', 0)
                totals['completion'] += row.get('completion', 0)
    check(not pending and not any(active.values()), 'undrained')
    check(all(counts[q['qid']] == q['attempts'] for q in questions), 'attempt_mismatch')
    for m, totals in models.items():
        totals['success_rate'] = totals['success'] / totals['attempts'] if totals['attempts'] else None
        totals['queue'] = quantiles(queues[m])
        totals['queue_peak'] = meta['queue_peak'].get(m, 0)
    wall = meta['batch_wall_s']
    starts = [q['start_s'] for q in questions]
    done = [q['end_s'] for q in questions]
    cost = wall / len(valid) if valid else None
    measured = meta['mode'] == 'local_pair' and meta['external_start']
    clean = (not meta['fatal'] and len(valid) == len(ids) and all(counts[q] for q in ids)
             and all(not t['unknown_usage'] and t['success'] == t['attempts'] for t in models.values())
             and not any(q.get('incomplete') for q in questions))
    delivery = [q['delivered_s'] - q['submitted_s'] for q in questions if 'delivered_s' in q]
    return dict(batch=meta['batch'], mode=meta['mode'], batch_wall_s=wall,
                scope='batch_screen_only', clean=clean, submit_to_delivery=quantiles(delivery),
                submit_to_start=quantiles([q['start_s'] - q['submitted_s'] for q in questions if 'submitted_s' in q]),
                includes_service_start=meta['external_start'], startup_s=min(starts),
                external_cold_start_s=meta['pre_runner_s'] if meta['external_start'] else None,
                runner_startup_s=min(starts) - meta['pre_runner_s'],
                pre_runner_s=meta['pre_runner_s'], admission_s=max(starts) - min(starts),
                drain_s=max(done) - max(starts), export_and_close_s=wall - max(done),
                admission=meta.get('admission'),
                incomplete_questions=sum(bool(q.get('incomplete')) for q in questions),
                questions=len(ids), valid=len(valid), failed=len(ids) - len(valid),
                success_rate=len(valid) / len(ids), amortized_s=cost, fatal=meta['fatal'],
                latency=quantiles([q['end_s'] - q['start_s'] for q in questions]),
                valid_latency=quantiles([q['end_s'] - q['start_s'] for q in questions if not q['error']]),
                models=models, within_60s=bool(clean and cost is not None and cost <= 60) if measured else None)


def _file_hash(path):
    try:
        return digest(path) if path.is_file() and not path.is_symlink() else None
    except OSError:
        return None


def _public_index(out, meta):
    """Derive identity only from the dispatch ledger, never from stage similarity."""
    directory = out / 'public'
    dispatched, finished = set(), {}
    with (out / 'requests.jsonl').open() as f:
        for line in f:
            r = json.loads(line)
            if r['event'] == 'dispatch':
                dispatched.add(r['index'])
            if r['event'] == 'finish':
                finished[r['index']] = r
    entries = []
    for i, r in sorted(finished.items()):
        fields = {k: r[k] for k in Ticket.__annotations__}
        ticket = Ticket(**fields)
        request_known = _file_hash(directory / f'{i:05d}.request') == ticket.request_sha256
        value_sha = _file_hash(directory / f'{i:05d}.json')
        usage_known = all(type(r.get(k)) is int and r[k] >= 0 for k in ('prompt', 'completion'))
        replayable = bool(i in dispatched and request_known and value_sha and usage_known
                          and r.get('status') == 200 and r.get('finish') == 'stop'
                          and not r['error'] and not r.get('incomplete'))
        entries.append(dict(fields, ticket=ticket.key, dispatched=i in dispatched, request_known=request_known,
                            value_sha256=value_sha, usage_known=usage_known, replayable=replayable))
    traces = []
    for qid in meta['ids']:
        path = out / 'traces' / f'{qid}.json'
        try:
            data = path.read_bytes()
            trace = json.loads(data)
            check(trace['qid'] == qid, 'foreign_trace')
            known = trace.get('state_known', True) is True
            checksum = sha256(data).hexdigest()
        except (OSError, ValueError, KeyError, TypeError):
            known, checksum = False, None
        traces.append(dict(qid=qid, sha256=checksum, state_known=known))
    return dict(version=1, batch=meta['batch'], tickets=entries, traces=traces)


def seal_public(out, meta):
    """Called before the wall clock stops; the four baseline digests stay unchanged."""
    index = _public_index(out, meta)
    path = out / 'public/index.json'
    with path.open('xb') as f:
        f.write((encode(index) + '\n').encode())
    rows = index['tickets']
    missing = dict(unknown_requests=sum(not r['request_known'] for r in rows),
                   unknown_values=sum(not r['value_sha256'] for r in rows),
                   unknown_usage=sum(not r['usage_known'] for r in rows),
                   unknown_traces=sum(not t['state_known'] for t in index['traces']))
    return dict(version=1, index_sha256=digest(path), tickets=len(rows), **missing,
                complete=not any(missing.values()))


def public_calls(out, qid, *, batch_sha256=None):
    """Offline only. Verify the sealed files, then return one question in ordinal order.

    Pin batch_sha256 to an independently accepted digest for external verification.
    Unknowns remain None. No response envelope or network client is required.
    """
    raw_meta = (out / 'batch.json').read_bytes()
    check(batch_sha256 is None or sha256(raw_meta).hexdigest() == batch_sha256, 'batch_mismatch')
    meta = json.loads(raw_meta)
    check(qid in meta['ids'], 'unknown_question')
    replay(out)
    root = out / 'public'
    index_data = (root / 'index.json').read_bytes()
    check(sha256(index_data).hexdigest() == meta['public']['index_sha256'], 'public_index_mismatch')
    index = json.loads(index_data)
    check(index == _public_index(out, meta), 'public_artifact_mismatch')
    with (out / 'requests.jsonl').open() as f:
        finished = {r['index']: r for r in map(json.loads, f) if r['event'] == 'finish' and r['qid'] == qid}
    rows = []
    for entry in index['tickets']:
        if entry['qid'] != qid:
            continue
        i = entry['index']
        raw = value = None
        if entry['request_known']:
            raw = (root / f'{i:05d}.request').read_bytes()
            check(sha256(raw).hexdigest() == entry['request_sha256'], 'request_mismatch')
        if entry['value_sha256']:
            data = (root / f'{i:05d}.json').read_bytes()
            check(sha256(data).hexdigest() == entry['value_sha256'], 'value_mismatch')
            value = json.loads(data)
            check(isinstance(value, (dict, list)) and public_only(value), 'non_public_value')
        finish = finished[i]
        rows.append(dict(entry, raw=raw, value=value, prompt=finish.get('prompt'),
                         completion=finish.get('completion'), finish=finish.get('finish'), error=finish['error']))
    return sorted(rows, key=lambda r: r['ordinal'])


def frozen_prefix(out, qid, through='write', *, batch_sha256=None):
    """Strict Fast backend for the original prefix. Never invoke or fall through to a live model."""
    rows = public_calls(out, qid, batch_sha256=batch_sha256)
    stops = [n for n, row in enumerate(rows, 1) if row['tag'] == 'fast_' + through]
    check(len(stops) == 1 and all(r['replayable'] for r in rows[:stops[0]]), 'incomplete_prefix')
    remaining = iter(rows[:stops[0]])
    failed = False

    def backend(stage, raw):
        nonlocal failed
        row = next(remaining, None)
        failed = failed or row is None or row['tag'] != 'fast_' + stage or row['raw'] != raw
        check(not failed, 'prefix_mismatch')
        return {k: row[k] for k in ('prompt', 'completion', 'finish', 'value')}
    return backend


def replay(out):
    meta = json.loads((out / 'batch.json').read_bytes())
    for name in ('questions.jsonl', 'requests.jsonl', 'answers.jsonl', 'errors.jsonl'):
        check(digest(out / name) == meta['digests'][name], 'artifact_mismatch')
    with (out / 'questions.jsonl').open() as f:
        questions = [json.loads(line) for line in f]
    with (out / 'requests.jsonl').open() as f:
        return summarize(meta, questions, map(json.loads, f))
