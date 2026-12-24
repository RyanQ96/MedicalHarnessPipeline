"""G1 control, offline only: rebuild V3 State and protect the already delivered rows.

No candidate import, live index, transport, model, or launch capability. An eligibility
proof is not a scientific verdict, a proposal requirement or permission to dispatch.
"""
from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from medharness import export, fast_core, fast_whole, pipeline
from scripts.batch04 import metrics
from scripts.batch04.dispatch import encode, QWEN

V2 = ROOT.parent / 'fast-launch-09b/once-devA-fast-v2/batch'
V3 = ROOT.parent / 'fast-suffix-06/once-v3-A125'
BASE = '523c21f99fefdff1cc092b1761efbad7b5191bb3'
BASE_DIGEST = '08c47b629696c635f462dc343cf963e418888e09821b5ed9670e0cc4583cb1b0'
FINAL = '381ccaa47a196d596972dd16c5d2ad7e3f669c8217b0a6a4bc5e426ec9660488'
COMBINED = '61e4cce6524e5431793406152417e39b401cb0f9df6af4bcec92ddf0d97ab2ff'
V2_BATCH = '6481b7a9f818d8b9da325ec166a348c4dd74dfbc6d8dcf5cc90efa369fb7442a'
V3_BATCH = 'fd80ef5c375e3b76c69d3f216fbd398dab49783f84339176984dd7cd36982ca2'
PREVIOUS = '62217e1d69ce5100c12c3e19f2b8cf4d7d87e681a65c21db7f07e4f9fea18bda'
IDS = ['W12_EXT_01', 'W16_EXT_03', 'W14_EXT_11', 'W17_EXT_07', 'W12_EXT_15', 'W17_EXT_11']
INCREMENTAL = [IDS[i] for i in (0, 1, 4)]
TAIL = ['fast_write', 'fast_local', 'fast_whole']
CAPS = {'g1_propose': 320, 'g1_local': 160, 'g1_whole': 192}
POLICY = 'G1-v1:checked-safe-nonempty-space:append-one:exact-card-path:old-spans-only:new-refs-last'


