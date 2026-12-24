"""In-memory H1 continuation protocol. No launcher, index, provider, network, or default backend.

An external authority must independently authenticate and atomically claim each
binding, authorize each new request, and verify each new receipt. Integrity here
is necessary, never sufficient for origin, permission, or independent acceptance.
The caller must pin the gate, candidate, runtime and this module out of band.
"""
from copy import deepcopy
from dataclasses import asdict, dataclass
import json
import math
import re
from pathlib import Path

from scripts import fast_h1_gate_04 as g
from scripts.fast_h1_gate_04 import digest, wire, pin, require, pipeline

GATE = 'bfa2e51cdae40bd18ef6f741f78412b388a1557c0af515a7f35c780af660df90'
SAFETY = {'no_observations', 'static_empty', 'local_empty', 'whole_empty', 'unsafe_residual'}
ORDER = ('read', 'expand', 'supplement', 'write', 'local', 'whole')
CAP = dict(plan=288, screen=224, read=1088, supplement=640, write=832, local=320, whole=192)


def _decode(raw):
    require(type(raw) is bytes, 'not_bytes')
    obj = json.loads(raw)
    require(wire(obj) == raw, 'noncanonical_or_duplicate')
    return obj


def _sha(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) and len(set(value)) > 1


@dataclass(frozen=True)
class Historical:
    """A separate input type, never a fallback from a failed fresh check."""
    snapshot: bytes
    control: bytes
    treatment: bytes
    provenance_sha256: str


@dataclass(frozen=True)
class Binding:
    run_id: str
    qid: str
    origin: str
    provenance_sha256: str
    epoch: str
    candidate: str
    gate_sha256: str
    snapshot_sha256: str
    seal_sha256: str
    prefix_sha256: str
    control_sha256: str
    treatment_sha256: str


@dataclass(frozen=True)
class Request:
    binding: Binding
    ordinal: int  # includes a possible expansion; distinct from model-call ordinal
    stage: str
    previous: str
    request_sha256: str
    raw: bytes

    def identity(self):
        return pin([asdict(self.binding), self.ordinal, self.stage, self.previous, self.request_sha256])


@dataclass(frozen=True)
class Receipt:
    identity: str
    origin: str  # new_model or new_retrieval; not independently trusted
    ticket: str
    payload_sha256: str
    payload: bytes


@dataclass(frozen=True)
class Outcome:
    category: str  # completed | safety_rejection | technical_error
    reason: str
    attempts: tuple
    verified: tuple
    state: object = None  # private; never present for a technical error


def _historical(ref, frozen, epoch):
    require(not ref.first.blocked and not ref.later_bounds and
            all('rrf' in d and type(d['passages']) is dict for d in ref.first.docs.values()), 'history_incomplete')
    # Compare against the independently pinned initial-only record; no use of a
    # terminal State, no substitutions for hidden passages or cumulative scores.
    expected = pipeline.State(ref.first.qid, ref.first.question, plan=ref.plan, docs=ref.first.docs,
                              rounds=ref.rounds, events=ref.events[:2])
    require(wire(vars(expected)) == frozen.snapshot, 'history_snapshot')
    g._check_docs(ref, expected.docs)
    control, treatment, _ = g._pair(ref, ref.first)
    require(control == frozen.control and treatment == frozen.treatment, 'history_wires')
    return pin(['historical_initial', epoch, ref.first.qid, frozen.provenance_sha256,
                digest(frozen.snapshot), digest(control), digest(treatment)])


