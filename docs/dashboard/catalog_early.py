"""Build the W0–W7 development archive and add missing SPARK sample runs.

The original result directories are local. The published catalogue freezes this
output for later readers. Do not scan unknown directories or import judgments.
"""

from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "eval"
COHORTS = [
    ("pilot", "W0", "Pilot", 3),
    ("wave2", "W1", "Second development set", 5),
    ("mechanism", "W1", "Mechanism set", 4),
    ("multisource", "W2", "Multiple primary studies", 4),
    ("linked", "W3", "Linked trials", 4),
]
# Explicit paths exclude judge-only controls, unissued runs and private returns.
EXPORTS = {
    "runs": " ".join(
        f"{p}-{v}"
        for p in ("s0", "s1")
        for v in (
            "0.6b-iter1",
            "0.6b-iter2",
            "0.6b-iter2b",
            "30b-iter1",
            "30b-iter2",
            "q35-iter2",
            "q35-iter3",
        )
    ),
    "data/w0": "s0-dev-pilot",
    "data/w1": "base context deep final final-seed11 focused guarded lexical live mech mechbase paired precise rank reader rescore select",
    "data/w2": """complementary dense-first draft expanded/checked expanded/incremental expanded/rewrite
                    hybrid/checked hybrid/incremental hybrid/rewrite live live-memory new/alternate new/baseline
                    new/dense new/hybrid/checked new/hybrid/incremental new/hybrid/rewrite new/primary new/trials
                    primary study/checked study/incremental study/rewrite trials""",
    "data/w3": """fresh/adaptive fresh/control fresh/draft fresh/hybrid/incremental fresh/hybrid/rewrite fresh/lite
                    fresh/proposal fresh/revised multi multi-adaptive multi-control multi-lite multi-revised original
                    original-adaptive original-control original-lite original-revised registered registry registry2
                    smoke-adaptive smoke-light smoke-registry units""",
    "data/w4": """e2e e2e-balance e2e-brief e2e-cause e2e-combined e2e-endpoint e2e-extra e2e-null e2e-specific
                    e2e-survival v10 v11demo v12 v12-balance v12-brief v12-cause v12-combined v12-endpoint
                    v12-extra v12-null v12-specific v12-survival v1demo v2 v3demo v4demo v5 v6demo v7demo v8 v9demo""",
    "data/w45/v2": "e2e v12",
    "data/oracle": " ".join(
        f"run{r}/{v}" for r in (1, 2) for v in "A Araw Arepair B B0 C D E F G".split()
    ),
    "data/astra": " ".join(
        f"eval/{v}-{m}-{s}"
        for v in "ACG"
        for m in ("model", "base1", "base2")
        for s in ("raw", "verified")
    )
    + " gap/full gap/paper gap/selection",
    "data": "w5-e2e w5-preserve",
    "data/w6": "e2e final/end_to_end final/fixed release/end_to_end release/fixed release/w4_same_gold",
    "data/w7": """A Acap Aplus Ar2 Ar3 B Bcap Bplus Br2 Br3 C C10 C12 Ccap Cplus Cr2 Cr3 D D10 D12 Dcap Dplus
                    Dr2 Dr3 graph graphcap graphplus graphr2 graphr3 raw rawr2 rawr3 table tabler2 tabler3""",
    "data/w8/demo": "G55 S100 S55",
}
# Immutable set of 201 exported answer files, hashed together with relative paths.
FINGERPRINT = "44ada5cc5a165fa754645f380011597641a6b3de6180678ba35ff1cc62fbd8f0"
POOLED = "Each cited paper carries the answer’s pooled excerpt. Multiple sentences can share the same passage list."


def _questions():
    rows = {}
    for group, wave, label, count in COHORTS:
        root = EVAL / f"dev_{group}_questions.jsonl"
        qs = [json.loads(line) for line in root.read_text().splitlines()]
        gold = (EVAL / f"dev_{group}_gold.jsonl").read_text().splitlines()
        if len(qs) != count:
            raise ValueError(f"Unexpected question count in {group}")
        for q, line in zip(qs, gold, strict=True):
            g = json.loads(line)
            qid = g["qid"]
            if (
                qid in rows
                or qid != q["info_need_id"]
                or g["question"] != q["info_need"]
            ):
                raise ValueError(qid)
            papers = {
                p["source_pmid"]: p["source_title"] for p in g.get("sources", [g])
            }
            targets = []
            for n in g["nuggets"]:
                k = n["source_pmid"]
                ref = dict(id=k, text=n["source_span"], title=papers[k])
                targets.append(dict(text=n["text"], refs=[ref]))
            rows[qid] = dict(
                id=qid,
                cohort=wave,
                origin=f"MedHarness · {wave} · {label}",
                question=g["question"],
                targets=targets,
                answers=[],
                note=g["source"].rstrip(".")
                + ". These development targets have not received expert validation.",
            )
    for line in (EVAL / "demo_questions.jsonl").read_text().splitlines():
        q = json.loads(line)
        qid = q["info_need_id"]
        rows[qid] = dict(
            id=qid,
            cohort="SPARK",
            origin="Competition sample",
            question=q["info_need"],
            targets=[],
            answers=[],
        )
    return rows