class Unknown(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Unknown(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def pin(obj):
    return digest(encode(obj).encode())


def pinned(path, expected):
    require(path.is_file() and not path.is_symlink(), 'missing_or_symlink')
    raw = path.read_bytes()
    require(digest(raw) == expected, 'artifact_hash:' + path.name)
    return raw


def sources():
    names = 'fast_core fast_evidence fast_whole pipeline _writer_contract full_writer export index prompts corpus'
    paths = [f'medharness/{name}.py' for name in names.split()] + [
        'scripts/batch04/metrics.py', 'scripts/batch04/dispatch.py', 'configs/fast_v3.toml']
    hashes = {p: digest((ROOT / p).read_bytes()) for p in paths}
    require(digest(json.dumps(hashes, sort_keys=True).encode()) == BASE_DIGEST, 'source_drift')
    require(all(Path(m.__file__).resolve().is_relative_to(ROOT) for m in
                (fast_core, fast_core.evidence, fast_whole, pipeline, export, metrics)), 'wrong_tree')
    require(fast_core.MAX_ROWS == 10, 'limit_drift')
    return dict(base=BASE, base_digest=BASE_DIGEST, files=hashes, script=digest(Path(__file__).read_bytes()))


EPOCH = pin(dict(base=BASE, code=BASE_DIGEST, v2=V2_BATCH, v3=V3_BATCH, final=FINAL, combined=COMBINED,
                 prefix=PREVIOUS, ids=IDS, policy=POLICY, row_limit=10, caps=CAPS))


def ref(r):
    return dict(ticket=r['ticket'], stage=r['tag'][5:], request_sha256=r['request_sha256'],
                value_sha256=r['value_sha256'])


def merge(qid, old, new, previous, batches):
    split = qid in INCREMENTAL
    head = ['fast_plan', 'fast_screen', 'fast_read'] + (['fast_supplement'] if qid == IDS[4] else [])
    require(previous['qid'] == qid and previous['full_reuse'] is (not split), 'wrong_origin')
    for calls, batch, tags in ((old, batches[0], head + ([] if qid == IDS[1] else TAIL)),
                               (new, batches[1], TAIL if split else [])):
        require([r['tag'] for r in calls] == tags, 'stage_order')
        for i, r in enumerate(calls, 1):
            require(r['batch'] == batch and r['qid'] == qid and r['ordinal'] == i
                    and r['ticket'] == f"{batch}-{r['index']}" and r['replayable'] and r['dispatched']
                    and r['model'] == QWEN and not r['error'] and r['finish'] == 'stop'
                    and r['usage_known'] and r['request_known'] and r['value_sha256']
                    and digest(r['raw']) == r['request_sha256'], 'ticket_mismatch')
    kept = old[:len(head)] if split else old
    require([ref(r) for r in kept] == previous['prefix'] and
            [r['ticket'] for r in old[len(kept):]] == previous['invalidated'], 'prefix_mismatch')
    if split:
        require(new[0]['request_sha256'] == previous['branch']['next_sha256'], 'wrong_new_write')
    return kept + new


class Retrieval:
    """Replay the recorded index result, never synthesize a new search."""
    spans_of = pipeline.Harness.spans_of

    def __init__(self, trace):
        self.trace = trace
        self.events = [e for e in trace['events'] if e['stage'] == 'retrieve']
        self.cfg = dict(llm=dict(model=QWEN, thinking=False),
                        fast=dict(enabled=True, admission='qwen', whole='keyed', reader_overlap='result_first'))

    def retrieve(self, s, queries, tag, rrf_k=60):
        i = len(s.rounds)
        item = dict(tag=tag, queries=queries)
        e = self.events[i]
        require((s.qid, s.question) == (self.trace['qid'], self.trace['question'])
                and item == self.trace['rounds'][i] and e['round'] == i and e['queries'] == queries
                and e['tag'] == tag and (tag, rrf_k) in (('initial', 60), ('SEARCH_EXPANDED', 20)),
                'retrieval_mismatch')
        s.rounds.append(item)
        s.docs = {k: d for k, d in self.trace['docs'].items() if any(str(j) in d['rounds'] for j in range(i + 1))}
        s.events.append(deepcopy(e))


def restore_history(s, trace, calls):
    """Keep the actual replayed state; restore only recorded timing/receipt metadata.

    Unchanged V2 rows lack V3's passive reader_overlap/normalized diagnostics.
    Those may be added by V3 only if the normalization list is empty.
    """
    require(len(s.events) == len(trace['events']), 'event_count')
    i = 0
    for e, old in zip(s.events, trace['events'], strict=True):
        require(e['stage'] == old['stage'], 'event_order')
        e['seconds'] = old['seconds']
        if 'attempt' in e:
            r = calls[i]
            i += 1
            require(old['usage']['ticket'] == r['ticket'] and e['stage'] == r['tag']
                    and e['attempt']['request_sha256'] == r['request_sha256']
                    and e['attempt']['outcome'] == 'ok', 'trace_ticket')
            for key in ('usage', 'attempt'):
                e[key]['seconds'] = old[key]['seconds']
            e['usage']['ticket'] = r['ticket']
            if 'origin' in old:
                require(old['origin'] == ('suffix' if r['tag'] in TAIL else 'prefix'), 'wrong_event_origin')
                e['origin'] = old['origin']
        if e['stage'] == 'fast_summary':
            e['wall_seconds'] = old['wall_seconds']
        checked = dict(e)
        if e['stage'] in ('fast_bind', 'fast_summary') and 'reader_overlap' not in old:
            require(s.qid not in INCREMENTAL and checked.pop('reader_overlap') == 'result_first'
                    and not checked.pop('normalized', []), 'unexpected_reader_change')
        require(checked == old, 'event_drift:' + e['stage'])
    require(i == len(calls) and s.cost() == trace['cost'], 'historical_usage')
    for k, v in vars(s).items():
        if k != 'events':
            require(v == trace[k], 'state_drift:' + k)


def render(s, row):
    metadata = json.loads(row)['metadata']
    args = metadata['team_id'], metadata['submission_id']
    if s.answer:
        require(not export.verbatim_issues(s), 'verbatim')
        value = export.render(s, *args, 'record_id')
        require(not export.audit([value])['warnings'], 'audit')
    else:
        value = export.empty_row(s.qid, s.question, *args)
    return (encode(value) + '\n').encode()


def replay_state(trace, calls, row):
    consumed = 0

    def historical(stage, raw):
        nonlocal consumed
        require(consumed < len(calls), 'extra_request')
        r = calls[consumed]
        require(r['tag'] == 'fast_' + stage and r['raw'] == raw and r['qid'] == trace['qid'], 'wire_drift')
        consumed += 1
        return {k: deepcopy(r[k]) for k in ('prompt', 'completion', 'finish', 'value')}

    h = Retrieval(trace)
    s = fast_core.run(h, trace['qid'], trace['question'], backend=historical)
    require(type(s) is pipeline.State and consumed == len(calls), 'incomplete_replay')
    restore_history(s, trace, calls)
    require(render(s, row) == row, 'export_drift')
    verify_delivered_links(s, calls[-2], calls[-1])
    return s


def verify_delivered_links(s, local, whole):
    """Recover links per retained sentence from the real Local and keyed Whole inputs.

    A correct union of all citations does not establish any individual sentence path.
    """
    require(local['tag'] == 'fast_local' and whole['tag'] == 'fast_whole', 'missing_verification')
    local_body, whole_body = [json.loads(json.loads(r['raw'])['messages'][1]['content']) for r in (local, whole)]
    cases = {c['id']: c for c in local_body['cases']}
    origin = event(s, 'fast_whole_check')['origin']
    require(len(cases) == len(local_body['cases']) and list(origin) == list(whole_body['answer'])
            and whole_body['question'] == s.question, 'verification_ids')
    if not s.answer:
        return
    summary = event(s, 'fast_summary')
    cards = {c['id']: c for c in summary['cards']}
    accepted = [(k, uid) for k, uid in origin.items() if whole['value']['decisions'][k] == 'keep']
    require(len(accepted) == len(s.answer), 'retained_count')
    for (k, uid), sentence in zip(accepted, s.answer, strict=True):
        case, item = cases[uid], whole_body['answer'][k]
        units = [link['unit'] for link in case['links']]
        paths = [{role: cards[u][role] for role in ('result', 'context')} for u in units]
        require(case['text'] == item['text'] == sentence['text'] and paths == item['links']
                and case['links'] == [dict(unit=u, **p) for u, p in zip(units, paths, strict=True)]
                and path_for(s, units) == sentence['spans'], 'original_sentence_link')
        for p in paths:
            for alias in p['result'] + p['context']:
                source = whole_body['sources'][alias]
                span = s.spans[summary['aliases'][alias]]
                require(source == local_body['sources'][alias] and source['text'] == span['text']
                        and source['record_id'] == export.record_id(s.docs[span['key']]), 'original_source')


def event(state, name):
    found = [e for e in state.events if e['stage'] == name]
    require(len(found) == 1, 'event_missing_or_reused:' + name)
    return found[0]


def eligibility(state):
    summary = event(state, 'fast_summary')
    whole = event(state, 'fast_whole_check')
    vote = event(state, 'fast_whole')['result']
    verdict, status = fast_whole.resolve(whole['origin'], vote)
    require(status == whole['status'] and vote['residual'] == whole['residual']
            and vote['decisions'] == whole['decisions'], 'whole_mismatch')
    if not state.answer:
        require(summary['empty'] and summary['status'] != 'delivered', 'empty_delivery')
        return False, 'empty_baseline'
    require(not summary['empty'] and summary['status'] == 'delivered' and not summary['incomplete']
            and not summary['usage_unknown'] and verdict and status == 'checked' and whole['residual'] == 'safe',
            'unverified_baseline')
    accepted = [v for k, v in whole['origin'].items() if vote['decisions'][k] == 'keep']
    require(accepted == summary['delivered'] and len(accepted) == len(state.answer)
            and all(event(state, 'fast_local')['result'][k] == 'ok' for k in accepted), 'decision_drift')
    require(len(state.answer) <= fast_core.MAX_ROWS, 'row_overflow')
    return (False, 'full_baseline') if len(state.answer) == fast_core.MAX_ROWS else (True, 'safe_with_space')


def path_for(state, links):
    """Rebuild a new sentence's own result/context path, never an article-level string match."""
    summary = event(state, 'fast_summary')
    cards = {c['id']: c for c in summary['cards']}
    aliases = summary['aliases']
    require(isinstance(links, (list, tuple)) and links and all(type(k) is str and k in cards for k in links)
            and len(set(links)) == len(links), 'bad_card_ids')
    cited = {}
    for a in state.answer:
        for sid in a['spans']:
            cited.setdefault(state.spans[sid]['key'], set()).add(sid)
    path = {}
    for name in links:
        card = cards[name]
        ids = card['result'] + card['context']
        require(card['result'] and len(set(ids)) == len(ids) and all(i in aliases for i in ids), 'bad_card')
        sids = [aliases[i] for i in ids]
        keys = {state.spans[sid]['key'] for sid in sids}
        require(len(keys) == 1, 'mixed_card')
        key, = keys
        doc = state.docs[key]
        require(key == (doc.get('pmid') or doc.get('pmcid')) and export.record_id(doc), 'invalid_report')
        if key in cited:
            require(set(sids) <= cited[key], 'would_extend_reference')
        else:
            require(not any(doc.get(field) and doc[field] == state.docs[prior].get(field)
                            for prior in cited for field in ('pmid', 'pmcid')), 'aliased_old_report')
        exact = {sp['id']: sp for sp in pipeline.Harness.spans_of(None, doc)}
        for sid in sids:
            sp = state.spans[sid]
            require(sp['id'] == sid and sp['text'].strip() and sp['view'] in ('abstract', 'fulltext')
                    and sid in state.evidence and exact.get(sid) == sp, 'invalid_source')
            path[sid] = None
    return list(path)


@dataclass(frozen=True)
class Snapshot:
    state: pipeline.State = field(repr=False)
    row: bytes = field(repr=False)
    eligible: bool
    reason: str
    baseline_sha256: str
    epoch: str = EPOCH


def verify_append(snapshot, proposed_state, rendered_bytes, *, links=None):
    """Structural gate only; a passing append still needs fresh Local and full Whole approval."""
    s, p = snapshot.state, proposed_state
    require(type(p) is pipeline.State and type(rendered_bytes) is bytes and snapshot.epoch == EPOCH
            and digest(snapshot.row) == snapshot.baseline_sha256, 'wrong_baseline')
    for k in ('qid', 'question', 'docs', 'spans', 'evidence', 'plan', 'rounds', 'done'):
        require(getattr(s, k) == getattr(p, k), 'changed_' + k)
    require(s.events == p.events[:len(s.events)], 'changed_history')
    if s.answer == p.answer:
        require(rendered_bytes == snapshot.row, 'changed_passthrough')
        return dict(ok=True, action='unchanged')
    require(snapshot.eligible and len(s.answer) < fast_core.MAX_ROWS and s.answer, 'not_eligible')
    require(len(p.answer) == len(s.answer) + 1 and encode(p.answer[:-1]) == encode(s.answer), 'changed_original')
    addition = p.answer[-1]
    require(set(addition) == {'text', 'spans'} and type(addition['text']) is str
            and addition['text'].strip() and '\n' not in addition['text'] and '\r' not in addition['text'], 'bad_row')
    require(addition['spans'] == path_for(s, links), 'wrong_sentence_path')
    require(render(p, snapshot.row) == rendered_bytes, 'render_mismatch')
    old, new = json.loads(snapshot.row), json.loads(rendered_bytes)
    for field_name in ('sentences', 'references'):
        require(encode(new[field_name][:len(old[field_name])]) == encode(old[field_name]), 'changed_' + field_name)
    before, marker, refs = old['response_str'].partition('\nReferences\n')
    after, marker2, refs2 = new['response_str'].partition('\nReferences\n')
    require(marker and marker2 and after.startswith(before + ' ')
            and (refs2 == refs or refs2.startswith(refs + '\n')), 'changed_body_or_bibliography')
    return dict(ok=True, action='append', structural_only=True)


@dataclass
class Bundle:
    report: dict
    _snapshots: dict = field(repr=False)
    epoch: str = EPOCH

    def restore(self, qid):
        require(qid in self._snapshots, 'unknown_question')
        return deepcopy(self._snapshots[qid])

    def verify(self, qid, proposed_state, rendered_bytes, *, links=None):
        require(qid in self._snapshots, 'unknown_question')
        return verify_append(self._snapshots[qid], proposed_state, rendered_bytes, links=links)

    def review(self, qid, proposed_state, rendered_bytes, *, links=None):
        """Fail closed and return the exact original LF-terminated line on structural rejection."""
        require(qid in self._snapshots, 'unknown_question')
        try:
            return self.verify(qid, proposed_state, rendered_bytes, links=links), rendered_bytes
        except Exception as exc:
            reason = str(exc) if isinstance(exc, Unknown) else type(exc).__name__
            return dict(ok=False, action='rollback', reason=reason), self._snapshots[qid].row


def prepare():
    hashes = sources()
    final = json.loads(pinned(V3 / 'final.json', FINAL))
    result = final['result']
    pins = result['digests']
    require(final['execution_ok'] is False and final['first_failure']['phase'] == 'post_idle'
            and result['reconciled'] and result['new_calls'] == 9 and not result['unknown_usage']
            and pins['prefix.json'] == PREVIOUS and pins['combined.jsonl'] == COMBINED
            and pins['batch/batch.json'] == V3_BATCH, 'wrong_screen')
    lines = pinned(V3 / 'combined.jsonl', COMBINED).splitlines(keepends=True)
    lineage = json.loads(pinned(V3 / 'lineage.json', pins['lineage.json']))
    old_plan = json.loads(pinned(V3 / 'prefix.json', PREVIOUS))
    b3 = V3 / 'batch'
    m2 = json.loads(pinned(V2 / 'batch.json', V2_BATCH))
    m3 = json.loads(pinned(b3 / 'batch.json', V3_BATCH))
    require(old_plan['batch_sha256'] == V2_BATCH and old_plan['sources']['candidate'] == BASE
            and m2['ids'] == IDS and m3['ids'] == INCREMENTAL and m2['batch'] != m3['batch']
            and all(m['public']['complete'] and m['admission'] == 'qwen' for m in (m2, m3)), 'wrong_batch')
    old_lines = pinned(V2 / 'answers.jsonl', m2['digests']['answers.jsonl']).splitlines(keepends=True)
    new_lines = pinned(b3 / 'answers.jsonl', pins['batch/answers.jsonl']).splitlines(keepends=True)
    fresh = dict(zip(INCREMENTAL, new_lines, strict=True))
    details = {r['qid']: r for r in result['new_questions']}
    require(list(details) == INCREMENTAL, 'suffix_order')
    index = json.loads(pinned(V2 / 'public/index.json', m2['public']['index_sha256']))
    t2 = {t['qid']: t['sha256'] for t in index['traces'] if t['state_known']}
    snapshots, report, tickets = {}, [], set()
    for qid, line, old_line, origin, prev in zip(IDS, lines, old_lines, lineage, old_plan['questions'], strict=True):
        changed = qid in INCREMENTAL
        require(origin['qid'] == qid and origin['origin'] == ('incremental' if changed else 'unchanged_v2')
                and origin['previous_sha'] == digest(old_line) and origin['line_sha'] == digest(line)
                and line == fresh.get(qid, old_line) and origin['empty'] == (qid == IDS[5]), 'lineage')
        old = metrics.public_calls(V2, qid, batch_sha256=V2_BATCH)
        new = metrics.public_calls(b3, qid, batch_sha256=V3_BATCH) if changed else []
        calls = merge(qid, old, new, prev, (m2['batch'], m3['batch']))
        trace_hash = t2[qid]
        trace = json.loads(pinned(V2 / 'traces' / f'{qid}.json', trace_hash))
        if changed:
            trace_hash = details[qid]['trace_sha256']
            latest = json.loads(pinned(b3 / 'traces' / f'{qid}.json', trace_hash))
            require(details[qid]['line_sha256'] == digest(line) and all(
                trace[k] == latest[k] for k in ('qid', 'question', 'rounds', 'docs')), 'retrieval_drift')
            trace = latest
        s = replay_state(trace, calls, line)
        allowed, reason = eligibility(s)
        snapshots[qid] = Snapshot(s, line, allowed, reason, digest(line))
        tickets.update(r['ticket'] for r in calls)
        linkable, blocked = [], {}
        for card in event(s, 'fast_summary')['cards']:
            if not allowed:
                blocked[card['id']] = reason
                continue
            try:
                path_for(s, [card['id']])
                linkable.append(card['id'])
            except Unknown as exc:
                blocked[card['id']] = str(exc)
        proof = dict(qid=qid, slot=len(report), epoch=EPOCH, baseline_sha256=digest(line), trace_sha256=trace_hash,
                     state_sha256=pin(vars(s)), control_sha256=pin([ref(r) for r in calls]),
                     whole_request_sha256=calls[-1]['request_sha256'], whole_value_sha256=calls[-1]['value_sha256'],
                     structurally_linkable=linkable, blocked=blocked,
                     eligible=allowed, reason=reason, existing_rows=len(s.answer), row_limit=fast_core.MAX_ROWS,
                     free_slots=fast_core.MAX_ROWS - len(s.answer), status=s.events[-1]['status'])
        report.append(dict(proof, eligibility_sha256=pin(proof), control=[ref(r) for r in calls], expected_sha256=None))
    require(len(tickets) == sum(len(q['control']) for q in report) == 37, 'missing_receipt')
    count = sum(q['eligible'] for q in report)
    manifest = dict(scope='offline_g1_control_only', epoch=EPOCH, policy=POLICY, caps=CAPS,
                    candidate_verified=False, launch_authorized=False, fresh_inference_calls=0,
                    v3_execution_ok=False, v3_failure='post_idle', v3_reconciled=True,
                    v2_batch_sha256=V2_BATCH, v3_batch_sha256=V3_BATCH, v3_final_sha256=FINAL,
                    combined_sha256=COMBINED, lineage_sha256=pins['lineage.json'], sources=hashes,
                    historical_calls=37, eligible=count, max_new_calls=3 * count, questions=report)
    return Bundle(manifest, snapshots)


if __name__ == '__main__':
    try:
        print(encode(prepare().report))
    except Exception as exc:
        print(encode(dict(scope='offline_g1_control_only', unknown=True, launch_authorized=False,
                          reason=str(exc) if isinstance(exc, Unknown) else type(exc).__name__)))
        raise SystemExit(2)
