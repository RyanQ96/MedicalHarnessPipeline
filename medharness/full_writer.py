"""Default-off final Writer. Active outcome navigation suppresses unadmitted fallback."""
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
import time
from urllib.parse import urlsplit

from . import _writer_contract as protocol, export
from ._writer_contract import require


CLAIM_BOUNDARY = """

Organize the answer around the comparisons the question asks for. Preserve each important result as
an independently supported statement. Before tying observations together, check that the cards for
that sentence establish the identity, population, comparison and timing on BOTH sides. Do not borrow
those details from the question, a different sentence, or a card you did not cite. If a result's
subject or endpoint is defined elsewhere in its report, pair that result card with the defining card.
If this leaves no room for another study, give that study its own sentence in a parallel form instead
of joining the claims. Use a descriptive attribution when the study name is not established. State
only the relationship supported by the sources: sequence is not causation, and co-reported statistics
need not follow from one another. Keep the supported observation even if a stronger link is uncertain."""


def instruction(option):
    revision = option.get('revision', 'original')
    if revision == 'original':
        return protocol.WRITE
    if revision in ('complete_comparisons', 'preserve_comparisons', 'preserve_explicit'):
        require(option['order'] == 'uses_first', 'invalid first-draft order')
        return protocol.WRITE
    require(revision == 'claim_boundary' and option['order'] == 'uses_first', 'unknown treatment')
    return protocol.WRITE + CLAIM_BOUNDARY


def project(state):
    """Read exactly the single-report claims in the final state, not an earlier scope event."""
    singles, excluded, sources = [], [], {}
    for n, finding in enumerate(state.answer, 1):
        path = finding['spans']
        require(path and len(set(path)) == len(path) and finding['text'].strip(), 'bad binding')
        reports = set()
        for sid in path:
            sp = state.spans[sid]
            key = sp['key']
            doc = state.docs[key]
            if sp['view'] == 'fulltext':
                address = doc.get('pmcid') and sid.startswith(doc['pmcid'] + ':')
            else:
                address = sid.startswith(key + '#')
            require(address and sp['id'] == sid and sp['text'].strip()
                    and doc['key'] == key == doc['pmid'], 'broken excerpt address')
            reports.add(key)
        if len(reports) != 1:
            excluded.append(n)
            continue
        singles.append(finding)
    ids = sorted({s for r in singles for s in r['spans']}, key=lambda x: sha256(x.encode()).digest())
    aliases = {sid: f'S{j}' for j, sid in enumerate(ids, 1)}
    for sid, label in aliases.items():
        sp = state.spans[sid]
        doc = state.docs[sp['key']]
        sources[label] = dict(record_id=export.record_id(doc), title=doc['title'], year=doc['year'],
                              view=sp['view'], section=sp['section'], text=sp['text'])
    cards = [dict(id=f'U{j}', text=r['text'], source_ids=[aliases[s] for s in r['spans']])
             for j, r in enumerate(singles, 1)]
    return dict(question=state.question, cards=cards, sources=sources), {v: k for k, v in aliases.items()}, excluded


def expand(payload, draft, *, relations=None, audit=None):
    paths = {c['id']: c['source_ids'] for c in payload['cards']}
    rows = []
    for position, sentence in enumerate(draft['sentences'], 1):
        if relations is not None and 'witnesses' in sentence:
            from .relation_witnesses import resolve
            sides = resolve(sentence, *relations)
            uses = [side['card'] for side in sides]
            require(all(w['result'] in paths[w['card']] for w in sides), 'result outside card')
            if audit is not None:
                audit.append(dict(position=position, outcome=sentence['outcome'], sides=sides))
        else:
            uses = sentence['uses']
            require(1 <= len(uses) <= 2 and len(set(uses)) == len(uses) and set(uses) <= paths.keys(),
                    'unknown or repeated card')
        require(sentence['text'].strip(), 'blank sentence')
        ids = list(dict.fromkeys(s for card in uses for s in paths[card]))
        rows.append(dict(text=sentence['text'], source_ids=ids))
    return rows


def _unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'duplicate key')
    return obj


