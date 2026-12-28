"""SPARK v2 pipeline: plan -> retrieve -> read (evidence cards) -> evidence map -> write -> verify -> export.

One model for every LLM stage. Evidence cards are atomic, condition-complete findings anchored to
verbatim sentence ids of their source paper, so citations and excerpts are derived mechanically.
"""
import asyncio
import difflib
import json
import re
import time

from . import prompts as P
from .text import clip, numbers, unsupported_numbers

META = re.compile(r"\b(?:provided|available|retrieved|supplied|given) (?:studies|evidence|cards|excerpts|papers|sources|data)\b"
                  r"|\b(?:the|these|cited) (?:cards|excerpts)\b|\bcards?\b|\bexcerpts?\b"
                  r"|\bno (?:conflicting|contradictory) (?:evidence|findings|results) (?:was|were) (?:identified|found)\b", re.I)
CARD_MARK = re.compile(r"\s*[\[(](?:cards?\s*:?\s*)?(?:P\d+\.F\d+[,;\s]*)+[\])]", re.I)


def _repair_evidence(claim, ev, ctx, units, title=""):
    """Add the sentences that contain the claim's numbers when the cited ones lack them.

    Keeps the reader's own evidence (it usually holds the result) and appends covering sentences. Numbers printed
    in the paper title count as found: every exported excerpt starts with the title.
    Returns (evidence, context, remaining_unfound_numbers, repaired_flag)."""
    flagged = unsupported_numbers(claim, " ".join([title or ""] + [units[s]["text"] for s in ev + ctx]))
    if not flagged:
        return ev, ctx, [], False
    remaining, chosen = set(flagged), []
    cand = [(uid, numbers(u["text"])) for uid, u in units.items() if uid not in ev and uid not in ctx]
    while remaining and len(chosen) < 3 and cand:
        uid, nums = max(cand, key=lambda x: len(x[1] & remaining))
        gain = nums & remaining
        if not gain:
            break
        chosen.append(uid)
        remaining -= gain
    if not chosen:
        return ev, ctx, sorted(remaining), False
    order = list(units)
    room = max(0, 4 - len(ev))  # the reader's own evidence always stays; covering units fill evidence up to 4
    new_ev = sorted(set(ev) | set(chosen[:room]), key=order.index)
    new_ctx = [x for x in ctx if x not in new_ev][:3]
    new_ctx += [c for c in chosen[room:] if c not in new_ev and c not in new_ctx]  # the rest travel as context
    return new_ev, new_ctx, sorted(remaining), True


def _hard_reject(unfound):
    """Discard a card only for numbers that look like results; one small integer (duration/count) is tolerated."""
    if not unfound:
        return False
    if len(unfound) == 1:
        try:
            v = float(unfound[0])
            return not (v.is_integer() and v <= 31)
        except ValueError:
            return True
    return True


_STOP = set("a an the and or of in on at to for with by from as is are was were be been than that this these those "
             "its their his her it which who whom whose while whereas both each also not no".split())


def _content_tokens(t):
    return {w.strip(".,;:()[]") for w in re.findall(r"[a-z0-9][a-z0-9.%\-]*", (t or "").lower())} - _STOP - {""}


_COMMON = set("""additionally also however whereas while although though compared versus vs than more less lower higher
increased decreased reduced similar significant significantly nonsignificant reported reports showed shows found finds
observed associated association may might suggest suggests suggested indicate indicates demonstrated demonstrates being
have has had been were was are is be study studies trial trials analysis analyses patients participants group groups
respectively overall including include included within among across between during after before per""".split())


_COMMON |= set("""et al but nor can could would will should either neither other others statistically statistical
often generally typically likely possibly potentially mainly mostly largely particularly specifically further furthermore
moreover thus therefore hence whether where when then so such only even still yet none any all some most many few
several various certain given using used use via through into onto upon about over under up down out""".split())


def _stem(w):
    for suf in ("ations", "ation", "ings", "ing", "edly", "ed", "ies", "es", "s", "ly"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


_REV_COMMON = set("""another one ones case cases following approximately about around nearly roughly almost those these
this that which whose there here both either each every same similar different respective corresponding relative
comparable total among""".split())


def _revision_ok(original, revised, evidence_text):
    """Accept a verifier rewrite if every added word is common or present in the cited evidence (compared by stem, so
    inflections pass; a lowercase word of 5+ letters also passes when it and an evidence word are the same stem with
    different suffixes: 'treated' / 'treatment'), and every added number occurs in the evidence. Capitalized words, names and tokens with
    digits must match exactly, which blocks invented entities such as a swapped trial name."""
    ev_raw = _content_tokens(evidence_text)
    ev_tok = {_stem(w) for w in ev_raw}
    ev_alpha = [w for w in ev_raw if w.isalpha() and len(w) >= 5]
    orig = {_stem(w) for w in _content_tokens(original)}
    common = {_stem(w) for w in _COMMON | _REV_COMMON}
    for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9.%\-]*", revised or ""):
        w0 = tok.strip(".,;:()[]")
        w = w0.lower()
        if not w or w in _STOP:
            continue
        st = _stem(w)
        if st in orig or st in common or st in ev_tok:
            continue
        if w0.isalpha() and w0.islower() and len(st) >= 5 and any(t.startswith(st) or st.startswith(_stem(t)) for t in ev_alpha):
            continue  # one word is the other's stem plus a suffix; a misspelling ('prophaxis') does not pass
        return False
    return not unsupported_numbers(revised, evidence_text + " " + original)


def _number_units(text, ev_text, cids, cards_by_id, packets_by_key, cap=2):
    """Units of the cited papers (outside the cards' own units) that state numbers the sentence has but its excerpt
    lacks; returned as {paper_key: [unit ids]} so the excerpt can cite them (same-paper repair, still verbatim)."""
    missing = set(unsupported_numbers(text, ev_text))
    if not missing:
        return {}
    out = {}
    for cid in cids:
        c = cards_by_id.get(cid) or {}
        pk = packets_by_key.get(c.get("paper_key")) or {}
        have = set(c.get("evidence", []) + c.get("context", []))
        for u in pk.get("units", []):
            if not missing or sum(len(v) for v in out.values()) >= cap:
                break
            if u["id"] in have:
                continue
            got = numbers(u["text"]) & missing
            if got:
                out.setdefault(pk["key"], []).append(u["id"])
                missing -= got
    return out


_BIGRAM_RE = re.compile(r"\b([a-z][a-z\-]*)\s+(\d+[a-z]?)\b")
_BIGRAM_SKIP = set("least most about nearly approximately phase part arm arms cohort cohorts study trial trials".split())


def _word_number_pairs(text):
    """'type 1', 'stage 3', 'grade 2': a word followed by a number, lowercased (the number tells them apart)."""
    return {f"{a} {b}" for a, b in _BIGRAM_RE.findall((text or "").lower()) if a not in _BIGRAM_SKIP and a not in _STOP}


def _title_term_units(text, cids, cards_by_id, packets_by_key, cap=2, extra_units=None):
    """Units of the cited papers that print the sentence's specific words (names, places, gene or variant symbols,
    word-number terms such as 'type 1') found only in that paper's title: the title may identify a paper but never
    support its results or populations, so a same-paper unit that states them is cited too (verbatim). Checked paper
    by paper: a word one cited paper prints does not cover another paper whose title alone has it. The paper's own
    study name is left to the identity units. Returns {paper_key: [unit ids]}."""
    skip = {_stem(w) for w in _COMMON | _RENAME_OK | _REV_COMMON}
    # specific words only: names, places, gene/variant symbols (capitals or digits as written, not sentence-initial)
    toks = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]*", text or "")[1:]
    sent = {_stem(w.lower()) for w in toks if re.search(r"[A-Z0-9]", w) and not re.fullmatch(r"[\d.%\-]+", w) and len(w) > 1} - skip
    sent_pairs = _word_number_pairs(text)
    sent_words = {_stem(w) for w in _content_tokens(text)}
    papers = {}  # paper key -> [packet, cited unit ids, study labels]
    for cid in cids:
        c = cards_by_id.get(cid) or {}
        pk = packets_by_key.get(c.get("paper_key")) or {}
        if not pk:
            continue
        ent = papers.setdefault(pk["key"], [pk, set(), []])
        ent[1] |= set(c.get("evidence", []) + c.get("context", []))
        ent[2].append((c.get("study") or {}).get("label") or "")
    for key, extra in (extra_units or {}).items():  # units already added to the excerpt (e.g. number repair)
        if key in papers:
            papers[key][1] |= set(extra)
    out = {}
    for key, (pk, ids, labels) in papers.items():
        title = pk.get("title") or ""
        # the study's own name (acronym-like label tokens such as 'SWITCH' or 'ALPHA-1'), left to the identity units;
        # descriptive label words ('Mo 2017 RCT (Chinese trial)') still need a unit
        own = {_stem(x.lower()) for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]*", " ".join(labels))
               if len(re.findall(r"[A-Z]", t)) >= 2 or (re.search(r"[A-Z]", t) and re.search(r"\d", t))
               for x in [t, *t.split("-")] if x}
        utext = " ".join(u["text"] for u in pk.get("units", []) if u["id"] in ids)
        miss = ((sent & {_stem(w) for w in _content_tokens(title)}) - {_stem(w) for w in _content_tokens(utext)} - own)
        miss |= {t for t in (sent_pairs & _word_number_pairs(title)) - _word_number_pairs(utext) if _stem(t.split()[0]) not in own}
        while miss and sum(len(v) for v in out.values()) < cap:
            best = None
            for u in pk.get("units", []):
                if u["id"] in ids or u["id"] in out.get(key, []):
                    continue
                words = {_stem(w) for w in _content_tokens(u["text"])}
                got = miss & (words | _word_number_pairs(u["text"]))
                # most missing terms first, then the unit closest to the sentence (a result, not background)
                rank = (len(got), len(words & sent_words), u.get("src") == "abstract", -len(u["text"]))
                if got and (best is None or rank > best[0]):
                    best = (rank, u, got)
            if not best:
                break
            out.setdefault(key, []).append(best[1]["id"])
            miss -= best[2]
    return out


def _same_text(a, b):
    return re.sub(r"\W+", " ", (a or "").lower()).strip() == re.sub(r"\W+", " ", (b or "").lower()).strip()


_deletion_only = None  # superseded by _revision_ok

_RENAME_OK = set("""trial trials study studies randomized randomised controlled clinical phase cohort analysis analyses
investigators et al by this that same earlier later multicenter multicentre international pivotal report reported paper
group led conducted""".split())


def _identity_words(label_text):
    """Stems of the cited papers' identity words, with the parts of hyphenated names ('orbita-2' gives 'orbita')."""
    toks = _content_tokens(label_text)
    return {_stem(w) for t in toks for w in [t, *t.split("-")] if w}


def _rename_allowed(label_text):
    return {_stem(w) for w in _RENAME_OK | _COMMON} | _identity_words(label_text)


def _name_only_rewrite(original, revised, label_text):
    """True when everything a rewrite adds is a generic stand-in for a study name ('the trial', 'the 2019 Coleman
    trial', 'the study by X et al.'): generic study words, common words, or words of the cited papers' identity
    (labels, first authors, years). A rewrite that also adds content ('... who underwent the procedure') is a
    correction, not a name-only rewrite."""
    allowed = _rename_allowed(label_text)
    added = {_stem(w) for w in _content_tokens(revised)} - {_stem(w) for w in _content_tokens(original)}
    return all(w in allowed for w in added)


_HEAD = {"trial", "trials", "study", "studies", "cohort", "analysis", "registry", "program", "programme", "substudy"}


