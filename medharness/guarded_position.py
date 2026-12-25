"""One literal definition for a statically rejected plain P1 position."""
import re

from . import _writer_contract as p, primary, registry, report_reader
from ._writer_contract import require
from .pipeline import Harness


# Match the ENTIRE excerpt. No trailing result, other arm, second bound or exception.
_AGE = re.compile(r'(eligible [a-z]+s) were (aged (?:at least|at most|above|below|over|under|'
                  r'more than|less than|>=|<=|>|<|≥|≤) [1-9][0-9]{0,2} years)\.')
_VISIT = re.compile(r'(the (?:final|baseline|first|second) visit) was at '
                    r'((?:day|week|month|year) [1-9][0-9]{0,2})\.')
_SCOPE = re.compile(r'\b(?:post[\W_]*hoc|sub[\W_]*group|pooled|extension|exploratory|'
                    r'secondary analysis|substudy|stratum|stratified|per.protocol)\b', re.I)


# Additional mentions can signal conflicting eligibility or visit schedules.
_COMPETING = {
    'population': re.compile(r'\b(?:age[ds]?|eligibility|older|younger|years? old)\b', re.I),
    'conditions': re.compile(r'\b(?:visits?|days?|weeks?|months?|years?)\b', re.I),
}


def _expansion(core, definition, name):
    for kind in ('trial', 'study'):
        prefix = f'In the {name} {kind}, '
        if core.startswith(prefix) and definition.startswith(prefix):
            body = definition[len(prefix):]
            if match := _AGE.fullmatch(body):
                return 'population', match[1], f'{match[1]} {match[2]}'
            if match := _VISIT.fullmatch(body):
                return 'conditions', match[1], f'{match[1]} ({match[2]})'
    raise ValueError('no_exact_definition')


def _proof(events, key, card, path):
    """An accepted check is provenance for the split, never admission of the new text."""
    checks = [(n, e) for n, e in events if e['stage'] in ('study_check', 'report_check')
              and e['candidate']['spans'] == path and e['candidate']['text'] == card['text']]
    require(len(checks) == 1, 'ambiguous_check')
    n, check = checks[0]
    stage = 'study_map' if check['stage'] == 'study_check' else 'report_read'
    require(check['key'] == key and check['accepted'] is True and check['flags'] == []
            and not check['error'] and check['response']['supported'] is True
            and check['result_ids'] == path[:1] and check.get('context_ids', path[1:]) == path[1:]
            and any(i < n and e['stage'] == stage and e['key'] == key and not e.get('error')
                    and set(path) <= set(e['sources']) for i, e in events), 'unverified_split')
    return n


def _study(state, events, key, path, donor_path):
    """Validate one literal identity shared by both selected abstract paths."""
    maps = [e for _, e in events if e['stage'] == 'study_map']
    nodes = [m for m in maps if m['key'] == key]
    require(len(nodes) == 1 and not nodes[0].get('error'), 'ambiguous_map')
    node = nodes[0]
    name = node['name']
    require(re.fullmatch(r'[A-Z]{3,}(?:-[A-Z0-9]+)*', name) and len(node['registrations']) == 1,
            'invalid_identity')
    code, anchors = next(iter(node['registrations'].items()))
    require(code.isascii() and registry._CODE.fullmatch(code) and not code.endswith('00000000')
            and len(anchors) == 1
            and not any(m is not node and (m['name'].casefold() == name.casefold()
                        or code in m['registrations']) for m in maps), 'ambiguous_identity')

    doc = state.docs[key]
    text = doc['title'] + '\n' + doc['abstract']
    require(len(text) <= 20000 and not primary._EXCLUDE.intersection(doc.get('pub_types', []))
            and not primary._DERIVED.search(text) and not _SCOPE.search(text), 'unsafe_scope')
    lines = {s['id']: s for s in Harness.spans_of(None, dict(doc, passages={}))}
    anchor = anchors[0]
    require(node['edges']['identity'] == [anchor] and path[1:] == [anchor]
            and anchor in donor_path[1:] and path[0] not in donor_path, 'no_shared_identity')
    selected = set(path + donor_path)
    require(selected <= set(state.evidence) and selected <= set(node['sources'])
            and all(lines[s] == state.spans[s] and lines[s]['view'] == 'abstract' for s in selected),
            'invalid_source')
    require(registry._CODE.findall(text) == [code]
            and re.fullmatch(rf'{re.escape(name)} (?:trial |study )?registration[:,]? {code}\.?',
                             lines[anchor]['text'])
            and set(primary._NAME.findall(text)) <= {name, code}, 'conflicting_alias')
    return node, lines, code


