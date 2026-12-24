"""Search and reading windows for fast v1. Retrieval cues never become citations."""
from collections import Counter
from math import log
from itertools import zip_longest

from . import export, index, primary, relevance
from ._writer_contract import line, require
from .corpus import sentences
from .pipeline import stems


def _terms(text):
    return set(stems(text))


def _interleave(lists):
    return list(dict.fromkeys(k for row in zip_longest(*lists) for k in row if k is not None))


def frontier(s, probes, limit=64):
    """Run each probe over the full round. Preserve fused hits and rare facet/name leads.

    Each probe ranks the admitted records by weighted overlap.
    No eligibility or credit follows from matching a date, author group or keyword.
    """
    rid = str(len(s.rounds) - 1)
    ranked = sorted((k for k, d in s.docs.items() if rid in d['rounds']
                     and (d['abstract'] or d['passages'])), key=lambda k: (-s.docs[k]['rounds'][rid], k))
    facets = list(filter(bool, map(_terms, [s.question, *probes])))
    vocab = set().union(*facets)
    df, hits = Counter(), {}
    for k in ranked:
        d = s.docs[k]
        head = _terms(d['title'] or '') & vocab
        body = _terms(d['abstract'] or '') & vocab
        identity = _terms(' '.join(d.get('authors') or []) + ' ' + str(d.get('year') or '')) & vocab
        all_hits = head | body | identity
        df.update(all_hits)
        hits[k] = (head, body, identity)
    idf = {t: 1 + log((len(ranked) + 1) / (n + 1)) for t, n in df.items()}

    def score(k, terms):
        head, body, identity = hits[k]
        return (sum(idf[t] * (1 + (t in head) + .5 * (t in identity))
                    for t in sorted((head | body | identity) & terms)))

    lanes = [ranked[:limit]]
    for terms in facets:
        scores = {k: score(k, terms) for k in ranked}
        lanes.append(sorted((k for k in ranked if scores[k]), key=lambda k: -scores[k])[:limit])
    # A separate lane for source identity, independent of result verbs or polarity.
    # An author group, registration or date is a lead, never a scientific witness.
    topical = _terms(s.question)
    anchors = {}
    for k in ranked:
        d = s.docs[k]
        head, body, identity = hits[k]
        if not relevance._original(d) or not (topical & (head | body)):
            continue
        direct = primary._signals(d, s.question)
        clue = identity & topical
        if direct or clue:
            anchors[k] = (bool(direct), len(clue), score(k, topical))
    by_anchor = sorted(anchors, key=lambda k: anchors[k], reverse=True)
    # Keep the fused head (including reviews and conflicting findings) intact.
    # Interleaving controls exposure order only. It never edits retrieval scores.
    streams = [ranked[:30], by_anchor[:8], _interleave(lanes)[:36]]
    keys = list(dict.fromkeys(ranked[:3] + _interleave(streams)))[:limit]
    return keys, {k: i for i, k in enumerate(ranked, 1)}


def menu(s, keys):
    """Allocate metadata first. Spend remaining preview space on complete lines."""
    question = _terms(s.question)
    menu, mapping = {}, {}
    for k in keys:
        d = s.docs[k]
        authors = [a for a in d.get('authors') or [] if _terms(a) & question]
        label = f'D{len(menu) + 1}'
        item = [d['year'], (d['title'] or '')[:210], ' '.join(authors)[:80], '']
        if len(line({**menu, label: item}).encode()) <= 16000:
            menu[label], mapping[label] = item, k
    for label, k in mapping.items():
        d = s.docs[k]
        candidates = sentences(d['abstract'] or '') or [p['text'] for p in d['passages'].values()]
        short = (c for c in candidates if len(c) <= 240)
        cue = max(short, key=lambda t: len(_terms(t) & question), default='')
        menu[label][-1] = cue
        if len(line(menu).encode()) > 16000:
            menu[label][-1] = ''
    return menu, mapping


def window(h, s, keys, probes, aliases, *, supplement=False):
    """Pack whole original lines fairly across reports, then display in source order.

    Aliases are per-question, never rebound. A second read can use original context
    from a report only when the new retrieval made another line available.
    """
    terms = _terms(' '.join([s.question, *probes]))
    known = {v: k for k, v in aliases.items()}
    budget = 11500 if supplement else 18500
    groups, remaining = {}, budget
    for k in keys:
        if k in groups:
            continue
        d = s.docs[k]
        rows = [sp for sp in h.spans_of(d) if sp['view'] != 'title' and sp['text'].strip()]
        if not any(sp['id'] not in known for sp in rows):
            continue
        # Keep short abstracts intact where possible. Under pressure reserve both
        # setup and later results, and high-overlap passages from the full text.
        abstract = [i for i, sp in enumerate(rows) if sp['view'] == 'abstract']
        topical = sorted(range(len(rows)), key=lambda i: -len(_terms(rows[i]['text']) & terms))
        order = _interleave([topical, abstract[::-1], abstract])
        groups[k] = (rows, order)
    picked = {k: [] for k in groups}
    # Round robin across reports, with original coordinates retained on every line.
    for indices in zip_longest(*(x[1] for x in groups.values())):
        for (k, (rows, _)), i in zip(groups.items(), indices, strict=True):
            if i is None:
                continue
            size = len(line([rows[i]['text'], rows[i]['section']]).encode()) + 18
            if size <= remaining:
                picked[k].append(i)
                remaining -= size
    reports, visible = [], {}
    for k, indices in picked.items():
        d = s.docs[k]
        rows = groups[k][0]
        if not any(rows[i]['id'] not in known for i in indices):
            continue
        rid = export.record_id(d)
        require(rid and k == (d['pmid'] or d['pmcid']), 'invalid report')
        report = dict(record_id=rid, title=d['title'], year=d['year'], lines={})
        for i in sorted(indices):
            sp = rows[i]
            sid = sp['id']
            require(sp['key'] == k and (sid not in s.spans or s.spans[sid] == sp), 'source drift')
            if sp['view'] == 'fulltext':
                require(d.get('pmcid') and sid.startswith(d['pmcid'] + ':'), 'foreign passage')
            if sid not in known:
                label = f'S{len(aliases) + 1}'
                aliases[label], known[sid], s.spans[sid] = sid, label, sp
            label = known[sid]
            report['lines'][label] = [sp['section'], sp['text']]
            visible[label] = sid
        reports.append(report)
    s.evidence = list(aliases.values())
    return reports, visible, dict(available=sum(len(r) for r, _ in groups.values()),
                                  displayed=len(visible), line_budget=budget, remaining=remaining)


def challenge(s, gap, cards, facets):
    """Only an explicit, grounded search gap or contrast buys a second read."""
    if not gap:
        return None, 'none'
    g, = gap
    query = ' '.join(g['query'].split())
    terms = set(index.terms(query))
    old = [set(index.terms(q)) for q in s.rounds[0]['queries']]
    if not g['need'].strip() or not 2 <= len(terms) <= 15 or terms in old:
        return None, 'no_new_query'
    if not _terms(query) & _terms(s.question + ' ' + facets[g['facet']]):
        return None, 'unlinked'
    if g['kind'] == 'conflict':
        # Two nonoverlapping result paths are a lead. Neither is deemed true.
        supports = [set(c['result']) for c in cards if c['facet'] == g['facet']]
        if not any(x.isdisjoint(y) for x in supports for y in supports):
            return None, 'missing_conflict_sides'
    return query, g['kind']
