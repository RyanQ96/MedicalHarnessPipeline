"""D1: opt-in, address-bound abbreviation context. No change to export.render.

The added sentence is background terminology only. No support, outcome or
cross-report inference is made. The sidecar must never enter a submission.
"""

from hashlib import sha256
import json
import re
import unicodedata

from . import corpus, export

_JOIN = " ... "
_EDGE = r"\w/\-+\u2010-\u2015"
_TOKEN = re.compile(rf"(?<![{_EDGE}])([A-Z]{{3,10}})(?![{_EDGE}])")
_LABEL = re.compile(r"^([A-Za-z][A-Za-z &/-]{0,60}):\s*")
_ALLOWED = {
    "background",
    "introduction",
    "definitions",
    "definition",
    "terminology",
    "methods",
    "materials and methods",
    "design",
    "objective",
    "objectives",
    "aim",
    "aims",
}
# Generic syntactic allow-list, not a nomenclature dictionary. Deliberately abstain
# on sentences that merely mention a term, or attach a finding to the expansion.
_DEFINES = re.compile(
    r" (?:(?:is|was) (?:an?|the|used|defined|called)|(?:are|were) (?:the|used|defined|called)|"
    r"denotes|means|refers to|stands for|is short for|describes|represents) ",
    re.I,
)
_INTRO = re.compile(
    r"^(?:(?:we|they) (?:used|use|defined|define)|using|known as|termed|called|named) (?:the |an? )?$", re.I
)
_DISCLOSURE = re.compile(
    r"\b(?:fund\w*|sponsor\w*|copyright|licen[cs]\w*|disclos\w*|"
    r"declar\w*|financial|interests?|conflicts?|competing|acknowledg\w*|contribut\w*|"
    r"authors?|registration|registered|ethics?|approval|consent|disclaimer|affiliat\w*)\b",
    re.I,
)
_VETO = re.compile(
    r"[\d%<>=±©®;]|\b(?:which|that|whereas|although|but|yielded|achieved|doubled|halved|"
    r"results?|conclusions?|findings?|outcomes?|compared|versus|significan\w*|difference\w*|"
    r"greater|higher|lower|better|worse|superior\w*|inferior\w*|increas\w*|decreas\w*|"
    r"reduc\w*|improv\w*|effect\w*|associated|outperform\w*|showed|found|led to)\b",
    re.I,
)


def _sha(x):
    if not isinstance(x, str):
        x = json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(x.encode()).hexdigest()


def _whole(text):
    core = text.rstrip("\"'”’)]}")
    if (
        not core.endswith(".")
        or core.endswith(corpus._ABBR)
        or "..." in text
        or "…" in text
        or any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in text)
    ):
        return False
    return not re.search(r"""[.?!]["'”’)\]}]*\s+""", text)


def _cited(state):
    """Verify original addresses and retain each (answer position, source) edge."""
    refs = {}
    seen = set()
    for pos, answer in enumerate(state.answer, 1):
        ids = answer["spans"]
        if not ids or len(ids) != len(set(ids)):
            raise ValueError("invalid citation path")
        for sid in ids:
            span = state.spans[sid]
            key = span["key"]
            doc = state.docs[key]
            if key not in refs:
                if (
                    doc["key"] != key
                    or not (doc.get("pmid") or doc.get("pmcid"))
                    or doc.get("pmid") not in (None, key)
                ):
                    raise ValueError("document identity")
                for field in ("pmid", "pmcid"):
                    if doc.get(field):
                        ident = (field, doc[field].casefold())
                        if ident in seen:
                            raise ValueError("duplicate document")
                        seen.add(ident)
                refs[key] = []
            if span["id"] != sid or not span["text"].strip():
                raise ValueError("source identity")
            if span["view"] == "title":
                if (sid, span["section"], span["text"]) != (key + "#t", "Title", doc["title"]):
                    raise ValueError("title address")
            else:
                if span["view"] == "abstract":
                    source, section, prefix = doc["abstract"], "Abstract", key + "#a"
                elif span["view"] == "fulltext":
                    pid = sid.rpartition(".s")[0]
                    if not doc.get("pmcid") or not re.fullmatch(re.escape(doc["pmcid"]) + r":[0-9]+", pid):
                        raise ValueError("passage address")
                    part = doc["passages"][pid]
                    source, section, prefix = part["text"], part["section"], pid + ".s"
                else:
                    raise ValueError("source view")
                if span["section"] != section or not any(
                    sid == prefix + str(i) and span["text"] == line
                    for i, line in enumerate(corpus.sentences(source))
                ):
                    raise ValueError("source address")
            refs[key].append((pos, sid, span, answer["text"]))
    return refs