def verify(bundle, qid, frozen, run_id):
    """Revalidate bytes before offering a binding to the independent authority."""
    require(digest(Path(g.__file__).read_bytes()) == GATE and g.candidate().CAP == CAP, 'code_pin')
    require(type(run_id) is str and re.fullmatch('[a-zA-Z0-9_-]{8,96}', run_id), 'run_id')
    require(type(bundle) is g.Bundle and bundle.report['epoch'] == bundle._epoch and _sha(bundle._epoch), 'epoch')
    ref = bundle._refs[qid]
    require(ref.first.qid == qid, 'slot')
    require(type(frozen) in (g.Frozen, Historical), 'snapshot_type')
    data = _decode(frozen.snapshot)
    require(type(frozen.control) is bytes and type(frozen.treatment) is bytes and frozen.control != frozen.treatment,
            'no_first_divergence')
    if type(frozen) is g.Frozen:
        origin = 'fresh_retrieval'
        provenance = frozen.report['provenance_sha256']
        check = bundle.gate(qid, pipeline.State(**data), provenance_sha256=provenance)
        require(check.snapshot == frozen.snapshot and check.control == frozen.control and
                check.treatment == frozen.treatment and wire(check.report) == wire(frozen.report), 'fresh_seal')
        seal = check.report['seal_sha256']
    else:
        origin = 'historical_initial'
        provenance = frozen.provenance_sha256
        seal = _historical(ref, frozen, bundle._epoch)
    require(_sha(provenance), 'provenance')
    prefix = bundle.prefix(qid)
    require(len(prefix) == 2 and [r['tag'] for r in prefix] == ['fast_plan', 'fast_screen'] and
            len({r['ticket'] for r in prefix}) == 2, 'prefix')
    return Binding(run_id, qid, origin, provenance, bundle._epoch, g.CANDIDATE, GATE, digest(frozen.snapshot), seal,
                   pin([g.prior.ref(r) for r in prefix]), digest(frozen.control), digest(frozen.treatment))


def _check_expansion(before, after, query):
    """Only one new ordered retrieval round. The external verifier checks actual execution."""
    require(list(after) == list(before), 'expanded_schema')
    for key in before:
        if key not in ('docs', 'events', 'rounds'):
            require(wire(before[key]) == wire(after[key]), 'expanded_mutation')
    require(wire(after['rounds']) == wire(before['rounds'] + [dict(tag='SEARCH_EXPANDED', queries=[query])]),
            'expanded_round')
    require(len(after['events']) == len(before['events']) + 1 and
            wire(after['events'][:-1]) == wire(before['events']), 'expanded_events')
    e = after['events'][-1]
    old, docs = before['docs'], after['docs']
    require(list(docs)[:len(old)] == list(old), 'expanded_admission_order')
    require(list(e) == ['stage', 'seconds', 'usage', 'tag', 'round', 'queries', 'new_docs', 'total_docs',
                        'dense_hits', 'rerank', 'top'] and e['stage'] == 'retrieve' and e['usage'] is None and
            e['tag'] == 'SEARCH_EXPANDED' and type(e['round']) is int and e['round'] == 1 and e['queries'] == [query]
            and e['total_docs'] == len(docs) and e['new_docs'] == len(docs) - len(old), 'expansion_event')
    scores = {}
    pids = set()
    for k, d in docs.items():
        require(list(d) == [*g.base.STATIC, 'rrf', 'rounds', 'passages'] and d['key'] == k and
                type(d['rrf']) is float and math.isfinite(d['rrf']) and d['rrf'] > 0, 'expanded_doc')
        if k in old:
            prior = old[k]
            if '1' not in d['rounds']:
                require(wire(d) == wire(prior), 'unhit_change')
            else:
                require(list(d['rounds']) == ['0', '1'] and wire(d['rounds']['0']) == wire(prior['rounds']['0'])
                        and d['rrf'] > prior['rrf'] and all(wire(d[f]) == wire(prior[f]) for f in g.base.STATIC),
                        'expanded_identity')
                pairs = list(prior['passages'].items())
                require(wire(list(d['passages'].items())[:len(pairs)]) == wire(pairs), 'passage_rewrite')
        else:
            require(list(d['rounds']) == ['1'], 'late_doc_round')
        for pid, p in d['passages'].items():
            require(pid and pid not in pids and list(p) == ['section', 'kind', 'text'] and
                    isinstance(p['section'], str) and isinstance(p['text'], str) and
                    (p['kind'] is None or isinstance(p['kind'], str)), 'passage_schema')
            pids.add(pid)
        if '1' in d['rounds']:
            score = d['rounds']['1']
            require(type(score) is float and math.isfinite(score) and score > 0, 'expanded_score')
            scores[k] = score
    top = sorted(scores, key=lambda k: (-scores[k], k))[:30]
    require(wire(e['top']) == wire([[k, round(scores[k], 4)] for k in top]) and
            type(e['dense_hits']) is list and all(k in scores for k in e['dense_hits']), 'expanded_top')
    rank = e['rerank']
    if scores:
        require(list(rank) == ['keys', 'logits', 'seconds'] and len(rank['keys']) == len(rank['logits']) > 0
                and len(set(rank['keys'])) == len(rank['keys']) and set(rank['keys']) <= set(scores) and
                all(type(v) in (int, float) and math.isfinite(v) for v in rank['logits']), 'expanded_rerank')
    else:
        require(rank == {}, 'empty_rerank')
    for part in (e, rank) if rank else (e,):
        require(type(part['seconds']) in (int, float) and 0 <= part['seconds'] < math.inf, 'expanded_time')


