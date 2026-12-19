"""Recover complete study answers and quotations for W8–W18, without scores.

Use build() for the study catalogue and checks() for W15 test assertions.
The W8 gold file is versioned. Its generated answers live in the private run
archive. W9–W18 use only the repository's frozen notebooks and replay logs.
"""

import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "docs/results"
W8 = ROOT / "data/w8"
ARMS = {
    8: {
        "G100": "Graph",
        "G55": "Compressed graph",
        "S100": "Study map",
        "S55": "Compressed study map",
    },
    9: {
        "A": "W8 compressed study map",
        "B": "Same-report context",
        "R": "Primary reports",
        "C": "Balanced compression",
        "D": "Combined",
    },
    10: {
        "A": "W8 compressed study map",
        "W": "W9 combined",
        "B": "Reread and reconcile",
        "D": "Relevance-based replacements",
    },
    11: {
        "A": "W10 combined",
        "B": "Supplement named trials",
        "G": "Report graph",
        "D": "Report graph with correction",
    },
    12: {
        "A": "W11 control",
        "R": "Raw excerpts",
        "F": "Flat second read",
        "T": "Study table",
        "G": "Linked graph",
    },
    13: {
        "A": "W12 candidate",
        "B": "S1 with up to two steps",
        "V": "Static pair audit",
        "C": "One late step",
        "D": "Up to two late steps",
        "E": "Up to four late steps",
    },
    14: {
        "A": "W12 candidate",
        **{
            f"{code}{n}": f"{name} · {n} extra " + ("step" if n == 1 else "steps")
            for code, name in [
                ("B", "Fixed evidence"),
                ("C", "Fixed evidence with memory"),
                ("D", "Matched retrieval"),
                ("E", "S1 with memory"),
            ]
            for n in (1, 2)
        },
    },
    16: {
        "A": "Frozen baseline",
        "R": "Raw lines",
        "B": "Study table",
        "C": "Late graph",
        "D": "Graph with planning",
    },
    17: {
        "A": "Frozen baseline",
        "C": "Late graph",
        "D": "Graph with planning",
        "R": "Early graph",
        "B": "Early graph with cross-paper audit",
    },
}


def _read(p):
    return json.loads(p.read_bytes())


def _lines(p):
    return [json.loads(s) for s in p.read_text().splitlines() if s.strip()]


def _check(test, key):
    if not test:
        raise ValueError(f"Inconsistent archived material for {key}")


def _record(w, g):
    titles = {r["source_pmid"]: r["source_title"] for r in g["sources"]}
    targets = []
    for t in g["nuggets"]:
        # A single archived quote can span several numbered lines. Keep the
        # quote together rather than guessing how to split its text.
        ref = dict(
            id=", ".join(t["source_span_ids"]),
            text=t["source_span"],
            title=titles[t["source_pmid"]],
        )
        targets.append(dict(text=t["text"], refs=[ref]))
    _check(len(targets) == 4, g["qid"])
    return dict(
        id=g["qid"],
        cohort=f"W{w}",
        origin=f"Project-authored W{w} question from {len(titles)} PubMed reports. "
        "The reference targets are provisional.",
        question=g["question"],
        targets=targets,
        answers=[],
    )


def _answer(record, w, label, sentences, note=""):
    result = dict(round=f"W{w}", name=label, sentences=sentences)
    if not sentences:
        note = (note + " The recorded answer was empty.").strip()
    if note:
        result["note"] = note
    record["answers"].append(result)


def _sentences(rows, sources):
    return [
        dict(
            text=r["text"],
            refs=[
                dict(id=sid, text=sources[sid]["excerpt"], title=sources[sid]["title"])
                for sid in (r["spans"] if "spans" in r else r["refs"])
            ],
        )
        for r in rows
    ]


def _notebook(w):
    if w <= 11:
        return _read(ROOT / f"docs/dashboard/src/w{w}.json")
    return _read(RESULTS / f"w{w}" / (f"w{w}.json" if w < 15 else "notebook.json"))


def _w8_rechecks():
    """Stream W8 post-hoc traces from the existing archive without extracting files."""
    archive = W8 / "rechecks.tar.zst"
    if not archive.is_file():
        for name in ("posthoc", "rescue"):
            for p in sorted((W8 / name).glob("*/traces/W8_HOLDOUT_*.json")):
                yield p.relative_to(W8), _read(p)
        return
    hashes = {
        name: digest
        for digest, name in (
            line.split() for line in (W8 / "rechecks.sha256").read_text().splitlines()
        )
    }
    with subprocess.Popen(
        ["zstd", "-q", "-dc", archive], stdout=subprocess.PIPE
    ) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            for item in tar:
                if item.isfile() and Path(item.name).name.startswith("W8_HOLDOUT_"):
                    raw = tar.extractfile(item).read()
                    _check(sha256(raw).hexdigest() == hashes[item.name], item.name)
                    yield Path(item.name), json.loads(raw)
        proc.stdout.read()
        _check(proc.wait() == 0, archive)


