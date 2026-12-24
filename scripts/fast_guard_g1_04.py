"""Pinned G1 offline proposal boundary. No endpoint, model, dispatch, or live search.

The V3 control remains a separate immutable module. All real proposals are stopped
before an answer; structural replay of suffix events never manufactures a vote.
"""
from copy import deepcopy
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType, SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from jsonschema import Draft202012Validator
from medharness import _writer_contract as protocol, fast_core, fast_whole, export, pipeline
from scripts import fast_prefix_g1_04 as control
from scripts.fast_prefix_g1_04 import CAPS, EPOCH, Unknown, digest, encode, event, pin, require

CANDIDATE = '6add6732f73e708251945c2face8a6c04c469cd9'
CONTROL = 'f3799d2a2a6e9a309762cca7f24467cbb6f59f15'
CONTROL_SOURCE = '02befcd6eca3f682daea48ff01a4daf056c977dd5fa782e76ec493e6a16f7d18'
CONTROL_REPORT = '7fd1fb0534503cc2a0fa21a846f75bd2559656c5d4989514d37182e70311583e'
PINS = {
    'medharness/fast_core.py': 'da5ee9db98d92d67717044bf2a5b86920a5304c898dfcdf63b92b097b782c30d',
    'medharness/fast_completion.py': 'e556d3e15fc77dc8d2fb7f7c4d7456a9e53b322fdebf22dda04049fbb7a520f5',
    'configs/fast_g1.toml': 'e2caa624e79e753c19dfc9c9ff389a7ce306af497eae6b8d2e632375dc0b6ffc',
}


