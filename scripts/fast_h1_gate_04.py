"""H1 Reader integrity gate, for an independently attested fresh initial retrieval.

No retrieval or model client here. prepare() verifies the archived control and the
restricted first pass. gate() accepts an external post-retrieve/pre-Screen State;
it neither executes it nor establishes origin. Its provenance SHA is a binding,
NOT proof of origin. Keep the returned bytes private. No dispatch authorization.
"""
from copy import deepcopy
import csv
from dataclasses import dataclass, replace
from functools import lru_cache
from importlib import import_module
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import fast_headroom_04 as base
from scripts.fast_headroom_04 import (Unknown, require, digest, encode, pin, pinned, pipeline,
                                     fast_core, prior, IDS, V2, V2_BATCH)

CANDIDATE = 'a6683e4f3ac264678908b4afe920e565dbddb082'
BLOBS = {'configs/fast_h1.toml': '257960d46451a1a9c8d3b8bba507fa72a7992d5bb93884d8586403cdc2e6359a',
         'medharness/fast_core.py': '3392b9ebd2959e46235686e8c0ad674a0c67bfc3d59329e073efede3e2009cd8',
         'medharness/fast_headroom.py': '15239b4268f7e2f1cc1376a7f8cdfded45cc9af4a3126eddc5eb2a143c842cb6'}
PINS = ROOT.parent / 'fast-headroom-01/data/local/headroom-01'
MANIFEST = '7ed8d221f90cc6b37d0ec3bfb4d3433958df9f8ce47bd341459e42cb5bf39108'
PAIRS = '06ae3e1991856dd037ff0c2f895f9c430d7ca5db13d8b072e43a8d2f582a5bb7'
CONTROL = '357e60591461904777d66b389cb56e1470dc4a99b3e8942930c3800cf11e5a1c'
FIRST = '328751fe5791e4f8e45d3363915543b707d95867514063da5a46c81919c197d6'