def _candidate(state, key, short, edges, old):
    doc = state.docs[key]
    abstract = doc.get("abstract") or ""
    # Reject multiple parenthetical forms even when only one matches the answer.
    marker = "(" + short + ")"
    mentions = re.findall(r"[\[(]\s*" + short + r"\s*[\])]", abstract, re.I | re.ASCII)
    if mentions != [marker]:
        return None
    lines = corpus.sentences(abstract)
    n, line = next(((n, line) for n, line in enumerate(lines) if marker in line), (None, ""))
    if (
        not line
        or len(_JOIN + line) > 420
        or not _whole(line)
        or _VETO.search(line)
        or abstract.find(line) != abstract.rfind(line)
        or line.count("(") != 1
        or line.count(")") != 1
    ):
        return None
    start = abstract.index(line)
    block = abstract[abstract.rfind("\n", 0, start) + 1 : start + len(line)].lstrip()
    if _DISCLOSURE.search(block):
        return None
    for text in (block, line):
        label = _LABEL.match(text)
        if label and label[1].casefold() not in _ALLOWED:
            return None
    before, _, after = line.partition(marker)
    # Exactly one single-space-separated word per letter; no skipped connectors,
    # reordering, suffix matching inside a token or fuzzy/normalized admission.
    match = re.search(rf"(?<![{_EDGE}])([A-Za-z]{{2,}}(?: [A-Za-z]{{2,}}){{{len(short)-1}}}) $", before)
    if not match:
        return None
    name = match[1]
    if "".join(w[0].upper() for w in name.split()) != short:
        return None
    prefix = _LABEL.sub("", before[: match.start()], count=1)
    subject = prefix.casefold() in ("", "a ", "an ", "the ")
    if not (
        (subject and _DEFINES.match(after))
        or (_INTRO.search(prefix) and (after == "." or after.startswith((" to ", " for ", " as "))))
    ):
        return None
    # Do not explain a term already printed in this article's evidence or citation.
    # Competing reverse definitions in the same document also cause abstention.
    printed = old + "\n" + export.citation(doc)
    competing = (
        rf"(?<![{_EDGE}]){short}(?![{_EDGE}])\s*"
        r"(?:\(|\[|:|=|(?:also )?(?:stands for|means|denotes|refers to|is short for|"
        r"is (?:an? )?(?:abbreviation|acronym) for|is defined as)\b)"
    )

    def norm(t):
        # Punctuation folding can veto an existing explanation, never create a match.
        return re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", t).casefold()).strip()

    lexical = _LABEL.sub("", line, count=1)
    if (
        norm(name) in norm(printed)
        or norm(line) in norm(old)
        or marker in printed
        or re.search(competing, abstract + "\n" + printed, re.I)
        or _TOKEN.findall(lexical) != [short]
    ):
        return None
    sid = f"{key}#a{n}"
    if sid in state.spans:
        sp = state.spans[sid]
        if (sp.get("id"), sp.get("key"), sp.get("view"), sp.get("section"), sp.get("text")) != (
            sid,
            key,
            "abstract",
            "Abstract",
            line,
        ):
            return None
    spelled = re.compile(rf"(?<![{_EDGE}])(?ai:{re.escape(name)})(?![{_EDGE}])")
    # An explicit competing gloss in the bound answer is a veto, not another
    # opportunity to infer the intended sense from neighboring claims.
    for _, _, answer in edges:
        if re.search(competing, answer, re.I):
            return None
        for gloss in re.finditer(r"[\[(]\s*" + short + r"\s*[\])]", answer, re.I | re.ASCII):
            if not any(
                m.end() + 1 == gloss.start() and answer[m.end()] == " " for m in spelled.finditer(answer)
            ):
                return None
    links = [
        dict(position=pos, source_sid=source_id)
        for pos, source_id, answer in edges
        if source_id != sid and spelled.search(answer)
    ]
    if not links:
        return None
    return line, dict(sid=sid, start=start, end=start + len(line), short=short, long_form=name, links=links)


def render_definition(state, team_id, submission_id, citation_field="record_id"):
    """Explicit D1 entry only. Return (submission row, non-submission provenance ledger)."""
    if citation_field not in ("record_id", "citation"):
        raise ValueError("citation field")
    refs = _cited(state)
    row = export.render(state, team_id, submission_id, citation_field)
    base = _sha(row)
    log = []
    for (key, edges), ref in zip(refs.items(), row["references"], strict=True):
        old = ref["ref_excerpt"]
        tokens = {}
        for pos, sid, span, answer in edges:
            if (
                span["view"] != "title"
                and not _DISCLOSURE.search(span["section"] + " " + span["text"])
                and not any(unicodedata.category(c) in ("Cf", "Mn", "Mc") for c in span["text"] + answer)
                and span["text"].rstrip("\"'”’)]}").endswith((".", "!", "?"))
            ):
                for token in dict.fromkeys(_TOKEN.findall(_LABEL.sub("", span["text"], count=1))):
                    tokens.setdefault(token, []).append((pos, sid, answer))
        candidates = []
        if state.docs[key].get("pmid") == key:
            for token, bindings in tokens.items():
                result = _candidate(state, key, token, bindings, old)
                if result:
                    candidates.append(result)
        entry = dict(
            key=key,
            reference_id=ref["reference_id"],
            positions=list(dict.fromkeys(x[0] for x in edges)),
            status="unchanged",
            reason="ambiguous" if candidates else "no_unique_definition",
            token_count=len(tokens),
            parenthetical_count=sum(
                ("(" + t + ")") in (state.docs[key].get("abstract") or "") for t in tokens
            ),
            candidate_count=len(candidates),
            sid=None,
            start=None,
            end=None,
            links=[],
            old_sha256=_sha(old),
        )
        if len(candidates) == 1:
            line, info = candidates[0]
            ref["ref_excerpt"] = old + _JOIN + line
            entry.update(info, status="appended", reason="definition_only")
        entry.update(new_sha256=_sha(ref["ref_excerpt"]), added_chars=len(ref["ref_excerpt"]) - len(old))
        log.append(entry)
    return row, dict(
        version="D1",
        role="background_definition_only",
        semantic_verified=False,
        base_sha256=base,
        row_sha256=_sha(row),
        changed=sum(bool(x["added_chars"]) for x in log),
        added_chars=sum(x["added_chars"] for x in log),
        references=log,
    )