def _restore_names(original, revised, names, label_text):
    """Put study names that a rewrite dropped back into it. Only a segment of the original that holds a name and
    otherwise just frame words (articles, years, generic study words, identity words) is restored: verbatim when
    the rewrite replaced it by a stand-in ('the 2019 Coleman trial') or deleted it in front of a generic head noun
    ('the 2014 trial of ...'); in front of the head noun when the rewrite replaced it by a description ('the trial
    of adults 70 years of age or older'). A name deleted together with content words is not restored: the rewrite
    may have removed that study's claim. Every other edit of the rewrite is kept."""
    allowed = _rename_allowed(label_text)
    frame = {_stem(w) for w in _RENAME_OK | _STOP} | _identity_words(label_text)
    name_keys = {re.sub(r"[^a-z0-9]", "", w.lower()) for n in names for w in n.split()}
    o, r = original.split(), revised.split()
    key = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())
    bare = lambda w: re.sub(r"^\W+|\W+$", "", w)
    sm = difflib.SequenceMatcher(a=[key(w) for w in o], b=[key(w) for w in r], autojunk=False)
    out, recase = [], False
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        seg_o, seg_r = o[i1:i2], r[j1:j2]
        named = tag in ("delete", "replace") and any(f" {_norm_id(n)} " in f" {_norm_id(' '.join(seg_o))} " for n in names)
        rest = [w for w in seg_o if key(w) and key(w) not in name_keys]
        if named and all(re.fullmatch(r"(?:19|20)\d\d", key(w)) or _stem(key(w)) in frame for w in rest):
            stand_in = all(_stem(w) in allowed for w in _content_tokens(" ".join(seg_r)))
            nxt = key(r[j2]) if j2 < len(r) else ""
            if tag == "delete" and i1 == 0 and seg_o[-1].endswith(","):  # a dropped opening 'In NAME,'
                out += seg_o
                recase = True
                continue
            if stand_in and (tag == "replace" or nxt in _HEAD):
                out += seg_o
                continue
            head = next((k for k, w in enumerate(seg_r) if key(w) in _HEAD), None)
            name = [bare(w) for w in seg_o if key(w) in name_keys]
            if tag == "replace" and head is not None:
                out += seg_r[:head] + name + seg_r[head:]
                continue
            if tag == "replace" and nxt in _HEAD:
                out += seg_r + name
                continue
        if recase and seg_r and tag != "delete":  # the rewrite capitalised the word after the dropped opening
            first = seg_r[0]
            seg_r = [first[:1].lower() + first[1:] if first[1:2].islower() else first] + seg_r[1:]
        recase = recase and tag == "delete"
        if tag != "delete":
            out += seg_r
    return " ".join(out)


def _resolve_sentence(text, verdict, rev, names, ev_text, label_text):
    """What verify resolution does with one draft sentence. names: question study names (core) and card-label names;
    ev_text: the cited excerpt blocks (plus same-paper number units); label_text: identity words of the cited papers.
    Returns (action, final text or None)."""
    rev = (rev or "").strip()
    if not re.search(r"[A-Za-z0-9]", rev):  # a placeholder such as "..." is no rewrite
        rev = ""
    ok_nums = not _hard_reject(unsupported_numbers(text, ev_text))
    if rev and _same_text(rev, text):  # an unchanged "revision" is not an objection worth acting on
        verdict = "supported"
    # a rewrite that strips a study name the cited excerpts do print is an identity false alarm
    ev_norm = f" {_norm_id(ev_text)} "
    stripped = [n for n in names if f" {_norm_id(n)} " in f" {_norm_id(text)} "
                and f" {_norm_id(n)} " not in f" {_norm_id(rev)} "] if rev else []
    name_alarm = bool(stripped) and all(f" {_norm_id(n)} " in ev_norm for n in stripped)
    keep_ok = name_alarm and ok_nums and _revision_ok(rev, text, ev_text)
    if keep_ok and _name_only_rewrite(text, rev, label_text):
        return "keep_name", text
    if verdict in ("supported", "error") and ok_nums:
        return "keep", text
    if (rev and not _same_text(rev, text) and not META.search(rev) and _revision_ok(text, rev, ev_text)
            and not _hard_reject(unsupported_numbers(rev, ev_text))):
        if name_alarm:  # keep the rewrite's correction, give the printed name back
            restored = _restore_names(text, rev, stripped, label_text)
            if (all(f" {_norm_id(n)} " in f" {_norm_id(restored)} " for n in stripped)
                    and not _hard_reject(unsupported_numbers(restored, ev_text))):
                return "revise_name", restored
        return "revise", rev
    if keep_ok:  # the rewrite itself is unusable: the original, whose name the excerpts print
        return "keep_name", text
    return ("drop" if ok_nums else "number_drop"), None


_LABEL_HEAD = (r"(?:trials?|stud(?:y|ies)|cohorts?|analys[ie]s|meta-analys[ie]s|reviews?|reports?|experiments?|models?|"
               r"data|RCTs?|series|investigations?|substudy|extension)")
_DET = r"(?:[Tt]he|[Aa]n?|[Bb]oth|[Tt]hese|[Tt]hose|[Tt]his|[Tt]hat|[Tt]wo|[Tt]hree|[Ee]ach)"
_LINK = r"(?!(?:in|of|on|at|to|for|with|by|from|and|or|the|a|an)\b)"


def _surname(author):
    t = (author or "").split()
    return " ".join(t[:-1]) if len(t) >= 2 else (author or "")


def _strip_labels(text, papers, printed):
    """Remove study labels made of a cited paper's first-author surname or publication year when the cited excerpts do
    not print them: readers and judges see only the excerpts, where such a label is unsupported identity. Handles
    citation parentheticals ('(Gu 2024, Magliano 2006)', '(Louie et al.)'), 'by' phrases ('the study by Imperiale et
    al.'), and labels in front of a head noun ('the 2013 Sihvonen sham-controlled trial' -> 'the sham-controlled
    trial'). A surname used as a subject ('Hato reported ...') is left alone. papers: [(authors, year)] of the cited
    papers; printed: the text of their excerpts (title and units)."""
    names = {_surname(au[0]) for au, _ in papers if au and _person_author(au[0])}
    names = sorted((n for n in names if len(n) >= 2 and not re.search(rf"(?<!\w){re.escape(n)}(?!\w)", printed)), key=len, reverse=True)
    years = sorted({str(y) for _, y in papers if y and not re.search(rf"\b{y}\b", printed)})
    out = text
    yr = r"(?:19|20)\d\d[a-z]?"

    def paren(m):  # a citation group: only author / name-year items, at least one an author label
        items = [x.strip() for x in re.split(r"[;,]", m.group(1)) if x.strip()]
        item_re = rf"[A-Z][\w'\u2019\-]+(?:\s+(?:and|&)\s+[A-Z][\w'\u2019\-]+)?(?:\s+et\s+al\.?)?(?:\s+\(?{yr}\)?)?|{yr}"
        if not items or not all(re.fullmatch(item_re, x) for x in items):
            return m.group(0)
        if any(re.search(r"\bet\s+al\b", x) or any(x.startswith(n) for n in names)
               or re.fullmatch(rf"[A-Z][a-z][\w'\u2019\-]*\s+\(?{yr}\)?", x) for x in items):  # 'Gu 2024', not 'WHI 2007'
            return ""
        return m.group(0)
    out = re.sub(r"\s*\(([^()]*)\)", paren, out)
    # a sentence that tells two or more studies apart by these labels keeps them (only its citation groups go)
    hit = {i for i, (au, y) in enumerate(papers)
           if (au and _surname(au[0]) in names and re.search(rf"(?<!\w){re.escape(_surname(au[0]))}(?!\w)", text))
           or (str(y) in years and re.search(rf"\b{_DET}\s+(?:same\s+)?{y}\b", text))}
    others = {m.group(1) for m in re.finditer(r"([A-Z][\w'\u2019\-]+)\s+et\s+al\b", text)} - {_surname(au[0]) for au, _ in papers if au}
    if len(hit) + len(others) < 2:
        if names:
            N = "|".join(re.escape(n) for n in names)
            by = rf"(?:\s+(?:reported|conducted|led|published|described|performed))?\s+by\s+(?:{N})"
            out = re.sub(rf"(\b{_LABEL_HEAD}){by}(?:\s+et\s+al\.?)?(?:,?\s*\(?{yr}\)?)?", r"\1", out)
            out = re.sub(rf"(\b{_DET}\s+(?:same\s+)?(?:{yr}\s+)?)(?:{N})(?:\s+et\s+al\.?)?(?:\s+{yr})?"
                         rf"(?=(?:\s+{_LINK}[a-z][\w\-'\u2019]*){{0,4}}\s+{_LABEL_HEAD}\b)", r"\1", out)
            out = re.sub(rf"(\b{_DET}\s+(?:{yr}\s+)?)(?:{N})\s+\(([A-Z][A-Z0-9\-]{{2,}})\)", r"\1\2", out)  # 'the Katz (METEOR) trial'
        out = re.sub(rf"(?:\s+(?:reported|conducted|led|published|described|performed))?\s+by\s+[A-Z][\w'\u2019\-]+\s+et\s+al\.?"
                     rf"(?:,?\s*\(?{yr}\)?)?", "", out)
        out = re.sub(rf"(\b{_DET}\s+(?:same\s+)?(?:{yr}\s+)?)[A-Z][\w'\u2019\-]+\s+et\s+al\.?(?:\s+{yr})?"
                     rf"(?=(?:\s+{_LINK}[a-z][\w\-'\u2019]*){{0,4}}\s+{_LABEL_HEAD}\b)", r"\1", out)  # 'the Lei et al. study'
        if years:
            Y = "|".join(years)

            def drop_year(m):  # 'a 2022 analysis' -> 'an analysis'
                det = m.group(1)
                if det.strip() in ("a", "A") and re.match(r"[aeioAEIO]", out[m.end():m.end() + 1]):
                    det = det.replace("a", "an").replace("A", "An")
                return det
            out = re.sub(rf"(\b{_DET}\s+(?:same\s+)?)(?:{Y})\s+(?=(?!(?:and|or|to|through|versus|vs)\b)[A-Za-z])", drop_year, out)
    if years:  # a year right before a trial name is redundant with the name, also when the sentence compares studies
        Y = "|".join(years)
        out = re.sub(rf"(\b(?:{_DET}|and|or)\s+(?:same\s+)?)(?:{Y})\s+(?=[A-Z][A-Za-z\-]*[A-Z0-9])", r"\1", out)
    if out == text:
        return text
    out = re.sub(r"\s+([,;:)]|\.(?!\d))", r"\1", re.sub(r"\(\s+", "(", re.sub(r"\s{2,}", " ", out))).strip()
    out = re.sub(r",\s*,", ",", out)
    if text.rstrip().endswith(".") and not out.endswith("."):
        out = out.rstrip(",;: ") + "."
    return out[:1].upper() + out[1:]


def _identity_text(cids, cards_by_id, packets_by_key):
    """Identity words of the cited papers: card labels, first-author surnames and years."""
    out = []
    for cid in cids:
        c = cards_by_id.get(cid) or {}
        pk = packets_by_key.get(c.get("paper_key")) or {}
        au = (pk.get("authors") or [""])[0].split(" ")[0] if pk.get("authors") else ""
        out += [(c.get("study") or {}).get("label") or "", au, str(pk.get("year") or c.get("year") or "")]
    return " ".join(out)


def _facet_list(plan):
    return "\n".join(f"{f['id']}: {f['need']}" for f in plan["facets"])


def _paper_text(pk):
    au = pk["authors"]
    first = (au[0].split()[0] if au else "")
    head = [f"PMID: {pk['pmid'] or '-'} | PMCID: {pk['pmcid'] or '-'} | Year: {pk['year'] or '-'} | Journal: {pk['journal']}",
            f"First author: {first or '-'} | Publication types: {', '.join(pk['pub_types'][:6]) or '-'}",
            f"Title: {pk['title']}"]
    lines, last = [], None
    for u in pk["units"]:
        if u["section"] != last:
            lines.append(f"[{u['section']}]")
            last = u["section"]
        lines.append(f"{u['id']}: {u['text']}")
    return "\n".join(head + lines)