def wire(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


def git(*args):
    return subprocess.check_output(['git', '--no-replace-objects', *args], cwd=ROOT,
                                   env={'PATH': '/usr/bin:/bin', 'GIT_NO_LAZY_FETCH': '1',
                                        'GIT_OPTIONAL_LOCKS': '0', 'GIT_TERMINAL_PROMPT': '0'})


@lru_cache(maxsize=1)
def candidate():
    """Private candidate package; no substitution of any installed or original module."""
    require(all(Path(x.__file__).resolve().is_relative_to(ROOT) for x in (base, prior, pipeline, fast_core)),
            'foreign_import')
    require(prior.sources()['script'] == base.HELPER and digest(Path(base.__file__).read_bytes()) == FIRST,
            'parent_drift')
    require(git('rev-parse', CANDIDATE + '^').decode().strip() == prior.BASE and
            set(git('diff', '--name-only', '--no-ext-diff', prior.BASE, CANDIDATE).decode().splitlines()) ==
            {*BLOBS, 'tests/test_fast_headroom.py'}, 'candidate_lineage')
    data = {p: git('cat-file', 'blob', CANDIDATE + ':' + p) for p in BLOBS}
    require({p: digest(b) for p, b in data.items()} == BLOBS, 'candidate_blob')
    namespace = '_headroom04_' + CANDIDATE
    require(namespace not in sys.modules, 'occupied_private_package')
    package = ModuleType(namespace)
    package.__path__ = []
    sys.modules[namespace] = package
    for name in ('export', '_writer_contract', 'fast_evidence', 'full_writer', 'pipeline', 'fast_whole',
                 'index', 'prompts'):
        module = import_module('medharness.' + name)
        require(Path(module.__file__).resolve() == ROOT / 'medharness' / (name + '.py'), 'foreign_dependency')
        setattr(package, name, module)
        sys.modules[namespace + '.' + name] = module
    for name in ('fast_core', 'fast_headroom'):
        path = 'medharness/' + name + '.py'
        module = ModuleType(namespace + '.' + name)
        module.__package__ = namespace
        module.__file__ = CANDIDATE + ':' + path
        sys.modules[module.__name__] = module
        setattr(package, name, module)
        exec(compile(data[path], module.__file__, 'exec'), vars(module))
    core = package.fast_core
    require(core.State is pipeline.State and core.evidence is fast_core.evidence and core.CAP == fast_core.CAP,
            'candidate_dependency')
    return core


def normalized(event, ticket=None):
    """Exclude elapsed times only; an absent Plan ticket is supplied by the pinned callback."""
    e = deepcopy(event)
    parts = [e]
    if e['stage'] == 'retrieve':
        parts.append(e['rerank'])
    if 'attempt' in e:
        parts.extend([e['attempt'], e['usage']])
        require(ticket is not None and e['usage'].setdefault('ticket', ticket) == ticket, 'ticket')
    for part in parts:
        v = part['seconds']
        require(type(v) in (int, float) and math.isfinite(v) and v >= 0, 'elapsed')
        part['seconds'] = 0
    return wire(e)


@dataclass(frozen=True)
class _Ref:
    first: base.First
    prefix: tuple
    events: list
    plan: dict
    rounds: list
    control_sha: str
    treatment_sha: str
    # Rejection-only constraints. No late record, passage bytes or raw cumulative
    # score is ever installed into a projected State, or used to build a packet.
    later_bounds: dict


def _bounds(first, docs):
    return {k: (docs[k]['rrf'], tuple(digest(pid.encode()) for pid in docs[k]['passages']))
            for k, d in first.docs.items() if 'rrf' not in d}


def _capture(first, prefix, core, enabled):
    """Only the two public responses are available. Stop at the first Read POST."""
    env = base.InitialOnly(first)
    if enabled:
        env.cfg['fast']['reader_headroom'] = True
    s = pipeline.State(first.qid, first.question)
    aliases, packets, saved = {}, [], {}

    def backend(tag, raw):
        i = len(packets)
        require(i < 3 and tag == ('plan', 'screen', 'read')[i], 'prefix_order')
        packets.append(raw)
        if i == 2:
            saved.update(events=list(s.events), aliases=dict(aliases), spans=dict(s.spans),
                         evidence=list(s.evidence), plan=s.plan, rounds=s.rounds, raw=raw)
            raise base.Boundary()
        r = prefix[i]
        require(r['qid'] == first.qid and r['ordinal'] == i + 1 and r['tag'] == 'fast_' + tag and
                r['raw'] == raw and r['request_sha256'] == digest(raw) and r['finish'] == 'stop', 'prefix_wire')
        return {k: deepcopy(r[k]) for k in ('value', 'prompt', 'completion', 'finish')}

    budget = core.Budget(env, s, backend)
    facets = core._plan(s, budget)
    keys = core._screen(env, s, budget, facets)
    try:
        core._read(env, s, budget, facets, keys, aliases, [], challenge_cards=[])
    except base.Boundary:
        require(len(packets) == 3 and len(saved['events']) == 5, 'incomplete_capture')
        return saved
    raise Unknown('read_not_reached')


def _paths(capture):
    spans, aliases = capture['spans'], capture['aliases']
    require(list(aliases.values()) == capture['evidence'] == list(spans) and
            wire(aliases) == wire(capture['events'][4]['visible']), 'address_order')
    return [[a, sid, pin([spans[sid]['section'], spans[sid]['text']])] for a, sid in aliases.items()]


def _projection(first, old, new):
    """Independent wire edit: one additional complete record, two schema enums; nothing else."""
    initial = old['events'][4]
    keys = initial['keys']
    head, = [k for k, rank in old['events'][2]['ranks'].items() if rank == 1]
    d = first.docs[head]
    require(d['key'] == head == (d['pmid'] or d['pmcid']) and list(d['rounds']) == ['0'], 'rank_identity')
    full = base.InitialOnly(first).spans_of(dict(key=head, title='', abstract=d['abstract'], passages={}))
    charge = sum(len(wire([sp['text'], sp['section']])) + 18 for sp in full)
    expected = json.loads(old['raw'])
    payload = json.loads(expected['messages'][1]['content'])
    aliases, spans = dict(old['aliases']), dict(old['spans'])
    changed = head not in keys
    extra = {}
    if changed:
        require(initial['available'] == initial['displayed'] == len(spans) and len(keys) == len(payload['reports'])
                and full and 0 < charge <= initial['remaining'], 'not_complete')
        require(not any(d.get(field) and d[field] == first.docs[k].get(field) for k in keys
                        for field in ('pmid', 'pmcid')), 'duplicate_identity')
        rest = d['abstract']
        for i, sp in enumerate(full):
            sid, label = sp['id'], 'S' + str(len(aliases) + 1)
            rest = rest.lstrip()
            require(sid == f'{head}#a{i}' and sp['key'] == head and sp['view'] == 'abstract'
                    and sp['section'] == 'Abstract' and sid not in spans and label not in aliases
                    and sp['text'].strip() and rest.startswith(sp['text']), 'appended_source')
            rest = rest[len(sp['text']):]
            spans[sid], aliases[label], extra[label] = sp, sid, [sp['section'], sp['text']]
        require(not rest.strip(), 'incomplete_source')
        payload['reports'].append(dict(record_id=prior.export.record_id(d), title=d['title'], year=d['year'],
                                       lines=extra))
        expected['messages'][1]['content'] = wire(payload).decode()
        properties = expected['response_format']['json_schema']['schema']['properties']
        fields = properties['observations']['items']['properties']
        for key in ('result', 'context'):
            require(fields[key]['items']['enum'] == list(old['aliases']), 'old_schema')
            fields[key]['items']['enum'].extend(extra)
    require(wire(expected) == new['raw'] and (new['raw'] != old['raw']) == changed, 'nonlocal_change')
    require(wire(aliases) == wire(new['aliases']) and wire(spans) == wire(new['spans']), 'new_source_drift')
    after = new['events'][4]
    note = after['headroom']
    reason = 'added' if changed else 'already_selected'
    require(note['reason'] == reason and note['head'] == head and note['screen_keys'] == keys
            and note['added'] == (head if changed else None) and note['prior_remaining'] == initial['remaining']
            and after['keys'] == keys + ([head] if changed else []) and not after['supplement']
            and after['line_budget'] == initial['line_budget'] == 18500
            and after['remaining'] == initial['remaining'] - (charge if changed else 0)
            and after['displayed'] == initial['displayed'] + len(extra)
            and after['available'] == initial['available'] + len(extra), 'window_budget')
    paths = _paths(old)
    actual = _paths(new)
    require(actual[:len(paths)] == paths, 'old_address_drift')
    return dict(reason=reason, rank1=head, keys=keys, abstract_bytes=len(d['abstract'].encode()),
                abstract_hash=digest(d['abstract'].encode()), abstract_lines=len(full), abstract_charge=charge,
                available=initial['available'], shown=len(paths), extra=len(extra), before=initial['remaining'],
                after=after['remaining'], prior=paths, appended=actual[len(paths):])


def _pair(ref, first):
    old = _capture(first, ref.prefix, fast_core, False)
    new = _capture(first, ref.prefix, candidate(), True)
    for item in (old, new):
        require(wire(item['rounds']) == wire(ref.rounds) and wire(item['plan']) == wire(ref.plan), 'plan_rounds')
        for i, e in enumerate(item['events'][:4]):
            ticket = ref.prefix[{0: 0, 3: 1}[i]]['ticket'] if i in (0, 3) else None
            target = first.retrieval if i == 1 else ref.events[i]
            require(normalized(e, ticket) == normalized(target, ticket), 'shared_prefix')
    require(normalized(old['events'][4]) == normalized(ref.events[4]), 'old_window')
    require(digest(old['raw']) == ref.control_sha and digest(new['raw']) == ref.treatment_sha, 'wire_pin')
    return old['raw'], new['raw'], _projection(first, old, new)


def _check_docs(ref, docs):
    """Check all identified values, and only necessary constraints on unidentified ones."""
    require(list(docs) == list(ref.first.docs), 'admission_order')
    seen = set()
    for k, expected in ref.first.docs.items():
        d = docs[k]
        require(list(d) == [*base.STATIC, 'rrf', 'rounds', 'passages'], 'doc_schema')
        require(wire([d[key] for key in base.STATIC]) == wire([expected[key] for key in base.STATIC]), 'metadata')
        require(wire(d['rounds']) == wire(expected['rounds']), 'rank_or_round')
        raw = d['rrf']
        require(type(raw) is float and math.isfinite(raw) and raw > 0, 'raw_type')
        passages = d['passages']
        require(type(passages) is dict, 'passage_map')
        if 'rrf' in expected:
            require(wire(raw) == wire(expected['rrf']), 'known_raw')
        else:
            upper, pids = ref.later_bounds[k]
            require(raw < upper, 'raw_not_initial')
            require(tuple(digest(p.encode()) for p in passages) == pids[:len(passages)], 'passage_prefix')
        before = expected['passages']
        if isinstance(before, base.NoPassageAccess):
            require(before.present is None or bool(passages) == before.present, 'forced_presence')
        else:
            require(wire(before) == wire(passages), 'known_passages')
        for pid, p in passages.items():
            require(type(pid) is str and pid and pid not in seen and list(p) == ['section', 'kind', 'text']
                    and isinstance(p['section'], str) and (p['kind'] is None or isinstance(p['kind'], str))
                    and isinstance(p['text'], str), 'passage_identity')
            seen.add(pid)


@dataclass(frozen=True)
class Frozen:
    snapshot: bytes
    control: bytes
    treatment: bytes
    report: dict


def _state_types(obj, path=()):
    # JSON silently turns integer keys into strings and tuples into lists. The
    # retriever itself constructs top as list[tuple]; allow that one conversion.
    if type(obj) is dict:
        for key, value in obj.items():
            require(type(key) is str, 'non_string_key')
            _state_types(value, (*path, key))
    elif type(obj) is list:
        for i, value in enumerate(obj):
            _state_types(value, (*path, i))
    elif type(obj) is tuple:
        require(len(path) == 4 and path[:3] == ('events', 1, 'top') and len(obj) == 2, 'unexpected_tuple')
        for i, value in enumerate(obj):
            _state_types(value, (*path, i))
    else:
        require(obj is None or type(obj) in (str, int, float, bool), 'non_json_type')


def _gate(ref, state, provenance_sha256, epoch):
    require(type(provenance_sha256) is str and re.fullmatch('[a-f0-9]{64}', provenance_sha256)
            and len(set(provenance_sha256)) > 1, 'external_provenance_required')
    require(type(state) is pipeline.State, 'state_class')
    # Copy once into immutable, ordered JSON before deriving either boundary.
    _state_types(vars(state))
    snapshot = wire(vars(state))
    data = json.loads(snapshot)
    first = ref.first
    empty = vars(pipeline.State(first.qid, first.question))
    require(list(data) == list(empty) and wire(data) == snapshot, 'state_schema')
    for k in ('qid', 'question', 'spans', 'evidence', 'answer', 'done'):
        require(wire(data[k]) == wire(empty[k]), 'not_initial:' + k)
    require(wire(data['rounds']) == wire(ref.rounds) and wire(data['plan']) == wire(ref.plan), 'input_drift')
    events = data['events']
    require(len(events) == 2 and [e['stage'] for e in events] == ['fast_plan', 'retrieve'], 'state_cut')
    t = ref.prefix[0]['ticket']
    require(normalized(events[0], t) == normalized(ref.events[0], t), 'plan_receipt')
    require(normalized(events[1]) == normalized(ref.events[1]), 'retrieval_observables')
    _check_docs(ref, data['docs'])
    fresh = replace(first, docs=data['docs'], retrieval=events[1])
    control, treatment, details = _pair(ref, fresh)
    require(wire(vars(state)) == snapshot, 'input_changed')
    report = dict(qid=first.qid, epoch=epoch, provenance_sha256=provenance_sha256,
                  snapshot_sha256=digest(snapshot), control_sha256=digest(control),
                  treatment_sha256=digest(treatment), changed=control != treatment,
                  ordered_addresses_sha256=pin(details['prior'] + details['appended']),
                  prefix_sha256=pin([prior.ref(r) for r in ref.prefix]),
                  origin='fresh_retrieval', observable_checks=True, historical_complete_equality_certified=False,
                  historical_unknown=list(first.blocked), origin_independently_verified_by_gate=False,
                  external_attestation_required=True, dispatch_authorized=False)
    return Frozen(snapshot, control, treatment, dict(report, seal_sha256=pin(report)))


class Bundle:
    def __init__(self, refs, report):
        self._refs = refs
        self._epoch = report['epoch']
        self.report = report

    def empty(self, qid):
        ref = self._refs[qid]
        return pipeline.State(qid, ref.first.question)

    def prefix(self, qid):
        return deepcopy(self._refs[qid].prefix)

    def gate(self, qid, state, *, provenance_sha256):
        try:
            return _gate(self._refs[qid], state, provenance_sha256, self._epoch)
        except Unknown:
            raise
        except Exception:
            raise Unknown('malformed_state_or_boundary') from None


def _sizes(raw):
    v = json.loads(raw)
    return dict(sha256=digest(raw), wire=len(raw), messages=sum(len(m['content'].encode()) for m in v['messages']),
                schema=len(wire(v['response_format'])), cap=v['max_tokens'])


def prepare():
    candidate()
    history = base.audit()
    require(digest(wire(history) + b'\n') == CONTROL, 'control_digest')
    manifest = json.loads(pinned(PINS / 'manifest.json', MANIFEST))
    pairs = list(csv.DictReader(pinned(PINS / 'pairs.tsv', PAIRS).decode().splitlines(), delimiter='\t'))
    batch = json.loads(pinned(V2 / 'batch.json', V2_BATCH))
    idx = batch['public']['index_sha256']
    require(manifest['parent'] == prior.BASE and manifest['commit'] == CANDIDATE and
            manifest['batch'] == V2_BATCH and manifest['index'] == idx, 'manifest_source')
    index = json.loads(pinned(V2 / 'public/index.json', idx))
    traces = {t['qid']: t['sha256'] for t in index['traces'] if t['state_known']}
    slots, refs = [], {}
    for qid, row, pair, control in zip(IDS, manifest['rows'], pairs, history['slots'], strict=True):
        slot = len(slots) + 1
        require(row['qid'] == qid and row['trace_sha256'] == traces[qid] and slot == control['slot'], 'slot_pin')
        trace = json.loads(pinned(V2 / 'traces' / (qid + '.json'), traces[qid]))
        events = trace['events'][:5]
        first = base.project(qid, trace['question'], trace['docs'], events[1], events[2]['pool'])
        # public_calls verifies the sealed ledger. Retain no Reader reply or later votes.
        plan, screen, read = base.metrics.public_calls(V2, qid, batch_sha256=V2_BATCH)[:3]
        require(row['ticket'] == read['index'] and control['stage_sha256']['read'] == read['request_sha256'],
                'control_ticket')
        ref = _Ref(first, (plan, screen), events, trace['plan'], trace['rounds'][:1],
                   read['request_sha256'], row['treatment']['sha256'], _bounds(first, trace['docs']))
        original, treatment, details = _pair(ref, first)
        raw, new = _sizes(original), _sizes(treatment)
        require(original == read['raw'] and row == dict(qid=qid, ticket=read['index'], trace_sha256=traces[qid],
                raw=raw, treatment=new, **details), 'manifest_mismatch')
        fields = [slot, details['reason'], details['available'], details['shown'], details['before'],
                  details['extra'], details['after'], raw['messages'], new['messages'], raw['sha256'], new['sha256']]
        require(list(pair.values()) == list(map(str, fields)), 'pairs_mismatch')
        changed = treatment != original
        total = control['history']['calls']
        kept = 2 if changed else total
        slots.append(dict(slot=slot, qid=qid, changed=changed, reason=details['reason'],
                          retained=kept, invalidated=total - kept, historical_unknown=list(first.blocked),
                          prior_count=len(details['prior']), appended_count=len(details['appended']),
                          prior_pin=pin(details['prior']), appended_pin=pin(details['appended']),
                          prefix_pin=pin([prior.ref(plan), prior.ref(screen)]), history_pin=control['history'],
                          control=raw, treatment=new))
        refs[qid] = ref
    kept = sum(x['retained'] for x in slots)
    invalid = sum(x['invalidated'] for x in slots)
    require([x['slot'] for x in slots if x['changed']] == [5, 6] and (kept, invalid) == (28, 9), 'partition')
    report = dict(scope='offline_restricted_boundary', dispatch_authorized=False, fresh_retrievals=0,
                  fresh_calls=0, historical_control_sha256=CONTROL, v3_execution_ok=False,
                  candidate=CANDIDATE, blobs=BLOBS, manifest=MANIFEST, pairs=PAIRS,
                  script=digest(Path(__file__).read_bytes()), all_changed_hypothetical=[12, 25],
                  retained=kept, invalidated=invalid, historical_control_calls=37, slots=slots)
    return Bundle(refs, dict(report, epoch=pin(report)))


if __name__ == '__main__':
    try:
        print(encode(prepare().report))
    except Exception as exc:
        print(encode(dict(blocked=True, dispatch_authorized=False,
                          reason=str(exc) if isinstance(exc, Unknown) else type(exc).__name__)))
        raise SystemExit(2)
