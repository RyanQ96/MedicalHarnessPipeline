"""Independent structural check of a J1 export, against trusted final State.

No candidate ledger, generator, runner, index, model or IO. An audit result
is NOT a semantic verdict or a certification of external contest limits.
"""

from hashlib import sha256
import json
import re
from types import SimpleNamespace
import unicodedata

from medharness import corpus, export

SEP = " ... "
MAX_ADDED = 420  # local experiment, Unicode code points, including SEP, per reference


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _sha(raw):
    return sha256(raw).hexdigest()


def _pairs(items):
    result = dict(items)
    _require(len(result) == len(items), "duplicate_field")
    return result


def _plain(value):
    # Exact containers and string fields only: e.g. no tuple/list ambiguity,
    # int/string key alias, bool/int equality or custom serialization hooks.
    if type(value) is dict:
        for k, v in value.items():
            _require(type(k) is str, "field_type")
            _plain(v)
    elif type(value) is list:
        for v in value:
            _plain(v)
    else:
        _require(type(value) is str, "scalar_type")


def _row(arg):
    if type(arg) is bytes:
        body = arg.removesuffix(b"\n")
        _require(b"\n" not in body and b"\r" not in body, "not_one_record")
        arg = json.loads(body.decode("utf-8"), object_pairs_hook=_pairs)
    _require(type(arg) is dict, "row_type")
    _plain(arg)
    return arg


def _wire(base, treatment, additions):
    """Verify literal insertions before closing JSON quotes, preserving all other bytes."""
    a = b = 0
    for suffix in additions:
        while a < len(base) and b < len(treatment) and base[a] == treatment[b]:
            a += 1
            b += 1
        encoded = _encode(suffix)[1:-1]
        # An ASCII-escaping JSON encoder spells non-ASCII characters as
        # \\uXXXX. Allow that spelling *only inside the new suffix*.
        if not treatment.startswith(encoded, b):
            encoded = json.dumps(suffix, ensure_ascii=True)[1:-1].encode("ascii")
        _require(base[a : a + 1] == b'"' and treatment.startswith(encoded, b), "wire_insertion")
        b += len(encoded)
    _require(base[a:] == treatment[b:], "wire_drift")


def _address(doc, sid, key, view, section, text):
    """Bind a pre-existing cited span to its physical field, not a joined substring."""
    if view == "title":
        _require(sid == key + "#t" and section == "Title" and text == doc.get("title"), "title_address")
    elif view == "abstract":
        prefix = key + "#a"
        _require(sid.startswith(prefix) and section == "Abstract", "abstract_address")
        _ordinal(sid[len(prefix) :], doc["abstract"], text)
    elif view == "fulltext":
        pid, dot, n = sid.rpartition(".s")
        pmcid = doc.get("pmcid")
        _require(
            dot
            and pmcid
            and pid.startswith(pmcid + ":")
            and pid[len(pmcid) + 1 :].isascii()
            and pid[len(pmcid) + 1 :].isdigit(),
            "passage_address",
        )
        p = doc["passages"][pid]
        _require(section == p["section"], "passage_section")
        _ordinal(n, p["text"], text)
    else:
        raise ValueError("source_view")


def _ordinal(n, source, text):
    _require(re.fullmatch(r"0|[1-9][0-9]*", n), "ordinal")
    _require(corpus.sentences(source)[int(n)] == text, "source_text")


def _cited(state):
    """First-citation order, positions per paper. IDs never come from the proposed row."""
    refs = {}
    identities = set()
    for pos, answer in enumerate(state.answer, 1):
        spans = answer["spans"]
        _require(type(spans) is list and spans and len(set(spans)) == len(spans), "citation_path")
        _require(type(answer["text"]) is str and answer["text"].strip(), "blank_answer")
        for sid in spans:
            sp = state.spans[sid]
            key = sp["key"]
            doc = state.docs[key]
            _require(
                sp["id"] == sid and doc["key"] == key and type(sp["text"]) is str and sp["text"].strip(),
                "source_binding",
            )
            if key not in refs:
                pmid, pmcid = doc.get("pmid"), doc.get("pmcid")
                _require((pmid or pmcid) and (not pmid or pmid == key), "document_identity")
                for name, value in (("pmid", pmid), ("pmcid", pmcid)):
                    if value:
                        _require(
                            type(value) is str and re.fullmatch(r"[A-Za-z0-9_-]+", value), "identifier"
                        )
                        marker = (name, value.casefold())
                        _require(marker not in identities, "duplicate_document")
                        identities.add(marker)
                refs[key] = []
            _address(doc, sid, key, sp["view"], sp["section"], sp["text"])
            if not refs[key] or refs[key][-1] != pos:
                refs[key].append(pos)
    return refs


