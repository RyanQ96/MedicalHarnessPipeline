"""First Reader only. Try the entire initial fused head in residual space."""

import json

from . import export
from ._writer_contract import line


class _Skip(ValueError):
    """Only these fixed reason codes can enter the audit."""


def _check(ok, reason):
    if not ok:
        raise _Skip(reason)


def _charge(section, text):
    # Same conservative allowance as fast_evidence.window, including UTF-8 escaping.
    return len(line([text, section]).encode()) + 18


def _head(s, keys):
    _check(len(s.rounds) == 1 and s.rounds[0]['tag'] == 'initial', 'not_initial')
    _check(not any(e['stage'] == 'fast_window' for e in s.events), 'not_initial')
    (frontier,) = [e for e in s.events if e['stage'] == 'fast_frontier']
    menu = list(frontier['reports'].values())
    ranks = frontier['ranks']
    _check(1 <= len(keys) <= 7 and len(set(keys)) == len(keys) and set(keys) <= set(menu), 'selection')
    _check(
        len(set(menu)) == len(menu)
        and set(menu) == set(ranks)
        and all(type(x) is int and x > 0 for x in ranks.values()),
        'frontier',
    )
    first = [k for k in menu if ranks[k] == 1]
    _check(len(first) == 1, 'no_unique_head')
    return first[0]


def _identity(d, key):
    _check(
        key and d['key'] == key == (d['pmid'] or d['pmcid']) and set(d['rounds']) == {'0'}, 'identity'
    )
    return dict(record_id=export.record_id(d), title=d['title'], year=d['year'])


def _validate_first(s, keys, aliases, reports, visible, sizes):
    """Validate against the original packer's count, exact paths and charge."""
    _check(
        sizes['line_budget'] == 18500
        and sizes['available'] == sizes['displayed'] == len(visible)
        and len(keys) == len(reports),
        'truncated',
    )
    _check(
        list(visible.items()) == list(aliases.items())
        and s.evidence == list(visible.values())
        and len(set(s.evidence)) == len(visible),
        'aliases',
    )
    spent = 0
    labels = []
    for k, report in zip(keys, reports, strict=True):
        _check(
            report['lines'] and report == dict(_identity(s.docs[k], k), lines=report['lines']),
            'old_report',
        )
        for label, pair in report['lines'].items():
            labels.append(label)
            sid = visible[label]
            sp = s.spans[sid]
            _check(
                sp['key'] == k
                and sp['id'] == sid
                and sp['view'] != 'title'
                and pair == [sp['section'], sp['text']],
                'old_span',
            )
            spent += _charge(*pair)
    _check(labels == list(visible) == [f'S{i+1}' for i in range(len(labels))], 'line_order')
    _check(spent + sizes['remaining'] == 18500 and spent <= 18500, 'accounting')


def _abstract(h, doc, key):
    """Use the original span splitter. Exclude all passages, even if space remains."""
    raw = doc['abstract']
    _check(isinstance(raw, str) and raw.strip(), 'no_abstract')
    rows = h.spans_of(dict(key=key, abstract=raw, title='', passages={}))
    cursor = 0
    for i, sp in enumerate(rows):
        text = sp['text']
        _check(
            sp['id'] == f'{key}#a{i}'
            and sp['key'] == key
            and sp['view'] == 'abstract'
            and sp['section'] == 'Abstract'
            and text.strip(),
            'abstract_path',
        )
        while cursor < len(raw) and raw[cursor].isspace():
            cursor += 1
        _check(raw.startswith(text, cursor), 'abstract_order')
        cursor += len(text)
    _check(rows and not raw[cursor:].strip(), 'incomplete_abstract')
    return rows


def extend(h, s, keys, aliases, reports, visible, sizes, prompt, facets):
    """Publish staged bindings only after both original budget checks pass."""
    from .fast_core import CAP, CONTEXT

    note = dict(screen_keys=list(keys), added=None, prior_remaining=sizes['remaining'])
    try:
        key = _head(s, keys)
        note['head'] = key
        _check(key not in keys, 'already_selected')
        _validate_first(s, keys, aliases, reports, visible, sizes)
        d = s.docs[key]
        meta = _identity(d, key)
        for field in ('pmid', 'pmcid'):
            _check(
                not d.get(field) or all(d[field] != s.docs[k].get(field) for k in keys),
                'duplicate_report',
            )
        spans = _abstract(h, d, key)
        lines, extra, staged = {}, {}, {}
        for i, sp in enumerate(spans, len(aliases) + 1):
            sid, label = sp['id'], f'S{i}'
            _check(sid not in s.spans and sid not in staged and label not in aliases, 'collision')
            lines[label] = [sp['section'], sp['text']]
            extra[label], staged[sid] = sid, sp
        charge = sum(_charge(*pair) for pair in lines.values())
        note.update(lines=len(lines), charge=charge)
        _check(charge <= sizes['remaining'], 'line_limit')
        candidate = [*reports, dict(meta, lines=lines)]
        payload = dict(question=s.question, facets=facets, reports=candidate)
        encoded = json.dumps(
            payload, ensure_ascii=False, allow_nan=False, separators=(',', ':')
        ).encode()
        note['message_bytes'] = len(prompt.encode()) + len(encoded)
        _check(note['message_bytes'] + CAP['read'] + 2048 <= CONTEXT, 'context_limit')
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        # The old window remains the only input, including when provenance is uncertain.
        note['reason'] = str(exc) if isinstance(exc, _Skip) else 'unproven'
        return reports, visible, dict(sizes, headroom=note)

    aliases.update(extra)
    s.spans.update(staged)
    s.evidence = list(aliases.values())
    note.update(added=key, reason='added')
    return (
        candidate,
        {**visible, **extra},
        dict(
            available=sizes['available'] + len(extra),
            displayed=len(visible) + len(extra),
            line_budget=sizes['line_budget'],
            remaining=sizes['remaining'] - charge,
            headroom=note,
        ),
    )
