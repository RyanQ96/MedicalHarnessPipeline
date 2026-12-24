"""Recompute performance from the local ledger. No answer text, prompts or votes needed."""
from collections import Counter
from hashlib import sha256
import json
import math

from .dispatch import QWEN, GPT, Ticket, check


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


def replay(out):
    meta = json.loads((out / 'batch.json').read_bytes())
    for name in ('questions.jsonl', 'requests.jsonl', 'answers.jsonl', 'errors.jsonl'):
        check(digest(out / name) == meta['digests'][name], 'artifact_mismatch')
    with (out / 'questions.jsonl').open() as f:
        questions = [json.loads(line) for line in f]
    with (out / 'requests.jsonl').open() as f:
        return summarize(meta, questions, map(json.loads, f))