def _label(folder, run):
    if folder == "runs":
        policy, model, iteration = run.split("-")
        return (
            "Iter " + iteration[4:],
            policy.upper()
            + " · "
            + {"q35": "Qwen3.5", "30b": "Qwen 30B", "0.6b": "Qwen 0.6B"}[model],
        )
    if folder == "data/w7":
        group, suffix = re.fullmatch(r"(graph|table|raw|[ABCD])(.*)", run).groups()
        view = {
            "A": "2 or 4 papers",
            "B": "Up to 4 papers",
            "C": "Up to 8 papers",
            "D": "Adaptive 4–12 papers",
            "graph": "Graph",
            "raw": "Raw excerpts",
            "table": "Study table",
        }[group]
        version = {
            "": "first pass",
            "r2": "repeat 2",
            "r3": "repeat 3",
            "cap": "recheck, 10 sentences",
            "plus": "recheck, 12 sentences",
            "10": "strict recheck, 10 sentences",
            "12": "strict recheck, 12 sentences",
        }[suffix]
        return "W7", f"{run} · {view} · {version}"
    if folder == "data/w8/demo":
        return (
            "W8",
            run
            + " · "
            + {
                "G55": "Compressed graph",
                "S100": "Study map",
                "S55": "Compressed study map",
            }[run],
        )
    if folder == "data/oracle":
        batch, kind = run.split("/")
        label = {
            "A": "Ordinary window",
            "Araw": "Ordinary, raw",
            "Arepair": "Ordinary, repaired",
            "B": "Selected papers",
            "B0": "Sample papers only",
            "C": "Compact evidence",
            "D": "Compact evidence, raw",
            "E": "Compact evidence, repaired",
            "F": "Additional source lines",
            "G": "Expanded context",
        }[kind]
        return "Oracle", f"{kind} · {label} · run {batch[-1]}"
    if folder == "data/astra":
        if run.startswith("gap/"):
            return "Writer study", "Evidence gap · " + run.split("/")[1]
        view, model, step = run.split("/")[1].split("-")
        writer = {"model": "Astra", "base1": "Qwen, run 1", "base2": "Qwen, run 2"}[
            model
        ]
        return "Writer study", f"{view} · {writer} · {step}"
    if folder == "data/w45/v2":
        return "W4.5", f"Re-scored W4 · {run}"
    if folder == "data":
        return "W5", {"w5-e2e": "End to end", "w5-preserve": "Preserve, paired"}[run]
    label = run.replace("/", " · ").replace("_", " ").replace("-", " ")
    return folder.split("/")[1].upper(), label


def _sentences(row):
    # In the submitted format references are per paper, not individual span IDs.
    bib = dict(
        re.findall(
            r"^\[(\d+)\] (.+)$",
            row["response_str"].partition("\nReferences\n")[2],
            re.MULTILINE,
        )
    )
    refs = {}
    for ref in row["references"]:
        num, k = ref["reference_id"], ref["record_id"]
        if num in refs or not bib[num].endswith(k + ".") or not ref["ref_excerpt"]:
            raise ValueError(f"Invalid source {k}")
        refs[num] = dict(
            id=k, text=ref["ref_excerpt"], title=bib[num].removesuffix(k + ".").strip()
        )
    result = []
    for i, item in enumerate(row["sentences"], 1):
        sentence = item[f"sentence{i}"]
        ids = sentence["supported_citations"]
        if not ids or not sentence["text"]:
            raise ValueError("Missing citation or sentence")
        result.append(dict(text=sentence["text"], refs=[refs[num] for num in ids]))
    return result


def build(dashboard=None):
    """Return all development rows and only the missing runs for official questions."""
    if dashboard is None:
        html = (ROOT / "docs/dashboard/index.html").read_text()
        dashboard = json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])
    existing = {
        (v["path"], qid): v["sha"]
        for key, v in dashboard["versions"].items()
        for qid in dashboard["answers"][key]
        if qid.startswith("PMT2_")
    }
    rows = _questions()
    h = sha256()
    selected = {
        Path(folder) / run / "answers.jsonl": (folder, run)
        for folder, ids in EXPORTS.items()
        for run in ids.split()
    }
    for path, (folder, run) in sorted(selected.items()):
        raw = (ROOT / path).read_bytes()
        checksum = sha256(raw)
        h.update(str(path).encode() + b"\0" + checksum.digest())
        wave, name = _label(folder, run)
        note = POOLED
        if wave in ("Oracle", "Writer study"):
            note = (
                "Diagnostic replay. Some variants used reference-guided evidence. "
                + note
            )
        if wave == "W4.5" or run in ("rescore", "release/w4_same_gold"):
            note = "This export reuses an earlier answer for evaluation. " + note
        for line in raw.splitlines():
            row = json.loads(line)
            qid = row["metadata"]["info_need_id"]
            target = rows[qid]
            if row["metadata"]["info_need"] != target["question"]:
                raise ValueError(f"Wrong question in {path} for {qid}")
            known = existing.pop((str(path), qid), None)
            if known:
                if known != checksum.hexdigest():
                    raise ValueError(f"Stale comparison for {path}")
                continue
            answer = dict(round=wave, name=name, sentences=_sentences(row), note=note)
            target["answers"].append(answer)
            if folder == "data/w7" and run == "graph":
                target["answers"].append(
                    dict(
                        answer,
                        round="W8",
                        name="G100 · Original graph",
                        note="W8 reused the W7 Graph first pass. " + POOLED,
                    )
                )
    if existing or h.hexdigest() != FINGERPRINT:
        raise ValueError("Early answer inventory changed")
    for q in rows.values():
        pairs = {(a["round"], a["name"]) for a in q["answers"]}
        if not pairs or len(pairs) != len(q["answers"]):
            raise ValueError(f"Missing or duplicate run for {q['id']}")
    return list(rows.values())