def _study_line(c):
    s = c["study"]
    bits = [s.get("design", ""), str(c["year"] or ""), f"PMID {c['pmid']}" if c.get("pmid") else f"{c['pmcid']}"]
    return f"{s.get('label') or c['paper_key']} ({'; '.join(b for b in bits if b)})"


def _card_block(c, with_study=True):
    lines = [f"[{c['id']}] {_study_line(c)} — facets: {', '.join(c['facets']) or '-'}"]
    if with_study:
        s = c["study"]
        ctx = "; ".join(f"{k}: {clip(s.get(v, ''), 160)}" for k, v in
                        [("population", "population"), ("intervention", "intervention_or_exposure"),
                         ("comparator", "comparator"), ("follow-up", "follow_up")] if s.get(v))
        if ctx:
            lines.append(f"  study: {ctx}")
    lines.append(f"  claim: {'(background) ' if c.get('direction') == 'background' else ''}{c['claim']}")
    if c.get("effect"):
        lines.append(f"  effect: {c['effect']}")
    return "\n".join(lines)


def _cards_by_paper(cards):
    """Map input: one header per paper (identity, design, year, journal, title, study PICO), then its cards."""
    groups = {}
    for c in cards:
        groups.setdefault(c["id"].split(".")[0], []).append(c)
    blocks = []
    for pid, cs in groups.items():
        c0, s = cs[0], cs[0]["study"]
        ident = f"PMID {c0['pmid']}" if c0.get("pmid") else c0.get("pmcid", "")
        head = (f"[{pid}] {s.get('label') or c0['paper_key']} — {s.get('design', '')} — {c0.get('year') or ''} — {ident}\n"
                f"  title: {clip(c0.get('title', ''), 200)}")
        pico = "; ".join(f"{k}: {clip(s.get(v, ''), 140)}" for k, v in
                         [("population", "population"), ("intervention", "intervention_or_exposure"),
                          ("comparator", "comparator"), ("follow-up", "follow_up")] if s.get(v))
        lines = [head] + ([f"  study: {pico}"] if pico else [])
        for c in cs:
            lines.append(f"  [{c['id']}] (facets {', '.join(c['facets']) or '-'}){' (background)' if c.get('direction') == 'background' else ''} {c['claim']}" +
                         (f" | effect: {c['effect']}" if c.get("effect") else ""))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


SECONDARY_TITLE = re.compile(
    r"\b(analys[ie]s|insights?|secondary|post[- ]?hoc|subgroups?|pooled|patient[- ]level|according to|by baseline|"
    r"cost[- ]effectiveness|quality of life|health status|sub-?stud(?:y|ies)|exploratory|pre-?specified|"
    r"rationale|design of|protocol|baseline characteristics|long-term follow-up|extension|in relation to)\b", re.I)
TOP_JOURNALS = ("new england journal of medicine", "n engl j med", "lancet", "lancet (london, england)", "jama",
                "bmj", "bmj (clinical research ed.)")


REGISTRY_PATTERNS = ("{} clinicaltrials gov", "{} study clinicaltrials gov", "{} trial clinicaltrials gov",
                     "{} randomized clinical trial", "{} current controlled trials")


_NAME_CONNECTORS = {"and", "of", "the", "in", "for", "on", "with", "to", "a", "trial", "trials", "study", "studies",
                    "cohort", "investigators", "group", "phase", "program", "programme", "registry", "substudy",
                    "extension"}


def _name_shaped(n):
    """True for strings a paper would print as a study's name: every word is an acronym, a capitalized word or a
    number (connectors such as 'trial' or 'of' allowed). Descriptive phrases that merely contain a gene or
    acronym ('AC3 knockout mice', '2008 CRISPR1 comparison') are not names, nor are the planner's year-led stand-ins
    ('2022 Aldh1l1-CreERT2 study'): trial names end with a year ('IFM 2009') but do not start with one."""
    words = [w for w in re.sub(r"\([^)]*\)", " ", n).replace(",", " ").split() if re.search(r"\w", w)]
    if words and re.fullmatch(r"(?:19|20)\d{2}", words[0]):
        return False
    return bool(words) and all(re.search(r"[A-Z0-9]", w) or w.lower() in _NAME_CONNECTORS for w in words)


def _study_names(plan, cards=None):
    """Named studies of the question that carry an acronym-like token (EARLY-AF, DAPA-HF, IFM 2009, STOP AF First).
    Descriptive stand-ins such as '2017 Chinese trial' are skipped. (The identity guard additionally keeps only
    name-shaped strings; keep_name still protects descriptive phrases such as 'AC3 knockout mice'.)"""
    out = set()
    for e in plan.get("entity_expansions", []):
        n = (e.get("entity") or "").strip()
        if not e.get("named_study") or not n or len(n.split()) > 5:
            continue
        nn = re.sub(r"[^a-z0-9]+", " ", n.lower()).strip()
        if len(nn) >= 3 and re.search(r"[A-Z]{2,}", n) and nn not in _NAME_STOP:
            out.add(n)
    return out


_NAME_STOP = {"rct", "hr", "ci", "or", "rr", "covid 19", "sars cov 2", "hiv", "usa", "uk", "fda", "nct"}


_GUARD_GENERIC = {"the", "trial", "trials", "study", "studies", "cohort", "cohorts", "program", "programme", "registry",
                  "investigators", "group"}


def _core_name(n):
    """'ION-2 trial' -> 'ION-2', 'the STRENGTH trial' -> 'STRENGTH', 'OPERA trials' -> 'OPERA': papers print the name,
    not the planner's generic wrapper words."""
    words = re.sub(r"\([^)]*\)", " ", n).split()
    while words and words[0].lower().strip(",.;:") in _GUARD_GENERIC:
        words.pop(0)
    while words and words[-1].lower().strip(",.;:") in _GUARD_GENERIC:
        words.pop()
    return " ".join(words)