def _local(cfg, tag, raw, *, raw_content=False, transport_meta=None):
    """Exactly one POST. Never forward elsewhere, retry or persist a raw model response."""
    role = cfg['llm' if tag == 'write' else 'verifier']
    url = urlsplit(role['base_url'])
    require(url.scheme == 'http' and url.hostname == '127.0.0.1' and url.port
            and url.path in ('', '/') and not (url.query or url.fragment or url.username or url.password),
            'explicit local endpoint required')
    require(role['model'] == (protocol.QWEN if tag == 'write' else protocol.GPT), 'model mismatch')
    conn = HTTPConnection('127.0.0.1', url.port, timeout=role.get('timeout', 300))
    try:
        conn.request('POST', '/v1/chat/completions', raw, {'Content-Type': 'application/json'})
        response = conn.getresponse()
        if transport_meta is not None and type(response.status) is int and 100 <= response.status <= 599:
            transport_meta['http_status'] = response.status
        require(response.status == 200, 'transport failure')
        reply = json.loads(response.read(), object_pairs_hook=_unique)
    finally:
        conn.close()
    require(reply['model'] == role['model'] and len(reply['choices']) == 1, 'unexpected model response')
    choice = reply['choices'][0]
    usage = reply['usage']
    result = dict(prompt=usage['prompt_tokens'], completion=usage['completion_tokens'],
                  finish=choice.get('finish_reason'), value=None)
    if result['finish'] != 'stop':
        return result
    msg = choice['message']
    if (msg.get('role', 'assistant') != 'assistant' or msg.get('tool_calls') or msg.get('refusal')
            or (tag == 'write' and (msg.get('reasoning_content') or msg.get('reasoning')))):
        return result
    text = msg.get('content')
    if not isinstance(text, str) or any(t in text.lower() for t in ('<think>', '</think>', '<¦channel¦>')):
        return result
    if raw_content:
        # The rewrite decoder must see duplicate keys and field order, not re-encoded JSON.
        result['value'] = text
        return result
    try:
        result['value'] = json.loads(text, object_pairs_hook=_unique)
    except ValueError:
        pass
    return result


def _navigation_enabled(option, shared_write):
    enabled = option.get('outcome_navigation', False)
    require(type(enabled) is bool, 'invalid outcome_navigation switch')
    if enabled:
        require(option.get('enabled') is True and shared_write is None
                and option.get('order') == 'uses_first' and option.get('revision') == 'preserve_explicit'
                and option.get('outcome_map', 'off') == 'off'
                and type(option.get('relation_completion', False)) is bool
                and option.get('relation_witnesses', False) is False
                and not any(option.get(k) for k in ('inline', 'inline_card_evidence', 'evidence_menu',
                                                     'evidence_rebind', 'reminder')),
                'outcome_navigation requires plain P1, optionally with its original relation_completion')
    return enabled


def _navigation_input(state, payload, aliases):
    from .outcome_navigation import qualify
    audit = qualify(state, payload, aliases)
    if not audit['eligible']:
        return payload, audit
    return dict(payload, comparison_to_check=audit['navigation']), audit


def navigation_preflight(state, option):
    """Build both exact W1 requests in memory, with no backend or state changes.

    Supply the enabled candidate full_writer section. An empty single-report
    projection gives no W1 on either path and therefore no packet hashes.
    """
    require(_navigation_enabled(option, None), 'enable outcome_navigation to compare W1')
    payload, aliases, _ = project(state)
    data, audit = _navigation_input(state, payload, aliases)
    control = candidate = None
    if payload['cards']:
        schema = protocol.schema(payload, 'B')
        control = protocol.wire('write', instruction(option), payload, schema)
        candidate = protocol.wire('write', instruction(option), data, schema)
        # Independently remove the sole permitted difference from the serialized W1.
        request = json.loads(candidate)
        user = json.loads(request['messages'][1]['content'])
        if audit['eligible']:
            require(user.pop('comparison_to_check') == audit['navigation'], 'navigation drift')
        request['messages'][1]['content'] = protocol.line(user)
        require(json.dumps(request, ensure_ascii=False, allow_nan=False,
                           separators=(',', ':')).encode() == control, 'W1 drift')
        require((candidate != control) == audit['eligible'], 'activation drift')
    return dict(audit=audit, control=control, candidate=candidate,
                control_sha256=sha256(control).hexdigest() if control else None,
                candidate_sha256=sha256(candidate).hexdigest() if candidate else None,
                delta_bytes=len(candidate or b'') - len(control or b''))


