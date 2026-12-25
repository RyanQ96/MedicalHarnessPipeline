"""Trace one omitted scope relation to existing P1 addresses. No model or index."""
from hashlib import sha256
import re
from types import SimpleNamespace

from . import _writer_contract as protocol, export, question_scope, registry
from ._writer_contract import require
from .corpus import sentences


_GUIDE = """

Read {left} and {right} together as a fallible lead only. Check each report's own excerpts.
If requested and supported on both sides, explicitly compare the two findings on the same outcome
and population in one concise sentence using both IDs in uses. Distinguish the reports, arms,
timing and analyses. Never rely on one report's summary to say what multiple reports found.
Separate significance tests cannot establish opposite effects, heterogeneity, interaction,
mechanism or equivalence. A nonsignificant result does not prove no effect.
Keep core findings and each important single-trial estimate with its conditions and uncertainty
in independently supported sentences even if you omit the link. Do not repeat estimates in the
comparison or force a link."""


def _response(event):
    require(event['error'] is None and (event.get('usage') or {}).get('finish', 'stop') == 'stop',
            'incomplete_call')
    return event['response']


def _challenges(event):
    return {row['id'] for row in _response(event)['violations'] if row['reason'].strip()}


def _selection(events, pair):
    pool, merge = events['scope_pool'], events['scope_merge']
    candidates, eligible, selected = pool['candidates'], pool['eligible'], merge['selected']
    require(isinstance(eligible, list) and isinstance(selected, list)
            and len(set(pair)) == 2 and set(pair) <= set(selected) <= set(eligible) <= candidates.keys()
            and all(re.fullmatch(r'C[1-9][0-9]*', cid) for cid in selected)
            and len(set(eligible)) == len(eligible) and len(set(selected)) == len(selected),
            'unresolved_candidates')
    # preserve() emits direct picks in order, then uncovered facets' first choices.
    picked = _response(events['scope_pick'])['ids']
    require(isinstance(picked, list) and set(picked) <= set(eligible)
            and set(eligible) == {i for f in pool['facets'] for i in f['ids']}, 'pool_drift')
    nominated = []
    for facet in pool['facets']:
        ids = facet['ids']
        if not set(ids).intersection(nominated):
            nominated.append(next((cid for cid in picked if cid in ids), ids[0]))
    require(selected == [i for i in dict.fromkeys(picked + nominated) if i in selected],
            'selection_drift')
    challenged = _challenges(events['scope_revision'])
    confirmed = _challenges(events['scope_appeal']) if 'scope_appeal' in events else set()
    require(not set(selected).intersection(merge.get('withheld_fills', []))
            and not set(selected).intersection(challenged & confirmed)
            and (not challenged.intersection(selected) or 'scope_appeal' in events)
            and ('withheld_fills' not in merge or not (challenged - set(picked)).intersection(selected)),
            'scope_veto')
    original = [candidates[cid] for cid in selected] + [merge['relation']]
    require(merge['answer'] == original, 'selection_drift')
    return [candidates[cid] for cid in pair]


def _trace(state):
    # Never combine a verdict from one attempt with another attempt's selected rows.
    stages = [e['stage'] for e in state.events]
    chain = ['scope_pool', 'scope_pick', 'scope_revision']
    if 'scope_appeal' in stages:
        chain.append('scope_appeal')
    chain.extend(['contrast', 'contrast_check', 'scope_merge'])
    require(all(stages.count(stage) == 1 for stage in chain), 'missing_or_repeated_stage')
    start, end = stages.index('scope_pool'), stages.index('scope_merge')
    require(stages[start:end + 1] == chain and 'contrast_veto' not in stages
            and not any(s.startswith(('pair_', 'policy_audit')) for s in stages[:start])
            and not any(s.startswith(('scope_', 'contrast')) for s in stages[end + 1:]),
            'uncertain_history')
    events = dict(zip(chain, state.events[start:end + 1], strict=True))
    pool, merge = events['scope_pool'], events['scope_merge']
    require(merge['fallback'] is False and merge['relation'] and not merge.get('error')
            and not pool.get('error'), 'no_accepted_relation')
    contrast = _response(events['contrast'])
    require(_response(events['contrast_check'])['supported'] is True
            and contrast['kind'] in ('agree', 'mixed', 'scope'), 'unsupported_contrast')
    text = contrast['text'].strip()
    require(24 <= len(text) <= 650 and not re.search(r'\bC\d+\b|\[\d+\]', text)
            and text == merge['relation']['text'], 'changed_contrast')

    sides = _selection(events, [contrast['left'], contrast['right']])
    relation = merge['relation']
    require(merge['answer'] == state.answer[:len(merge['answer'])]
            and sum(r['text'] == relation['text'] and r['spans'] == relation['spans']
                    for r in state.answer) == 1, 'stale_merge')
    require(relation['spans'] == sides[0]['spans'] + sides[1]['spans'], 'changed_boundaries')
    return sides, merge, state.events[end + 1:]