def _mentions(text, name):
    """The sentence names the study: normalized phrase match, and all-caps words in the name appear in capitals
    ('STRENGTH' the trial, not 'muscle strength')."""
    if f" {_norm_id(name)} " not in f" {_norm_id(text)} ":
        return False
    caps = [w for w in re.findall(r"[A-Za-z]+", name) if len(w) >= 2 and w.isupper()]
    return all(re.search(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", text) for w in caps)


def _named_mismatch(text, cids, cards_by_id, packets_by_key, names):
    """Study names the sentence mentions that none of its cited papers reports in its card label, title, collective
    author ('RE-COVER Study Group', as in label validation) or packet. Both sides use _mentions, so 'muscle strength'
    neither names nor reports the STRENGTH trial."""
    blobs = []
    for cid in cids:
        c = cards_by_id.get(cid) or {}
        pk = packets_by_key.get(c.get("paper_key")) or {}
        blobs.append(" ".join([(c.get("study") or {}).get("label") or "", c.get("title") or "", pk.get("title") or ""] +
                              [a for a in pk.get("authors") or [] if not _person_author(a)] +
                              [u["text"] for u in pk.get("units", [])]))
    return [n for n in names if blobs and _mentions(text, n) and not any(_mentions(b, n) for b in blobs)]


def _primary_score(doc, ncts, earliest):
    """Heuristic likelihood that a candidate is the primary results report of a named trial."""
    title = doc.get("title") or ""
    pt = " ".join(doc.get("pub_types") or [])
    b = 0.0
    if "Randomized Controlled Trial" in pt or "Clinical Trial" in pt:
        b += 1.5
    if not SECONDARY_TITLE.search(title):
        b += 2.0
    if any(n in (doc.get("abstract") or "") for n in ncts):
        b += 2.0
        if earliest and doc.get("year") == earliest:
            b += 1.5
    jn = re.sub(r"^the\s+", "", (doc.get("journal") or "").lower()).strip()
    if jn in TOP_JOURNALS or jn.startswith(("new england journal of medicine", "lancet (london")):
        b += 1.0
    if "Review" in pt or "Meta-Analysis" in pt:
        b -= 2.0
    if re.search(r"\b(rationale|design of|protocol)\b", title, re.I):
        b -= 3.0
    return b



_AUTHOR_YEAR = re.compile(r"^[A-Z][A-Za-z'\-]+(?:\s(?:et al\.?|and [A-Z][A-Za-z'\-]+))?\s(?:19|20)\d{2}\b")
_GENERIC_LABEL = {"trial", "trials", "study", "rct", "cohort", "analysis", "review", "meta-analysis", "substudy",
                  "registry", "randomized", "randomised", "controlled", "phase", "the", "a", "an"}
_DESIGN_SHORT = {"randomized controlled trial": "RCT", "meta-analysis": "meta-analysis", "systematic review": "review",
                 "narrative review": "review", "cohort": "cohort", "case-control": "case-control study",
                 "guideline/statement": "statement", "non-randomized trial": "trial", "animal study": "study",
                 "in vitro/cell study": "study", "genetic/omics study": "study", "cross-sectional": "study"}


_ACRO = re.compile(r"\b[A-Za-z]*(?:[A-Z][A-Za-z]*[A-Z0-9]|[A-Z][0-9])[A-Za-z0-9]*(?:-[A-Za-z0-9]+)*\b")
_ACRO_STOP = {"ITC", "NMA", "MAIC", "STC", "MITT", "ITT", "IPDMA", "RWE", "RWD", "HRQOL", "QOL", "ICER", "QALY", "SLR",
              "RCT", "RCTS", "NEJM", "JAMA", "BMJ", "USA", "HIV", "COVID", "SARS", "MRI", "ICU", "DNA", "RNA", "IPD",
              "OLE", "LTE", "QSP", "BMI", "CVD", "CHD", "GI", "UK", "US", "EU", "WHO", "FDA", "NIH"}


def _label_chunks(label, surnames=()):
    """(chunk, name_phrase, acronym_tokens) for the label head and each parenthetical part. Author surnames
    (McDade, MacKenzie) are not acronyms."""
    label = label or ""
    parts = [re.split(r"[(\[]", label)[0]] + re.findall(r"[(\[]([^)\]]+)[)\]]", label)
    sur = {x.lower() for x in surnames}
    out = []
    for part in parts:
        words = [w for w in part.split() if w.lower().strip(".") not in _GENERIC_LABEL]
        phrase = " ".join(words).strip()
        toks = [t for t in _ACRO.findall(part) if len(t) >= 3 and t.upper() not in _ACRO_STOP
                and not re.fullmatch(r"(?:19|20)\d{2}", t) and t.lower() not in sur
                and not re.fullmatch(r"Ma?c[A-Z][a-z]+", t) and not re.fullmatch(r"[IVXL]+", t)]
        out.append((part, phrase, toks))
    return out


def _label_names(label):
    return [phrase for _, phrase, toks in _label_chunks(label) if toks]


_COLLECTIVE_WORDS = re.compile(r"\b(investigators?|group|committee|consortium|collaborat\w*|trialists?|network|steering|"
                               r"writing|working|alliance|society|association|council|team|members|trial|study|project|"
                               r"programm?e?|initiative|commission|kommission|organi[sz]ation)\b", re.I)


def _person_author(a):
    """PubMed person authors read 'Surname Initials' ('Andrade JG'); collective authors ('KEYNOTE-189
    Investigators', 'FREEDOM Trial') must not be treated as surnames, or the trial acronym is exempted from
    validation and the unit that names the trial is never attached."""
    t = a.split()
    return (len(t) >= 2 and t[-1].isalpha() and t[-1].isupper() and len(t[-1]) <= 4
            and not _COLLECTIVE_WORDS.search(a))


_EXP_SKIP = {"of", "and", "for", "in", "the", "on", "with", "to", "du", "de", "des", "la", "le", "et", "a", "an", "by", "at"}


def _expansion_spans(acr, text):
    """Spans of text whose capitalized words' initials spell the acronym's letters, connector words skipped and no
    sentence break inside: 'Diabetes Prevention Program' for DPP, 'U.S. Preventive Services Task Force' for USPSTF,
    'Intergroupe Francophone du Myelome' for IFM. Acronyms of fewer than 3 letters never match."""
    letters = re.sub(r"[^A-Za-z]", "", acr or "").upper()
    if not 3 <= len(letters) <= 12:
        return []
    ws = list(re.finditer(r"[A-Za-z][A-Za-z'\u2019\-]*", text or ""))
    spans = []
    for i, m in enumerate(ws):
        if m.group()[0] != letters[0]:
            continue
        k, j, last = 0, i, i
        while j < len(ws) and k < len(letters):
            w = ws[j].group()
            if w[0] == letters[k]:
                k, last = k + 1, j
            elif not (k > 0 and w.lower() in _EXP_SKIP):
                break
            j += 1
        seg = (text or "")[ws[i].start():ws[last].end()]
        if k == len(letters) and not re.search(r"(?<![A-Z])[.;:!?]\s|[;:!?]\s", seg):
            spans.append((ws[i].start(), ws[last].end()))
    return spans


def _spelled_out(tok, text, rest=()):
    """Spans where text spells out all of tok's letters (see _expansion_spans) and prints tok's digit runs and the
    name's remaining words right after it: 'HIV Prevention Trials Network 084' for HPTN 084, 'Intergroupe Francophone
    du Myelome 2009' for IFM 2009; 'Diabetes Prevention Program' alone is not DPP-OS, 'European Myeloma Network'
    alone is not EMN02."""
    need = re.findall(r"\d+", tok) + list(rest)
    out = []
    for i, j in _expansion_spans(tok, text):
        after = _key_norm(text[j:]).split()[:len(need) + 2]
        if all(x in after for x in need):
            out.append((i, j))
    return out


def _name_unit(units, name):
    """The packet unit that prints a study name as a whole phrase (registry/funding line first, then abstract, then
    shortest): used when the label's acronym tokens find none, e.g. 'Clarity AD' (no 3-letter acronym token)."""
    k = _key_norm(name)
    if len(k) < 3:
        return None
    hits = [u for u in units if f" {k} " in f" {_key_norm(u['text'])} "]
    hits.sort(key=lambda u: (0 if re.search(r"clinicaltrials|registration|registered|funded by", u["text"], re.I) else 1,
                             0 if u.get("src") == "abstract" else 1, len(u["text"])))
    return hits[0]["id"] if hits else None


def _validate_label(study, pk, question_names, study_names=()):
    """Keep only study names whose acronyms the paper itself prints (title or packet units) or the question names;
    a label part with an acronym found nowhere (e.g. a different trial's name) is dropped, and a dropped head is
    replaced by first author + year + design. Returns (study, removed_name_phrases, identity_unit_id, author_year)."""
    label = study.get("label") or ""
    authors = pk.get("authors") or []
    collective = [a for a in authors if not _person_author(a)]  # 'EARLY-AF Investigators', 'FREEDOM Trial'
    # letter/digit runs compared apart: label 'EORTC1325' is printed as '(EORTC) 1325', 'CheckMate067' as 'CheckMate 067'
    raw = ' '.join([pk.get('title') or ''] + [u['text'] for u in pk['units']] + collective)
    text = f" {_key_norm(raw)} "
    qtext = " ".join(f" {_split_num(q)} " for q in question_names)
    surnames = [a.split()[0] for a in authors if _person_author(a)]
    chunks = _label_chunks(label, surnames)
    au = (pk.get("authors") or [""])[0].split()
    author_year = " ".join(x for x in [au[0] if au else "", str(pk.get("year") or "")] if x)
    # question-named studies this paper prints (anywhere), and those it prints as its own (title, registry or funding
    # line, collective author): only the latter may replace a wrong name
    printed_q = [n for n in study_names or () if f" {_key_norm(n)} " in text]
    own_txt = f" {_key_norm(' '.join([pk.get('title') or ''] + collective + [u['text'] for u in pk['units'] if re.search(r'clinicaltrials|registration|registered|funded by|trial number|isrctn|actrn', u['text'], re.I)]))} "
    own_q = [n for n in printed_q if f" {_key_norm(n)} " in own_txt]

    def question_ok(t):  # the question names it; but a paper that prints another of the question's studies is that study's report
        k = _key_norm(t)
        if f" {k} " not in qtext:
            return False
        return not any(_key_norm(n) != k and k not in _key_norm(n) and _key_norm(n) not in k for n in printed_q)

    bad, good_names, kept, swap = [], [], [], None
    for i, (part, phrase, toks) in enumerate(chunks):
        fails = [t for t in toks if f" {_key_norm(t)} " not in text and not question_ok(t)
                 and not _spelled_out(t, raw)]  # spelled out: 'Diabetes Prevention Program' for DPP
        if fails:
            bad.append(phrase or part.strip())
            if len(own_q) == 1 and any(f" {_key_norm(t)} " in qtext for t in fails):
                swap = own_q[0]  # e.g. a BELINDA report the reader labelled with ZUMA-7, the question's other trial
            continue
        kept.append((i, part.strip()))
        if toks and phrase:
            good_names.append((part, toks[0]))
    if bad:
        head = next((p for i, p in kept if i == 0), "")
        if not head:
            head = f"{author_year} {_DESIGN_SHORT.get(study.get('design') or '', 'study')}".strip()
        extra = [p for i, p in kept if i > 0 and _norm_id(p) != _norm_id(author_year)]
        if swap and not any(f" {_key_norm(swap)} " in f" {_key_norm(p)} " for p in [head] + extra):
            extra.append(swap)
        study = dict(study, label=head + (f" ({'; '.join(extra)})" if extra else ""))
        if swap:
            study["name_swap"] = swap
    ident = None
    for part, tok in good_names:  # the label head (the paper's own study) first, then parenthetical parts
        ident = _identity_unit(pk["units"], part, tok, label)
        if ident:
            break
    if not ident:  # a planner-named study the label carries but the acronym keys miss ('Clarity AD', 'TEMPO 3/4')
        lab = f" {_key_norm(study.get('label') or label)} "
        for n in sorted(study_names or (), key=len, reverse=True):
            if f" {_key_norm(n)} " in lab:
                ident = _name_unit(pk["units"], n)
                if ident:
                    break
    return study, bad, ident, author_year


_NUMLIKE = re.compile(r"^(?:\d+(?:[:\-.]\d+)*[A-Z]{0,3}|[IVX]{1,4}|[A-Z]-?\d+[A-Z]?)$")  # 4:4, 084-01, 76K, 9LA, II, S0777
_KEY_SKIP = _GENERIC_LABEL | {"study", "studies", "trials", "analysis", "subgroup", "update", "extension", "protocol",
                              "post", "hoc", "secondary", "pooled", "report", "substudy", "sub-study", "follow-up"}
_CONT_OK = {"clinicaltrials.gov", "trial", "trials", "study", "studies", "investigators", "group", "program", "programme",
            "registry", "phase", "cohort", "and", "or"}
_REG_TOK = re.compile(r"^(?:nct|isrctn|actrn|chictr|eudract|umin|drks|jrct|ctri|clinicaltrials)$")
_REG_PHRASE = re.compile(r"\s*\(?\s*(?:Current Controlled Trials|(?:[A-Z][a-z]+\s+){0,3}(?:Clinical\s+)?Trials?\s+Regist\w*"
                         r"|(?:[A-Z][a-z]+\s+){0,2}Registry\b|ClinicalTrials\.gov|ISRCTN|NCT\d|ACTRN|ChiCTR|EudraCT|UMIN|DRKS"
                         r"|jRCT|CTRI)")  # 'LEAP Current Controlled Trials number', 'LoDoCo2 Australian New Zealand Clinical ...' 


def _split_num(s):
    """'76k' -> '76 k', 'impassion031' -> 'impassion 031': labels and abstracts space trial numbers differently."""
    return re.sub(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", s)


def _key_norm(s):
    return _split_num(_norm_id(s))


def _name_keys(part, tok):
    """Study-name keys from the label part, most specific first, and whether the name carries a number.
    word key: the acronym plus following name tokens ('CLEAR Outcomes', 'ACT HIV', 'TEMPO 4:4', 'HPTN 084-01',
    'CheckMate 9LA'), stopping at lowercase, generic or design words, years and list commas; 'VOYAGE 1/2' and
    'OPERA I/II' give one key per number. number key: the acronym plus number tokens only ('IMpassion031' for
    'IMpassion031 Japanese subgroup', 'REDUCE-IT' for 'REDUCE-IT CABG')."""
    words = part.split()
    idx = next((i for i, w in enumerate(words) if w.strip("()[],;.") == tok), None)
    word, nums, has_num, alts = [tok], [tok], False, []
    listed = idx is not None and re.search(r"[,;]$", words[idx].rstrip(")]"))  # 'ZOE-50, ZOE-70, and ZOE-HSCT'
    for j, w in enumerate(words[idx + 1:] if idx is not None and not listed else []):
        c = w.strip("()[];.").rstrip(",")
        parts = c.split("/")
        if not c or c.lower() in _KEY_SKIP or (re.fullmatch(r"(?:19|20)\d{2}", c) and j > 0):
            break
        if re.match(r"\d", c) and not all(_NUMLIKE.match(x) for x in parts if x):
            break  # durations such as '5-year' or '12m'
        if not re.match(r"[0-9A-Z]", c):
            break
        if re.fullmatch(r"(?:19|20)\d{2}", c):  # 'IFM 2009' is a name, 'INMARK 2019' a label year: try both
            alts = [" ".join(word + [c])]
            break
        if len(parts) > 1 and all(_NUMLIKE.match(x) for x in parts if x):
            alts = [" ".join(word + [x]) for x in parts if x]
            nums_alts = [" ".join(nums + [x]) for x in parts if x]
            has_num = True
            word = None
            break
        word.append(parts[0])
        if _NUMLIKE.match(parts[0]) and nums is not None and len(nums) == len(word) - 1:
            nums.append(parts[0])
            has_num = True
        if w.rstrip(")]").endswith(","):
            break
    keys = []
    if word is None:
        keys = alts + nums_alts
    else:
        keys = alts + [" ".join(word), " ".join(nums)]
    out = []
    for k in keys:
        k = _key_norm(k)
        if k and k not in out:
            out.append(k)
    return out, has_num


def _strip_parens(t):
    """Remove (nested) parenthetical and bracketed groups: 'OPG-deficient (OPG(-/-)) mice' -> 'OPG-deficient  mice'."""
    prev = None
    while prev != t:
        prev, t = t, re.sub(r"\([^()]*\)|\[[^\[\]]*\]", " ", t)
    return t


def _after_parens(r):
    """Text after any parenthetical groups that open right at the start of r: ' (Semaglutide ...) trial' -> ' trial'."""
    while True:
        m = re.match(r"\s*[(\[]", r)
        if not m:
            return r
        depth, i = 0, m.end() - 1
        while i < len(r):
            depth += r[i] in "(["
            depth -= r[i] in ")]"
            if depth == 0:
                break
            i += 1
        r = r[i + 1:]


_CONT_DESC = {"japanese", "chinese", "korean", "asian", "european", "american", "african", "indian", "taiwanese",
              "os", "pfs", "dfs", "efs", "rfs", "orr", "dor", "ttp", "mrd", "hr", "ci", "pp", "pk", "pd", "pro", "pros",
              "data", "results", "population", "cohort", "cohorts", "participants", "patients"}


def _name_hit(text, key, part, case_lead=None, siblings=False):
    """Some occurrence of the normalized key in the text such that the first word is printed in capitals when
    case_lead is set ('BENEFIT', not 'benefit'); and, with siblings=True (a bare acronym), the name is not part of
    a different study's name: the next adjacent word (after any parenthetical expansion) is a lowercase word, a
    number, a label word, a generic word or a registry phrase, not another name word ('CLEAR Harmony', 'CLEAR (...)
    Harmony', 'SELECT-LIFE', 'SYMPLICITY HTN-3'), and the previous adjacent word is not an all-caps word ('LAST
    ACT'; 'phase III' and stop acronyms excepted). Non-bare keys may also match with parentheticals removed
    ('TEMPO (...) 3:4')."""
    k = key.split()
    label_toks = set(_key_norm(part).split())
    for t in ((text,) if siblings else (text, _strip_parens(text))):
        toks = list(re.finditer(r"[A-Za-z]+|\d+", t))
        low = [m.group().lower() for m in toks]
        for i in range(len(toks) - len(k) + 1):
            if low[i:i + len(k)] != k or (case_lead and toks[i].group() != case_lead):
                continue
            if not siblings:
                return True
            rest = _after_parens(t[toks[i + len(k) - 1].end():])
            m = re.match(r"[ \t\-]*([A-Za-z]+|\d+)", rest)
            if m:
                nx = m.group(1)
                if (re.match(r"[A-Z]", nx) and nx.lower() not in label_toks and nx.lower() not in _CONT_OK
                        and nx.lower() not in _CONT_DESC and nx.upper() not in _ACRO_STOP
                        and not re.fullmatch(r"[IVX]{1,4}", nx) and not _REG_PHRASE.match(rest)):
                    continue
            if i > 0 and re.fullmatch(r"[ \t\-]*", t[toks[i - 1].end():toks[i].start()]):
                pv = toks[i - 1].group()
                if (len(pv) >= 2 and pv.isalpha() and pv.isupper() and pv.lower() not in label_toks
                        and pv.lower() not in _CONT_OK and not re.fullmatch(r"[IVXLC]+", pv) and pv not in _ACRO_STOP):
                    continue
            return True
    return False


def _identity_unit(units, part, tok, label=""):
    """The packet unit that prints the label's study name (see _name_keys), preferring a line where a registry id
    follows the name, then abstract units, then units sharing more label words, then shorter ones. Words anywhere in
    the label (e.g. its '(Japanese subpopulation)' part) never mark a sibling name."""
    tok = next((w.strip("()[],;.") for w in part.split()
                if re.search(rf"-{re.escape(tok)}(?:-|$)", w.strip("()[],;."))), tok)  # 'VTE' of 'Hokusai-VTE'
    lead = (re.match(r"[A-Za-z]+", tok) or re.match(r".*", tok)).group()
    keys, has_num = _name_keys(part, tok)
    bare = _key_norm(tok)
    part_toks = {t for t in _key_norm(part).split() if t not in _GENERIC_LABEL and not re.fullmatch(r"(?:19|20)\d{2}", t)}

    def near_registry(u, key):
        k = key.split()
        for t in (u["text"], re.sub(r"\[[^\[\]]*\]", " ", u["text"]), _strip_parens(u["text"])):
            toks = _key_norm(t).split()
            for i in range(len(toks) - len(k) + 1):
                if toks[i:i + len(k)] == k and any(_REG_TOK.match(x) for x in toks[i + len(k):i + len(k) + 12]):
                    return True
        return False

    for key in keys:
        is_bare = key == bare
        if is_bare and has_num:
            continue  # a numbered name never falls back to its bare acronym (TEMPO 4:4 vs TEMPO 3:4)
        case_lead = lead if (len(key.split()) == 1 and lead.isupper() and len(lead) >= 2) else None
        hits = [u for u in units if _name_hit(u["text"], key, f"{part} {label}", case_lead, siblings=is_bare)]
        if hits:
            hits.sort(key=lambda u: (0 if near_registry(u, key) else 1, 0 if u.get("src") == "abstract" else 1,
                                     -len(part_toks & set(_key_norm(u["text"]).split())), len(u["text"])))
            return hits[0]["id"]
    # the paper spells the name out ('The Intergroupe Francophone du Myelome 2009 trial' for IFM 2009): all of the
    # token's letters, then its digits and the name's remaining words; a numbered name whose number cannot be
    # checked this way never matches
    rest = keys[0].split()[len(bare.split()):] if keys else []
    checkable = bool(rest or re.search(r"\d", tok)) or not has_num
    hits = [u for u in units if checkable and _spelled_out(tok, u["text"], rest)]
    if hits:
        hits.sort(key=lambda u: (0 if re.search(r"clinicaltrials|registration|registered|funded by", u["text"], re.I) else 1,
                                 0 if u.get("src") == "abstract" else 1, len(u["text"])))
        return hits[0]["id"]
    return None


def _anchor_depth_plan(emap, cards, k=3, per=3, cap=10):
    """Broad questions: official-style answers report several specific findings of a few key papers. Add, for each of
    the map's first k anchor papers, up to `per` of its question-linked cards that no key point cites yet, as their own
    key points (the map's key points stay first; total capped). Returns (emap, added card ids)."""
    kps = list(emap.get("key_points", []))
    cited = {c for kp in kps for c in kp.get("cards", [])}
    by_paper = {}
    for c in cards:
        by_paper.setdefault(c["id"].split(".")[0], []).append(c)
    anchors = [a.get("paper") for a in emap.get("anchor_papers", []) if a.get("paper") in by_paper][:k]
    added = []
    for p in anchors:
        n = 0
        for c in sorted(by_paper[p], key=lambda c: int(c["id"].split(".F")[1]) if ".F" in c["id"] else 0):
            if len(kps) >= cap or n >= per:
                break
            if c["id"] in cited or not c.get("facets") or c.get("direction") == "background":
                continue
            kps.append(dict(point=c["claim"], kind="finding", cards=[c["id"]], source="anchor_depth"))
            cited.add(c["id"]); added.append(c["id"]); n += 1
    return dict(emap, key_points=kps), added


def is_broad_question(question):
    """Official question form: one sentence (the official samples are all single questions; project questions with
    explicit multi-part asks have 2-4 sentences)."""
    parts = [x for x in re.split(r"(?<=[?.!])\s+(?=[A-Z(])", (question or "").strip()) if x.strip()]
    return len(parts) == 1


def _focal_packets(emap, packets, k=2):
    """Broad questions: the reference reports a few papers in depth, mostly open-access full-text papers (official samples:
    5/6 read reference papers had full text vs 15% of other read papers). Focal papers = the round-1 map's anchors (paper
    labels P<rank> of the round-1 packets), full-text ones first, at most k."""
    by_rank = {f"P{pk['rank']}": pk for pk in packets if pk.get("rank")}
    seen, anchors = set(), []
    for a in emap.get("anchor_papers", []) or []:
        pk = by_rank.get((a or {}).get("paper"))
        if pk and pk["key"] not in seen:
            seen.add(pk["key"])
            anchors.append(pk)
    return ([pk for pk in anchors if pk.get("fulltext")] + [pk for pk in anchors if not pk.get("fulltext")])[:k]


def _dedup_against(new, old, thr=0.6):
    """Drop deep-read cards that repeat a card of the same paper (same evidence sentences or near-identical claim)."""
    seen = [({_stem(w) for w in _content_tokens(c["claim"])}, set(c["evidence"])) for c in old]
    out = []
    for c in new:
        t, ev = {_stem(w) for w in _content_tokens(c["claim"])}, set(c["evidence"])
        if any((t and ot and len(t & ot) / len(t | ot) >= thr) or (ev and ev <= oev) for ot, oev in seen):
            continue
        out.append(c)
        seen.append((t, ev))
    return out


def _focal_depth_plan(emap, cards, focal_keys, per=3, cap=10):
    """After a focal deep read the re-map still plans ~5 key points and leaves most deep-read results unused. Add, for
    each focal paper, up to `per` of its question-linked cards that no key point cites yet, alternating first-read
    (abstract-level) and deep-read (full-text) results; the map's key points stay first; total capped.
    Returns (emap, added card ids)."""
    kps = list(emap.get("key_points", []))
    cited = {c for kp in kps for c in kp.get("cards", [])}
    added = []
    for key in focal_keys:
        own = [c for c in cards if c["paper_key"] == key and c["id"] not in cited and c.get("facets")
               and c.get("direction") != "background"]
        first, deep = [c for c in own if ".D" not in c["id"]], [c for c in own if ".D" in c["id"]]
        order = [c for i in range(max(len(first), len(deep))) for c in (first[i:i + 1] + deep[i:i + 1])]
        for c in order[:per]:
            if len(kps) >= cap:
                break
            kps.append(dict(point=c["claim"], kind="finding", cards=[c["id"]], source="focal_depth"))
            cited.add(c["id"])
            added.append(c["id"])
    return dict(emap, key_points=kps), added


async def _none():
    return None


class Pipeline:
    def __init__(self, llm, retriever, reranker, cfg=None):
        self.llm, self.ret, self.rr = llm, retriever, reranker
        self.cfg = dict(n_candidates=200, n_read=30, per_facet=3, per_entity=2, n_passages=6, max_units=60,
                        followup=True, n_read_followup=8, think_map=False, think_write=False,
                        verify=True, max_read_tokens=3000, rerank_threads=None, anchors=True,
                        # broad-question variants (off): focal deep read of the anchors' full text, method framing
                        focal_deep=False, focal_k=2, deep_passages=20, deep_units=160, read_method=False, write_method=False)
        self.cfg.update(cfg or {})

    # ---------------------------------------------------------------- stages
    async def plan(self, qid, question):
        msgs = [{"role": "system", "content": P.PLAN_SYSTEM}, {"role": "user", "content": f"Question: {question}"}]
        try:
            plan = await self.llm.chat(msgs, schema=P.PLAN_SCHEMA, max_tokens=2048, tag="plan", qid=qid)
        except Exception:  # degenerate (looping) output: one brief re-plan with a changed input, then a minimal plan
            brief = msgs[:1] + [{"role": "user", "content": f"Question: {question}\n\nBe brief: at most 6 facets, at most 4 "
                                                            "entity_expansions (one short sentence each), at most 8 short queries."}]
            try:
                plan = await self.llm.chat(brief, schema=P.PLAN_SCHEMA, max_tokens=3000, tag="plan", qid=qid, retries=2)
                plan["replanned"] = True
            except Exception:
                plan = dict(question_type="other", answer_shape="", facets=[{"id": "f1", "need": question}], entities=[],
                            entity_expansions=[], queries=[question], year_min=None, year_max=None, fallback=True)
        for i, f in enumerate(plan["facets"], 1):
            f["id"] = f"f{i}"
        return plan

    def _named_study_candidates(self, plan, cands):
        """Extra candidates for named studies: content query in the stated year window + NCT backfill."""
        named = [e for e in plan.get("entity_expansions", []) if e.get("named_study")]
        have = {k for k, _, _ in cands}
        extra, nct_of = [], {}
        for e in named:
            q = (e.get("content_query") or e.get("expansion") or "").strip()
            yr = e.get("year")
            if q:
                for h in self.ret.pubmed_search(q, 25, (yr - 1) if yr else None, (yr + 1) if yr else None):
                    if h["pmid"] not in have:
                        have.add(h["pmid"]); extra.append((h["pmid"], 0.0, h))
            # registry-line phrases ('EARLY-AF ClinicalTrials.gov number', 'The STRENGTH Randomized Clinical Trial'):
            # exact token order makes acronyms made of common words findable and marks reports of that study
            if self.cfg.get("registry_phrases", True):
                docs = {k: d for k, _, d in cands + extra}
                for pat in REGISTRY_PATTERNS:
                    for h in self.ret.phrase_search(pat.format(e["entity"]), 10):
                        d = docs.get(h["pmid"])
                        if d is None:
                            have.add(h["pmid"]); extra.append((h["pmid"], 0.0, h)); docs[h["pmid"]] = d = h
                        d.setdefault("_registry_of", [])
                        if e["entity"] not in d["_registry_of"]:
                            d["_registry_of"].append(e["entity"])
            # NCT backfill: registry ids that co-occur with the study name in >=2 candidate abstracts
            name = e["entity"].lower()
            toks = [t for t in re.findall(r"[a-z0-9]+", name) if len(t) > 2]
            ncts = {}
            for _, _, d in cands + extra:
                txt = f"{d.get('title') or ''} {d.get('abstract') or ''}"
                low = txt.lower()
                if toks and all(t in low for t in toks):
                    for n in set(re.findall(r"NCT\d{8}", txt)):
                        ncts[n] = ncts.get(n, 0) + 1
            best = [n for n, c in sorted(ncts.items(), key=lambda x: -x[1]) if c >= 2][:2]
            nct_of[e["entity"]] = best
            for n in best:
                for h in self.ret.pubmed_search(n, 15):
                    if h["pmid"] not in have and n in (h.get("abstract") or ""):
                        have.add(h["pmid"]); extra.append((h["pmid"], 0.0, h))
        return extra, nct_of

    def _retrieve_sync(self, question, plan, exclude=(), queries=None, focus=None, n_read=None):
        queries = list(dict.fromkeys((queries or (plan["queries"] + [question]))))
        cands = self.ret.multi_search(queries, year_lo=plan.get("year_min"), year_hi=plan.get("year_max"))
        pool = [c for c in cands if c[0] not in exclude]
        cands = pool[: self.cfg["n_candidates"]]
        slots = self.cfg.get("rank_slots", 0)
        if slots:  # a paper in the top `slots` of any single query's ranking stays a candidate even when fusion cuts it
            cands += [c for c in pool[self.cfg["n_candidates"]:] if c[2].get("_best_rank", 10 ** 9) <= slots]
        nct_of = {}
        if queries is None or not focus:  # first round: add named-study candidates
            extra, nct_of = self._named_study_candidates(plan, cands)
            cands += [c for c in extra if c[0] not in exclude]
        if not cands:
            return [], []
        texts = [f"{d.get('title') or ''} {d.get('abstract') or ''}" for _, _, d in cands]
        focus = focus or [f["need"] for f in plan["facets"]]
        exp = " ".join(e["expansion"] for e in plan.get("entity_expansions", []))[:300]
        q_scores = self.rr.score(question + (" " + exp if exp else ""), texts)
        f_scores = [self.rr.score(f, texts) for f in focus]
        n_read = n_read or self.cfg["n_read"]
        chosen = []
        # reserved slots: likely primary reports of each named study
        for e in plan.get("entity_expansions", []) if not exclude else []:
            if not e.get("named_study"):
                continue
            es = self.rr.score(f"{e['entity']}: {e['expansion']}", texts)
            ncts = nct_of.get(e["entity"], [])
            years = [cands[i][2].get("year") for i in range(len(cands))
                     if any(n in (cands[i][2].get("abstract") or "") for n in ncts) and cands[i][2].get("year")]
            earliest = min(years) if years else None

            def bonus(i, e=e, ncts=ncts, earliest=earliest):
                d = cands[i][2]
                b = _primary_score(d, ncts, earliest)
                if e.get("year") and d.get("year") and abs(d["year"] - e["year"]) <= 1:
                    b += 1.5
                if e["entity"] in (d.get("_registry_of") or []):
                    b += 3.0
                return b
            top = max(es) if es else 0.0
            on_topic = [i for i in range(len(cands)) if es[i] >= top - 5.0]
            # primary-report likelihood first (cross-encoder scores saturate for on-topic papers), entity CE breaks ties
            for i in sorted(on_topic, key=lambda i: (-round(bonus(i) * 2) / 2, -es[i]))[: self.cfg["per_entity"]]:
                if i not in chosen:
                    chosen.append(i)
        for fs in f_scores:  # per-facet coverage
            for i in sorted(range(len(cands)), key=lambda i: -(fs[i] + 0.5 * q_scores[i]))[: self.cfg["per_facet"]]:
                if i not in chosen:
                    chosen.append(i)
        # overall fill: question relevance, with evidence level breaking near-ties inside the saturated top band
        # (dozens of narrative reviews reach the cross-encoder ceiling on broad questions) and a cap on narrative reviews
        top_q = max(q_scores) if q_scores else 0.0

        def level(i):
            pt = set(cands[i][2].get("pub_types") or [])
            if pt & {"Meta-Analysis", "Systematic Review", "Randomized Controlled Trial", "Practice Guideline", "Guideline",
                     "Clinical Trial", "Clinical Trial, Phase III", "Multicenter Study"}:
                return 1.0
            if "Review" in pt:
                return -1.0
            return 0.0
        reviews = sum(1 for i in chosen if level(i) < 0)
        cap = self.cfg.get("max_narrative_reviews", 10)
        # saturated question score (broad questions: dozens of candidates at the cross-encoder ceiling): the question
        # score no longer ranks them, so fill round-robin over the facets' own rankings (cfg facet_fill, off by default)
        band = self.cfg.get("saturation_band", 1.0)
        saturated = sum(1 for x in q_scores if x >= top_q - band) >= self.cfg.get("saturation_min", 15)
        if saturated and self.cfg.get("n_read_saturated") and not exclude:  # broad first-round retrieval: read more papers
            n_read = max(n_read, self.cfg["n_read_saturated"])
        if self.cfg.get("facet_fill") and saturated and f_scores:
            orders = [sorted(range(len(cands)), key=lambda i, fs=fs: -(fs[i] + 0.5 * q_scores[i])) for fs in f_scores]
            pos = [0] * len(orders)
            while len(chosen) < n_read and any(p < len(o) for p, o in zip(pos, orders)):
                for k, o in enumerate(orders):
                    while pos[k] < len(o) and (o[pos[k]] in chosen or (level(o[pos[k]]) < 0 and reviews >= cap)):
                        pos[k] += 1
                    if pos[k] < len(o) and len(chosen) < n_read:
                        i = o[pos[k]]
                        reviews += level(i) < 0
                        chosen.append(i)
                        pos[k] += 1
        # broad (single-sentence) questions: official references are mostly PMC open-access papers with full text in the
        # whitelist (9 of 11 in-corpus official references), and full text carries the specific findings such answers
        # use; cfg ft_prior adds that preference to the fill score (off by default)
        ft = self.cfg.get("ft_prior", 0.0) if is_broad_question(question) else 0.0
        has_ft = [bool(ft) and self.ret.has_fulltext(cands[i][2].get("pmcid")) for i in range(len(cands))]
        for i in sorted(range(len(cands)), key=lambda i: -(q_scores[i] + (0.75 * level(i) if q_scores[i] >= top_q - 2.0 else 0.0)
                                                            + (ft if has_ft[i] else 0.0))):
            if len(chosen) >= n_read:
                break
            if i in chosen:
                continue
            if level(i) < 0:
                if reviews >= cap:
                    continue
                reviews += 1
            chosen.append(i)
        ranked = [dict(key=cands[i][0], rrf=round(cands[i][1], 5), ce=round(q_scores[i], 3),
                       ce_facets=[round(fs[i], 3) for fs in f_scores], title=clip(cands[i][2].get("title"), 140),
                       year=cands[i][2].get("year"), chosen=(i in chosen)) for i in range(len(cands))]
        focus_q = question + " " + " ".join(focus)
        packets = []
        for i in chosen:
            pk = self.ret.packet(cands[i][2], focus_q, n_passages=self.cfg["n_passages"], max_units=self.cfg["max_units"])
            if pk["units"]:
                pk["rank"] = len(packets) + 1
                packets.append(pk)
        return ranked, packets

    async def read(self, qid, question, plan, pk, idx, system=None, id_tag="F", extra=""):
        if system is None:
            system = P.READ_SYSTEM_METHOD if self.cfg.get("read_method") and is_broad_question(question) else P.READ_SYSTEM
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": f"Question: {question}\n\nFacets:\n{_facet_list(plan)}\n\nPaper:\n{_paper_text(pk)}"
                                            + (f"\n\n{extra}" if extra else "")}]
        try:
            out = await self.llm.chat(msgs, schema=P.READ_SCHEMA, max_tokens=self.cfg["max_read_tokens"], tag="read", qid=qid)
        except Exception as e:  # one unreadable paper must not sink the question
            return dict(paper=pk["key"], error=str(e)[:200]), []
        units = {u["id"]: u for u in pk["units"]}
        cards = []
        facet_ids = {f["id"] for f in plan["facets"]}
        qn = f" {_norm_id(question)} "
        question_names = {_norm_id(question)}
        study, bad_names, ident, author_year = (out["study"], [], None, "")
        if self.cfg.get("label_check", True):
            study_names = {c for n in _study_names(plan) if _name_shaped(n) for c in [_core_name(n)] if len(_norm_id(c)) >= 3}
            study, bad_names, ident, author_year = _validate_label(dict(out["study"]), pk, question_names, study_names)
            if bad_names:
                out["label_removed"] = bad_names
        for j, f in enumerate(out.get("findings", []), 1):
            ev = [s for s in f.get("evidence", []) if s in units]
            ctx = [s for s in f.get("context", []) if s in units and s not in ev]
            if not ev or not f.get("claim"):
                continue
            claim = f["claim"].strip()
            for n in bad_names:  # a study name the paper never prints must not travel with its results
                claim = re.sub(re.escape(n), study.get("name_swap") or author_year or "this study", claim, flags=re.I)
            ev, ctx, unfound, repaired = _repair_evidence(claim, ev, ctx, units, pk.get("title") or "")
            if ident and ident not in ev and ident not in ctx:
                ctx = ctx + [ident]  # the unit that names the study travels with every card (verify + export)
            cards.append(dict(id=f"P{idx}.{id_tag}{j}", paper_key=pk["key"], pmid=pk["pmid"], pmcid=pk["pmcid"], year=pk["year"],
                              title=pk["title"], study=study, facets=[x for x in f.get("facets", []) if x in facet_ids],
                              claim=claim, outcome=f.get("outcome", ""), effect=f.get("effect", ""),
                              direction=f.get("direction", ""), evidence=ev, context=ctx, num_flags=unfound,
                              repaired=repaired))
        return out, cards

    async def evidence_map(self, qid, question, plan, cards):
        body = _cards_by_paper(cards)
        system, schema = (P.MAP_SYSTEM, P.MAP_SCHEMA) if self.cfg["anchors"] else (P.MAP_SYSTEM_NOANCHOR, P.MAP_SCHEMA_NOANCHOR)
        if self.cfg.get("open_coverage") and self.cfg["anchors"]:
            system = P.MAP_SYSTEM_COVERAGE
        if self.cfg.get("broad_mode") and self.cfg["anchors"] and is_broad_question(question):
            system = P.MAP_SYSTEM_BROAD
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": f"Question: {question}\n\nFacets:\n{_facet_list(plan)}\n\nEvidence cards:\n{body}"}]
        return await self.llm.chat(msgs, schema=schema, max_tokens=6000 if self.cfg["think_map"] else 3000,
                                   think=self.cfg["think_map"], tag="map", qid=qid)

    async def write(self, qid, question, plan, emap, cards):
        used = []
        for kp in emap["key_points"]:
            used += kp["cards"]
        for cf in emap["conflicts"]:
            used += cf["cards"]
        ids = {c["id"] for c in cards}
        keep = [c for c in cards if c["id"] in set(used)] or cards
        plan_txt = "\n".join(f"{i}. ({kp['kind']}) {kp['point']}  [cards: {', '.join(x for x in kp['cards'] if x in ids)}]"
                             for i, kp in enumerate(emap["key_points"], 1))
        conf_txt = "\n".join(f"- {c['description']} (reasons: {c['reasons']}) [cards: {', '.join(c['cards'])}]"
                             for c in emap["conflicts"]) or "- none identified"
        body = "\n\n".join(_card_block(c) for c in keep)
        write_system = P.WRITE_SYSTEM_COVERAGE if self.cfg.get("open_coverage") else P.WRITE_SYSTEM
        if self.cfg.get("broad_mode") and is_broad_question(question):
            write_system = (P.WRITE_SYSTEM_BROAD_SPECIFICS if self.cfg.get("broad_specifics") else
                            P.WRITE_SYSTEM_BROAD_METHOD if self.cfg.get("write_method") else P.WRITE_SYSTEM_BROAD)
        msgs = [{"role": "system", "content": write_system},
                {"role": "user", "content": f"Question: {question}\n\nFacets:\n{_facet_list(plan)}\n\nAnswer plan:\n{plan_txt}\n\n"
                                            f"Conflicts / uncertainty:\n{conf_txt}\n\nEvidence cards:\n{body}"}]
        out = await self.llm.chat(msgs, schema=P.WRITE_SCHEMA, max_tokens=6000 if self.cfg["think_write"] else 2500,
                                  think=self.cfg["think_write"], tag="write", qid=qid)
        sents = []
        for s in out["sentences"]:
            cs = [c for c in dict.fromkeys(s.get("cards", [])) if c in ids]
            text = CARD_MARK.sub("", s.get("text", "")).strip()
            if text and cs and not META.search(text):
                sents.append(dict(text=text, cards=cs))
        return sents, out

    def _deep_packet(self, pk, focus_q):
        """The same paper with many more full-text passages. The original units keep their ids (existing cards stay valid)
        and the new units follow them, so the deep packet can replace the original one everywhere."""
        if not pk.get("pmcid") or not pk.get("fulltext"):
            return None
        doc = ((self.ret.get_pubmed(pk["pmid"]) if pk.get("pmid") else None) or self.ret.get_pubmed_by_pmcid(pk["pmcid"])
               or dict(pmid=pk.get("pmid"), pmcid=pk["pmcid"], title=pk.get("title") or "", abstract="", year=pk.get("year"),
                       journal=pk.get("journal") or "", authors=pk.get("authors") or [], pub_types=pk.get("pub_types") or []))
        cap = self.cfg.get("deep_units", 160)
        deep = self.ret.packet(doc, focus_q, n_passages=self.cfg.get("deep_passages", 20), max_units=cap + len(pk["units"]))
        have = {u["text"] for u in pk["units"]}
        units = [dict(u) for u in pk["units"]]
        for u in deep["units"]:
            if len(units) >= cap:
                break
            if u["text"] in have:
                continue
            have.add(u["text"])
            units.append(dict(u, id=f"S{len(units) + 1}"))
        if len(units) == len(pk["units"]):
            return None
        return dict(pk, units=units, deep_added=len(units) - len(pk["units"]))

    def _excerpt_block(self, card, packets_by_key):
        pk = packets_by_key[card["paper_key"]]
        units = {u["id"]: u for u in pk["units"]}
        sids = card["evidence"] + card["context"]
        au = (pk.get("authors") or [""])[0].split(" ")[0]
        # no reader-assigned design here: a design word ('randomized') must be supported by the paper's own text
        ident = f"Paper: {pk.get('title') or ''} ({au} {pk.get('year') or ''}; " \
                f"{'PMID ' + str(pk['pmid']) if pk.get('pmid') else pk.get('pmcid')})"
        return f"{ident}\n" + "\n".join(f"- {units[s]['text']}" for s in sids if s in units)

    async def verify(self, qid, question, sent, cards_by_id, packets_by_key):
        ex = "\n\n".join(self._excerpt_block(cards_by_id[c], packets_by_key) for c in sent["cards"])
        msgs = [{"role": "system", "content": P.VERIFY_SYSTEM},
                {"role": "user", "content": f"Question (context only): {question}\n\nSentence: {sent['text']}\n\nCited excerpts:\n{ex}"}]
        try:
            return await self.llm.chat(msgs, schema=P.VERIFY_SCHEMA, max_tokens=2048, tag="verify", qid=qid)
        except Exception as e:
            return dict(verdict="error", problems=str(e)[:200], revised="")

    # ---------------------------------------------------------------- orchestration
    async def run(self, qid, question):
        t0 = time.time()
        tr = dict(qid=qid, question=question, cfg=self.cfg, timings={})

        def mark(name, since):
            tr["timings"][name] = round(time.time() - since, 2)

        t = time.time(); plan = await self.plan(qid, question); mark("plan", t); tr["plan"] = plan
        t = time.time()
        ranked, packets = await asyncio.to_thread(self._retrieve_sync, question, plan)
        mark("retrieve", t); tr["candidates"] = ranked
        t = time.time()
        reads = await asyncio.gather(*[self.read(qid, question, plan, pk, i) for i, pk in enumerate(packets, 1)])
        mark("read", t)
        all_cards = [c for _, cs in reads for c in cs]
        cards = [c for c in all_cards if not _hard_reject(c["num_flags"])]
        tr["cards_rejected"] = [c for c in all_cards if _hard_reject(c["num_flags"])]
        tr["reads"] = [dict(key=pk["key"], rank=pk["rank"], fulltext=pk["fulltext"], n_units=len(pk["units"]), out=r)
                       for pk, (r, _) in zip(packets, reads)]
        if not cards:  # nothing usable was read: one broader retry with the plan's queries before giving up
            tr["no_cards_round1"] = True
        t = time.time()
        empty_map = dict(notes="no cards", facet_status=[], key_points=[], conflicts=[],
                         missing=[f["need"] for f in plan["facets"]], followup_queries=plan["queries"][:4])
        try:
            emap = await self.evidence_map(qid, question, plan, cards) if cards else empty_map
        except Exception as e:  # never lose the question to one failed synthesis call
            emap = dict(empty_map, notes=f"map failed: {str(e)[:120]}", followup_queries=[])
            tr["map_failed"] = True
        mark("map", t)
        tr["map_round1"] = emap
        do_followup = bool(self.cfg["followup"] and emap.get("followup_queries") and emap.get("missing"))
        do_deep = bool(self.cfg.get("focal_deep") and cards and emap.get("anchor_papers") and is_broad_question(question))

        async def followup_round():
            t1 = time.time()
            seen = {pk["key"] for pk in packets}
            ranked2, packets2 = await asyncio.to_thread(
                self._retrieve_sync, question, plan, seen, emap["followup_queries"], emap["missing"],
                self.cfg["n_read_followup"])
            base = len(packets)
            reads2 = await asyncio.gather(*[self.read(qid, question, plan, pk, base + i) for i, pk in enumerate(packets2, 1)])
            mark("followup_read", t1)
            return packets2, reads2

        async def deep_round():  # second read of the focal full-text papers with many more passages
            t1 = time.time()
            focal = _focal_packets(emap, packets, k=self.cfg.get("focal_k", 2))
            focus_q = question + " " + " ".join(f["need"] for f in plan["facets"])
            deeps = await asyncio.to_thread(lambda: [self._deep_packet(pk, focus_q) for pk in focal])
            jobs = []
            for pk, dpk in zip(focal, deeps):
                if dpk:
                    have = [c["claim"] for c in cards if c["paper_key"] == pk["key"]]
                    extra = ("Already extracted from this paper (do not repeat these results):\n"
                             + "\n".join(f"- {x}" for x in have)) if have else ""
                    jobs.append((pk, dpk, self.read(qid, question, plan, dpk, pk["rank"], system=P.READ_SYSTEM_DEEP,
                                                    id_tag="D", extra=extra)))
            outs = await asyncio.gather(*[j[2] for j in jobs])
            mark("deep_read", t1)
            return focal, [(pk, dpk, o) for (pk, dpk, _), o in zip(jobs, outs)]

        new_cards = []
        if do_followup or do_deep:
            fu_res, deep_res = await asyncio.gather(followup_round() if do_followup else _none(),
                                                    deep_round() if do_deep else _none())
            if fu_res:
                packets2, reads2 = fu_res
                new_cards += [c for _, cs in reads2 for c in cs if not _hard_reject(c["num_flags"])]
                tr["cards_rejected"] += [c for _, cs in reads2 for c in cs if _hard_reject(c["num_flags"])]
                tr["followup"] = dict(queries=emap["followup_queries"], missing=emap["missing"],
                                      reads=[dict(key=pk["key"], fulltext=pk["fulltext"], out=r) for pk, (r, _) in zip(packets2, reads2)])
                packets += packets2
            if deep_res:
                focal, items = deep_res
                info = dict(papers=[pk["key"] for pk in focal], deep=[])
                for pk, dpk, (r, cs) in items:
                    tr["cards_rejected"] += [c for c in cs if _hard_reject(c["num_flags"])]
                    ok = _dedup_against([c for c in cs if not _hard_reject(c["num_flags"])],
                                        [c for c in cards if c["paper_key"] == pk["key"]])
                    packets[:] = [dpk if x["key"] == pk["key"] else x for x in packets]  # superset, same unit ids
                    new_cards += ok
                    info["deep"].append(dict(key=pk["key"], units_before=len(pk["units"]), units_after=len(dpk["units"]),
                                             cards_read=len(cs), cards_new=len(ok), out=r))
                tr["focal"] = info
        if new_cards:
            cards += new_cards
            t = time.time()
            try:
                emap = await self.evidence_map(qid, question, plan, cards)
            except Exception:
                tr["map2_failed"] = True
            mark("map2", t)
        tr["cards"] = cards
        valid = {c["id"] for c in cards}
        by_paper = {}
        for c in cards:
            by_paper.setdefault(c["id"].split(".")[0], []).append(c["id"])

        cards_by_id0 = {c["id"]: c for c in cards}

        def _expand(ids, text=""):  # the map sometimes cites a paper id (P12): keep that paper's cards closest to the point
            out = []
            tt = {_stem(w) for w in _content_tokens(text)}
            for x in ids or []:
                x = (x or "").strip()
                if x in valid:
                    out.append(x)
                elif re.fullmatch(r"P\d+", x) and x in by_paper:
                    ranked = sorted(by_paper[x], key=lambda c: -len(tt & {_stem(w) for w in _content_tokens(cards_by_id0[c]["claim"])}))
                    out += ranked[:2]
            return list(dict.fromkeys(out))
        for kp in emap.get("key_points", []):
            kp["cards"] = _expand(kp.get("cards"), kp.get("point", ""))
        for cf in emap.get("conflicts", []):
            cf["cards"] = _expand(cf.get("cards"), cf.get("description", ""))
        for kp in emap.get("key_points", []):
            kp["cards"] = [c for c in kp["cards"] if c in valid]
        emap["key_points"] = [kp for kp in emap.get("key_points", []) if kp["cards"]]
        for cf in emap.get("conflicts", []):
            cf["cards"] = [c for c in cf["cards"] if c in valid]
        if self.cfg.get("anchor_plan") and is_broad_question(question) and emap.get("key_points"):
            emap, added = _anchor_depth_plan(emap, cards, k=self.cfg.get("anchor_k", 3), per=self.cfg.get("anchor_per", 3))
            tr["anchor_plan_added"] = added
        if self.cfg.get("focal_plan") and tr.get("focal") and emap.get("key_points"):
            emap, added = _focal_depth_plan(emap, cards, tr["focal"]["papers"], per=self.cfg.get("focal_per", 3),
                                            cap=self.cfg.get("focal_cap", 10))
            tr["focal_plan_added"] = added
        tr["map"] = emap
        t = time.time()
        try:
            draft, write_raw = await self.write(qid, question, plan, emap, cards) if cards else ([], None)
        except Exception as e:
            draft, write_raw = [], {"error": str(e)[:200]}
            tr["write_failed"] = True
        mark("write", t)
        tr["draft"] = draft
        tr["write_raw"] = write_raw
        cards_by_id = {c["id"]: c for c in cards}
        packets_by_key = {pk["key"]: pk for pk in packets}
        final = draft
        if self.cfg["verify"] and draft:
            t = time.time()
            verdicts = await asyncio.gather(*[self.verify(qid, question, s, cards_by_id, packets_by_key) for s in draft])
            mark("verify", t)
            tr["verify"] = verdicts
            final, pending = [], []
            names = ({c for n in _study_names(plan) for c in [_core_name(n)] if len(_norm_id(c)) >= 3}
                     | {n for c in cards for n in _label_names((c.get("study") or {}).get("label"))})
            for s, v in zip(draft, verdicts):
                ev_text = " ".join(self._excerpt_block(cards_by_id[c], packets_by_key) for c in s["cards"])
                extra = _number_units(s["text"], ev_text, s["cards"], cards_by_id, packets_by_key)
                if extra:  # numbers stated elsewhere in the same cited paper: cite those units too
                    s["extra_units"] = extra
                    ev_text += " " + " ".join(u["text"] for k, ids in extra.items() for u in packets_by_key[k]["units"] if u["id"] in ids)
                action, text = _resolve_sentence(s["text"], v.get("verdict"), v.get("revised"), names, ev_text,
                                                 _identity_text(s["cards"], cards_by_id, packets_by_key))
                if action in ("keep", "keep_name"):
                    s["verify_action"] = action
                    final.append(s)
                elif action in ("revise", "revise_name"):
                    final.append(dict(text=text, cards=s["cards"], revised_from=s["text"], verify_action=action,
                                      extra_units=s.get("extra_units", {})))
                else:  # unresolved objection (or a number the excerpts lack): at most one validated card claim
                    s["verify_action"] = action
                    pending.append((len(final), s))
            stated = set().union(*[numbers(x["text"]) for x in final]) if final else set()
            for pos, s in reversed(pending):
                nums = numbers(s["text"])
                cands = [c for c in s["cards"] if not _hard_reject(cards_by_id[c]["num_flags"])]
                toks = {_stem(w) for w in _content_tokens(s["text"])}

                def overlap(c):
                    ct = {_stem(w) for w in _content_tokens(cards_by_id[c]["claim"])}
                    return len(ct & toks) / max(1, len(ct))
                best = max(cands, key=lambda c: (len(numbers(cards_by_id[c]["claim"]) & nums), overlap(c)), default=None)
                if not best or (nums and not numbers(cards_by_id[best]["claim"]) & nums):
                    continue
                if not nums and overlap(best) < 0.5:  # a number-free draft only falls back to a card it paraphrased
                    continue
                result_nums = {n for n in numbers(cards_by_id[best]["claim"]) & nums if n not in ("95",)}
                if result_nums and result_nums <= stated:  # its result is already stated by another sentence
                    continue
                stated |= numbers(cards_by_id[best]["claim"])
                final.insert(pos, dict(text=cards_by_id[best]["claim"], cards=[best], revised_from=s["text"],
                                       verify_action="card_fallback"))
        if self.cfg.get("identity_guard", True) and final:
            # a sentence that names a study none of its cited papers reports (label, title or packet text) binds
            # another study's result to that name: drop it (deterministic; the reader's own labels stay intact)
            names = {c for n in _study_names(plan, cards) if _name_shaped(n)  # 'AC3 knockout mice' is not a name
                     for c in [_core_name(n)] if len(_norm_id(c)) >= 3}
            kept = []
            for s in final:
                bad = _named_mismatch(s["text"], s["cards"], cards_by_id, packets_by_key, names)
                if bad:
                    s["verify_action"] = "identity_drop"
                    s["identity_mismatch"] = bad
                    tr.setdefault("identity_drops", []).append(dict(text=s["text"], cards=s["cards"], names=bad))
                else:
                    kept.append(s)
            final = kept
        if not final and cards:  # never deliver an empty answer when usable evidence exists
            tr["empty_fallback"] = True
            seen = set()
            for kp in emap.get("key_points", [])[:6]:
                cid = next((c for c in kp["cards"] if c in cards_by_id and c not in seen), None)
                if cid:
                    seen.add(cid)
                    final.append(dict(text=cards_by_id[cid]["claim"], cards=[cid], verify_action="empty_fallback"))
            if not final:  # no plan either: the first validated card of each of the top papers
                for c in cards:
                    if len(final) >= 4:
                        break
                    if c["paper_key"] not in {cards_by_id[x["cards"][0]]["paper_key"] for x in final} and not _hard_reject(c["num_flags"]):
                        final.append(dict(text=c["claim"], cards=[c["id"]], verify_action="empty_fallback"))
        for i, s in enumerate(final):  # words only a cited title prints: cite the same-paper unit that states them
            extra = _title_term_units(s["text"], s["cards"], cards_by_id, packets_by_key, extra_units=s.get("extra_units"))
            if extra:
                eu = {k: list(v) for k, v in (s.get("extra_units") or {}).items()}
                for k, ids in extra.items():
                    eu[k] = list(dict.fromkeys(eu.get(k, []) + ids))
                final[i] = dict(s, extra_units=eu, title_units=extra)
        if self.cfg.get("strip_labels", True):  # author/year labels the cited excerpts do not print
            for i, s in enumerate(final):
                papers, printed, seen_pk = [], [], set()
                for cid in s["cards"]:
                    c = cards_by_id.get(cid)
                    pk = packets_by_key.get(c["paper_key"]) if c else None
                    if not pk:
                        continue
                    if pk["key"] not in seen_pk:  # one entry per paper: two cards of one paper are not two studies
                        seen_pk.add(pk["key"])
                        papers.append((pk.get("authors") or [], pk.get("year")))
                    units = {u["id"]: u["text"] for u in pk["units"]}
                    ids = c["evidence"] + c["context"] + list((s.get("extra_units") or {}).get(pk["key"], []))
                    printed += [pk.get("title") or ""] + [units[x] for x in ids if x in units]
                new = _strip_labels(s["text"], papers, " ".join(printed))
                if new != s["text"]:
                    final[i] = dict(s, text=new, label_stripped_from=s["text"])
        tr["final"] = final
        tr["packets"] = [dict(key=pk["key"], pmid=pk["pmid"], pmcid=pk["pmcid"], title=pk["title"], year=pk["year"],
                              journal=pk["journal"], authors=pk["authors"][:4], fulltext=pk["fulltext"], units=pk["units"])
                         for pk in packets]
        tr["timings"]["total"] = round(time.time() - t0, 2)
        return tr


# -------------------------------------------------------------------- export
_LABEL_GENERIC = {"trial", "trials", "study", "studies", "randomized", "randomised", "controlled", "cohort", "analysis",
                  "secondary", "substudy", "registry", "program", "programme", "the", "a", "an", "phase", "of", "et", "al"}


def _norm_id(s):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split())