def deliver(harness, state, *, backend=None, shared_write=None):
    """One preassigned order, never a tournament. Keep candidate failure and fallback distinct.

    full_writer.outcome_map = 'direct' or 'map' requires the original shared_write
    (.request bytes, .json bytes). Only the rewrite backend returns raw JSON in value.
    """
    cfg = harness.cfg
    option = cfg.get('full_writer', {})
    if option.get('enabled') is not True:
        return
    navigate = _navigation_enabled(option, shared_write)
    original, evidence = state.answer, state.evidence
    summary = dict(original=original, prior_evidence=evidence, fallback=True, attempts=0,
                   order=option.get('order'), candidate=[], admitted=[])
    start = time.time()
    phase = 'projection'

    variant = option.get('outcome_map', 'off')
    rebind = option.get('evidence_rebind') is True
    local_vote = None

    def ask(tag, system, data, schema, *, decode=None):
        nonlocal phase, local_vote
        phase = tag
        role = 'write' if tag in ('complete', 'rewrite') else tag.removeprefix('rebind_')
        raw = protocol.wire(role, system, data, schema, serialized=tag == 'rewrite')
        t0 = time.time()
        summary['attempts'] += 1
        usage, ok = None, False
        try:
            if backend is not None:
                reply = backend(tag, raw)
            elif tag == 'rewrite':
                reply = _local(cfg, role, raw, raw_content=True)
            else:
                reply = _local(cfg, role, raw)
            p, c = reply['prompt'], reply['completion']
            require(type(p) is int and p > 0 and type(c) is int and c >= 0, 'usage')
            usage = dict(model=protocol.QWEN if role == 'write' else protocol.GPT,
                         prompt=p, completion=c, seconds=round(time.time() - t0, 3))
            require(reply['finish'] == 'stop' and 0 < c <= protocol.CAP[role]
                    and p + protocol.CAP[role] <= 32768, 'unfinished or over budget')
            value = reply['value']
            if decode is not None:
                value = decode(value)
            else:
                require(Draft202012Validator(schema).is_valid(value), 'malformed reply')
            if rebind and tag == 'local':
                local_vote = value
            ok = True
            return value
        finally:
            state.log('full_writer_' + tag, t0, usage, request_sha256=sha256(raw).hexdigest(), valid=ok)

    try:
        from jsonschema import Draft202012Validator
        arm = {'text_first': 'A', 'uses_first': 'B'}[option['order']]
        relation_mode = option.get('relation_witnesses', False)
        require(type(relation_mode) is bool, 'invalid relation switch')
        bind_summary = option.get('relation_completion', False)
        require(type(bind_summary) is bool, 'invalid relation completion switch')
        if relation_mode and bind_summary:
            summary['reason'] = 'conflicting_relation_modes'
            return
        if relation_mode or bind_summary:
            summary['relation_witnesses' if relation_mode else 'relation_completion'] = dict(positions=[])
            if (variant != 'off' or shared_write is not None or arm != 'B'
                    or option.get('revision') != 'preserve_explicit'
                    or any(option.get(k) for k in ('inline', 'inline_card_evidence', 'evidence_menu',
                                                   'evidence_rebind', 'reminder'))):
                summary['reason'] = 'relation_requires_plain_p1'
                return
        if variant != 'off':
            summary['outcome_map'] = variant
            require(variant in ('direct', 'map') and arm == 'B'
                    and option.get('revision') == 'preserve_explicit' and shared_write is not None
                    and not any(option.get(k) for k in ('evidence_menu', 'evidence_rebind', 'inline', 'reminder')),
                    'rewrite requires plain P1 and a frozen shared write')
        else:
            require(shared_write is None, 'shared write requires an explicit rewrite arm')
        if rebind:
            require(arm == 'B' and option.get('revision') == 'complete_comparisons'
                    and not option.get('evidence_menu'), 'rebind requires unexpanded B2')
        if option.get('evidence_menu') is True:
            from . import evidence_menu
            require(arm == 'B' and option.get('revision') == 'complete_comparisons',
                    'evidence menu requires B2')
            payload, aliases, excluded, summary['evidence_menu'] = evidence_menu.project(state)
        else:
            payload, aliases, excluded = project(state)
        summary.update(excluded_positions=excluded, aliases=aliases)
        if not payload['cards']:
            summary['reason'] = 'no_single_report'
            return
        summary['revision'] = option.get('revision', 'original')
        if relation_mode:
            from . import relation_witnesses
            relations = relation_witnesses.index(state, payload, aliases)
            system, data, schema = relation_witnesses.request(payload, *relations)
            relation_log = summary['relation_witnesses']
            relation_log.update(enabled='witness_options' in data, options=relations[0])
            draft = ask('write', system, data, schema)
        elif variant == 'off':
            data = payload
            if navigate:
                data, audit = _navigation_input(state, payload, aliases)
                if audit['eligible']:
                    summary['outcome_navigation'] = audit
            draft = ask('write', instruction(option), data, protocol.schema(payload, arm))
        else:
            from experiments.outcome_map import p1_rewrite
            phase = 'shared_write'
            shared = p1_rewrite.replay(payload, shared_write, summary)
            draft, expected, diagnostics = p1_rewrite.rewrite(payload, shared, variant, ask)
            phase = 'binding'
            require(Draft202012Validator(protocol.schema(payload, arm)).is_valid(draft), 'invalid P1 draft')
            if variant == 'map':
                summary['pre_complete_diagnostics'] = diagnostics
        summary['field_order'] = [list(s) for s in draft['sentences']]
        phase = 'binding'
        if relation_mode:
            rows = expand(payload, draft, relations=relations, audit=relation_log['positions'])
            by_position = {r['position']: [w['card'] for w in r['sides']] for r in relation_log['positions']}
            summary['uses'] = [by_position[i] if i in by_position else s['uses']
                               for i, s in enumerate(draft['sentences'], 1)]
        else:
            summary['uses'] = [s['uses'] for s in draft['sentences']]
            rows = expand(payload, draft)
        if variant != 'off':
            require(rows == expected, 'rewrite binding drift')
        if summary['revision'] in ('complete_comparisons', 'preserve_comparisons', 'preserve_explicit'):
            from . import comparison_completion
            summary['first_draft'] = [dict(text=s['text'], spans=[aliases[k] for k in s['source_ids']])
                                      for s in rows]
            plan = None
            if bind_summary:
                from . import relation_completion
                plan = relation_completion.offer(state, payload, aliases, summary['uses'], rows)
                summary['relation_completion'] = dict(status='off_path' if plan is None else 'offered', plan=plan)
            if plan is not None:
                decision = ask('complete', *relation_completion.request(payload, rows, plan))
                rows, summary['relation_completion'] = relation_completion.apply(rows, plan, decision)
            else:
                revised = ask('complete', *comparison_completion.request(
                    payload['question'], payload['sources'], rows,
                    preserve=summary['revision'] == 'preserve_comparisons',
                    explicit=summary['revision'] == 'preserve_explicit'))
                rows = comparison_completion.apply(rows, revised)
        proposed = [dict(text=s['text'], spans=[aliases[k] for k in s['source_ids']]) for s in rows]
        summary['candidate'] = proposed
        checks = protocol.admit(payload['sources'], rows, payload['question'], ask)
        summary.update(checks)
        if variant != 'off':
            # Do not report a filtered residual as a pass for the tested candidate.
            from dataclasses import replace
            if checks['status'] != 'global_checked' or checks['final_indices'] != list(range(1, len(rows) + 1)):
                summary['reason'] = 'rewrite_not_admitted'
                return
            if export.verbatim_issues(replace(state, answer=proposed)):
                summary['reason'] = 'non_verbatim'
                return
        kept = [proposed[i - 1] for i in checks['final_indices']]
        summary['admitted'] = kept
        if not kept:
            summary['reason'] = 'empty_after_admission'
            return
        phase = 'delivery'
        # Keep the frozen P7 admission unchanged; U1 can also be a scientific name.
        # The complete already-bound article paths are the only permissible source of new IDs.
        updated = list(dict.fromkeys(evidence + [sid for row in kept for sid in row['spans']]))
        state.answer, state.evidence = kept, updated
        summary.update(fallback=False, reason='delivered')
        if rebind:
            try:
                from . import evidence_rebind
            except ImportError as exc:
                summary['rebind'] = dict(status='import_error', error=type(exc).__name__, attempts=0)
            else:
                evidence_rebind.attempt(state, summary, local_vote, ask)
    except (OSError, HTTPException, ImportError, LookupError, TypeError, ValueError, AttributeError,
            RuntimeError, ArithmeticError) as exc:
        summary.update(reason=phase + '_failure', error=type(exc).__name__)
    finally:
        if 'outcome_navigation' in summary:
            audit = summary['outcome_navigation']
            pair = {side['card'] for side in audit['navigation']['sides']}
            # These count joint citations only, never inferred agreement or coverage.
            positions = [i for i, ids in enumerate(summary.get('uses', []), 1) if set(ids) == pair]
            audit['paired_draft_positions'] = positions
            audit['paired_kept_positions'] = [i for i in positions if i in summary.get('final_indices', [])]
            audit['blocked_upstream_fallback'] = summary['fallback']
            if summary['fallback']:
                # No draft or upstream comparison has passed this complete admission.
                # Keep original and failure in the event, with an explicit empty export.
                state.answer = []
        # Model durations are already counted once in the per-call events.
        state.log('full_writer', time.time(), elapsed=round(time.time() - start, 3), **summary)
