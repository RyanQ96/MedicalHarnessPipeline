"""Blind a fixed P5.M panel offline. Only distribute the individual reader files."""

from pathlib import Path
import secrets

from scripts import p5_blind as blind


_FIELDS = ("record_id", "title", "year", "text")


def _project(answer):
    """Recode citations in first-use order within this answer's own source pool."""
    blind.require(type(answer) is dict and set(answer) == {"sentences", "sources"}
                  and type(answer["sentences"]) is list and type(answer["sources"]) is dict,
                  "Expected sentences and a local source dictionary")
    pool = answer["sources"]
    names, sources, sentences = {}, {}, []
    for row in answer["sentences"]:
        blind.require(type(row) is dict and set(row) == {"text", "source_ids"}
                      and type(row["source_ids"]) is list, "Malformed sentence")
        ids = []
        for sid in row["source_ids"]:
            blind.require(blind.valid_id(sid) and sid in pool, "Unresolved local citation")
            if sid not in names:
                source = pool[sid]
                blind.require(type(source) is dict and source.keys() >= set(_FIELDS),
                              "Incomplete cited source")
                names[sid] = f"R{len(names) + 1}"
                sources[names[sid]] = {field: source[field] for field in _FIELDS}
            ids.append(names[sid])
        sentences.append(dict(text=row["text"], source_ids=ids))
    projected = dict(sentences=sentences, sources=sources)
    # Validate before deduplication, even for an answer that aliases another arm.
    return blind.visible(dict(answer_id="pending", **projected)), projected


def _panel(items):
    blind.require(type(items) is list and items, "Empty panel")
    panel, seen = [], set()
    labels = None
    for item in items:
        blind.require(type(item) is dict and set(item) == {"question", "arms"}
                      and blind.string(item["question"]), "Question schema")
        question, arms = item["question"], item["arms"]
        blind.require(question not in seen, "Duplicate question")
        seen.add(question)
        blind.require(type(arms) is dict and arms and all(map(blind.valid_id, arms)), "Arm labels")
        if labels is None:
            labels = set(arms)
        blind.require(set(arms) == labels, "Inconsistent arm membership")
        answers, lookup = {}, {}
        for label, answer in arms.items():
            fingerprint, projection = _project(answer)
            lookup[label] = fingerprint
            answers.setdefault(fingerprint, projection)
        panel.append((question, answers, lookup))
    return panel


def _reader(panel, used):
    def mask():
        opaque = secrets.token_hex(12)
        blind.require(opaque not in used, "Mask collision")
        used.add(opaque)
        return opaque

    rng = secrets.SystemRandom()
    records, keys = [], []
    for question, by_hash, lookup in panel:
        names = {fingerprint: mask() for fingerprint in by_hash}
        answers = [dict(answer_id=names[k], **answer) for k, answer in by_hash.items()]
        rng.shuffle(answers)
        records.append(dict(item_id=mask(), question=question, answers=answers))
        keys.append(dict(question_sha256=blind.qhash(question),
                         arms={label: names[k] for label, k in lookup.items()}))
    rng.shuffle(records)
    return records, keys


def make(items, root):
    """Write readers/{r1,r2}.jsonl and sealed/{r1,r2}.jsonl, returning SHA-256 lists.

    The sealed hashes, in r1/r2 order, are phase-one crosswalk commitments.
    Labels and question hashes only appear in sealed files. Supply all arm labels
    on every question, including explicit empty responses where applicable.
    """
    panel = _panel(items)
    root = Path(root)
    groups = ("readers", "sealed")
    for name in groups:
        path = root / name
        if path.is_symlink() or (path.exists() and (not path.is_dir() or any(path.iterdir()))):
            raise FileExistsError(f"Fresh {name} directory required")
    paths = {name: [] for name in groups}
    used = set()
    for side in blind.READERS:
        for name, rows in zip(groups, _reader(panel, used), strict=True):
            path = root / name / f"{side}.jsonl"
            blind.write(path, "".join(blind.line(row) + "\n" for row in rows).encode())
            paths[name].append(path)
    return {name: blind.file_hashes(files) for name, files in paths.items()}