def _w8(records):
    def primary():
        for p in sorted((W8 / "holdout").glob("*/traces/W8_HOLDOUT_*.json")):
            yield p.relative_to(W8), _read(p)

    names = {
        "holdout": "Frozen comparison",
        "posthoc": "Post-hoc check",
        "rescue": "Citation recovery",
    }
    retrieved = {}
    for stream in (primary(), _w8_rechecks()):
        for path, trace in stream:
            stage, arm = path.parts[:2]
            qid = trace["qid"]
            _check(
                path.stem == qid and trace["question"] == records[qid]["question"], path
            )
            sentences = []
            for row in trace["answer"]:
                refs = []
                for sid in row["spans"]:
                    span = trace["spans"][sid]
                    refs.append(
                        dict(
                            id=sid,
                            text=span["text"],
                            title=trace["docs"][span["key"]]["title"],
                        )
                    )
                sentences.append(dict(text=row["text"], refs=refs))
            retrieved[stage, arm, qid] = sentences
    for stage, label in names.items():
        for arm, method in ARMS[8].items():
            export = W8 / stage / arm / "answers.jsonl"
            saved = (
                {a["metadata"]["info_need_id"]: a for a in _lines(export)}
                if export.exists()
                else {}
            )
            for qid, r in records.items():
                rows = retrieved.get((stage, arm, qid))
                if rows is None:
                    r["note"] = (
                        "Some W8 answers require the archived W8 traces. Missing answers have been omitted."
                    )
                    continue
                if saved:
                    _check(
                        [
                            next(iter(s.values()))["text"]
                            for s in saved[qid]["sentences"]
                        ]
                        == [s["text"] for s in rows],
                        export,
                    )
                _answer(r, 8, f"{arm} · {method} · {label}", rows)


