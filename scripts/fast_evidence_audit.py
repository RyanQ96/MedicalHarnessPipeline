"""Offline, source-only cost and exposure audit. No index, network or model execution.

Use audit(trace, counters) on a hash-verified generation State.to_json() projection.
The counters argument maps tokenizer labels to functions taking a whole string.
Never use destination coverage or historical outcomes for selecting a passage.
"""
from collections import Counter, defaultdict
from hashlib import sha256

from medharness import complementary, primary, relevance
from medharness.pipeline import Harness


def ordered(values):
    return list(dict.fromkeys(values))


def span_ids(rows):
    return ordered(sid for row in rows for sid in row['spans'])


def initial(trace):
    """Do not silently backdate passages appended to a report after initial retrieval."""
    events = trace['events']
    first = next(x for x in events if x['stage'] == 'retrieve')
    selected = next(x for x in events if x['stage'] == 'select')
    docs = trace['docs']
    rank = sorted((k for k, v in docs.items() if '0' in v['rounds']),
                  key=lambda k: (-docs[k]['rounds']['0'], k))
    if any(first.get(k) is None for k in ('total_docs', 'round')):
        raise ValueError('missing initial retrieval provenance')
    ordered_head = set(rank[:len(selected['pool'])])
    if (first['round'] != 0 or len(rank) != first['total_docs']
            or set(selected['pool']) != ordered_head or len(ordered_head) != len(selected['pool'])):
        raise ValueError('unreconciled initial pool')
    rows = {}
    for k in rank:
        d = docs[k]
        # Full text in final doc.passages has no per-passage round stamp.
        for line in Harness.spans_of(None, dict(key=k, title=d['title'], abstract=d['abstract'])):
            rows[line['id']] = line
    for sid in selected['spans']:
        line = trace['spans'][sid]
        if line['key'] not in selected['pool'] or line['id'] != sid:
            raise ValueError('unbound visible line')
        if line['view'] == 'fulltext':
            rows[sid] = line
        if line != rows.get(sid):
            raise ValueError('source changed')
    return rank, rows, selected


def probe(question, rank, docs):
    """Fixed information-budget sensitivity probe. No plan, draft or suffix read here."""
    head = rank[:8]
    years = {v for k, v in complementary.needs(question) if k == 'year'}
    topic = relevance._terms(question)
    year_hits, signals = defaultdict(list), defaultdict(list)
    for k in rank:
        d = docs[k]
        if not relevance._original(d) or not primary._RESULT.search(d['abstract']):
            continue
        if len(topic & relevance._terms(d['title'] + ' ' + d['abstract'])) < 2:
            continue
        year = str(d.get('year'))
        if year in years:
            year_hits[year].append(k)
        for name in sorted(primary._signals(d, question)):
            signals[name].append(k)
    missing = [y for y in sorted(years) if not set(year_hits[y]).intersection(head)]
    outside = [s for s in signals if not set(signals[s]).intersection(head)]
    leads = ordered([k for y in sorted(years) for k in year_hits[y][:2]] + [rows[0] for rows in signals.values()])
    return dict(years=sorted(years), year_missing_from_head=missing,
                absent_identity_count=len(outside), gap=bool(missing or outside),
                leads=leads, compact=ordered(rank[:2] + leads))


def packet(ids, lines, docs, counters):
    """Measure actual delimited content, not estimates from characters or chat tokens."""
    grouped = defaultdict(list)
    segments = set()
    ids = ordered(ids)
    for sid in ids:
        r = lines[sid]
        key, view = r['key'], r['view']
        if r['id'] != sid:
            raise ValueError('unbound source address')
        if view != 'title':
            segments.add((key, 'abstract' if view == 'abstract' else sid.rsplit('.s', 1)[0]))
        grouped[key].append(sid)
    parts = []
    for key, group in grouped.items():
        parts.append(f"[{key} {docs[key].get('year') or '-'}]")
        for sid in group:
            parts.append(f"{sid}\t{lines[sid]['text']}")
    text = '\n'.join(parts)
    return dict(docs=len(grouped), segments=len(segments), lines=len(ids),
                titles=sum(lines[i]['view'] == 'title' for i in ids), chars=len(text),
                tokens={k: f(text) for k, f in counters.items()}, digest=sha256(text.encode()).hexdigest())


def role(stage, late=False, repair=False, draft=False):
    if stage == 'plan': return 'plan'
    if stage == 'compose' and draft: return 'draft'
    if stage in ('expand', 'route', 'focus_papers', 'focus_core'): return 'route'
    if stage == 'result_memory': return 'memory'
    if stage in ('focus_write', 'compose'): return 'rewrite'
    if stage in ('locate_result', 'check_revision', 'check_sentence'): return 'claim'
    if stage in ('report_read', 'report_check', 'report_merge'): return 'late_report' if late else 'report'
    if stage == 'study_repair' or (stage == 'study_check' and repair): return 'repair'
    if stage in ('study_map', 'study_pick', 'study_check', 'study_merge'): return 'late_map' if late else 'map'
    if stage.startswith(('scope_', 'contrast')): return 'scope'
    if stage.startswith(('recheck_', 'reconsider_')): return 'recheck'
    if stage.startswith('full_writer_'): return stage.removeprefix('full_writer_')
    return stage


def inputs(event):
    """Explicit source-line payloads only; omit titles/previews and isolated metadata hints."""
    stage = event['stage']
    if stage in ('result_memory', 'report_read', 'study_map', 'locate_result'):
        return event['sources']
    if stage in ('report_check', 'study_check', 'check_sentence'):
        return event['candidate']['spans']
    return []


