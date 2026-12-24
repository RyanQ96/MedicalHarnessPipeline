"""Reader boundary audit for the fixed Dev-A receipts. No retrieval, model, or dispatch.

Distinct proofs: (1) reconstruct the original first Reader POST using the first
round only, stopping before its reply, (2) reconcile the full *historical* run,
(3) decide if the complete pre-Reader state is identified for a different branch.
Only counts, hashes and block reasons leave the audit. No continuation API.
"""
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import fast_headroom_control_04 as prior
from scripts.fast_headroom_control_04 import (V2, V3, FINAL, COMBINED, V2_BATCH, V3_BATCH, PREVIOUS, IDS,
                                       INCREMENTAL, digest, encode, pin, pinned, require, Unknown,
                                       metrics, fast_core, pipeline)

HELPER = '9ca0fd437f821bfd67dcda3a170b99fd2b40995e855d00d52aec630285721a37'
STATIC = ('key', 'pmid', 'pmcid', 'doi', 'title', 'abstract', 'year', 'journal', 'authors', 'pub_types')
INITIAL = ['fast_plan', 'retrieve', 'fast_frontier', 'fast_screen', 'fast_window']


class NoPassageAccess:
    """Truth only when forced by the initial pool; no physical or textual contents."""
    def __init__(self, present=None):
        self.present = present

    def __bool__(self):
        require(self.present is not None, 'unknown_initial_membership')
        return self.present

    def deny(self, *args):
        raise Unknown('unproven_passage_access')

    values = items = keys = get = __iter__ = __len__ = __getitem__ = __contains__ = deny


@dataclass
class First:
    qid: str
    question: str
    docs: dict
    retrieval: dict
    blocked: list
    stats: dict


def project(qid, question, docs, retrieve, pool):
    """Use the append-only insertion proof, not the final corpus as an initial snapshot.

    _admit never replaces metadata. A passage assignment always contributes a
    channel hit, and rrf/_rank_articles keep every hit key. A record never hit
    again therefore retains its exact original passage map. Shared records do
    not carry per-pid arrival or a split of the raw additive score.
    """
    n = retrieve['total_docs']
    require(retrieve['tag'] == 'initial' and retrieve['round'] == 0 and n == retrieve['new_docs']
            and 0 < n <= len(docs), 'bad_initial_counts')
    first, ambiguous = {}, []
    shared = hidden = hidden_pids = definite = exact_pids = 0
    for i, (key, doc) in enumerate(docs.items()):
        require(('0' in doc['rounds']) == (i < n), 'initial_insertion_order')
        if i >= n:
            continue  # no late-only metadata, positions, scores, passages or text
        require(key == doc['key'] and list(doc) == [*STATIC, 'rrf', 'rounds', 'passages']
                and list(doc['rounds'])[0] == '0', 'unknown_doc_schema')
        d = {k: deepcopy(doc[k]) for k in STATIC}
        shared_doc = len(doc['rounds']) > 1
        if shared_doc:
            shared += 1
            # Deliberately absent: not zero, not rounds[0], not the final rrf.
        else:
            d['rrf'] = doc['rrf']
        d['rounds'] = {'0': doc['rounds']['0']}
        if shared_doc and doc['passages']:
            hidden += 1
            hidden_pids += len(doc['passages'])
            d['passages'] = NoPassageAccess()
            if not d['abstract']:
                ambiguous.append(key)
        else:
            # Empty final map proves empty initial map (no deletion).
            d['passages'] = deepcopy(doc['passages'])
            exact_pids += len(d['passages'])
        if d['abstract'] or (not isinstance(d['passages'], NoPassageAccess) and d['passages']):
            definite += 1
        first[key] = d
    # frontier.pool is a counter logged before Screen. Among first-round records
    # only non-abstract records with indeterminate passages can vary in membership.
    # All or none is identifiable. An intermediate count cannot identify the keys.
    remainder = pool - definite
    require(remainder in (0, len(ambiguous)), 'ambiguous_initial_pool')
    for key in ambiguous:
        first[key]['passages'] = NoPassageAccess(bool(remainder))
    blocked = []
    if shared:
        blocked.append('unsplit_raw_rrf')
    if hidden:
        blocked.append('passage_membership_and_order_not_stamped')
    stats = dict(initial_docs=n, late_only=len(docs) - n, shared_docs=shared,
                 raw_rrf_withheld=shared, shared_with_passages=hidden, withheld_final_pids=hidden_pids,
                 exact_initial_pids_outside_withheld_maps=exact_pids, forced_presence_count=remainder,
                 initial_rank_pool=pool, doc_order_sha256=pin(list(first)),
                 metadata_sha256=pin([[k, [d[field] for field in STATIC]] for k, d in first.items()]),
                 round0_scores_sha256=pin([[k, d['rounds']['0']] for k, d in first.items()]),
                 known_rrf_sha256=pin([[k, d['rrf']] for k, d in first.items() if 'rrf' in d]),
                 known_passages_sha256=pin([[k, list(d['passages'].items())] for k, d in first.items()
                                            if not isinstance(d['passages'], NoPassageAccess)]),
                 initial_retrieve_sha256=pin(retrieve))
    return First(qid, question, first, deepcopy(retrieve), blocked, stats)


