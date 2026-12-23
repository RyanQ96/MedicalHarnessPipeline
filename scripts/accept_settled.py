"""Read one immutable fresh-five question. Standard library only; never run the producer."""

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys


COMMIT = 'd38f0e981496f1117f718b63b92f56e47e022830'
# A1 manifest config + the sole change specified by fresh_five_01.py, sorted JSON.
CONFIG = 'a5e47a86272baed7e16faf34cdcefec8a906e9abafd90d9504317e11a9ca46be'
FIVE = ('W16_EXT_03', 'W14_EXT_11', 'W17_EXT_07', 'W12_EXT_15', 'W17_EXT_11')
QWEN, GPT = 'Qwen/Qwen3.5-35B-A3B', 'openai/gpt-oss-20b'
PORTS = {QWEN: 32571, GPT: 32572}
STEPS = ('write', 'complete', 'local', 'whole')


def check(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def parse(data):
    def unique(pairs):
        result = dict(pairs)
        check(len(result) == len(pairs), 'duplicate JSON key')
        return result

    def number(s):
        x = float(s)
        check(math.isfinite(x), 'nonfinite JSON value')
        return x

    return json.loads(data, object_pairs_hook=unique, parse_float=number, parse_constant=number)


def regular(path):
    check(stat.S_ISREG(path.lstat().st_mode), f'not a regular file: {path.name}')
    return path.read_bytes()


def directory(path):
    check(stat.S_ISDIR(path.lstat().st_mode), f'not a real directory: {path.name}')
    return path


def seconds(value, label, positive=False):
    check(type(value) in (float, int) and math.isfinite(value) and value >= 0
          and (not positive or value > 0), f'invalid seconds: {label}')
    return value


def usage(row, label):
    for field in ('prompt', 'completion'):
        check(type(row[field]) is int and row[field] > 0, f'{label}: unknown/invalid {field}')
    check(row['model'] in PORTS, f'{label}: model')
    return row['model'], row['prompt'], row['completion']


def upstream(root, qid, question, events, review):
    up = directory(root / 'upstream')
    starts, requests, receipts = (directory(up / k) for k in ('starts', 'requests', 'receipts'))
    names = {p.name for p in starts.iterdir()}
    n = len(names)
    check(1 <= n <= 200 and names == {f'{i:05}.json' for i in range(1, n + 1)}, 'start sequence')
    check({p.name for p in up.iterdir()} == names | {'starts', 'requests', 'receipts'},
          'upstream meter inventory or fatal')
    check({p.name for p in receipts.iterdir()} == names, 'receipt inventory')
    check({p.name for p in requests.iterdir()} == {x[:-5] + '.request' for x in names},
          'request inventory')
    rows, replies = [], Counter()
    for i, name in enumerate(sorted(names), 1):
        start, m, r = (parse(regular(folder / name)) for folder in (starts, up, receipts))
        body = regular(requests / f'{i:05}.request')
        req = parse(body)
        key = usage(m, name)
        expected = dict(index=i, ordinal=i, qid=qid, model=req['model'], port=PORTS[m['model']],
                        request=sha(body), start=seconds(m['start'], name, True))
        check(canonical(start) == canonical(expected) == canonical({k: m[k] for k in expected}),
              f'{name}: start/request/meter')
        common = ('index', 'request', 'model', 'finish', 'prompt', 'completion', 'status', 'error')
        check(canonical({k: r[k] for k in common}) == canonical({k: m[k] for k in common}),
              f'{name}: receipt mismatch')
        check(m['error'] is None and m['status'] == 200 and m['finish'] == 'stop', f'{name}: transport')
        seconds(m['elapsed'], name, True)
        check(type(req['max_tokens']) is int and m['completion'] <= req['max_tokens']
              and isinstance(req['messages'], list) and req['messages'], f'{name}: request fields')
        if i == 1:
            check(question in '\n'.join(x['content'] for x in req['messages'] if x['role'] == 'user')
                  and key == usage(events[0]['usage'], 'plan'), 'first request/plan binding')
        try:
            check(isinstance(r['content'], str), 'not text')
            replies[key, canonical(parse(r['content']))] += 1
        except ValueError:
            review.append(f'{name}: receipt content not JSON')
        rows.append(m)

    # Multiple upstream workers may finish in a different order. Never zip calls to events.
    keys = Counter(usage(m, 'meter') for m in rows)
    seen, matched = Counter(), 0
    for e in events:
        u = e['usage']
        if u is None:
            continue
        k = usage(u, e['stage'])
        check(u['finish'] == 'stop', f"{e['stage']}: finish")
        seen[k] += 1
        value = e.get('response') if e['stage'] != 'plan' else e['plan']
        if value is not None and not e.get('error'):
            pair = k, canonical(value)
            if replies[pair]:
                replies[pair] -= 1
                matched += 1
            else:
                review.append(f"{e['stage']}: receipt content not directly matched (normalization?)")
    check(seen == keys, 'upstream trace usage multiset')
    return rows, dict(content_matches=matched, usage_collision_groups=sum(v > 1 for v in keys.values()))


def writer(root, calls, events, answer, review):
    final = events[-1]
    n = len(calls)
    check(isinstance(calls, list) and n <= 4 and type(final['attempts']) is int
          and final['attempts'] == n and not final.get('error'), 'writer attempts/error')
    files = {p.name for p in root.iterdir() if p.suffix in ('.start', '.meter')}
    check(files == {f'{i}.{ext}' for i in range(n) for ext in ('start', 'meter')}, 'writer inventory')
    steps = [e for e in events if e['stage'].startswith('full_writer_')]
    check([e['stage'] for e in steps] == ['full_writer_' + k for k in STEPS[:n]]
          and steps == events[-1-n:-1], 'writer event sequence')
    for i, (entry, e) in enumerate(zip(calls, steps, strict=True)):
        start = regular(root / f'{i}.start')
        receipt = regular(root / f'{i}.meter')
        m = parse(receipt)
        check(canonical(entry) == canonical(dict(m, receipt=sha(receipt)))
              and 'receipt' not in m, f'writer {i}: settled receipt')
        check(re.fullmatch('[0-9a-f]{64}', e['request_sha256']) and e['valid'] is True
              and not e.get('error'), f'writer {i}: invalid event')
        expected = dict(step=STEPS[i], request=e['request_sha256'], model=QWEN if i < 2 else GPT,
                        at=seconds(m['at'], 'writer start', True), reserved=2048 if i < 2 else 3072)
        check(canonical(parse(start)) == canonical(expected) == canonical({k: m[k] for k in expected})
              and m['start'] == sha(start), f'writer {i}: start/request')
        check(m['finish'] == 'stop' and m['status'] == 200 and not m.get('error')
              and usage(m, 'writer') == usage(e['usage'], 'writer event')
              and m['completion'] <= m['reserved'] and e['usage'].get('finish', 'stop') == 'stop',
              f'writer {i}: transport/usage')
        seconds(m['seconds'], 'writer receipt')

    fallback, reason, original = final['fallback'], final['reason'], final['original']
    check(type(fallback) is bool and isinstance(original, list) and isinstance(reason, str) and reason,
          'writer outcome fields')
    if fallback:
        check(reason != 'delivered' and answer == original, 'fallback did not restore original')
        if final.get('admitted') not in (None, [], original):
            review.append('writer fallback: admitted differs from restored output')
        outcome = 'fallback_original' if answer else 'fallback_empty'
    else:
        check(n == 4 and final['status'] == 'global_checked' and reason == 'delivered',
              'unsupported non-fallback writer outcome')
        cand, kept, indices = final['candidate'], final['kept'], final['final_indices']
        check(len(cand) == len(final['flags']) and isinstance(indices, list) and indices
              and all(type(i) is int and 1 <= i <= len(cand) for i in kept + indices)
              and len(set(kept)) == len(kept) and len(set(indices)) == len(indices)
              and set(indices) <= set(kept) and not any(final['flags'][i-1] for i in kept),
              'writer admission indices')
        check(answer == final['admitted'] == [cand[i-1] for i in indices], 'writer admitted answer')
        check([r['spans'] for r in final['first_draft']] == [r['spans'] for r in cand]
              and all(s in final['aliases'].values() for r in cand for s in r['spans']),
              'writer evidence changed')
        outcome = 'delivered_changed' if answer != original else 'delivered_unchanged'
    return dict(outcome=outcome, fallback=fallback, reason=reason, status=final.get('status'),
                attempts=n, steps=list(STEPS[:n]), original_sentences=len(original),
                final_indices=final.get('final_indices'), text_changed=(
                    [r['text'] for r in answer] != [r['text'] for r in original]))


def citation(doc, rid, texts):
    record = ', '.join(f'{k.upper()}: {doc[k]}' for k in ('pmid', 'pmcid') if doc.get(k))
    check(record, 'missing PMID/PMCID')
    authors = doc.get('authors') or []
    names = ', '.join(authors[:3]) + (', et al' if len(authors) > 3 else '')
    parts = [names, doc.get('title'), doc.get('journal'), doc.get('year'), record]
    line = f'[{rid}] ' + ' '.join(str(x).rstrip('.') + '.' for x in parts if x)
    return dict(reference_id=rid, record_id=record, ref_excerpt=' ... '.join(texts)), line


def rebuild(t, config):
    ids, excerpts, sentences, body, locations = {}, {}, [], [], Counter()
    for index, row in enumerate(t['answer'], 1):
        text = row['text']
        check(text.strip() and isinstance(row['spans'], list) and row['spans'], 'uncited/blank sentence')
        refs = []
        for sid in row['spans']:
            sp = t['spans'][sid]
            key, quote, view = sp['key'], sp['text'], sp['view']
            doc = t['docs'][key]
            check(sp['id'] == sid and doc['key'] == key and quote.strip(), f'span identity {sid}')
            if view in ('title', 'abstract'):
                source = doc[view]
            else:
                check(view == 'fulltext', f'unknown citation view {view}')
                source = doc['passages'][sid.rsplit('.s', 1)[0]]['text']
            check(quote in source, f'non-verbatim {sid}')
            locations[view] += 1
            rid = ids.setdefault(key, str(len(ids) + 1))
            if rid not in refs:
                refs.append(rid)
            excerpts.setdefault(key, {})[quote] = None
        sentences.append({f'sentence{index}': dict(text=text, supported_citations=refs)})
        end = text[-1] if text[-1] in '.!?' else ''
        body.append((text[:-1] if end else text) + ' [' + ', '.join(refs) + ']' + end)
    references, lines = [], []
    for key, rid in ids.items():
        ref, line = citation(t['docs'][key], rid, excerpts[key])
        references.append(ref)
        lines.append(line)
    metadata = dict(info_need_id=t['qid'], info_need=t['question'], team_id=config['team_id'],
                    submission_id=config['submission_id'])
    response = ' '.join(body) + '\nReferences\n' + '\n'.join(lines) if lines else ''
    return dict(metadata=metadata, response_str=response, sentences=sentences,
                references=references), dict(locations)


def stages(t, prefix, lock, review):
    events = t['events']
    seq = [e['stage'] for e in events]
    counts = Counter(seq)
    required = ('plan', 'retrieve', 'select', 'compose', 'expand', 'scope_selection', 'scope_pool',
                'scope_merge', 'full_writer')
    cursor = iter(seq)
    check(all(k in cursor for k in required) and seq[0] == 'plan' and seq[-1] == 'full_writer'
          and all(counts[k] == 1 for k in ('plan', 'scope_selection', 'scope_pool', 'scope_merge',
                                           'full_writer')), 'missing/reordered/duplicate stage')
    check(not any(e.get('replay') for e in events) and events[0]['plan'] == t['plan'], 'plan or replay')
    # The fresh launcher allows branches. Check order when present, but do not force
    # A1's number of searches, claim checks, studies or reconsideration calls.
    stage_path = ['expand', 'report_read', 'study_map', 'scope_selection', 'scope_pool',
                  'scope_merge', 'reconsider_action', 'full_writer']
    observed = [seq.index(k) for k in stage_path if counts[k]]
    check(observed == sorted(observed), 'stage order')
    for name in ('compose', 'expand'):
        if not any(e['usage'] is not None for e in events if e['stage'] == name):
            review.append(f'{name}: no metered call observed')
    for name in ('report_read', 'study_map', 'reconsider_action'):
        if not counts[name]:
            review.append(f'{name}: not observed; verify branch')
    errors = Counter(e['stage'] for e in events if e.get('error'))
    check(canonical(errors) == canonical(lock['errors']), 'event error summary')
    if errors:
        review.append('trace contains stage errors')
    rounds = [e for e in events if e['stage'] == 'retrieve']
    check(rounds[0]['tag'] == 'initial' and t['rounds'] == [dict(tag=e['tag'], queries=e['queries'])
                                                            for e in rounds], 'retrieval rounds')
    for i, e in enumerate(rounds):
        check(e['round'] == i, 'round index')
        if 'rerank' in e:
            r = e['rerank']
            check(len(r['keys']) == len(r['logits']) and all(math.isfinite(x) for x in r['logits']),
                  'rerank logits')
    at = seq.index('scope_pool')
    pool, merge = events[at], events[seq.index('scope_merge')]
    check('complementary' in events[seq.index('scope_selection')] and prefix['events'] == at + 1
          and prefix['pool'] == pool['eligible'] and prefix['view'] == merge['view'] == 'G'
          and all(isinstance(prefix[k], list) for k in ('nodes', 'answer', 'evidence', 'done')),
          'pre-merge boundary')
    withheld = merge.get('withheld_fills')
    check(isinstance(merge.get('withheld_fills', []), list) and type(merge['fallback']) is bool
          and merge['fallback'] is lock['scope_fallback'] and merge['selected'] == lock['selected']
          and lock['withheld'] == merge.get('withheld_fills', []), 'scope summary')
    check(all(k in pool['candidates'] for k in pool['eligible']), 'unknown eligible candidate')
    after = events[seq.index('scope_merge') + 1:-1]
    actions = [e.get('action') for e in after if e['stage'] == 'reconsider_action']
    if 'answer' not in merge:
        review.append('scope_merge: no answer to cross-check')
    elif not actions or actions == ['STOP']:
        check(merge['answer'] == events[-1]['original'], 'scope to writer handoff')
    scope = dict(fallback=merge['fallback'], selected=merge['selected'], guard_enabled=True,
                 reconsider_actions=actions, withholding_recorded=bool(withheld),
                 withheld_fills=withheld, guard_triggered=None if withheld is None else bool(withheld))
    return dict(counts=dict(counts), errors=dict(errors), rounds=[e['tag'] for e in rounds],
                fallbacks=[dict(stage=e['stage'], reason=e.get('reason')) for e in events if e.get('fallback')],
                exceptions=[dict(stage=e['stage'], error=e['error']) for e in events if e.get('error')]), scope


def costs(rows, t, mf, lock):
    elapsed = seconds(lock['elapsed'], 'settled elapsed', True)
    run_seconds = seconds(mf['seconds'], 'manifest', True)
    check(run_seconds <= elapsed + 0.01, 'manifest exceeds latency')
    total = {k: sum(m[k] for m in rows) for k in ('prompt', 'completion')}
    c = t['cost']
    check(type(lock['posts']) is int and len(rows) == lock['posts'] == c['llm_calls']
          and canonical(total) == canonical(lock['usage'])
          and all(type(c[k + '_tokens']) is int and c[k + '_tokens'] == v for k, v in total.items()),
          'usage totals (trace/settlement/meters)')
    for field, records in [('seconds', t['events']), ('llm_seconds', [e['usage'] for e in t['events']
                                                                   if e['usage'] is not None])]:
        summed = math.fsum(seconds(e['seconds'], field) for e in records)
        check(abs(seconds(c[field], field) - summed) <= 0.00501, f'trace {field} sum')
    # Starts are wall-clock timestamps; elapsed durations may overlap upstream.
    # Only the outer envelope is comparable to the monotonic question timer.
    def start(r):
        return r['at'] if 'step' in r else r['start']

    def duration(r):
        return r['seconds'] if 'step' in r else r['elapsed']

    envelope = max(start(r) + duration(r) for r in rows) - min(map(start, rows))
    check(envelope <= elapsed + 0.01, 'request envelope exceeds latency')
    previous = max(start(r) + duration(r) for r in rows if 'step' not in r)
    for r in lock['writer']:
        check(r['at'] + 0.01 >= previous, 'overlapping writer steps')
        previous = r['at'] + r['seconds']
    by_model = {}
    for model in PORTS:
        model_rows = [r for r in rows if r['model'] == model]
        by_model[model] = dict(posts=len(model_rows), **{k: sum(r[k] for r in model_rows) for k in total},
                               transport_seconds_sum=round(math.fsum(map(duration, model_rows)), 3))
    return dict(latency_seconds=elapsed, manifest_seconds=run_seconds, trace_cost=c,
                request_envelope_seconds=round(envelope, 3), posts=len(rows), usage=total,
                by_model=by_model, usd=None, cold_start_seconds=None)


def inspect(folder, *, expected_lock=None, expected_question=None, allowed=FIVE):
    root = Path(folder).absolute()
    check('..' not in root.parts, 'use a normalized path')
    for p in reversed((root, *root.parents)):
        directory(p)
    # No enumeration or payload reads before this gate. No paths from manifest are opened.
    seal = regular(root / 'settled.lock')
    check(expected_lock is None or expected_lock == sha(seal), 'external settled digest')
    lock = parse(seal)
    qid = lock['qid']
    check(qid in allowed and re.fullmatch(r'W\d+_EXT_\d+', qid), 'unexpected qid')
    if re.fullmatch(r'W\d+_EXT_\d+', root.name):
        check(root.name == qid, 'directory qid mismatch')
    question = regular(root / 'question.jsonl')
    check(expected_question is None or expected_question == sha(question), 'external question digest')
    q = parse(question)
    run = directory(root / 'run')
    traces = directory(run / 'traces')
    check([p.name for p in traces.iterdir()] == [qid + '.json'], 'trace inventory')
    mf = parse(regular(run / 'manifest.json'))
    cfg = mf['config']
    check(mf['n'] == 1 and mf['errors'] == 0 and mf['plans_from'] is None
          and not regular(run / 'errors.jsonl') and mf['git'] == dict(commit=COMMIT, dirty=False)
          and set(mf['indexes']) == {'pubmed_index', 'pmc_index'}
          and sha(canonical(cfg).encode()) == CONFIG, 'manifest provenance/errors/config')
    payloads = {}
    for key, path in [('trace', traces / (qid + '.json')), ('export', run / 'answers.jsonl'),
                      ('prefix', root / 'pre-merge.json')]:
        raw = regular(path)
        check(sha(raw) == lock[key], f'{key} SHA256')
        payloads[key] = parse(raw)
    t, row = payloads['trace'], payloads['export']
    check(t['qid'] == qid and t['question'].strip() and q == dict(info_need_id=qid, info_need=t['question'])
          and parse(regular(run / 'plans.jsonl')) == dict(qid=qid, question=t['question'], plan=t['plan']),
          'question/plan binding')
    review = []
    stage_info, scope = stages(t, payloads['prefix'], lock, review)
    calls = lock['writer']
    result = writer(root, calls, t['events'], t['answer'], review)
    check(result['fallback'] is lock['writer_fallback'] and result['reason'] == lock['reason'],
          'writer settlement outcome')
    rows, binding = upstream(root, qid, t['question'], t['events'][:-1-len(calls)], review)
    check(t['events'][-1]['usage'] is None, 'unexpected terminal usage')
    cost = costs(rows + calls, t, mf, lock)
    check(isinstance(t['answer'], list) and not t['verbatim_issues'], 'trace verbatim issues')
    rebuilt, locations = rebuild(t, cfg)
    if not t['answer']:
        review.append('empty answer; no scientific output')
        if row['response_str'].strip() == 'References':
            rebuilt['response_str'] = row['response_str']
    check(rebuilt == row, 'export reconstruction (including bibliography)')
    check(lock['sentences'] == len(row['sentences']) and lock['refs'] == len(row['references']),
          'export count summary')
    audit = mf['audit']
    check(not audit.get('warnings') and audit['questions'] == 1 and all(
        audit.get(k, 0) == v for k, v in [('references', lock['refs']), ('record_id', lock['refs']),
                                         ('sentence_entries', lock['sentences'])]), 'manifest audit')
    check(regular(root / 'settled.lock') == seal, 'settlement changed')
    return dict(status='review' if review else 'consistent', review=review, qid=qid, question=t['question'],
                hashes=dict(settled=sha(seal), question=sha(question), trace=lock['trace'],
                            export=lock['export'], prefix=lock['prefix']), cost=cost, stages=stage_info,
                scope=scope, writer=result, upstream=binding, nonempty=bool(t['answer']),
                citation_views=locations, export=row, limitations=[
                    'Local consistency, not authenticated provenance; no batch or external resources read.',
                    'Writer raw requests/responses absent; digests cross-checked, not reconstructed.',
                    'Upstream usage matched as a multiset; only explicit trace responses compared.',
                    'Guard means recorded withholding; missing field is unknown. No counterfactual.',
                    'Verbatim within trace only; no assessment of scientific correctness or support.',
                    'No pricing or cold-start data. Trace seconds are sums, not wall time.',
                ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--expected-lock', help='trusted SHA256 of settled.lock')
    parser.add_argument('--expected-question', help='trusted SHA256 of question.jsonl')
    args = parser.parse_args()
    try:
        result = inspect(args.folder, expected_lock=args.expected_lock, expected_question=args.expected_question)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        print(json.dumps(dict(status='rejected', error=f'{type(exc).__name__}: {exc}')))
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    return 3 if result['review'] else 0


if __name__ == '__main__':
    sys.exit(main())
