"""Optional citation-only carry between plain W2 and native Writer admission."""
import re
from types import SimpleNamespace
from unicodedata import normalize

from . import _writer_contract as protocol, full_writer, primary, registry, study_binding as sb
from .pipeline import Harness

_INVALID = (LookupError, TypeError, ValueError, AttributeError)
_LABEL = re.compile(r'([A-Za-z-]+)[ -]([0-9]+)')


def _replay(state, node):
    """Reconstruct the graph from canonical article addresses, without trusting its name."""
    key = node['key']
    doc = state.docs[key]
    lines = Harness.spans_of(None, dict(doc, passages={}))
    ids = [sp['id'] for sp in lines]
    if (node['error'] is not None or node['sources'] != ids
            or any(state.spans[s] != sp for s, sp in zip(ids, lines))
            or primary._EXCLUDE.intersection(doc.get('pub_types', []))):
        return False
    numbers = {s: i for i, s in enumerate(ids, 1)}
    raw = {role: numbers[refs[0]] for role, refs in node['edges'].items() if role in sb._ROLES}
    raw['findings'] = [dict(text=f['text'], result=[numbers[s] for s in f['result']],
                            context=[numbers[s] for s in f['context']]) for f in node['findings']]
    replay = sb._registration_hint(lines, sb.graph(lines, raw))
    return bool(replay['name']) and all(node[k] == v for k, v in replay.items())


def _attribution(text, label, stem, digits):
    # Only a literal, leading attribution with a single numeric component.
    lead = re.match(r'(?i:(?:(?:in|from) )?(?:the )?)' + re.escape(label)
                    + r'(?i:(?: (?:trial|study))?(?:, | (?:reported|found|showed|observed) ))', text)
    if not lead:
        return False
    rest = normalize('NFKC', text[lead.end():])
    return (bool(rest.strip()) and '?' not in rest and stem.casefold() not in rest.casefold()
            and not re.search(r'(?<!\d)0*' + digits + r'(?!\d)', rest)
            and not sb._MULTI.search(rest) and not registry._CODE.search(rest)
            and not re.search(r'(?i:\b(?:trials?|studies|study|reports?|papers?|cohorts?)\b)'
                              r'|\b[A-Z][A-Z-]+[0-9]*\b|\b[A-Z][a-z-]+[ -]\d', rest))


def _checked_suffix(state, index, node, paths, text, stem, digits):
    """Only accept a trailing label on an otherwise byte-identical checked result.

    This is not fuzzy attribution. No prior verdict may replace admission. The
    candidate must come from an unmodified map finding on the selected path.
    """
    label = node['name']
    suffix = ' in ' + label + '.'
    if len(paths) != 1 or not text.endswith(suffix):
        return False
    rest = text[:-len(suffix)] + '.'
    plain = normalize('NFKC', rest)
    if (not rest.strip('.') or stem.casefold() in plain.casefold() or '?' in plain
            or re.search(r'(?<!\d)0*' + digits + r'(?!\d)', plain)
            or sb._MULTI.search(plain) or registry._CODE.search(plain.upper())
            or re.search(r'\b(?:trials?|studies|study|reports?|papers?|cohorts?)\b', plain, re.I)):
        return False
    path, = paths
    # Keep an exact, accepted, context-free result; do not revive a discarded
    # candidate, borrow a different analysis, or attach another paper's lines.
    if not any(f['text'] == rest and f['result'] == path and not f['context']
               for f in node['findings']):
        return False
    proof = []
    for event in state.events[index + 1:]:
        if event['stage'] == 'scope_pool':
            break
        if (event['stage'] == 'study_check' and event['key'] == node['key']
                and event['candidate'] == dict(text=rest, spans=path) and event['result_ids'] == path):
            proof.append(event)
    check, = proof
    return (check['repair'] is False and check['accepted'] is True and not check['flags']
            and not check['error'] and check['response']['supported'] is True)


def _distinct_unselected(state, aliases, other, stem, digits):
    """An unused, title-attested different numeric version is not this trial."""
    key = other['key']
    if other['error'] or any(state.spans[s]['key'] == key for s in aliases.values()):
        return False
    label = other['name']
    m = re.fullmatch(re.escape(stem) + r'[ -](\d+)(?:-\d+)*', label.casefold())
    if not m or len(m[1]) != len(digits) or int(m[1]) == int(digits):
        return False
    title = state.docs[key]['title']
    return (other['edges'].get('identity') == [key + '#t'] and key + '#t' in other['sources']
            and state.spans[key + '#t']['text'] == title and title.casefold().count(stem) == 1
            and re.search(r'(?<![\w-])' + re.escape(label) + r'(?![\w-])', title) is not None)