def _proposal(state, cards, aliases, row, original, audit):
    path = [aliases[s] for s in row['source_ids']]
    key = state.spans[path[0]]['key']
    require(re.fullmatch('[1-9][0-9]*', key), 'invalid_report')
    uid = original['id']
    other = [c for c in cards if c['id'] != uid and state.spans[aliases[c['source_ids'][0]]]['key'] == key]
    require(len(other) == 1, 'ambiguous_donor')
    donor = other[0]
    # Donor order is result first, then the definition and shared anchor in either order.
    added = [s for s in donor['source_ids'] if s not in row['source_ids']]
    require(len(added) == 2 and added[0] == donor['source_ids'][0], 'ambiguous_context')
    context = aliases[added[1]]
    require(original['source_ids'] == row['source_ids'], 'path_drift')
    donor_path = [aliases[s] for s in donor['source_ids']]

    events = []
    for n, event in enumerate(state.events, 1):
        if event['stage'] in ('scope_pool', 'scope_pick', 'scope_merge'):
            break
        events.append((n, event))
    node, lines, code = _study(state, events, key, path, donor_path)
    name = node['name']
    checks = [_proof(events, key, original, path), _proof(events, key, donor, donor_path)]
    require(not any(e['stage'] in ('study_check', 'report_check') and e['accepted']
                    and (context in e['result_ids'] or path[0] in e['candidate']['spans'][len(e['result_ids']):])
                    for _, e in events), 'role_conflict')

    core = lines[path[0]]['text']
    definition = lines[context]['text']
    role, term, expansion = _expansion(core, definition, name)
    require(node['edges'][role] == [context]
            and not any(path[0] in ids or (r != role and context in ids) for r, ids in node['edges'].items())
            and not any(context in f['result'] for f in node['findings']), 'wrong_role')
    # A substring inside 'ineligible', a modifier or another visit is not this referent.
    require(core == original['text'] and p.numbers(core.partition(', ')[2]) and core.count(term) == 1
            and re.search(r'(?<![\w-])' + re.escape(term) + r'(?=[,.])', core)
            and core.replace(term, expansion) == row['text']
            and len(p.numbers(row['text']) - p.numbers(core)) == 1, 'core_or_condition_mismatch')
    remainder = ' '.join(sp['text'] for sid, sp in lines.items() if sid != context)
    require(remainder.casefold().count(term) == 1
            and not _COMPETING[role].search(remainder.replace(term, '')), 'competing_condition')
    require(not report_reader.guard(row['text'], [lines[path[0]]],
                                    [lines[s] for s in path[1:] + [context]]), 'grounding')
    audit.update(card=uid, donor=donor['id'], checks=checks, study=name, registration=code,
                 role=role, added=context, source_id=added[1])
    return dict(row, source_ids=row['source_ids'] + [added[1]])


def apply(state, payload, aliases, rows, summary):
    """Abstention preserves the original rows, including their static rejection."""
    audit = dict(status='abstained')
    try:
        cards, sources = payload['cards'], payload['sources']
        require(len(cards) <= 32 and len(state.events) <= 2048
                and all(len(r['text']) <= 800 for r in rows), 'limit')
        flags = [(i, f) for i, row in enumerate(rows, 1) if (f := p.issues(row, sources))]
        require(len(flags) == 1 and flags[0][1] == ['unlocated_number'], 'no_isolated_flag')
        i, trigger = flags[0]
        row = rows[i - 1]
        audit.update(position=i, trigger=trigger, original=[aliases[s] for s in row['source_ids']])
        uses = summary['uses'][i - 1]
        require(summary['relation_completion']['status'] == 'off_path' and len(uses) == 1,
                'not_single_card')
        first = summary['first_draft'][i - 1]
        original = next(c for c in cards if c['id'] == uses[0])
        require(first['spans'] == audit['original'] and first['text'] in (original['text'], row['text']),
                'draft_drift')
        proposed = _proposal(state, cards, aliases, row, original, audit)
        require(not p.issues(proposed, sources), 'still_flagged')
        revised = list(rows)
        revised[i - 1] = proposed
        return revised, dict(audit, status='proposed')
    except ValueError as exc:
        audit['reason'] = str(exc)
    except (LookupError, TypeError, AttributeError, ArithmeticError, StopIteration):
        audit['reason'] = 'incomplete_proof'
    return rows, audit
