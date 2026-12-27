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
                half="0.5", once="1", twice="2", thrice="3")
# 'single', 'double', 'triple' are adjectives in this literature ('triple-negative', 'double-blind', 'single-arm'), and
# 'half-life' / 'half-maximal' are not halves: none of them is read as a number ('four-year' and 'two-fold' still are)
_WORD_RE = re.compile(r"\b(?!half-)(" + "|".join(_WORDNUM) + r")\b", re.I)


_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                      "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = dict(twenty=20, thirty=30, forty=40, fifty=50, sixty=60, seventy=70, eighty=80, ninety=90)
_COMPOUND_RE = re.compile(r"\b(?:(?:" + "|".join(list(_UNITS) + list(_TENS) + ["hundred", "thousand"]) +
                          r")(?:[\s\-]+(?:and[\s\-]+)?|\b)){2,}", re.I)
_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_THOUSANDS = re.compile(r"(?<![\d.,])(\d{1,3})((?:[ \u2009\u202f\u00a0]\d{3})+)([.\u00b7]\d+|,\d{1,2}(?!\d))?(?![\d])")


def _compound_value(phrase):
    """'one hundred fifty' -> 150, 'forty-six' -> 46, 'two thousand' -> 2000, 'nineteen hundred and eighty-four' ->
    1984. None if the words are not one number: 'six and twelve' or 'three four' are two numbers, not 18 or 7."""
    total, cur, prev = 0, 0, None
    for w in re.split(r"[\s\-]+", phrase.lower()):
        if not w:
            continue
        if w == "and":
            if prev not in ("hundred", "thousand"):
                return None
            prev = "and"
            continue
        if w in _UNITS:
            if prev in ("unit", "teen") or (prev == "tens" and not 0 < _UNITS[w] < 10):
                return None
            cur += _UNITS[w]
            prev = "teen" if _UNITS[w] >= 10 else "unit"
        elif w in _TENS:
            if prev in ("unit", "teen", "tens"):
                return None
            cur += _TENS[w]
            prev = "tens"
        elif w == "hundred":
            if prev not in (None, "unit", "teen"):
                return None
            cur = (cur or 1) * 100
            prev = "hundred"
        elif w == "thousand":
            if prev == "and":
                return None
            total += (cur or 1) * 1000
            cur = 0
            prev = "thousand"
        else:
            return None
    return total + cur if prev not in (None, "and") else None


_COMMA_GROUPED = re.compile(r"^[-+]?\d{1,3}(?:,\d{3})+(?:[.\u00b7]\d+)?(?:\s?%)?$")


def _fmt(v):
    """Ten significant digits: '%g' (six) made 67416.54 equal 67416.50 and printed 5230189 as 5.23019e+06."""
    return "%.10g" % v


def _compound_segments(phrase):
    """Split a run of number words at 'and' unless it follows hundred/thousand, dropping a trailing 'and':
    'Fifty-one and 58' -> 'Fifty-one'; 'six and twelve' -> 'six', 'twelve'; 'one hundred and fifty' stays whole.
    Returns (start, end) offsets into phrase."""
    segs, cur, prev = [], [], None
    for w in re.finditer(r"[A-Za-z]+", phrase):
        t = w.group().lower()
        if t == "and" and prev not in ("hundred", "thousand"):
            segs.append(cur)
            cur, prev = [], "and"
            continue
        cur.append((t, w.start(), w.end()))
        prev = t
    segs.append(cur)
    out = []
    for seg in segs:
        while seg and seg[-1][0] == "and":
            seg = seg[:-1]
        if seg:
            out.append((seg[0][1], seg[-1][2]))
    return out


def numbers(text, parts=True):
    return _numbers(text, parts)[0]


def _numbers(text, parts=True):
    """Normalized numeric tokens (for checking that numbers in a claim occur in its evidence).

    Spelled-out numbers ("nine months", "twice daily", "One hundred fifty") count as their digits; digit groups
    separated by (thin) spaces ("47 000", "67 416.50") also count joined; superscript exponents ("10⁹/L", "10^9/L") are
    flattened the way abstracts lose them ("109/L"). With parts=False a spelled-out compound or digit group counts only
    as its joined value ('One hundred fifty' -> 150, not also 1, 100 and 50): use it for the side whose numbers must
    be found, so '150' in the evidence supports 'One hundred fifty' in a claim. Returns (tokens, joined values)."""
    text = (text or "").translate(_SUP)
    text = re.sub(r"10\s?\^\s?(\d+)", r"10\1", text)
    text = re.sub(r"(?<![\d.])\.(\d)", r"0.\1", text)  # P = .017 -> 0.017
    out, vals, spans = set(), set(), []
    for m in _COMPOUND_RE.finditer(text):
        for i, j in _compound_segments(m.group()):
            seg = m.group()[i:j]
            if len(re.findall(r"[A-Za-z]+", seg)) < 2:
                continue  # single number words are read by _WORD_RE below
            v = _compound_value(seg)
            if v is not None:
                vals.add(str(v))
                spans.append((m.start() + i, m.start() + j))
    for m in _THOUSANDS.finditer(text):
        whole = m.group(1) + re.sub(r"\D", "", m.group(2))
        if m.group(3):
            vals.add(_fmt(float(whole + "." + m.group(3)[1:])))
            if parts:  # '16 287.26, 34': a sentence period followed by citation numbers reads as a decimal tail
                out.add(str(int(whole)))
        else:
            vals.add(str(int(whole)))
        spans.append(m.span())
    out |= vals
    if not parts and spans:
        chars = list(text)
        for i, j in spans:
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
        val = _fmt(v).lstrip("-")
        out.add(val)
        if _COMMA_GROUPED.match(m.group()):
            vals.add(val)  # '1,952 patients' is a count: years are never written with a thousands comma
    return out, vals


def unsupported_numbers(claim, evidence_text):
    """Numbers stated in the claim that never occur in the evidence (ignores years and 95% CI levels). Claim-side
    compounds and digit groups count as their joined value only, and such a value is never mistaken for a year
    ('1 984 participants' is a count)."""
    ev = numbers(evidence_text)
    claim_nums, joined = _numbers(claim, parts=False)
    bad = []
    for n in claim_nums:
        if n in ev or n in ("95", "100", "0", "1", "2"):
            continue
        try:
            v = float(n)
        except ValueError:
            continue
        if 1950 <= v <= 2030 and float(n).is_integer() and n not in joined:
            continue  # years are identity metadata, checked elsewhere
        bad.append(n)
    return bad


def clip(s, n):
    s = s or ""
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"