class InitialOnly:
    """The first pass has no reference to the archived State or the late retrieval."""
    spans_of = pipeline.Harness.spans_of

    def __init__(self, first):
        self.qid, self.question = first.qid, first.question
        self.docs, self.retrieval = first.docs, first.retrieval
        self.cfg = dict(llm=dict(model=prior.QWEN, thinking=False),
                        fast=dict(enabled=True, admission='qwen', whole='keyed', reader_overlap='result_first'))

    def retrieve(self, s, queries, tag, rrf_k=60):
        e = self.retrieval
        require((s.qid, s.question) == (self.qid, self.question) and not s.rounds and not s.docs
                and tag == e['tag'] == 'initial' and rrf_k == 60 and queries == e['queries'], 'initial_request_drift')
        s.docs = self.docs
        s.rounds.append(dict(tag=tag, queries=list(queries)))
        s.events.append(deepcopy(e))


class Boundary(BaseException):
    pass


def first_packets(first, responses):
    """Run the pinned program. Only Plan and Screen replies enter. No Read vote or SHA input."""
    require(len(responses) == 2, 'only_two_responses')
    h = InitialOnly(first)
    s = pipeline.State(first.qid, first.question)
    packets, aliases = [], {}
    saved = {}

    def backend(stage, raw):
        require(stage == ('plan', 'screen', 'read')[len(packets)], 'early_stage_order')
        packets.append(raw)
        if stage == 'read':
            # Raise before the budget receives any reply. Its finally may log an
            # incomplete attempt, so take only events preceding this boundary.
            require(not s.answer and not s.done, 'dirty_boundary')
            saved.update(events=list(s.events), aliases=dict(aliases), evidence=list(s.evidence),
                         spans=dict(s.spans), rounds=list(s.rounds), plan=s.plan, answer=[], done=[])
            raise Boundary()
        return deepcopy(responses[len(packets) - 1])

    budget = fast_core.Budget(h, s, backend)
    facets = fast_core._plan(s, budget)
    keys = fast_core._screen(h, s, budget, facets)
    try:
        fast_core._read(h, s, budget, facets, keys, aliases, [], challenge_cards=[])
    except Boundary:
        require(len(packets) == 3, 'missing_packet')
        return packets, saved
    raise Unknown('no_read_boundary')


