"""Verbatim sentence units with stable IDs, and small text checks.

Every evidence unit is a verbatim substring of a stored record field (PubMed title/abstract or a
whitelisted PMC full-text passage), so excerpts built from units are always verbatim.
"""
import re

from medharness.corpus import sentences as _split

_LABEL = re.compile(r"^([A-Z][A-Z0-9 ,/&()\-]{1,60}):\s+")
_NUM = re.compile(r"(?<![A-Za-z])[-+]?\d+(?:[.,·]\d+)*(?:\s?%)?")


def abstract_units(abstract):
    """Split a stored PubMed abstract ("LABEL: text" blocks joined by newlines) into sentences.

    Returns [(label, sentence)], where sentence is a verbatim substring of the abstract with the
    structural label removed (the label is kept separately as section context).
    """
    out = []
    for block in (abstract or "").split("\n"):
        block = block.strip()
        if not block:
            continue
        label = ""
        m = _LABEL.match(block)
        if m and len(m.group(1)) <= 40:
            label, block = m.group(1).title(), block[m.end():]
        for s in _split(block):
            if len(s) >= 3:
                out.append((label, s))
    return out


def passage_units(text):
    return [s for s in _split(text or "") if len(s) >= 3]


_WORDNUM = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                             "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
_WORDNUM.update(thirty="30", forty="40", fifty="50", sixty="60", seventy="70", eighty="80", ninety="90", hundred="100",
                half="0.5", once="1", twice="2", thrice="3", single="1", double="2", triple="3")
_WORD_RE = re.compile(r"\b(" + "|".join(_WORDNUM) + r")\b", re.I)


def numbers(text):
    """Normalized numeric tokens (for checking that numbers in a claim occur in its evidence).

    Spelled-out numbers ("nine months", "twice daily") count as their digits."""
    out = {_WORDNUM[m.group(1).lower()] for m in _WORD_RE.finditer(text or "")}
    for m in _NUM.finditer(text or ""):
        tok = m.group().replace(" ", "").replace("·", ".").replace(",", "")
        tok = tok.lstrip("+")
        if tok.endswith("%"):
            tok = tok[:-1]
        if tok in ("", "-"):
            continue
        try:
            v = float(tok)
        except ValueError:
            continue
        out.add(("%g" % v).lstrip("-"))
    return out


def unsupported_numbers(claim, evidence_text):
    """Numbers stated in the claim that never occur in the evidence (ignores years and 95% CI levels)."""
    ev = numbers(evidence_text)
    bad = []
    for n in numbers(claim):
        if n in ev or n in ("95", "100", "0", "1", "2"):
            continue
        try:
            v = float(n)
        except ValueError:
            continue
        if 1950 <= v <= 2030 and float(n).is_integer():
            continue  # years are identity metadata, checked elsewhere
        bad.append(n)
    return bad


def clip(s, n):
    s = s or ""
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"