def _study_labels(card, entities):
    """Names a sentence may use for the card's own study: the card label head (e.g. 'STOP AF First') and acronyms
    inside the label, plus named-study entities from the plan that the card label or paper title contains.
    Only distinctive strings (acronym-like or with digits)."""
    out = set()
    lab = (card.get("study") or {}).get("label") or ""
    words = re.split(r"[(\[]", lab)[0].split()
    while words and words[-1].lower() in _LABEL_GENERIC:
        words.pop()
    while words and words[0].lower() in _LABEL_GENERIC:
        words.pop(0)
    head = " ".join(words)
    own = f" {_norm_id(lab)} {_norm_id(card.get('title'))} "
    named = [e for e in entities if e and f" {_norm_id(e)} " in own]
    for cand in [head] + re.findall(r"\b[A-Z][A-Za-z0-9]*[A-Z0-9][A-Za-z0-9\-]*\b", lab) + named:
        cand = (cand or "").strip()
        if len(_norm_id(cand)) >= 3 and (re.search(r"[A-Z]{2,}", cand) or re.search(r"\d", cand)):
            out.add(cand)
    return out


def _identity_units(sentence, card, pk, used, entities, cap=2):
    """Unit ids from the cited paper that name the study the sentence names, when the current excerpt does not.
    Keeps excerpts verbatim: only whole packet units are added (e.g. an NEJM '(Funded by ...; ACRONYM
    ClinicalTrials.gov number ...)' line or a methods sentence naming the trial)."""
    sent = f" {_norm_id(sentence)} "
    have = f" {_norm_id(' '.join(u['text'] for u in pk['units'] if u['id'] in used))} "
    added = []
    for lab in sorted(_study_labels(card, entities), key=len, reverse=True):
        ln = _norm_id(lab)
        if f" {ln} " not in sent or f" {ln} " in have:
            continue
        hits = [u for u in pk["units"] if f" {ln} " in f" {_norm_id(u['text'])} " and u["id"] not in used]
        if not hits:
            continue
        hits.sort(key=lambda u: (0 if re.search(r"clinicaltrials|funded by|registration|registered", u["text"], re.I) else 1,
                                 0 if u.get("src") == "abstract" else 1, len(u["text"])))
        added.append(hits[0]["id"])
        have += f" {_norm_id(hits[0]['text'])} "
        if len(added) >= cap:
            break
    return added