def verify_initial(first, rows, trace):
    """Reference bytes are compared only after construction. They never seed the packet."""
    require(len(rows) == 3, 'need_three_wires')
    replies = [{k: r[k] for k in ('prompt', 'completion', 'finish', 'value')} for r in rows[:2]]
    packets, saved = first_packets(first, replies)
    events = trace['events'][:5]
    require([e['stage'] for e in events] == INITIAL and len(saved['events']) == 5, 'initial_events')
    for raw, stage, r in zip(packets, ('fast_plan', 'fast_screen', 'fast_read'), rows[:3], strict=True):
        require(r['qid'] == first.qid and stage == r['tag'] and raw == r['raw']
                and digest(raw) == r['request_sha256'], 'byte_drift:' + stage)
    for rebuilt, actual in zip(saved['events'], events, strict=True):
        require(rebuilt['stage'] == actual['stage'], 'event_order')
        rebuilt['seconds'] = actual['seconds']
        if 'attempt' in actual:
            rebuilt['attempt']['seconds'] = actual['attempt']['seconds']
            rebuilt['usage']['seconds'] = actual['usage']['seconds']
            rebuilt['usage']['ticket'] = actual['usage']['ticket']
        require(encode(rebuilt) == encode(actual), 'initial_event_drift:' + actual['stage'])
    front, window = events[2], events[4]
    require(encode(saved['rounds']) == encode(trace['rounds'][:1]) and encode(saved['plan']) == encode(trace['plan'])
            and window['supplement'] is False and saved['aliases'] == window['visible']
            and list(saved['spans']) == saved['evidence'] == list(window['visible'].values()), 'physical_order')
    require(all(sp == trace['spans'][sid] and sp['id'] == sid and sp['key'] in window['keys']
                for sid, sp in saved['spans'].items()), 'physical_source')
    require(all(not isinstance(first.docs[k]['passages'], NoPassageAccess) for k in window['keys']),
            'selected_hidden_map')
    # The input fingerprint covers key and passage insertion order, title and
    # abstract bytes, views, addresses, aliases and per-span source contents.
    counts = dict(selected=len(window['keys']), visible=len(saved['spans']),
                  selected_fulltext=sum(s['view'] == 'fulltext' for s in saved['spans'].values()),
                  menu=len(front['reports']), hidden_maps_in_menu=sum(
                      isinstance(first.docs[k]['passages'], NoPassageAccess) for k in front['reports'].values()),
                  selected_order_sha256=pin(window['keys']), menu_order_sha256=pin(list(front['reports'].items())),
                  alias_order_sha256=pin(list(saved['aliases'].items())),
                  source_bytes_sha256=pin(list(saved['spans'].items())),
                  selected_original_maps_sha256=pin([[k, first.docs[k]['passages']] for k in window['keys']]))
    full = not first.blocked
    if full:
        require(encode(first.docs) == encode(trace['docs']), 'full_initial_drift')
    return dict(first_wire_exact=True, stage_sha256=dict(zip(('plan', 'screen', 'read'), map(digest, packets))),
                physical_window=counts, full_initial_state_proven=full, blocked_reasons=first.blocked,
                full_snapshot_sha256=pin([first.qid, first.question, first.docs, saved]) if full else None,
                **first.stats)


class HistoricalOnly(InitialOnly):
    """Allow the authenticated second retrieval only on the *archived* branch.

    Never returned to a candidate. Late docs only become visible when both the
    original first Read wire/reply and the original expansion request match.
    """
    def __init__(self, first, trace):
        super().__init__(first)
        self.trace = trace
        self.used = 0

    def retrieve(self, s, queries, tag, rrf_k=60):
        if not s.rounds:
            return super().retrieve(s, queries, tag, rrf_k)
        require(self.used == 3 and len(s.rounds) == 1 and len(self.trace['rounds']) == 2
                and tag == 'SEARCH_EXPANDED' and rrf_k == 20
                and dict(tag=tag, queries=queries) == self.trace['rounds'][1], 'new_search_forbidden')
        later, = [e for e in self.trace['events'] if e['stage'] == 'retrieve' and e['round'] == 1]
        require(later['tag'] == tag and later['queries'] == queries, 'expansion_drift')
        s.docs = self.trace['docs']
        s.rounds.append(dict(tag=tag, queries=list(queries)))
        s.events.append(deepcopy(later))