def _identity(state, key):
    """Use available identifiers only to veto a pair, never to nominate one."""
    doc = state.docs[key]
    require(doc['key'] == doc['pmid'] == key and re.fullmatch(r'[1-9][0-9]*', key)
            and question_scope.years(state.question).accepts(doc), 'report_address')
    identity = {('pmid', key)}
    if doc.get('pmcid'):
        accession = doc['pmcid'].strip().upper()
        require(re.fullmatch(r'PMC[1-9][0-9]*(?:\.[0-9]+)?', accession), 'bad_pmcid')
        identity.add(('pmcid', accession.partition('.')[0]))
    if doc.get('doi'):
        doi = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', doc['doi'].strip().casefold())
        require(doi, 'bad_doi')
        identity.add(('doi', doi))
    texts = [doc['title'], doc.get('abstract') or '']
    texts.extend(p['text'] for p in doc.get('passages', {}).values())
    identity.update(('registration', code.upper()) for t in texts for code in registry._CODE.findall(t))
    for node in state.events:
        if node['stage'] == 'study_map' and node['key'] == key:
            if node.get('name'):
                identity.add(('study', ' '.join(node['name'].casefold().split())))
            identity.update(('registration', code.strip().upper()) for code in node['registrations'])
    return identity


def _check_address(doc, sp):
    """Check the exact sentence at this address, not a substring anywhere in the paper."""
    key, sid = doc['key'], sp['id']
    if sp['view'] == 'title':
        require(sid == key + '#t' and sp['section'] == 'Title' and sp['text'] == doc['title'],
                'stale_title')
        return
    if sp['view'] == 'abstract':
        prefix, section, source = key + '#a', 'Abstract', doc['abstract']
    else:
        pid, _, _ = sid.rpartition('.s')
        require(sp['view'] == 'fulltext' and pid.startswith(doc['pmcid'] + ':')
                and pid.split(':', 1)[1], 'bad_passage')
        passage = doc['passages'][pid]
        prefix, section, source = pid + '.s', passage['section'], passage['text']
    number = sid.removeprefix(prefix)
    require(re.fullmatch(r'0|[1-9][0-9]*', number) and sid == prefix + number
            and section == sp['section'] and sentences(source)[int(number)] == sp['text'],
            'stale_excerpt')


def _address(state, row, payload, aliases):
    path = row['spans']
    key = state.spans[path[0]]['key']
    doc = state.docs[key]
    require(isinstance(path, list) and len(set(path)) == len(path)
            and isinstance(state.evidence, list), 'broken_path')
    require(any(state.spans[sid]['view'] != 'title' for sid in path), 'title_only')
    # Two propositions may cite identical lines. Only the original claim AND
    # exact ordered path can resolve the contrast's candidate to a Writer ID.
    matches = [c for c in payload['cards'] if c['text'] == row['text']
               and [aliases[s] for s in c['source_ids']] == path]
    require(len(matches) == 1, 'ambiguous_card')
    card = matches[0]
    for sid, label in zip(path, card['source_ids'], strict=True):
        sp = state.spans[sid]
        require(sp['id'] == sid and sp['key'] == key and state.evidence.count(sid) == 1,
                'broken_path')
        _check_address(doc, sp)
        source = payload['sources'][label]
        require(source['record_id'] == export.record_id(doc)
                and all(source[k] == sp[k] for k in ('view', 'section', 'text'))
                and all(source[k] == doc[k] for k in ('title', 'year')), 'stale_source')
    return key, card['id']


