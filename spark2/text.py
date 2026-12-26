"""Verbatim sentence units with stable IDs, and small text checks.

Every evidence unit is a verbatim substring of a stored record field (PubMed title/abstract or a
whitelisted PMC full-text passage), so excerpts built from units are always verbatim.
"""
import re

from medharness.corpus import sentences as _split

_LABEL = re.compile(r"^([A-Z][A-Z0-9 ,/&()\-]{1,60}):\s+")
_NUM = re.compile(r"(?<![A-Za-z0-9])(?<![A-Za-z]-)[-+]?\d+(?:[.,·]\d+)*(?:\s?%)?")  # not inside identifiers (IMpassion130, GOG-0213)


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


_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                      "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = dict(twenty=20, thirty=30, forty=40, fifty=50, sixty=60, seventy=70, eighty=80, ninety=90)
_COMPOUND_RE = re.compile(r"\b(?:(?:" + "|".join(list(_UNITS) + list(_TENS) + ["hundred", "thousand"]) +
                          r")(?:[\s\-]+(?:and[\s\-]+)?|\b)){2,}", re.I)
_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_THOUSANDS = re.compile(r"(?<![\d.,])(\d{1,3})((?:[ \u2009\u202f\u00a0]\d{3})+)(?![\d])")


def _compound_value(phrase):
    """'one hundred fifty' -> 150, 'forty-six' -> 46, 'two thousand' -> 2000 (None if not a clean number phrase)."""
    total, cur, seen = 0, 0, False
    for w in re.split(r"[\s\-]+", phrase.lower()):
        if not w or w == "and":
            continue
        if w in _UNITS:
            cur += _UNITS[w]
        elif w in _TENS:
            cur += _TENS[w]
        elif w == "hundred":
            cur = (cur or 1) * 100
        elif w == "thousand":
            total += (cur or 1) * 1000
            cur = 0
        else:
            return None
        seen = True
    return total + cur if seen else None


def numbers(text, parts=True):
    """Normalized numeric tokens (for checking that numbers in a claim occur in its evidence).

    Spelled-out numbers ("nine months", "twice daily", "One hundred fifty") count as their digits; digit groups
    separated by (thin) spaces ("47 000") also count joined; superscript exponents ("10⁹/L", "10^9/L") are flattened
    the way abstracts lose them ("109/L"). With parts=False a spelled-out compound or digit group counts only as
    its joined value ('One hundred fifty' -> 150, not also 1, 100 and 50): use it for the side whose numbers must
    be found, so '150' in the evidence supports 'One hundred fifty' in a claim."""
    text = (text or "").translate(_SUP)
    text = re.sub(r"10\s?\^\s?(\d+)", r"10\1", text)
    text = re.sub(r"(?<![\d.])\.(\d)", r"0.\1", text)  # P = .017 -> 0.017
    out, joined = set(), []
    for m in _COMPOUND_RE.finditer(text):
        v = _compound_value(m.group())
        if v is not None:
            out.add(str(v))
            joined.append(m.span())
    for m in _THOUSANDS.finditer(text):
        out.add(str(int(m.group(1) + re.sub(r"\D", "", m.group(2)))))
        joined.append(m.span())
    if not parts and joined:
        chars = list(text)
        for i, j in joined:
            chars[i:j] = " " * (j - i)
        text = "".join(chars)
    out |= {_WORDNUM[m.group(1).lower()] for m in _WORD_RE.finditer(text)}
    for m in _NUM.finditer(text):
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
    for n in numbers(claim, parts=False):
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