def _complete(piece):
    # corpus.sentences also returns incomplete last/newline blocks, and can
    # group sentences followed by lowercase or non-ASCII starts. Fail closed
    # on ambiguous punctuation. This is not a grammar/completeness classifier.
    _require(piece and piece == piece.strip() and any(c.isalpha() for c in piece), "blank_or_padding")
    _require(
        not any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in piece), "control_character"
    )
    _require("..." not in piece and "…" not in piece and not re.search(r"\.\s+\.\s+\.", piece), "ellipsis")
    core = piece.rstrip("\"'”’)]}")
    _require(core.endswith((".", "!", "?")) and not core.endswith(corpus._ABBR), "incomplete")
    for hit in re.finditer(r"""[.?!]["'”’)\]}]*\s+""", piece):
        prefix = piece[: hit.start() + 1]
        _require(
            prefix.endswith(corpus._ABBR) or re.search(r"(?:^|\s)[A-Z]\.$", prefix), "multiple_sentences"
        )


def _location(state, key, old, new):
    _require(new.startswith(old + SEP), "not_append_only")
    _require(len(new) - len(old) <= MAX_ADDED, "per_reference_limit")
    piece = new[len(old) + len(SEP) :]
    _complete(piece)
    doc = state.docs[key]
    _require(doc.get("pmid") == key, "no_abstract_record")
    abstract = doc["abstract"]
    _require(type(abstract) is str, "abstract_type")
    sentences = corpus.sentences(abstract)
    _require(sentences.count(piece) == 1, "not_unique_abstract_sentence")
    start = abstract.find(piece)
    _require(start >= 0 and start == abstract.rfind(piece), "ambiguous_offset")
    end = start + len(piece)
    _require(abstract[start:end] == piece, "non_verbatim")
    sid = f"{key}#a{sentences.index(piece)}"
    if sid in state.spans:
        sp = state.spans[sid]
        _require(
            (sp["id"], sp["key"], sp["view"], sp["section"], sp["text"])
            == (sid, key, "abstract", "Abstract", piece),
            "cached_address_conflict",
        )

    # Raw containment catches a repeated sentence inside an already submitted
    # piece too. Normalization is used only to reject duplicates, never to admit.
    def norm(s):
        return " ".join(unicodedata.normalize("NFKC", s).casefold().split())

    _require(norm(piece) not in norm(old), "duplicate_excerpt")
    return sid, start, end, piece


def _audit(state, base_row, treatment_row):
    _require(type(base_row) is type(treatment_row), "mixed_representations")
    base, after = _row(base_row), _row(treatment_row)
    if type(state) is dict:
        state = SimpleNamespace(**{k: state[k] for k in ("qid", "question", "answer", "spans", "docs")})
    linked = _cited(state)
    meta, refs = base["metadata"], base["references"]
    field = "citation" if refs and "citation" in refs[0] else "record_id"
    expected = export.render(state, meta["team_id"], meta["submission_id"], field)
    _require(_encode(expected) == _encode(base), "base_not_original_render")
    _require(len(refs) == len(after["references"]) == len(linked), "reference_count")
    additions, records = [], []
    for n, (key, positions) in enumerate(linked.items()):
        old, new = refs[n]["ref_excerpt"], after["references"][n]["ref_excerpt"]
        _require(old.strip(), "empty_reference")
        sid = start = end = None
        if old != new:
            sid, start, end, piece = _location(state, key, old, new)
            additions.append(SEP + piece)
            expected["references"][n]["ref_excerpt"] = old + SEP + piece
        records.append(
            dict(
                reference_id=str(n + 1),
                key=key,
                positions=positions,
                sid=sid,
                start=start,
                end=end,
                added_chars=len(new) - len(old),
                old_sha256=_sha(old.encode()),
                new_sha256=_sha(new.encode()),
            )
        )
    base_bytes, new_bytes = _encode(base), _encode(after)
    _require(_encode(expected) == new_bytes, "other_change")
    raw = type(base_row) is bytes
    _wire(base_row if raw else base_bytes, treatment_row if raw else new_bytes, additions)
    return dict(
        changed=len(additions),
        added_chars=sum(map(len, additions)),
        references=records,
        base_sha256=_sha(base_bytes),
        row_sha256=_sha(new_bytes),
        byte_check="original_utf8" if raw else "ordered_compact_utf8",
        semantic_verified=False,
        official_limits_verified=False,
    )


def audit(state, base_row, treatment_row):
    """Return a structural receipt or raise ValueError. Never mutate either row or state.

    Both rows must be ordered dicts, or both exact UTF-8 JSONL bytes (LF optional).
    Dicts cannot prove original transport spelling. Pass bytes to check it too.
    The State and original team/submission IDs are externally trusted anchors.
    """
    try:
        return _audit(state, base_row, treatment_row)
    except (
        AttributeError,
        KeyError,
        TypeError,
        IndexError,
        UnicodeError,
        RecursionError,
        json.JSONDecodeError,
    ):
        raise ValueError("invalid_structure") from None