def _check_later(later, merge, keys):
    """A subsequent evidence-policy review must have kept this very pair."""
    relation = merge['relation']
    audit = []
    for e in later:
        if e['stage'] == 'dependency_decision' and e['index'] == len(merge['answer']):
            require(e['removed'] is False, 'dependency_veto')
        if e['stage'].startswith('pair_') or e['stage'] == 'policy_audit':
            audit.append(e)
    if not audit:
        require(not any(e['stage'] == 'policy_decision' for e in later), 'missing_policy_audit')
        return
    require([e['stage'] for e in audit] ==
            ['pair_split', 'pair_side', 'pair_side', 'pair_relation', 'policy_audit'], 'partial_audit')
    split, left, right, joint, result = audit
    claims, verdict = _response(split), _response(joint)
    require(split['spans'] == joint['spans'] == relation['spans'] and result['row'] == relation
            and result['removed'] is False and result['supported'] is True
            and verdict['faithful'] is True and verdict['compatible'] is True
            and verdict['kind'] == result['kind'] and verdict['kind'] in ('mixed', 'scope', 'agree')
            and verdict['basis'] not in ('unclear', 'significance_only')
            and len(result['sides']) == 2, 'policy_veto')
    for key, side, vote, label in zip(keys, result['sides'], [left, right], ['left', 'right']):
        require(key == side['key'] == vote['key'] and side['claim'] and side['claim'] == claims[label].strip()
                and side['supported'] is True and _response(vote)['supported'] is True, 'side_veto')


def _pair(state, payload, aliases, excluded):
    sides, merge, later = _trace(state)
    require(len(merge['answer']) in excluded, 'relation_not_excluded')
    cards = payload['cards']
    singles = [row for n, row in enumerate(state.answer, 1) if n not in excluded]
    require(len(cards) == len(singles) and all(
        card['id'] == f'U{i}' and card['text'] == row['text']
        and [aliases[label] for label in card['source_ids']] == row['spans']
        for i, (card, row) in enumerate(zip(cards, singles), 1)), 'bad_card_address')
    (left, a), (right, b) = [_address(state, row, payload, aliases) for row in sides]
    require(a != b and _identity(state, left).isdisjoint(_identity(state, right)), 'identity_collision')
    _check_later(later, merge, [left, right])
    return [a, b]


def instruction(system, state, payload, aliases, excluded):
    """Return the system string, addresses and offline diagnostic without changing the projection."""
    try:
        if any(e['stage'].startswith('full_writer') for e in state.events):
            return system, [], 'post_writer'
        pair = _pair(state, payload, aliases, excluded)
        return system + _GUIDE.format(left=pair[0], right=pair[1]), pair, 'eligible'
    except (AttributeError, LookupError, TypeError, ValueError, OverflowError) as exc:
        # Unavailable provenance must never divert an otherwise valid P1 call.
        return system, [], str(exc) if type(exc) is ValueError else 'missing_or_invalid_trace'


def reconstruct(state):
    """Compare plain P1 and opt-in requests from a pre-Writer State or its JSON dict."""
    from .full_writer import project

    if isinstance(state, dict):
        state = SimpleNamespace(**state)
    if any(isinstance(e, dict) and str(e.get('stage')).startswith('full_writer')
           for e in (getattr(state, 'events', None) or [])):
        raise ValueError('expected pre-Writer state')
    try:
        payload, aliases, excluded = project(state)
        schema = protocol.schema(payload, 'B')
        original = sha256(protocol.wire('write', protocol.WRITE, payload, schema)).hexdigest()
    except (AttributeError, LookupError, TypeError, ValueError, OverflowError):
        return dict(eligible=False, pair=[], reason='no_w1', original_w1_sha256=None, guided_w1_sha256=None)

    system, pair, reason = instruction(protocol.WRITE, state, payload, aliases, excluded)
    guided = original
    if pair:
        guided = sha256(protocol.wire('write', system, payload, schema)).hexdigest()
    return dict(eligible=bool(pair), pair=pair, reason=reason,
                original_w1_sha256=original, guided_w1_sha256=guided)