def _replay(records):
    """The W15 replay saved actions shared across selectors. The only allowed edit was append."""
    folder = RESULTS / "w15"
    limits = _read(folder / "limits.json")
    selectors = {
        "check": "Recheck only",
        "write": "Rewrite only",
        "rule": "Rule",
        "model": "Model",
    }
    with (folder / "paired.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    table = {(r["question"], r["base"], r["stage"], r["selector"]): r for r in rows}
    _check(len(table) == len(rows) == len(records) * 24, "W15 selector count")
    for qid, record in records.items():
        original = {
            a["name"].split(" · ")[0]: a["sentences"] for a in record["answers"]
        }
        for base in ("A", "B2", "C1"):
            filename = f"{base}-{qid}.json"
            log = _read(folder / "replay" / filename)
            _check((log["base"], log["id"]) == (base, qid), filename)
            for stage in ("linked", "confirmed"):
                for selector, label in selectors.items():
                    stat = table[qid, base, stage, selector]
                    action = stat["action"]
                    src = log["actions"][action]["additions"]
                    retained = limits[filename][action]["keep"]
                    additional = []
                    for item, keep in zip(src, retained, strict=True):
                        if stage == "confirmed" and not keep:
                            continue
                        row, audit = item["row"], item["audit"]
                        _check(
                            row["text"] == audit["sentence"]
                            and set(audit["excerpts"]) == {"r1"},
                            filename,
                        )
                        refs = [
                            dict(id=sid, text=text)
                            for sid, text in zip(
                                row["spans"], audit["excerpts"]["r1"], strict=True
                            )
                        ]
                        additional.append(dict(text=row["text"], refs=refs))
                    _check(len(additional) == int(stat["added"]), filename)
                    description = (
                        f"Reconstructed from W14 {base} and {len(additional)} appended "
                        "sentence(s)."
                        if additional
                        else f"W14 {base} unchanged."
                    )
                    description += " Selectors reuse the saved outcome of each action."
                    _answer(
                        record,
                        15,
                        f"{base} · {label} · {stage}",
                        original[base] + additional,
                        description,
                    )


def _extra_w16(records, notebook):
    for dev in notebook["dev"]:
        qid = "W14_EXT_" + dev["id"][1:].zfill(2)
        record = records[qid]
        previous = next(
            a
            for a in record["answers"]
            if a["round"] == "W14" and a["name"].startswith("B2 ·")
        )
        _check(
            record["question"] == dev["question"]
            and _sentences(dev["old"], dev["refs"]) == previous["sentences"],
            qid,
        )
        _answer(
            record,
            16,
            "Development replay · W14 B2",
            _sentences(dev["new"], dev["refs"]),
            "Reused a W14 question for diagnosis outside the W16 cohort.",
        )
    refs = {
        q["id"]: {
            sid: ref for a in q["arms"].values() for sid, ref in a["refs"].items()
        }
        for q in notebook["questions"]
    }
    repeats = _read(RESULTS / "w16/repeat.json")
    _check(
        {(r["qid"], r["arm"], r["repeat"]) for r in repeats}
        == {(q, arm, n) for q in refs for arm in ("C", "D") for n in (1, 2)}
        and len(repeats) == 48,
        "W16 repeats",
    )
    for rep in repeats:
        qid = rep["qid"]
        _answer(
            records[qid],
            16,
            f"{rep['arm']} · Editing repeat {rep['repeat']}",
            _sentences(rep["answer"], refs[qid]),
            "Post-hoc replay of the editing step on the same frozen baseline.",
        )


def draft_answers():
    """Keep W17 authorship separate from the W18 answer generation round."""
    if __package__:
        from . import drafts
    else:
        import drafts

    for question, _ in drafts.questions():
        row = dict(answers=[])
        for arm, label in drafts.ARMS.items():
            state = question["arms"][arm]
            _answer(
                row,
                18,
                f"{arm} · {label}",
                _sentences(state["answer"], state["refs"]),
                "W18 resumed from archived W17 drafts and reran the later steps.",
            )
        yield question["id"], row["answers"]


def build():
    records = {}
    for w in ARMS:
        stem = "holdout" if w == 8 else "extension"
        gold = _lines(ROOT / f"eval/w{w}_{stem}_gold.jsonl")
        cohort = {g["qid"]: _record(w, g) for g in gold}
        _check(len(cohort) == len(gold) and not records.keys() & cohort.keys(), w)
        if w == 8:
            _w8(cohort)
        else:
            notebook = _notebook(w)
            for g, q in zip(gold, notebook["questions"], strict=True):
                qid = g["qid"]
                _check(
                    q["id"] == qid
                    and q["question"] == g["question"]
                    and q["targets"] == [n["text"] for n in g["nuggets"]]
                    and q["arms"].keys() == ARMS[w].keys(),
                    qid,
                )
                for arm, name in ARMS[w].items():
                    state = q["arms"][arm]
                    _answer(
                        cohort[qid],
                        w,
                        f"{arm} · {name}",
                        _sentences(state["answer"], state["refs"]),
                    )
        records.update(cohort)
        if w == 14:
            _replay(cohort)
        if w == 16:
            _extra_w16(records, notebook)
    for qid, answers in draft_answers():
        records[qid]["answers"].extend(answers)
    return list(records.values())


def checks():
    """Separate W15 component tests. These are candidate claims, never gold answers."""
    result = []
    for stage in ("transfer", "confirm"):
        questions = {}
        for row in _lines(RESULTS / f"w15/{stage}/items.jsonl"):
            key = row["question"]
            if key not in questions:
                questions[key] = dict(
                    id=f"W15_{stage.upper()}_{len(questions)+1:02}",
                    cohort="W15 checks",
                    origin="Project-authored verifier test.",
                    question=key,
                    targets=[],
                    answers=[],
                    note="Synthetic test claims may be intentionally wrong or outside the question. "
                    "No reference answer was supplied. Review the quoted paper independently.",
                )
            refs = [
                dict(id=row["pmid"], text=txt, title=row["title"])
                for txt in row["excerpts"]
            ]
            _answer(
                questions[key],
                15,
                f"{stage.title()} · Test claim {row['id']} · May be wrong",
                [dict(text=row["claim"], refs=refs)],
            )
        result.extend(questions.values())
    return result


def components():
    """Strip support and coverage labels from the W19 reading copy."""
    if __package__:
        from . import verification
    else:
        import verification

    for panel, spec in verification.PANELS.items():
        questions, _ = verification.load(panel)
        yield from _component_rows(panel, spec, questions)


def _component_rows(panel, spec, questions):
    for q in questions:
        record = dict(
            id=q["id"],
            cohort=f"W{panel}",
            component=True,
            origin=f"MedHarness team question for the W{panel} verification study.",
            note=spec["design"] + " F contains the fixed input. A, M, I and P show what each verifier returned. "
            "Inputs may include unsupported details. The two local targets are unscored here. "
            "Open the citations under each claim to inspect its source.",
            question=q["question"],
            targets=[dict(text=target, refs=[]) for target in q["targets"]],
            answers=[],
        )
        for key, label in {"F": "Fixed input", **spec["arms"]}.items():
            state = q["arms"][key]
            _answer(
                record,
                panel,
                f"{key} · {label}",
                _sentences(state["answer"], state["refs"]),
                "Input shared by all four methods." if key == "F" else "Verifier output.",
            )
        yield record
