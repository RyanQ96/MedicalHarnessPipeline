"""Optional single-cue treatment after fast_evidence.menu has finished packing.

Only a screening lead changes. The Reader must still locate usable evidence.
"""
from collections import Counter
from math import fsum, log

from ._writer_contract import line, require
from .corpus import sentences
from .fast_evidence import _terms


def family(doc):
    """Use exactly the original source family, with provenance in document order."""
    abstract = sentences(doc['abstract'] or '')
    if abstract:
        return [(f"{doc['key']}#a{i}", text) for i, text in enumerate(abstract)]
    return [(pid, row['text']) for pid, row in doc['passages'].items()]


def widths(text):
    """Individual UTF-8 lengths before, inside and outside the serialized user message."""
    encoded = line(text)
    return tuple(len(v.encode()) for v in (text, encoded, line(encoded)))


def _words(text):
    return {w for w in _terms(text) if not w.isdigit()}


def project(docs, menu, mapping, facets):
    """Preserve the frozen menu, every slot's metadata, and each cue's own allowances."""
    require(list(mapping) == list(menu), 'preview mapping drift')
    probes = [_words(f) for f in facets]
    vocab = set().union(*probes)
    df, rows, titles = Counter(), {}, {}
    for slot, key in mapping.items():
        title = titles[slot] = _words(menu[slot][1]) & vocab
        seen = set(title)
        rows[slot] = []
        for _, text in family(docs[key]):
            if len(text) <= 240 and text.strip():
                extra = (_words(text) & vocab) - title
                rows[slot].append((text, extra))
                seen.update(extra)
        df.update(seen)
    weights = {w: 1 + log((1 + len(menu)) / (1 + df[w])) for w in vocab}

    def score(terms):
        return fsum(weights[w] for w in sorted(terms))

    def counts(terms):
        return [len(f & terms) for f in probes]

    result = {}
    for slot, item in menu.items():
        original = item[-1]
        result[slot] = list(item)
        if not original:
            continue
        prior = (_words(original) & vocab) - titles[slot]
        baseline = counts(prior)
        limit = widths(original)
        best = score(prior)
        for text, terms in rows[slot]:
            if not terms or text == original:
                continue
            coverage = counts(terms)
            if coverage == baseline or any(a < b for a,b in zip(coverage,baseline,strict=True)):
                continue
            value = score(terms)
            if value <= best or any(x > y for x,y in zip(widths(text),limit,strict=True)):
                continue
            result[slot][-1], best = text, value
    return result
