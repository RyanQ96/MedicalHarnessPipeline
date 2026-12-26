"""S25b: the unit of citation is a complete card, not a chosen number."""
from collections import defaultdict
import re

from medharness import _writer_contract as wc
from research.writer_lineage26 import Request

from . import adapter as base, choices

_GUIDE = """

routes is an optional reading index, not evidence. Each report maps original U IDs to their
complete result and context address lists. A line can contain several results. A number may
have been noticed on a different card: never copy its interpretation. Re-read the original
paths including nonnumeric results. For each requested outcome separately, look for one
sufficient U from EACH report. Align the actual population, arms, endpoint, analysis, time
and effect measure on each side. Account for other requested reports outside the index too.

When supported, answer the comparison explicitly in a sentence citing BOTH relevant U IDs
in uses. Say which report found what. Distinguish the direction of estimates from whether
each report showed a statistically significant benefit. A difference in significance does
not establish a difference in treatment effect. Never derive ratios from descriptive values.
Do not merge unlike endpoints or omit material qualifiers. Keep distinct findings separately
checkable and give the requested numbers. If a comparison is unwarranted, keep the supported
observations separate. Never infer independence from this index. In reports_only mode compare
only what each publication reported, not independent trials. Never infer identity from years."""


def _index(state, native, roles, selected, info):
    from medharness import primary, relation_witnesses as rw

    pl, aliases, _ = native
    maps = rw._reports(state)
    _, identities = rw.index(state, pl, aliases)
    paths, names = defaultdict(dict), {}
    for uid, role in roles.items():
        sid = role['result'][0]
        key = state.spans[aliases[sid]]['key']
        if not maps.get(key) or primary._EXCLUDE.intersection(state.docs[key].get('pub_types', [])):
            continue
        paths[key][uid] = role
        names[key] = pl['sources'][sid]['record_id']
    # Discovery may start on a lead. Only the independently replayed checked U
    # can supply a side, never that lead or its interpretation of the observation.
    discovered = {b['result'] for b in selected}
    active = [key for key, cards in paths.items()
              if any(discovered.intersection(v['result']) for v in cards.values())]
    info.update(checked=list(paths), discovered=active, registered=[k for k in active if k in identities])
    if len(info['registered']) == 2:
        active = info['registered']  # Other cards remain available, never silently treated as independent.
    if len(active) != 2:
        return None
    left, right = active
    if len(info['registered']) == 2:
        if not rw.distinct(active, identities):
            return None
        mode = 'check_overlap'
    else:
        # This is a different question: compare two named publications as reports.
        # At least one unique registration; absence, not contradictory registration,
        # on the other. No assertion that these are independent trials.
        if len(info['registered']) != 1 or len(paths) != 2:
            return None
        years = re.findall(r'(?<!\w)(?:19|20)\d{2}(?!\w)', pl['question'])
        if len(set(years)) != 2 or set(years) != {str(state.docs[k]['year']) for k in active}:
            return None
        for k in active:
            if 'Randomized Controlled Trial' not in state.docs[k].get('pub_types', []):
                return None
            if k not in identities and maps[k]['registrations']:
                return None
        mode = 'reports_only'
    def keys(k):
        doc = state.docs[k]
        result = {(f, doc[f].strip().casefold()) for f in ('pmcid', 'doi', 'title') if doc.get(f)}
        if maps[k].get('name'):
            result.add(('study', maps[k]['name'].strip().casefold()))
        for role in paths[k].values():
            for sid in role['result']:
                result.add(('line', ' '.join(pl['sources'][sid]['text'].casefold().split())))
        return result
    if names[left] == names[right] or keys(left) & keys(right):
        return None
    info['mode'] = mode
    return dict(mode=mode, reports={names[k]: paths[k] for k in active})


def _prepare(state, native, sent, reply):
    original = choices.render(state, native, sent, reply)
    old = choices.validate(state, native, sent, reply)
    info = dict(status='no_op', reason=old['reason'], independence='unknown',
                selected=len(old['bindings']), invalid=old['invalid'])
    if original is None or not old['bindings'] or old['invalid'] or old['status'] != 'proposed':
        return original, info
    try:
        review = choices.offer(state, native)
        wc.require(review and review.wire == sent, 'offer')
        routes = _index(state, native, review.data['roles'], old['bindings'], info)
        if not routes:
            info['reason'] = 'no_bilateral_route'
            return original, info
        system, data = original.system + _GUIDE, dict(original.data, routes=routes)
        wire = wc.wire('write', system, data, original.schema)
        if not base._fits(wire, 'write'):
            info['reason'] = 'route_budget'
            return original, info
        info.update(status='proposed', reason='routes')
        return Request(system, data, original.schema, wire), info
    except base._INVALID:
        info['reason'] = 'invalid_input'
        return original, info


def render(state, native, sent, reply):
    return _prepare(state, native, sent, reply)[0]


def audit(state, native, sent, reply):
    return _prepare(state, native, sent, reply)[1]
