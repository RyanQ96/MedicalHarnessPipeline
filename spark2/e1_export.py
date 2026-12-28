"""Normalize frozen SPARK final exports and explicit gold for offline readers.

Accept the native renderers' exact body and numbered bibliography. No corpus,
trace, demo lookup, inferred authors, or automatic title detection. The label
is the complete printed citation excluding its index, for identity only.
"""

import re


def _require(valid, message):
    if not valid:
        raise ValueError(message)


def _text(value, field):
    _require(isinstance(value, str) and value.strip(), f"missing or invalid {field}")
    return value


def _list(value, field):
    _require(isinstance(value, list), f"expected list for {field}")
    return value


def _id(value, field):
    if type(value) is int:
        return str(value)
    value = _text(value, field)
    _require(value == value.strip(), f"padded {field}")
    return value


def _number(value):
    key = _id(value, "reference number")
    _require(re.fullmatch(r"[1-9][0-9]*", key), "invalid reference number")
    return key


def _targets(gold):
    facts = {}
    for nugget in _list(gold["nuggets"], "nuggets"):
        key = _id(nugget["id"], "nugget ID")
        _require(key not in facts, f"duplicate nugget {key}")
        text = _text(nugget["text"], "nugget text")
        required = nugget.get("key_elements")
        if required is not None:
            for element in _list(required, "key_elements"):
                text += "\nRequired: " + _text(element, "key element")
        facts[key] = text
    _require(facts, "no reference facts")
    seen = set()
    conflicts = []
    for event in _list(gold.get("conflicts", []), "conflicts"):
        if isinstance(event, dict):
            if "id" in event:
                key = _id(event["id"], "conflict ID")
                _require(key not in seen, f"duplicate conflict {key}")
                seen.add(key)
            text = _text(event["text"], "conflict text")
            if "left" in event or "right" in event:
                a, b = (_id(event[k], "conflict side") for k in ("left", "right"))
                _require(a != b and {a, b} <= facts.keys(), "invalid conflict sides")
                text += f" [facts {a} and {b}]"
        else:
            text = _text(event, "conflict text")
        _require(text not in conflicts, "duplicate conflict text")
        conflicts.append(text)
    return facts, conflicts


def _response(row, title_first):
    body, divider, bibliography = row["response_str"].partition("\nReferences\n")
    _require(divider and bibliography, "missing numbered bibliography")
    labels = {}
    for line in bibliography.splitlines():
        match = re.fullmatch(r"\[([1-9][0-9]*)\] (.+)", line)
        _require(match, "malformed bibliography line")
        key, label = match.groups()
        _require(key not in labels, f"duplicate bibliography index {key}")
        labels[key] = label

    references, records = {}, set()
    for ref in _list(row["references"], "references"):
        key = _number(ref["reference_id"])
        _require(
            key not in references and key in labels, f"duplicate or unprinted ref {key}"
        )
        rid = _text(
            ref.get("record_id") or ref.get("citation"), "record_id or citation"
        )
        _require(
            not ref.get("citation") or ref["citation"] == rid, "conflicting record IDs"
        )
        label = labels[key]
        _require(
            label == rid + "." or label.endswith(". " + rid + "."),
            f"record mismatch {key}",
        )
        _require(rid not in records, f"duplicate record ID for {key}")
        records.add(rid)
        title, excerpt = "", _text(ref["ref_excerpt"], "excerpt")
        if title_first:
            title, sep, excerpt = excerpt.partition(" ... ")
            _require(
                sep and title.strip() and excerpt.strip(),
                f"missing title or evidence {key}",
            )
            # Titleless papers can also have multiple excerpt pieces.
            _require(
                title.rstrip(".") + ". " in label and title + sep not in label,
                f"title absent or ambiguous in bibliography {key}",
            )
        references[key] = dict(label=label, title=title, excerpt=excerpt)
    _require(references.keys() == labels.keys(), "unbound bibliography entry")

    sentences, printed, cited = [], [], set()
    for i, entry in enumerate(_list(row["sentences"], "sentences"), 1):
        _require(set(entry) == {f"sentence{i}"}, f"unexpected sentence index {i}")
        sentence = entry[f"sentence{i}"]
        text = _text(sentence["text"], "sentence text")
        refs = [_number(x) for x in _list(sentence["supported_citations"], "citations")]
        _require(
            refs and len(set(refs)) == len(refs),
            f"missing or duplicate citation in {i}",
        )
        _require(set(refs) <= references.keys(), f"dangling citation in {i}")
        cited.update(refs)
        marker = "[" + ", ".join(refs) + "]"
        printed.append(
            f"{text[:-1]} {marker}." if text.endswith(".") else f"{text} {marker}"
        )
        sentences.append(dict(text=text, refs=refs))
    _require(
        sentences and body == " ".join(printed),
        "response body differs from sentence records",
    )
    _require(cited == references.keys(), "uncited reference")
    return sentences, references


def build(answers, gold, *, title_first=False):
    """Return canonical packets by ID. Both decoded JSONL lists must match exactly.

    Use title_first=True only for batches known to start every excerpt with
    the title. The default preserves the entire excerpt. Invalid pairs raise
    ValueError, so the caller cannot silently score a subset.
    """
    _require(type(title_first) is bool, "title_first must be boolean")
    targets, packets = {}, {}
    try:
        for target in _list(gold, "gold"):
            qid = _id(target.get("qid", target.get("info_need_id")), "gold question ID")
            if "info_need_id" in target and "qid" in target:
                _require(
                    _id(target["info_need_id"], "info_need_id") == qid,
                    "gold ID mismatch",
                )
            _require(qid not in targets, f"duplicate gold {qid}")
            targets[qid] = target
        _require(targets, "empty gold")
        for row in _list(answers, "answers"):
            meta = row["metadata"]
            qid = _id(meta["info_need_id"], "answer question ID")
            _require(
                qid in targets and qid not in packets,
                f"unknown or duplicate answer {qid}",
            )
            question = _text(meta["info_need"], "question")
            target = targets[qid]
            for field in ("question", "info_need"):
                _require(
                    target.get(field, question) == question, f"question mismatch {qid}"
                )
            facts, conflicts = _targets(target)
            sentences, references = _response(row, title_first)
            packets[qid] = dict(
                question=question,
                sentences=sentences,
                references=references,
                facts=facts,
                conflicts=conflicts,
            )
        _require(targets.keys() == packets.keys(), "missing answer(s)")
    except (TypeError, KeyError, AttributeError) as exc:
        raise ValueError(f"malformed export or gold: {exc}") from exc
    return packets
