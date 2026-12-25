"""Read-only provenance gate for one comparison omitted by full_writer.project.

Only navigation may travel to a Writer. The rest is structural audit. An edge
is a reason to inspect the pair, never a finding or a license to cite a side.
"""
from . import evidence_map, evidence_menu, full_writer, primary, registry, scope_synthesis
from .reader import _exact_offset


class _Stop(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise _Stop(reason)


def _join(state, excluded, audit):
    events = state.events
    pools = [i for i, e in enumerate(events) if e['stage'] == 'scope_pool']
    merges = [i for i, e in enumerate(events) if e['stage'] == 'scope_merge']
    _need(len(pools) == len(merges) == 1, 'no_unique_scope')
    p, m = pools[0], merges[0]
    pool, merge = events[p], events[m]
    audit.update(pool_event=p+1, merge_event=m+1)
    _need(merge.get('fallback') is False and merge.get('relation'), 'no_live_relation')
    _need(p < m-2 and [e['stage'] for e in events[p+1:m] if e['stage'].startswith('contrast')]
          == ['contrast', 'contrast_check'], 'ambiguous_contrast')
    proposal, check = events[m-2:m]
    _need(proposal['stage'] == 'contrast' and check['stage'] == 'contrast_check'
          and not proposal['error'] and not check['error']
          and check['response']['supported'] is True, 'unconfirmed_contrast')
    out = proposal['response']
    ids = (out['left'], out['right'])
    selected = merge['selected']
    _need(len(set(selected)) == len(selected) and len(set(ids)) == 2
          and set(ids) <= set(selected) <= set(pool['eligible']), 'not_selected')
    _, vetoed = evidence_menu._vetoes(events, p+1)
    _need(set(ids).isdisjoint(vetoed + merge.get('withheld_fills', [])), 'withheld')
    rows = [pool['candidates'][cid] for cid in ids]
    _need(scope_synthesis.independent(state, *rows), 'same_report_or_registration')
    relation = dict(text=out['text'].strip(), spans=rows[0]['spans'] + rows[1]['spans'])
    expected = [pool['candidates'][cid] for cid in selected] + [relation]
    _need(out['kind'] in ('agree', 'mixed', 'scope') and 24 <= len(relation['text']) <= 650
          and relation == merge['relation'] and merge['answer'] == expected
          and state.answer[:len(expected)] == expected and len(expected) in excluded,
          'broken_merge')
    audit.update(contrast_event=m-1, contrast_check_event=m, excluded_position=len(expected))
    # Remove unrelated event bodies without renumbering any event. The map checks
    # source, window-before-check, ordered results and support on the original prefix.
    stages = {'report_read', 'report_check', 'study_map', 'study_check', 'scope_pool'}
    prefix = [e if e['stage'] in stages else {'stage': '_'} for e in events[:p+1]]
    index = evidence_map.build(dict(qid=state.qid, question=state.question, events=prefix,
                                    spans=state.spans, docs=state.docs))
    return ids, index


def _anchor(state, key, card, path, reads, detail):
    doc = state.docs[key]
    _need(not primary._EXCLUDE.intersection(doc.get('pub_types', [])), 'excluded_report_type')
    maps = [r['event'] for r in reads if r['stage'] == 'study_map' and not r['error']]
    _need(len(maps) == 1, 'no_unique_study_map')
    detail['map_event'] = maps[0]
    node = state.events[maps[0]-1]
    name = node['name']
    identity = node['edges'].get('identity', [])
    codes = node['registrations']
    _need(len(codes) <= 1, 'multiple_registrations')
    names = {('name', ' '.join(name.split()).casefold())} if name else set()
    names.update(('registration', code.upper()) for code in codes)
    names.update((k, doc[k].strip().casefold()) for k in ('doi', 'pmcid') if doc.get(k))
    # Author, group, population and intervention fields are not identity sources.
    if (len(identity) == 1 and identity[0] in path and len(name.strip()) >= 3
            and _exact_offset(name, card['text']) is not None
            and _exact_offset(name, state.spans[identity[0]]['text']) is not None):
        detail['anchor_kind'] = 'mapped_study_name'
        return identity[0], names
    if codes:
        code, addresses = next(iter(codes.items()))
        hits = [sid for sid in path if sid in addresses and sid in node['sources']
                and registry._CODE.fullmatch(code)
                and _exact_offset(code.upper(), state.spans[sid]['text'].upper()) is not None]
        if len(hits) == 1:
            detail['anchor_kind'] = 'mapped_registration'
            return hits[0], names
    raise _Stop('no_bound_study_anchor')


def _side(state, index, cards, labels, cid, detail):
    row = index['candidates'][cid]
    sources = [labels[sid] for sid in row['spans']]
    matches = [c for c in cards if c['text'] == row['text'] and c['source_ids'] == sources]
    _need(len(matches) == 1, 'no_unique_card')
    card = matches[0]
    detail['card'] = card['id']
    problem = evidence_menu._binding(state, index, row, detail, {})
    _need(not problem, problem)
    key = detail['pmid']
    _need(not any(c['key'] == key and c['text'] == row['text'] and
                  c['result'] + c['context'] == row['spans'] and c['accepted'] is not True
                  for c in index['checks']), 'disputed_binding')
    anchor, names = _anchor(state, key, card, row['spans'], index['reports'][key]['reads'], detail)
    detail['anchor'] = anchor
    side = dict(card=card['id'], result=[labels[i] for i in detail['result']],
                context=[labels[i] for i in detail['context']], identity=labels[anchor])
    return side, names


def qualify(state, payload, aliases):
    """Use the pre-Writer State and the first two outputs of full_writer.project.

    Event numbers are one-based. No text, votes, kind or new sources in navigation.
    Reject incomplete joins. Do not infer an endpoint from words, numbers or facets.
    """
    audit = dict(eligible=False, reason='incomplete_provenance', side_checks=[], navigation=None)
    try:
        actual, mapping, excluded = full_writer.project(state)
        _need(actual == payload and mapping == aliases, 'projection_mismatch')
        ids, index = _join(state, excluded, audit)
        labels = {sid: label for label, sid in aliases.items()}
        sides, identities = [], []
        for cid in ids:
            detail = dict(candidate=cid)
            audit['side_checks'].append(detail)
            try:
                side, names = _side(state, index, payload['cards'], labels, cid, detail)
            except _Stop as why:
                detail['reason'] = str(why)
            else:
                detail['reason'] = 'bound'
                sides.append(side)
                identities.append(names)
        _need(len(sides) == 2, 'unbound_side')
        _need(identities[0].isdisjoint(identities[1]), 'identity_collision')
        # Stable card order, never an implicit ordering by the contrast's conclusion.
        order = [card['id'] for card in payload['cards']]
        sides.sort(key=lambda x: order.index(x['card']))
        navigation = dict(sides=sides, compare_if_supported=dict(
            comparable='Same observed endpoint and contrast? Check each population, time, units and analysis.',
            direction='What direction does each report show, if clear?',
            uncertainty='What did each test establish separately? Interaction or causation needs direct evidence.'))
        audit.update(eligible=True, reason='pair_available', navigation=navigation)
    except _Stop as why:
        audit['reason'] = str(why)
    except (ValueError, LookupError, TypeError, AttributeError):
        pass
    return audit