def historical_control(first, trace, calls, line):
    h = HistoricalOnly(first, trace)
    def replay(tag, raw):
        r = calls[h.used]
        require(r['tag'] == 'fast_' + tag and raw == r['raw'] and r['qid'] == first.qid, 'historical_wire')
        h.used += 1
        return {k: deepcopy(r[k]) for k in ('prompt', 'completion', 'finish', 'value')}
    s = fast_core.run(h, first.qid, first.question, backend=replay)
    require(h.used == len(calls), 'history_truncated')
    prior.restore_history(s, trace, calls)
    require(prior.render(s, line) == line, 'historical_export')
    return dict(calls=h.used, receipt_sha256=pin([prior.ref(r) for r in calls]), line_sha256=digest(line))


def audit():
    sources = prior.sources()
    require(sources['script'] == HELPER, 'wrong_helper')
    final = json.loads(pinned(V3 / 'final.json', FINAL))
    result = final['result']
    pins = result['digests']
    require(not final['execution_ok'] and final['first_failure']['phase'] == 'post_idle' and result['reconciled']
            and result['new_calls'] == 9 and not result['unknown_usage'] and pins['prefix.json'] == PREVIOUS
            and pins['combined.jsonl'] == COMBINED and pins['batch/batch.json'] == V3_BATCH, 'wrong_control')
    lines = pinned(V3 / 'combined.jsonl', COMBINED).splitlines(keepends=True)
    origins = json.loads(pinned(V3 / 'lineage.json', pins['lineage.json']))
    previous = json.loads(pinned(V3 / 'prefix.json', PREVIOUS))
    b3 = V3 / 'batch'
    m2 = json.loads(pinned(V2 / 'batch.json', V2_BATCH))
    m3 = json.loads(pinned(b3 / 'batch.json', V3_BATCH))
    require(previous['batch_sha256'] == V2_BATCH and previous['sources']['candidate'] == prior.BASE
            and m2['ids'] == IDS and m3['ids'] == INCREMENTAL and m2['batch'] != m3['batch']
            and all(m['public']['complete'] and m['admission'] == 'qwen' for m in (m2, m3)), 'wrong_batch')
    old_lines = pinned(V2 / 'answers.jsonl', m2['digests']['answers.jsonl']).splitlines(keepends=True)
    new_lines = pinned(b3 / 'answers.jsonl', pins['batch/answers.jsonl']).splitlines(keepends=True)
    fresh = dict(zip(INCREMENTAL, new_lines, strict=True))
    details = {r['qid']: r for r in result['new_questions']}
    index = json.loads(pinned(V2 / 'public/index.json', m2['public']['index_sha256']))
    t2 = {t['qid']: t['sha256'] for t in index['traces'] if t['state_known']}
    slots, tickets = [], set()
    for qid, line, old_line, origin, prev in zip(IDS, lines, old_lines, origins, previous['questions'], strict=True):
        changed = qid in INCREMENTAL
        require(origin['qid'] == qid and origin['origin'] == ('incremental' if changed else 'unchanged_v2')
                and origin['previous_sha'] == digest(old_line) and origin['line_sha'] == digest(line)
                and line == fresh.get(qid, old_line), 'lineage')
        old = metrics.public_calls(V2, qid, batch_sha256=V2_BATCH)
        new = metrics.public_calls(b3, qid, batch_sha256=V3_BATCH) if changed else []
        calls = prior.merge(qid, old, new, prev, (m2['batch'], m3['batch']))
        trace = json.loads(pinned(V2 / 'traces' / f'{qid}.json', t2[qid]))
        require(trace['qid'] == qid and [e['stage'] for e in trace['events'][:5]] == INITIAL, 'bad_prefix')
        first = project(qid, trace['question'], trace['docs'], trace['events'][1], trace['events'][2]['pool'])
        # The Read ticket supplies a comparison target only. No reply, usage or
        # later ticket crosses the boundary. The archived spans are a cross-check
        # *after* construction, never a source for the window.
        wires = [*old[:2], {k: old[2][k] for k in ('qid', 'tag', 'raw', 'request_sha256')}]
        proof = verify_initial(first, wires, trace)
        if changed:
            latest = json.loads(pinned(b3 / 'traces' / f'{qid}.json', details[qid]['trace_sha256']))
            # The incremental recorder serialized each round object's two fields in
            # a different order. Keep the live V2 order, verify the ordered query
            # lists, outer rounds and both field values, and disclose this difference.
            require(details[qid]['line_sha256'] == digest(line) and trace['rounds'] == latest['rounds']
                    and all(encode(trace[k]) == encode(latest[k]) for k in ('qid', 'question', 'docs', 'spans', 'plan')),
                    'changed_history')
            proof['incremental_round_field_order_differs'] = encode(trace['rounds']) != encode(latest['rounds'])
            trace = latest
            # The later run recorded its own historical timing metadata.
            first.retrieval = deepcopy(trace['events'][1])
        hist = historical_control(first, trace, calls, line)
        tickets.update(r['ticket'] for r in calls)
        slots.append(dict(slot=len(slots) + 1, history=hist, **proof))
    require(len(tickets) == sum(q['history']['calls'] for q in slots) == 37, 'historical_count')
    return dict(scope='offline_physical_boundary_only', launch_authorized=False, fresh_calls=0, live_retrievals=0,
                base=prior.BASE, source_sha256=digest(Path(__file__).read_bytes()), helper_sha256=HELPER,
                v2_batch=V2_BATCH, v3_batch=V3_BATCH, final=FINAL, combined=COMBINED,
                v3_execution_ok=False, v3_failure='post_idle', historical_calls=len(tickets),
                reusable_generations_if_first_read_changes=2 * len(slots),
                invalidated_from_read=len(tickets) - 2 * len(slots),
                continuation_gate=[
                    'No dispatch permission. No candidate inspected. Archive alone cannot resume all slots.',
                    'For a blocked slot, start empty with pinned original code/config, index snapshots, '
                    'ranking models, runtime, filters, tie/order and deterministic settings.',
                    'Verify Plan POST and receipt. Re-execute only the original ordered initial retrieval. '
                    'Check all observable data excluding elapsed times: ordered doc ids and immutable metadata, '
                    'known passage maps and raw scores, round-zero scores, dense hits, shortlist, logits and top.',
                    'Check frontier, raw Screen and its receipt, selected order, all addresses and source bytes, '
                    'and original Read POST in a control before using the independently frozen new boundary.',
                    'Seal the fresh full first state, including all passage bytes, ordered ids and raw rrf. '
                    'Unobserved historical fields are not proven equal: label as fresh retrieval; require an '
                    'independent contemporaneous snapshot or equivalent provenance for historical identity.',
                    'Never feed old Reader or suffix replies to a changed branch. Any new searches must arise '
                    'from that branch and execute for real under separate authorization; stop on drift.'
                ],
                first_wire_exact=sum(q['first_wire_exact'] for q in slots),
                full_initial_state_proven=sum(q['full_initial_state_proven'] for q in slots),
                blocked_slots=[q['slot'] for q in slots if not q['full_initial_state_proven']], slots=slots)


if __name__ == '__main__':
    try:
        print(encode(audit()))
    except Exception as exc:
        print(encode(dict(scope='offline_physical_boundary_only', blocked=True,
                          reason=str(exc) if isinstance(exc, Unknown) else type(exc).__name__)))
        raise SystemExit(2)