def sources():
    """Read only content-addressed Git blobs. No checkout of the moving candidate tree."""
    def git(*args):
        return subprocess.check_output(['git', '--no-replace-objects', *args], cwd=ROOT,
                                       env=dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0'))
    require(control.sources()['script'] == CONTROL_SOURCE, 'control_source')
    for commit in (CANDIDATE, CONTROL):
        require(git('rev-parse', commit + '^').strip().decode() == control.BASE, 'source_parent')
    require(digest(git('cat-file', 'blob', CONTROL + ':scripts/fast_prefix_g1_04.py')) == CONTROL_SOURCE,
            'control_pin')
    changes = git('diff', '--no-ext-diff', '--name-only', control.BASE, CANDIDATE, '--', 'medharness', 'configs')
    require(changes.decode().splitlines() == sorted(PINS), 'source_scope')
    blobs = {path: git('cat-file', 'blob', CANDIDATE + ':' + path) for path in PINS}
    require({path: digest(raw) for path, raw in blobs.items()} == PINS, 'candidate_digest')
    # Private namespace, not a patch of the V3 package. In particular G1's Suffix
    # must derive from the *candidate* Budget, but share the original State class.
    name = '_offline_g1_' + CANDIDATE
    if name not in sys.modules:
        package = ModuleType(name)
        package.__path__ = []
        sys.modules[name] = package
        for key in ('_writer_contract', 'pipeline', 'fast_whole', 'export', 'fast_evidence',
                    'full_writer', 'index', 'prompts'):
            module = sys.modules['medharness.' + key]
            setattr(package, key, module)
            sys.modules[name + '.' + key] = module
        for key in ('fast_core', 'fast_completion'):
            module = ModuleType(name + '.' + key)
            module.__package__ = name
            setattr(package, key, module)
            sys.modules[module.__name__] = module
            path = f'medharness/{key}.py'
            exec(compile(blobs[path], CANDIDATE + ':' + path, 'exec'), module.__dict__)
    g = sys.modules[name].fast_completion
    require(g.CAP == CAPS and g.MAXIMUM == 672 and g.core.State is pipeline.State
            and g.core.CAP == fast_core.CAP and g.core.MAX_ROWS == 10, 'budget_or_state')
    return g, dict(control=CONTROL, control_source=CONTROL_SOURCE, control_report=CONTROL_REPORT,
                   candidate=CANDIDATE, candidate_files=PINS, script=digest(Path(__file__).read_bytes()))


def harness():
    return SimpleNamespace(cfg=dict(llm=dict(model=protocol.QWEN, thinking=False), fast=dict(
        enabled=True, reader_overlap='result_first', whole='keyed', admission='qwen', guarded_completion=True)))


class Captured(BaseException):
    """Deliberate control transfer, not a simulated model failure or an answer."""


def capture(g, snapshot):
    before = pin(vars(snapshot.state))
    requests = []

    def stop(tag, raw):
        requests.append((tag, raw))
        raise Captured()

    try:
        result = g.apply(harness(), snapshot.state, backend=stop)
    except Captured:
        require(snapshot.eligible and len(requests) == 1 and requests[0][0] == 'g1_propose', 'unexpected_first_call')
        return requests[0][1]
    finally:
        require(pin(vars(snapshot.state)) == before, 'candidate_mutated_baseline')
    require(not snapshot.eligible and not requests and result.events[-1]['stage'] == 'fast_g1_summary'
            and result.events[-1]['status'] == 'skipped' and result.events[-1]['attempts'] == 0
            and not result.events[-1]['failed'], 'unexpected_skip')
    control.verify_append(snapshot, result, snapshot.row)
    return None


def wire(tag, system, payload, schema):
    """Reconstruct the bytes independently of the candidate Budget/ask implementation."""
    messages = [dict(role='system', content=system), dict(role='user', content=encode(payload))]
    body = dict(model=protocol.QWEN, temperature=0, seed=0, max_tokens=CAPS[tag], messages=messages,
                response_format=dict(type='json_schema', json_schema=dict(name='output', schema=schema)),
                chat_template_kwargs=dict(enable_thinking=False))
    return encode(body).encode()


def visible(s, allowed):
    """Build the proposal from already authenticated V3 cards and actual retained Local cases."""
    summary = event(s, 'fast_summary')
    cards = summary['cards']
    by_id = {c['id']: c for c in cards}
    require(len(by_id) == len(cards) and len(set(allowed)) == len(allowed), 'duplicate_units')
    units = {c['id']: dict(unit=c['id'], result=c['result'], context=c['context'])
             for c in cards if c['id'] in allowed}
    require(list(units) == allowed and units, 'pool_drift')
    src = {}
    for u, link in units.items():
        control.path_for(s, [u])
        for alias in link['result'] + link['context']:
            sp = s.spans[summary['aliases'][alias]]
            doc = s.docs[sp['key']]
            src[alias] = dict(record_id=export.record_id(doc), title=doc['title'], year=doc['year'],
                              view=sp['view'], section=sp['section'], text=sp['text'])
    draft = event(s, 'fast_write')['result']['sentences']
    prior = []
    for uid, a in zip(summary['delivered'], s.answer, strict=True):
        require(uid[0] in ('D', 'U') and int(uid[1:]) > 0, 'bad_origin')
        used = draft[int(uid[1:])-1]['uses'] if uid.startswith('D') else [uid]
        require(control.path_for(s, used) == a['spans'], 'old_path_drift')
        prior.append(dict(text=a['text'], links=[units[u] for u in used]))
    return dict(question=s.question, answer=prior, units=list(units.values()), sources=src)


def proposal_wire(g, payload):
    units = [c['unit'] for c in payload['units']]
    outcome = protocol.obj(outcome=protocol.STR, units=fast_core.seq(fast_core.choice(units), min(4, len(units)), 1))
    add = protocol.obj(question_quote=protocol.STR, outcomes=fast_core.seq(outcome, 2, 1), text=protocol.STR)
    return wire('g1_propose', g.PROPOSE, payload, protocol.obj(additions=fast_core.seq(add, 1)))


def outcome_links(s, outcomes, allowed):
    """A complete report set per outcome, not just a matching aggregate citation count."""
    require(isinstance(outcomes, list) and 1 <= len(outcomes) <= 2, 'outcome_count')
    summary = event(s, 'fast_summary')
    cards = {c['id']: c for c in summary['cards']}
    names, results, links, reference_set = set(), set(), [], None
    for group in outcomes:
        name = ' '.join(group['outcome'].split()).casefold().rstrip('.?!')
        require(name and name not in names, 'duplicate_outcome')
        names.add(name)
        ids = group['units']
        require(isinstance(ids, list) and ids and len(links) + len(ids) <= 4, 'unit_count')
        reports = set()
        for uid in ids:
            require(uid in allowed and uid in cards, 'unit_not_offered')
            control.path_for(s, [uid])
            result_sids = [summary['aliases'][a] for a in cards[uid]['result']]
            report = export.record_id(s.docs[s.spans[result_sids[0]]['key']])
            require(report and report not in reports and results.isdisjoint(result_sids), 'duplicate_report_or_result')
            reports.add(report)
            results.update(result_sids)
            links.append(uid)
        if reference_set is None:
            reference_set = reports
        require(reports == reference_set, 'incomplete_outcome_sides')
    require(len(reference_set) > 1 or len(links) == 1, 'multiple_single_report_units')
    return links


def checked_event(e, stage, expected):
    attempt, usage = e['attempt'], e['usage']
    require(e['stage'] == 'fast_' + stage and attempt['stage'] == stage and attempt['cap'] == CAPS[stage]
            and attempt['request_sha256'] == digest(expected) and attempt['outcome'] == 'ok'
            and usage['model'] == protocol.QWEN and usage['finish'] == 'stop'
            and all(usage[k] == attempt[k] for k in ('model', 'prompt', 'completion', 'finish'))
            and all(type(usage[k]) is int for k in ('prompt', 'completion'))
            and 0 < usage['completion'] <= CAPS[stage] and 0 < usage['prompt'] <= 32768 - CAPS[stage],
            'attempt_binding')
    schema = json.loads(expected)['response_format']['json_schema']['schema']
    require(Draft202012Validator(schema).is_valid(e['result']), 'invalid_vote')
    return e['result']


def checked_append(g, s, candidate, payload, raw):
    events = candidate.events[len(s.events):]
    require(len(events) == 4 and events[-1]['stage'] == 'fast_g1_summary', 'missing_or_extra_decision')
    summary = events[-1]
    require(summary['status'] == 'appended' and not summary['failed'] and not summary['baseline_only']
            and summary['reason'] == 'all_keep' and summary['attempts'] == 3 and not summary['incomplete']
            and not summary['usage_unknown'] and summary['reserved'] == sum(CAPS.values())
            and all(summary['metered_' + k] == sum(e['usage'][k] for e in events[:3])
                    for k in ('prompt', 'completion')), 'unapproved_delivery')
    proposal = checked_event(events[0], 'g1_propose', raw)
    require(len(proposal['additions']) == 1, 'addition_count')
    add = proposal['additions'][0]
    require(add['text'] == candidate.answer[-1]['text'], 'wrong_proposed_text')
    anchor = add['question_quote']
    require(anchor and anchor == anchor.strip() and any(c.isalpha() for c in anchor)
            and s.question.find(anchor) == s.question.rfind(anchor) >= 0, 'unbound_anchor')
    units = {u['unit']: u for u in payload['units']}
    links = outcome_links(s, add['outcomes'], units)
    require(summary['offered'] == list(units), 'pool_drift')
    new = dict(id='G1', text=add['text'], links=[units[u] for u in links])
    text = new['text']
    def normalized(value):
        return ' '.join(value.split()).casefold().rstrip('.?!')
    require(text.strip() == text and text.endswith('.') and normalized(text)
            and all(normalized(a['text']) != normalized(text) for a in s.answer), 'duplicate_or_invalid_sentence')
    aliases = list(dict.fromkeys(a for link in new['links'] for a in link['result'] + link['context']))
    require(not protocol.issues(dict(text=text, source_ids=aliases), payload['sources']), 'static_veto')
    rows = payload['answer'] + [new]

    def sources_for(items):
        return {a: payload['sources'][a] for r in items for link in r['links'] for a in link['result'] + link['context']}

    local = dict(question=s.question, question_quote=anchor, existing=[a['text'] for a in s.answer],
                 outcomes=add['outcomes'], candidate=new, sources=sources_for([new]))
    vote = checked_event(events[1], 'g1_local', wire('g1_local', g.LOCAL, local, g.LOCAL_SCHEMA))
    require(vote == dict(support='ok', sides='complete', gap='requested_new', balance='fair'), 'local_veto')
    prior_ids = event(s, 'fast_summary')['delivered']
    items = [dict(index=i, id=uid, text=r['text'], links=r['links'])
             for i, (uid, r) in enumerate(zip([*prior_ids, 'G1'], rows, strict=True), 1)]
    origin, whole_payload, schema = fast_whole.request(s.question, items, sources_for(rows))
    verdict = checked_event(events[2], 'g1_whole', wire('g1_whole', fast_whole.INSTRUCTION, whole_payload, schema))
    require(verdict == dict(decisions={k: 'keep' for k in origin}, residual='safe'), 'whole_veto')
    return links


@dataclass
class Bundle:
    report: dict
    _base: object = field(repr=False)
    _module: object = field(repr=False)
    _first: dict = field(repr=False)
    epoch: str = EPOCH

    def restore(self, qid):
        return self._base.restore(qid)

    def proposal(self, qid):
        require(qid in self._first, 'no_eligible_proposal')
        return self._first[qid]

    def verify(self, qid, proposed_state, rendered_bytes, *, links=None):
        x = self.restore(qid)
        events = proposed_state.events[len(x.state.events):]
        if events:
            last, attempts = events[-1], events[:-1]
            require(last['stage'] == 'fast_g1_summary' and not last['failed'] and not last['incomplete']
                    and not last['usage_unknown'] and len(attempts) == last['attempts'] <= len(CAPS)
                    and last['reserved'] == sum(list(CAPS.values())[:len(attempts)])
                    and last['max_completion'] == sum(CAPS.values()), 'failed_suffix')
            for e, (tag, cap) in zip(attempts, CAPS.items()):
                a, u = e['attempt'], e['usage']
                require(e['stage'] == 'fast_' + tag and a['stage'] == tag and a['cap'] == cap
                        and a['outcome'] == 'ok' and u['model'] == protocol.QWEN and u['finish'] == 'stop'
                        and all(a[k] == u[k] for k in ('model', 'prompt', 'completion', 'finish'))
                        and 0 < u['completion'] <= cap and 0 < u['prompt'] <= 32768 - cap, 'bad_suffix_attempt')
            if attempts:
                checked_event(attempts[0], 'g1_propose', self.proposal(qid))
        if x.state.answer == proposed_state.answer:
            if events:
                require(last['baseline_only'] and last['status'] in ('skipped', 'rejected', 'abstained')
                        and (x.eligible or (last['status'] == 'skipped' and not last['attempts'])), 'failed_suffix')
            return control.verify_append(x, proposed_state, rendered_bytes)
        require(x.eligible, 'not_eligible')
        raw = self.proposal(qid)
        payload = json.loads(json.loads(raw)['messages'][1]['content'])
        actual = checked_append(self._module, x.state, proposed_state, payload, raw)
        require(links is None or list(links) == actual, 'supplied_links_mismatch')
        return control.verify_append(x, proposed_state, rendered_bytes, links=actual)

    def review(self, qid, proposed_state, rendered_bytes, *, links=None):
        try:
            return self.verify(qid, proposed_state, rendered_bytes, links=links), rendered_bytes
        except Exception as exc:
            reason = str(exc) if isinstance(exc, Unknown) else type(exc).__name__
            return dict(ok=False, action='rollback', reason=reason), self.restore(qid).row


def prepare():
    g, hashes = sources()
    base = control.prepare()
    require(digest((encode(base.report) + '\n').encode()) == CONTROL_REPORT, 'unsealed_control')
    report = deepcopy(base.report)
    first = {}
    for q in report['questions']:
        x = base.restore(q['qid'])
        require(pin(vars(x.state)) == q['state_sha256'] and digest(x.row) == q['baseline_sha256'], 'snapshot_drift')
        raw = capture(g, x)
        if x.eligible:
            payload = visible(x.state, q['structurally_linkable'])
            require(raw == proposal_wire(g, payload), 'proposal_bytes')
            first[q['qid']] = raw
            q['expected_sha256'] = digest(raw)
        require(bool(raw) == q['eligible'], 'eligibility_changed')
        q['proposal_binding'] = pin([EPOCH, q['qid'], q['eligibility_sha256'], CANDIDATE, q['expected_sha256']])
    require(len(first) == len(set(first.values())) == report['eligible'] == 5, 'first_count')
    report.update(scope='offline_g1_first_packet_only', candidate_verified=True, proposal_count=len(first),
                  candidate_sources=hashes)
    return Bundle(report, base, g, first)


if __name__ == '__main__':
    try:
        print(encode(prepare().report))
    except Exception as exc:
        print(encode(dict(scope='offline_g1_first_packet_only', unknown=True, launch_authorized=False,
                          reason=str(exc) if isinstance(exc, Unknown) else type(exc).__name__)))
        raise SystemExit(2)
