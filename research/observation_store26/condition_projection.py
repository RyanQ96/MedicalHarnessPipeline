"""Checked S30 pre-W1 proposal. Preserve old occurrence choices; never rewrite fallback."""
from copy import deepcopy
from hashlib import sha256
from typing import NamedTuple

from medharness import _writer_contract as wc, full_writer, export
from research import writer_lineage26 as lineage
from . import adapter, choices, condition_links as links


class Projection(NamedTuple):
    native: tuple
    request: lineage.Request
    audit: dict


_GUIDE = """

proposed_context points to additional method excerpts for one specific result. Check applicability
against the original passages yourself. Include conditions needed to distinguish the requested
setting, population, analysis or time window when explicitly supported. They are not outcomes.
Do not transfer them to other results or add incidental design details. Use only the original U IDs."""


def _bound(state, native):
    base = links.offer(state, native)
    if base is None:
        return None
    paths = links.validate(state, native, None, None)['candidates']
    data = deepcopy(base.data)
    for name, item in data['candidates'].items():
        p = paths[name]
        wc.require(p['card'] == item['card'] and p['roles'] == item['roles'], 'path')
        sp = state.spans[p['span_id']]
        wc.require(sp['text'] == data['passages'][item['passage']], 'excerpt')
        item['record_id'] = export.record_id(state.docs[sp['key']])
        wc.require(all(native[0]['sources'][a]['record_id'] == item['record_id']
                       for a in data['roles'][item['card']]['result']), 'different report')
    # The first version had no explicit provenance on E; the all-uncertain example
    # could also be copied as an answer. Supply shape only, not a pre-filled verdict.
    system, marker, _ = base.system.partition('Return only one JSON object')
    wc.require(marker, 'unexpected review system')
    key, = base.schema['required']
    fields = base.schema['properties'][key]['properties']
    shape = {key: dict.fromkeys(fields, '<vote>')}
    system += ('record_id binds a proposed passage to a report, not a particular trial or outcome.\n'
               'Return only this JSON object. Replace each <vote> with one applicable vote.\n'
               'No prose, copied text, source IDs, or extra fields.\n' + wc.line(shape))
    review = adapter.Review(system, data, base.schema)
    if adapter._fits(review.wire, 'local'):
        return base, review
    return None


def offer(state, native):
    result = _bound(state, native)
    return result[1] if result else None


def _remap(anchors, before, after):
    """S labels are not durable. Copy exact prior occurrences through real passage IDs."""
    reverse = {sid: a for a, sid in after[1].items()}
    wc.require(len(reverse) == len(after[1]), 'duplicate alias')
    cards = {c['id']: c['source_ids'] for c in after[0]['cards']}
    result = deepcopy(anchors)
    for row in result:
        old = row['result']
        source = before[0]['sources'][old]
        new = reverse[before[1][old]]
        wc.require(new in cards[row['card']] and after[0]['sources'][new] == source,
                   'anchor moved to different evidence')
        wc.require(source['text'][slice(*row['at'])] == row['estimate'], 'offset drift')
        row['result'] = new
    return result


def prepare(state, native, selection_wire, selection, sent, reply):
    """Caller uses returned projection in deliver.project only, on the original state.

    Do not run deliver() on an amended state: it would implicitly authorize a fallback
    containing unverified links. Nothing here changes state, or the preserved findings.
    """
    old = choices.render(state, native, selection_wire, selection)
    wc.require(old is not None and 'anchors' in old.data, 'no frozen S24e.1 choices')

    def stop(reason):
        return Projection(native, old, dict(status='no_op', reason=reason, links=[]))

    pair = _bound(state, native)
    if not pair or type(sent) is not bytes or sent != pair[1].wire:
        return stop('unavailable_or_stale')
    base, view = pair
    audit = links.validate(state, native, base.wire, reply)
    if audit['status'] != 'proposed':
        return stop(audit['reason'])
    isolated = links.apply(state, native, base.wire, reply)
    wc.require(isolated is not state and isolated.events == state.events, 'history')
    new = full_writer.project(isolated)
    payload, aliases, excluded = new
    wc.require(aliases == audit['augmented_aliases'] and excluded == native[2], 'address drift')
    inverse = {sid: key for key, sid in aliases.items()}
    hints = []
    for x in audit['links']:
        hints.append(dict(card=x['card'], methods=inverse[x['span_id']],
                          results=[inverse[sid] for sid in x['result_ids']]))
    anchors = _remap(old.data['anchors'], native, new)
    schema = wc.schema(payload, 'B')
    wc.require(old.schema == schema, 'new output vocabulary')
    data = dict(payload, anchors=anchors, proposed_context=hints)
    system = old.system + _GUIDE
    wire = wc.wire('write', system, data, schema)
    if not adapter._fits(wire, 'write'):
        return stop('writer_budget')
    # Archive the actual outbound review digest, not an intermediate local replay.
    summary = dict(status='proposed', reason='unverified', links=audit['links'],
                   review=sha256(view.wire).hexdigest(), aliases=aliases,
                   anchors=len(anchors), trial_identity='unknown')
    return Projection(new, lineage.Request(system, data, schema, wire), summary)