def to_submission(tr, team_id="medharness", submission_id="v2", identity_units=True):
    packets = {pk["key"]: pk for pk in tr["packets"]}
    cards = {c["id"]: c for c in tr["cards"]}
    plan = tr.get("plan") or {}
    entities = [e.get("entity", "") for e in plan.get("entity_expansions") or [] if e.get("named_study")]
    refnum, used_units = {}, {}
    entries, body = [], []
    tr.setdefault("export", {})["identity_units"] = []
    for i, s in enumerate(tr["final"], 1):
        nums = []
        for cid in s["cards"]:
            c = cards[cid]
            key = c["paper_key"]
            n = refnum.setdefault(key, str(len(refnum) + 1))
            used_units.setdefault(key, set()).update(c["evidence"] + c["context"])
            used_units[key].update((s.get("extra_units") or {}).get(key, []))
            if identity_units and key in packets:
                extra = _identity_units(s["text"], c, packets[key], used_units[key], entities)
                if extra:
                    used_units[key].update(extra)
                    tr["export"]["identity_units"].append(dict(sentence=i, paper=key, units=extra))
            if n not in nums:
                nums.append(n)
        entries.append({f"sentence{i}": {"text": s["text"], "supported_citations": nums}})
        marker = f"[{', '.join(nums)}]"
        t = s["text"]
        body.append(f"{t[:-1]} {marker}." if t.endswith(".") else f"{t} {marker}")
    refs, lines = [], []
    for key, n in refnum.items():
        pk = packets[key]
        order = [u for u in pk["units"] if u["id"] in used_units[key]]
        pieces = ([pk["title"].strip()] if pk.get("title") else []) + [u["text"] for u in order]
        rid = ", ".join(x for x in [f"PMID: {pk['pmid']}" if pk.get("pmid") else "",
                                     f"PMCID: {pk['pmcid']}" if pk.get("pmcid") else ""] if x)
        refs.append(dict(reference_id=n, ref_excerpt=" ... ".join(pieces), record_id=rid))
        au = pk.get("authors") or []
        cit = ". ".join(x for x in [", ".join(au[:3]) + (", et al" if len(au) > 3 else ""), (pk.get("title") or "").rstrip("."),
                                     pk.get("journal") or "", str(pk.get("year") or "")] if x)
        lines.append(f"[{n}] {cit}. {rid}.")
    response = " ".join(body) + ("\nReferences\n" + "\n".join(lines) if lines else "")
    return dict(metadata=dict(team_id=team_id, submission_id=submission_id, info_need_id=tr["qid"], info_need=tr["question"]),
                response_str=response, sentences=entries, references=refs)