def provenance(events, wanted):
    first, seen, checks, stages, raw = {}, {}, [], {}, []
    costs, models = defaultdict(Counter), defaultdict(Counter)
    late = draft = False
    visible = []
    for n, e in enumerate(events, 1):
        kind = e['stage']
        late |= kind == 'scope_selection'
        if kind == 'select':
            visible = e['spans']
            for sid in visible: seen.setdefault(sid, n)
        if kind == 'writer_input': visible = e['spans']
        if kind == 'readback':
            for a in e['articles']:
                for sid in a['spans']: seen.setdefault(sid, n)
        name = role(kind, late, e.get('repair', False), not draft)
        draft |= kind == 'compose'
        if kind == 'claim_decision' and e.get('result'):
            checks.append((n, kind, e['result']))
        if kind in ('report_check', 'study_check') and e['accepted']:
            checks.append((n, name, e['candidate']))
        u = e.get('usage')
        if not u: continue
        stages[n] = name
        if u.get('retried') or e.get('error') or u.get('finish') == 'length':
            raise ValueError('non-unit request, audit receipt separately')
        count = dict(calls=1, prompt=u['prompt'], completion=u['completion'], ms=round(u['seconds'] * 1000))
        costs[name].update(count)
        models[u['model']].update(count)
        ids = visible if kind in ('focus_write', 'compose') and 'decisions' not in e else inputs(e)
        if ids:
            raw.extend(ids)
            costs[name]['line_visits'] += len(ids)
            for sid in ids:
                if sid not in first:
                    first[sid] = n
                    costs[name]['unique_new'] += 1
                    costs[name]['new_final'] += int(sid in wanted)
    return dict(first=first, seen=seen, checks=checks, stages=stages, costs=dict(costs),
                models=dict(models), visits=len(raw), distinct=len(set(raw)))


def used_positions(writer):
    """Check delivered source equality; a rejected sentence is not a use."""
    available = {f'U{i}': row for i, row in enumerate(writer['original'], 1)
                 if i not in writer['excluded_positions']}
    used = set()
    for i, row in zip(writer['final_indices'], writer['admitted'], strict=True):
        if type(i) is not int or not 1 <= i <= len(writer['uses']):
            raise ValueError('invalid writer destination')
        refs = writer['uses'][i - 1]
        if not refs or not set(refs) <= available.keys():
            raise ValueError('unknown or excluded evidence')
        if set(row['spans']) != set(span_ids(available[k] for k in refs)):
            raise ValueError('mismatched citation union')
        used.update(refs)
    return used


def audit(trace, counters, required=()):
    """Retrospective accounting. Optional human evidence addresses only affect scoring columns."""
    events, docs, spans = trace['events'], trace['docs'], trace['spans']
    rank, lines, selected = initial(trace)
    ranks = {k: i for i, k in enumerate(rank, 1)}
    cue = probe(trace['question'], rank, docs)
    visible = selected['spans']
    prefix_keys = ordered(spans[s]['key'] for s in visible)
    by_key = defaultdict(list)
    for sid, r in lines.items(): by_key[r['key']].append(sid)
    def expand(group): return [sid for k in group for sid in by_key[k]]
    packets = {f'top{n}': expand(rank[:n]) for n in (4, 8, 12, 30)}
    packets.update(visible=visible, visible_docs=expand(prefix_keys),
                   plus=expand(ordered(rank[:8] + prefix_keys + cue['leads'])), compact=expand(cue['compact']))
    writer = events[-1]
    if writer['stage'] != 'full_writer' or writer['admitted'] != trace['answer']:
        raise ValueError('unresolved exported answer')
    final, prior = span_ids(trace['answer']), span_ids(writer['original'])
    target = dict(final=final, prior=prior, review=ordered(required))
    p = provenance(events, set(final))
    dest = ordered(final + prior + list(required))
    for sid in dest:
        if sid in lines and sid in spans and lines[sid] != spans[sid]:
            raise ValueError('source change in suffix')
    src = {**spans, **lines}
    columns = {}
    for sid in dest:
        k = src[sid]['key']
        n = p['first'].get(sid)
        columns[sid] = dict(key=k, rank=ranks.get(k), initial=sid in lines, visible=sid in visible,
                            view=src[sid]['view'], first_window=p['seen'].get(sid), first_payload=n,
                            first_role=p['stages'].get(n), text_sha=sha256(src[sid]['text'].encode()).hexdigest())
    projections = {}
    for label, ids in {**packets, **target}.items():
        available = set(ids)
        projections[label] = dict(packet(ids, src, docs, counters),
                                  hits={k: len(available.intersection(v)) for k, v in target.items()},
                                  keys=ordered(src[s]['key'] for s in ids))
    for label, ids in target.items():
        projections[label]['round0_hits'] = len(set(ids).intersection(lines))
    origins, used = [], used_positions(writer)
    draft_rows = next(e['answer'] for e in events if e['stage'] == 'compose')
    for i, row in enumerate(writer['original'], 1):
        proofs = [[n, key] for n, key, result in p['checks'] if result == row]
        origins.append(dict(position=i, spans=row['spans'], proofs=proofs,
                            excluded=i in writer['excluded_positions'], delivered=f'U{i}' in used))
    return dict(qid=trace['qid'], initial_docs=len(rank), prefix_cues=cue, targets=target,
                projections=projections, sources=columns, origins=origins,
                costs=p['costs'], models=p['models'], visits=p['visits'], distinct=p['distinct'],
                draft_rows=len(draft_rows), full_write_changed=writer['first_draft'] != writer['candidate'],
                candidate_changed=writer['admitted'] != writer['candidate'],
                uses=writer['uses'], final_indices=writer['final_indices'])
