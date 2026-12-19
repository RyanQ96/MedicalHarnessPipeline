"""Audit archived D/A claims and final sentence screens without invoking any model.

Run from the checkout root with python -m scripts.w19_history. These lexical bins
describe the retired panel only. No runtime prompt, rule, or policy uses them.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tarfile
from types import SimpleNamespace

from medharness import claims, intervals, registry
from medharness.cli import load_config
from medharness.evaluate import digest
from scripts.w9_support import LABELS, SUPPORT, material

YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
LABEL = re.compile(r"\b(?:19|20)\d\d\s+(?:[\w-]+\.?(?:\s+|,\s*)){0,5}"
                   r"(?:stud(?:y|ies)|trials?|reports?|systematic review|meta-analysis)\b", re.I)
NAME = re.compile(r"\bIFM(?:/DFCI)?\s+2009\b", re.I)


def category(text):
    if not YEAR.search(text):
        return "none"
    if NAME.search(text):
        return "study_name"
    return "study_label" if LABEL.search(text) else "other_or_ambiguous"


def tokens(events):
    return sum(e["usage"][k] for e in events if e.get("usage") for k in ("prompt", "completion"))


def traces(week, arms):
    base = Path(f"data/w{week}")
    folder = Path(f"docs/results/w{week}")
    hashes = folder / ("traces.sha256" if week == 16 else "outputs.sha256")
    expected = {name: sig for sig, name in (r.split() for r in hashes.read_text().splitlines())}
    wanted = {f"run/{arm}/traces/W{week}_EXT_{i:02}.json" for arm in arms for i in range(1, 13)}
    with subprocess.Popen(["zstd", "-dc", base/"run-traces.tar.zst"], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
            for item in archive:
                if item.name not in wanted:
                    continue
                raw = archive.extractfile(item).read()
                if sha256(raw).hexdigest() != expected[str(base/item.name)]:
                    raise ValueError("Trace differs from frozen run")
                wanted.remove(item.name)
                yield item.name.split("/")[1], json.loads(raw)
        if proc.wait() or wanted:
            raise ValueError("Incomplete archive")


def inputs(t):
    """Recover the active draft D and later proposal A before claims.check."""
    events = t["events"]
    versions = [e["answer"] for e in events if e["stage"] in ("compose", "focus_write")
                and "changes" not in e]
    if len(versions) != 4 or any(e.get("trial_blocks") for e in events):
        raise ValueError("Unexpected generation sequence or registry enrichment")
    seen, rows = set(), {}
    state = SimpleNamespace(spans=t["spans"])
    for prefix, lines in zip("DA", versions[-2:], strict=True):
        for n, row in enumerate(lines, 1):
            excerpts = [t["spans"][sid]["text"] for sid in row["spans"]]
            text, _ = intervals.check(row["text"], excerpts, omit_unverified=True)
            revised = registry.restore_units(state, dict(row, text=text))
            key = (revised["text"], tuple(revised["spans"]))
            if key not in seen:
                rows[f"{prefix}{n}"] = revised
                seen.add(key)
    return rows


def inspect_claim(t, row, logs):
    text, refs = row["text"], row["spans"]
    reports = {t["spans"][r]["key"] for r in refs}
    years = {key: t["docs"][key]["year"] for key in sorted(reports)}
    dates = set(YEAR.findall(text))
    category_name = category(text)
    (decision,) = [e for e in logs if e["stage"] == "claim_decision"]
    result = decision["result"]
    if result and ((decision["action"] == "narrow") != (result["text"] != text)):
        raise ValueError("Recorded claim and reconstructed input disagree")
    after = set(YEAR.findall(result["text"])) if result else set()
    data = dict(kind=category_name, action=decision["action"],
                readback=int(any(e["stage"] == "readback" for e in logs)),
                tokens=tokens(logs), blind_checks=sum(e["stage"] == "check_sentence" for e in logs),
                revision_checks=sum(e["stage"] == "check_revision" for e in logs),
                retained=int(bool(after & dates)), substituted=int(bool(after - dates)),
                exact_final=int(result in t["answer"]))
    if not dates:
        return data
    data.update(years=sorted(dates), reports=years, text=text,
                revision=result["text"] if result else None)
    if category_name != "study_label":
        return data
    if len(reports) != 1:
        data.update(binding="multiple_reports")
        return data
    year = next(iter(years.values()))
    if dates != {str(year)}:
        data.update(binding="different_or_unknown")
        return data
    data.update(binding="matching_single", cited_year=int(any(
        dates.intersection(YEAR.findall(t["spans"][sid]["text"])) for sid in refs)))
    (event,) = [e for e in logs if e["stage"] == "locate_result" and e["action"] == "readback"]
    flags = event["flags"]
    data.update(flags=flags, missing=event["response"].get("missing"),
                locator_status=event["response"].get("status"),
                number=int("number" in flags), witness=event["witness"], no_witness=int(not event["witness"]))
    if event["witness"]:
        lines = [t["spans"][sid] for sid in event["witness"]]
        if claims._guard(text, lines) != flags:
            raise ValueError("Guard changed relative to the archived locator")
        # The counterfactual deletes digits only. It does not supply evidence or re-score meaning.
        other = claims._guard(YEAR.sub("", text), lines)
        data.update(guard_after=other, number_cleared=int("number" in flags and "number" not in other),
                    all_cleared=int(flags == ["number"] and not other))
    return data


def inspect_path(t, arm, support, cfg):
    events, qid = t["events"], t["qid"]
    logs = defaultdict(list)
    for e in events:
        if "sentence_id" in e:
            logs[e["sentence_id"]].append(e)
    rows = inputs(t)
    if list(rows) != [e["sentence_id"] for e in events if e["stage"] == "claim_decision"]:
        raise ValueError("Claim IDs differ")
    candidates = {k: inspect_claim(t, row, logs[k]) for k, row in rows.items()}
    final = []
    for row, code in zip(t["answer"], support["inputs"][arm][qid], strict=True):
        if digest([cfg, SUPPORT, LABELS, material(t, row)]) != code:
            raise ValueError("Stale support screen")
        final.append(dict(kind=category(row["text"]), support=support["reviews"][code]["result"]["support"],
                          contrast=int(any(e["stage"] == "contrast" and e["response"].get("text") == row["text"]
                                           for e in events))))
    return dict(qid=qid, arm=arm, tokens=tokens(events), candidates=candidates, final=final)


def totals(paths):
    counts, finals = defaultdict(Counter), defaultdict(Counter)
    for path in paths:
        for c in path["candidates"].values():
            groups = ["all", c["kind"]]
            if "binding" in c:
                groups.append(c["binding"])
            if c.get("all_cleared"):
                groups.append("matching_single_all_flags_clear")
                counts[groups[-1]]["locator_" + c["locator_status"]] += 1
            for group in groups:
                counts[group].update(n=1)
                counts[group][c["action"]] += 1
                counts[group].update({k: v for k, v in c.items() if type(v) is int})
        for r in path["final"]:
            for group in ("all", r["kind"]):
                finals[group].update(n=1, contrast=r["contrast"])
                finals[group][r["support"]] += 1
    matching = [p for p in paths if any(c.get("binding") == "matching_single" for c in p["candidates"].values())]
    return dict(paths=len(paths), questions=len({p["qid"] for p in paths}),
                matching_paths=len(matching), matching_questions=len({p["qid"] for p in matching}),
                tokens=sum(p["tokens"] for p in paths), candidates=counts, final=finals)


def main():
    cfg = load_config("configs/judge_v2.toml")["llm"]
    paths, summary = [], {}
    for week, arms in [(16, "A"), (17, "AR")]:
        support = json.loads(Path(f"docs/results/w{week}/support.json").read_bytes())
        cohort = [inspect_path(t, a, support, cfg) for a, t in traces(week, arms)]
        paths.extend(cohort)
        for a in arms:
            summary[f"W{week}{a}"] = totals([p for p in cohort if p["arm"] == a])
    summary["all"] = totals(paths)
    paths.sort(key=lambda p: (p["qid"], p["arm"]))
    notes = [
        "Counts use one entry per actual D/A claim decision. W17 A and R share the same 12 questions.",
        "Study label is a date preceding a study, report, trial or review noun. This is a lexical screen.",
        "IFM 2009 is a trial name. Separate protocol, experiment and time expressions stay in other_or_ambiguous.",
        "Matching single requires exactly one cited paper. Multiple reports receive no collective year credit.",
        "A matching publication year cannot validate a trial name, population, geography or study date.",
        "Retained/substituted concern year digits in the verified result. Exact final matches require text and citations.",
        "Counterfactuals use the fixed same-report readback witness. They do not establish semantic correctness.",
        "Candidate tokens count all usage bearing that sentence ID. These are upper bounds on direct work, not savings.",
        "Final support uses the independent screen for the full sentence, not a separate year verdict.",
    ]
    path = Path("data/w19/history.json")
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(dict(notes=notes, summary=summary, paths=paths), indent=2, ensure_ascii=False)+"\n")
    print(json.dumps(summary["all"]))


if __name__ == "__main__":
    main()