def _witness(state, aliases, paths, text):
    key, = {state.spans[s]['key'] for path in paths for s in path}
    maps = [(i, e) for i, e in enumerate(state.events) if e['stage'] == 'study_map']
    (index, node), = [(i, m) for i, m in maps if m['key'] == key]
    for i, event in enumerate(state.events):
        if event['stage'] == 'scope_pool' and i < index:
            return None
        if event['stage'] == 'report_read' and event['key'] == key:
            if i >= index or event.get('error') or event['sources'] != node['sources']:
                return None
    label = node['name']
    match = _LABEL.fullmatch(label)
    if not match or not _replay(state, node):
        return None
    certified = _checked_suffix(state, index, node, paths, text, *match.groups())
    if not certified and not _attribution(text, label, *match.groups()):
        return None
    sid, = node['edges']['identity']
    code, = node['registrations']
    alias, = [a for a, s in aliases.items() if s == sid]
    if (sid not in state.evidence or any(sid in path for path in paths)
            or any(sid in refs for role, refs in node['edges'].items() if role != 'identity')):
        return None
    # Each used card must start with a whole mapped result from this paper.
    roles = {s for refs in node['edges'].values() for s in refs}
    results = [f['result'] for f in node['findings'] if roles.isdisjoint(f['result'])]
    if any(not set(path) <= set(node['sources'])
           or not any(path[:len(r)] == r for r in results) for path in paths):
        return None

    # A shared name, registration or competing version cannot disambiguate a report.
    stem = match[1].casefold()
    for _, other in maps:
        if other is node:
            continue
        name = other['name'].casefold()
        if stem in name and not (certified and _distinct_unselected(
                state, aliases, other, stem, match[2])):
            return None
        if ((name and name in text.casefold()) or code in (c.upper() for c in other['registrations'])
                or sid in other['sources']):
            return None
    declaration = state.spans[sid]['text']
    sponsor = sb._REGISTERED.fullmatch(declaration.strip())['sponsor'] or ''
    if declaration.casefold().count(stem) != 1 or re.search(r'\d', sponsor):
        return None
    for s in set(aliases.values()).union(node['sources']) - {sid}:
        sp = state.spans[s]
        content = sp['text'] if sp['key'] == key else sp['text'] + ' ' + state.docs[sp['key']]['title']
        if stem in content.casefold() or code in content.upper():
            return None
    for finding in node['findings']:
        prose = finding['text']
        if (sb._MULTI.search(prose) or registry._CODE.search(prose)
                or any(name != label for name in sb._TRIAL.findall(prose))):
            return None
    return alias, label


def apply(state, payload, aliases, uses, rows):
    """Pure offline proposal for plain W2 rows. Return (rows, one-based additions)."""
    try:
        view = SimpleNamespace(answer=state.answer, spans=state.spans, docs=state.docs, question=None)
        expected, addresses, _ = full_writer.project(view)
        if aliases != addresses or any(payload[k] != expected[k] for k in ('sources', 'cards')):
            return rows, []
        cards = {c['id']: [aliases[a] for a in c['source_ids']] for c in payload['cards']}
        if not isinstance(uses, list) or not isinstance(rows, list) or len(rows) != len(uses):
            return rows, []
    except _INVALID:
        return rows, []

    out, added = list(rows), []
    sources = payload['sources']
    for i, row in enumerate(rows):
        try:
            if protocol.issues(row, sources) != ['unlocated_number']:
                continue
            ids = uses[i]
            if not isinstance(ids, list) or not 1 <= len(ids) <= 2 or len(ids) != len(set(ids)):
                continue
            paths = [cards[c] for c in ids]
            original = [aliases[a] for a in row['source_ids']]
            if original != list(dict.fromkeys(s for path in paths for s in path)):
                continue
            witness = _witness(state, aliases, paths, row['text'])
            if not witness:
                continue
            alias, label = witness
            # The sentence without the label must already pass on the original sources.
            masked = dict(row, text=row['text'].replace(label, 'Study', 1))
            proposed = dict(row, source_ids=row['source_ids'] + [alias])
            if protocol.issues(masked, sources) or protocol.issues(proposed, sources):
                continue
            out[i] = proposed
            added.append(dict(position=i + 1, original=original, added=aliases[alias]))
        except _INVALID:
            continue
    return out, added