class _Abort(BaseException):
    """Cross the pinned core's Exception catch; a contract failure is never a ballot."""


class Continuation:
    """One-shot. No trusted providers built in. Callers supply separate external witnesses.

    authority.claim(binding) -> True: verify source/environment/branch + atomic single-use claim.
    authority.authorize(request) -> True: reserve exact new request, check global history and limits.
    authority.verify(request, receipt) -> True: independently attest the actual new work and ticket.
    model(request) / expand(request) -> Receipt. Expansion is LOCAL ONLY: raw contains an ordered
    private State and query. Its receipt payload is the ordered State after ONE natural retrieval.
    A model receipt payload is canonical {prompt, completion, finish, value} public JSON only.
    """
    spans_of = pipeline.Harness.spans_of

    def __init__(self, bundle, qid, frozen, run_id, *, authority=None, model=None, expand=None):
        self.bundle, self.qid, self.frozen, self.run_id = bundle, qid, frozen, run_id
        self.authority, self.model, self.expand = authority, model, expand
        self.used = False
        self.attempts, self.verified = [], []
        self.cfg = dict(llm=dict(model=g.prior.QWEN, thinking=False),
                        fast=dict(enabled=True, admission='qwen', whole='keyed', reader_overlap='result_first',
                                  reader_headroom=True))

    def _fail(self, code):
        raise _Abort(code)

    def _exchange(self, stage, raw):
        previous = self.attempts[-1][0] if self.attempts else None
        allowed = {None: ('read',), 'read': ('expand', 'write'), 'expand': ('supplement', 'write'),
                   'supplement': ('write',), 'write': ('local',), 'local': ('whole',), 'whole': ()}
        require(stage in allowed[previous] and len(self.attempts) == len(self.verified), 'transition')
        if previous == 'expand' and stage == 'write':
            e = self.state.events[-1]
            require(e['stage'] == 'fast_window' and e['supplement'] and e['displayed'] == 0, 'missing_supplement')
        req = Request(self.binding, len(self.attempts) + 1, stage, self.chain, digest(raw), raw)
        handler = self.expand if stage == 'expand' else self.model
        require(callable(handler) and self.authority.authorize(req) is True, 'unauthorized_request')
        self.attempts.append((stage, req.identity(), req.request_sha256))  # spent even on failure
        receipt = handler(req)
        require(type(receipt) is Receipt and receipt.identity == req.identity() and
                receipt.origin == ('new_retrieval' if stage == 'expand' else 'new_model') and
                type(receipt.ticket) is str and receipt.ticket.strip() and receipt.ticket not in self.tickets and
                type(receipt.payload) is bytes and receipt.payload_sha256 == digest(receipt.payload), 'receipt_binding')
        require(self.authority.verify(req, receipt) is True, 'receipt_unproven')
        obj = _decode(receipt.payload)
        self.tickets.add(receipt.ticket)
        self.chain = pin([req.identity(), receipt.ticket, receipt.payload_sha256])
        self.verified.append((stage, receipt.ticket, receipt.payload_sha256, self.chain))
        return obj

    def retrieve(self, s, queries, tag, rrf_k=60):
        try:
            if tag == 'initial':
                require(self.state is None and self.prefix_used == 1 and rrf_k == 60, 'initial_cut')
                expected = _decode(self.frozen.snapshot)
                require(digest(self.frozen.snapshot) == self.binding.snapshot_sha256 and
                        queries == expected['rounds'][0]['queries'] and len(s.events) == 1 and
                        g.normalized(s.events[0], self.prefix[0]['ticket']) ==
                        g.normalized(expected['events'][0], self.prefix[0]['ticket']), 'initial_request')
                for k in ('qid', 'question', 'plan', 'answer', 'done', 'spans', 'evidence'):
                    require(wire(vars(s)[k]) == wire(expected[k]), 'initial_identity')
                require(not s.docs and not s.rounds, 'not_empty')
                s.docs, s.rounds, s.events = expected['docs'], expected['rounds'], expected['events']
                require(wire(vars(s)) == self.frozen.snapshot, 'mount_drift')
                self.state = s
                return
            require(s is self.state and self.prefix_used == 2 and tag == 'SEARCH_EXPANDED' and rrf_k == 20 and
                    len(s.rounds) == 1 and len(queries) == 1 and queries[0].strip() and
                    s.events[-1]['stage'] == 'fast_bind' and not s.events[-1]['supplement'] and
                    self.verified[-1][0] == 'read', 'unsolicited_expansion')
            before = _decode(wire(vars(s)))
            after = self._exchange('expand', wire(dict(state=before, tag=tag, queries=queries, rrf_k=rrf_k)))
            _check_expansion(before, after, queries[0])
            require(wire(vars(s)) == wire(before), 'mutated_in_flight')
            s.docs, s.rounds, s.events = after['docs'], after['rounds'], after['events']
        except g.Unknown as exc:
            self._fail(str(exc))
        except Exception:
            self._fail('retrieval_error')

    def _backend(self, stage, raw):
        try:
            if self.prefix_used < 2:
                r = self.prefix[self.prefix_used]
                require(stage == ('plan', 'screen')[self.prefix_used] and raw == r['raw'] and
                        r['qid'] == self.qid and r['request_sha256'] == digest(raw), 'replay_mismatch')
                self.prefix_used += 1
                return {k: deepcopy(r[k]) for k in ('prompt', 'completion', 'finish', 'value')}
            if not self.attempts:
                require(self.state is not None and stage == 'read' and raw == self.frozen.treatment and
                        digest(raw) == self.binding.treatment_sha256 and raw != self.frozen.control, 'first_read')
            body = _decode(raw)
            require(stage in CAP and stage not in ('plan', 'screen') and body['max_tokens'] == CAP[stage]
                    and body['model'] == g.prior.QWEN, 'model_budget')
            reply = self._exchange(stage, raw)
            require(set(reply) == {'prompt', 'completion', 'finish', 'value'} and reply['finish'] == 'stop'
                    and type(reply['prompt']) is int and 0 < reply['prompt'] <= g.fast_core.CONTEXT - CAP[stage]
                    and type(reply['completion']) is int and 0 < reply['completion'] <= CAP[stage]
                    and g.fast_core.Draft202012Validator(body['response_format']['json_schema']['schema']).is_valid(
                        reply['value']), 'invalid_reply')
            self.model_checks.append((stage, digest(raw), pin([reply[k] for k in
                                                               ('prompt', 'completion', 'finish', 'value')])))
            return reply
        except g.Unknown as exc:
            self._fail(str(exc))
        except Exception:
            self._fail('transport_or_receipt_error')

    def _reconcile(self, s):
        """Join every attempt/result and the budget to this run's verified receipts."""
        summary = s.events[-1]
        events = [e for e in s.events if 'attempt' in e]
        stages = [stage for stage, *_ in self.verified if stage != 'expand']
        require([e['stage'] for e in events] == ['fast_' + k for k in ('plan', 'screen', *stages)]
                and len(self.model_checks) == len(stages), 'attempt_order')
        for e, expected, row in zip(events[:2], (self.ref.events[0], self.ref.events[3]), self.prefix, strict=True):
            require(g.normalized(e, row['ticket']) == g.normalized(expected, row['ticket']), 'prefix_result')
        for e, (stage, request_sha, reply_sha) in zip(events[2:], self.model_checks, strict=True):
            attempt, usage = e['attempt'], e['usage']
            require(attempt['stage'] == stage and attempt['request_sha256'] == request_sha
                    and attempt['cap'] == CAP[stage] and attempt['outcome'] == 'ok'
                    and attempt['model'] == usage['model'] == g.prior.QWEN
                    and all(attempt[k] == usage[k] for k in ('prompt', 'completion', 'finish', 'seconds'))
                    and pin([usage['prompt'], usage['completion'], usage['finish'], e['result']]) == reply_sha,
                    'receipt_event_drift')
        expanded = any(x[0] == 'expand' for x in self.verified)
        require(len(s.rounds) == 1 + expanded and
                len([e for e in s.events if e['stage'] == 'retrieve']) == len(s.rounds), 'round_ledger')
        require(summary['stage'] == 'fast_summary' and not summary['usage_unknown'] and not summary['incomplete']
                and summary['attempts'] == len(events) and summary['reserved'] == sum(e['attempt']['cap'] for e in events)
                and summary['reserved'] <= (3584 if expanded else 2944)
                and summary['metered_prompt'] == sum(e['usage']['prompt'] for e in events)
                and summary['metered_completion'] == sum(e['usage']['completion'] for e in events), 'ledger')
        return stages

    def _out(self, kind, reason, state=None):
        return Outcome(kind, reason, tuple(self.attempts), tuple(self.verified), state)

    def run(self):
        if self.used:
            return self._out('technical_error', 'already_spent')
        self.used = True
        try:
            require(self.authority is not None and callable(self.model), 'disabled')
            self.binding = verify(self.bundle, self.qid, self.frozen, self.run_id)
            self.prefix = self.bundle.prefix(self.qid)
            self.ref = self.bundle._refs[self.qid]
            self.model_checks = []
            self.prefix_used, self.state = 0, None
            self.tickets = {r['ticket'] for r in self.prefix}
            self.chain = pin(asdict(self.binding))
            require(self.authority.claim(self.binding) is True, 'unproven_or_spent')
            s = g.candidate().run(self, self.qid, self.bundle.empty(self.qid).question, backend=self._backend)
            require(self.prefix_used == 2 and s is self.state and self.attempts and
                    len(self.attempts) == len(self.verified), 'incomplete_run')
            summary = s.events[-1]
            stages = self._reconcile(s)
            status = summary['status']
            if status in SAFETY and not s.answer:
                return self._out('safety_rejection', status, s)
            require(status == 'delivered' and s.answer and stages[-3:] == ['write', 'local', 'whole']
                    and s.events[-2]['stage'] == 'fast_whole_check' and s.events[-2]['status'] == 'checked'
                    and not g.prior.export.verbatim_issues(s), 'non_delivery')
            return self._out('completed', status, s)
        except _Abort as exc:
            return self._out('technical_error', str(exc))
        except g.Unknown as exc:
            return self._out('technical_error', str(exc))
        except Exception:
            return self._out('technical_error', 'invalid_input_or_contract')
