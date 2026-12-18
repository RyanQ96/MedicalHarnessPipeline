"""Study-aware Writer inputs. Registry mentions connect reports, never their effect estimates."""
from collections import defaultdict
import json
import re
import time

from . import registry, result_memory
from .pipeline import stems

_GUIDE = """
Study map. Every finding belongs to its own paper and quoted source. A registration shared
by papers is a lead, not proof of a common analysis. A study name or registration on a different
line must be explicitly linked before use. Check the numbered lines for all conditions. Never
transfer population, regimen, comparator, time, effect or endpoint between findings. Separate
trials, analyses and follow-up periods. A pooled estimate cannot establish period-specific
effects. Avoid claiming statistical significance without explicit support. Report null results.
For a comparison, give each study's own result with its own citations before comparing.
"""
_OUTCOME = re.compile(r"\b(?:risk|ratio|CI|p\s*[=<>]|no |not |decreas\w*|increas\w*|"
                      r"reduc\w*|unchanged|associated|observed|found|conclu\w*)\b|%", re.I)
_METHODS = re.compile(r"\b(?:randomi[zs]\w*|assigned|enrolled|eligib\w*|participants|"
                      r"follow.up|primary (?:outcome|endpoint)|placebo|inclusion)\b", re.I)
_QUALIFIER = re.compile(r"\b(?:control(?:s| group| arm)?|compar(?:ed with|ed to|ator)|versus|"
                        r"usual care|untreated|subgroups?|stratifi\w*|restricted to|only in|"
                        r"except|excluded|exclusion|dose|dosage|regimen|at baseline|methods)\b", re.I)


def _nearby_qualifiers(s, findings):
    """Keep the closest qualifying context on each side, within two lines of the same report."""
    groups = defaultdict(list)
    for sid in s.evidence:
        sp = s.spans[sid]
        if sp["view"] != "title":
            groups[sp["key"]].append(sid)
    context = set()
    for group in groups.values():
        for i, sid in enumerate(group):
            if sid not in findings:
                continue
            for neighbors in (reversed(group[max(0, i-2):i]), group[i+1:i+3]):
                for other in neighbors:
                    if other in findings:
                        break
                    text = s.spans[other]["text"]
                    if _QUALIFIER.search(text) or _METHODS.search(text):
                        context.add(other)
                        break
    return context


def study_index(s, records):
    """Make explicit edges to local study mentions. Keep unassigned findings unassigned."""
    reports, findings, refs = {}, [], defaultdict(dict)
    study_mentions = defaultdict(list)
    for i, sid in enumerate(s.evidence, 1):
        sp = s.spans[sid]
        if sp["view"] == "title":
            continue
        for code in registry._CODE.findall(sp["text"].upper()):
            refs[code].setdefault(sp["key"], f"E{i}")
    for n, (source, fields) in enumerate(records, 1):
        key = source["paper"]
        sp = s.spans[source["span"]]
        if (key != sp["key"] or source["quote"] != sp["text"][source["start"]:source["end"]]
                or any(text not in source["quote"] for text in fields.values())):
            raise ValueError("Unanchored study record")
        ref = f"R{n}"
        reports.setdefault(key, []).append(ref)
        findings.append(dict(id=ref, line=source["line"], quote=source["quote"], **fields))
        # Never infer a trial from other lines in the paper. A quote can name more than one.
        labels = set(registry._CODE.findall(source["quote"].upper()))
        if fields.get("study"):
            labels.add(fields["study"])
        for label in sorted(labels):
            study_mentions[label].append(ref)
    # No edges inferred from question text, diseases, acronyms or author overlap.
    return dict(report_findings=reports, registrations=dict(refs),
                study_mentions=dict(study_mentions), findings=findings)


def select_lines(s, memory, pinned, fraction):
    """Prefer whole results, study anchors and adjacent context. The mandatory set is a soft floor."""
    if not 0 < fraction <= 1:
        raise ValueError("Expected a fraction in (0,1]")
    spans = {k: s.spans[k] for k in s.evidence}
    if fraction == 1:
        return list(spans)
    topical = set(stems(s.question))
    queries = set(stems(" ".join(s.plan.get("facets", []))))
    weights, papers = {}, defaultdict(list)
    for sid, sp in spans.items():
        terms = set(stems(sp["text"]))
        score = 3 * len(terms & topical) + len(terms & queries)
        score += 5 * bool(memory.get(sid)) + 3 * bool(_OUTCOME.search(sp["text"]))
        score += 3 * bool(_METHODS.search(sp["text"])) + 2 * (sp["view"] == "abstract")
        weights[sid] = score / (1 + len(sp["text"]) / 600)
        if sp["view"] != "title":
            papers[sp["key"]].append(sid)
    required = set(pinned)
    for group in papers.values():
        required.add(max(group, key=weights.get))
        methods = [k for k in group if _METHODS.search(spans[k]["text"])]
        if methods:
            required.add(methods[0])
        for i, sid in enumerate(group):
            if sid in pinned:
                # Adjacent context is preferred within the same report only.
                for other in group[max(i-1, 0):i+2]:
                    weights[other] += 4
    sizes = {k: len(v["text"]) + 15 for k, v in spans.items()}
    left = int(sum(sizes.values()) * fraction) - sum(sizes[i] for i in required)
    chosen = set(required)
    seen = {(spans[i]["key"], spans[i]["text"]) for i in chosen}
    for sid in sorted(spans, key=weights.get, reverse=True):
        identity = (spans[sid]["key"], spans[sid]["text"])
        if sizes[sid] <= left and identity not in seen:
            chosen.add(sid)
            left -= sizes[sid]
            seen.add(identity)
    return [i for i in spans if i in chosen]


def writer_input(h, s):
    """Return a view, leaving the Verifier's source pool and cached extractions intact."""
    cfg = h.cfg["writer_input"]
    if h.cfg.get("result_view", {}).get("mode") != "graph" or not h.cfg["claim_verification"]["writer_memory"]:
        raise ValueError("Expected the W7 graph and Writer memory")
    memory = result_memory.prepare(h, s, s.evidence)
    start = time.time()
    balanced = cfg.get("balanced", False)
    records = result_memory.paired_records(s.evidence, memory, balanced=balanced, question=s.question)
    index = study_index(s, records)
    pinned = {source["span"] for source, _ in records}
    if balanced:
        qualifiers = _nearby_qualifiers(s, pinned)
        pinned.update(qualifiers)
    for papers in index["registrations"].values():
        pinned.update(s.evidence[int(line[1:])-1] for line in papers.values())
    fraction = cfg.get("fraction", .55 if balanced else 1.0)
    ids = select_lines(s, memory, pinned, fraction)
    study = cfg.get("study", False)
    if study:
        suffix = _GUIDE + json.dumps(index, ensure_ascii=False, separators=(",", ":"))
    else:
        suffix = result_memory._render_views(records)["graph"] if records else ""
    # Sparse line numbers stay fixed across the factorial comparison.
    def size(keys):
        return sum(len(s.spans[k]["text"]) + 15 for k in keys)

    original, chars = size(s.evidence), size(ids)
    detail = {}
    if balanced:
        target = int(original * fraction)
        detail = dict(balanced=True, target_chars=target, overhead_chars=max(0, chars - target),
                      qualifier_spans=[sid for sid in s.evidence if sid in qualifiers])
    s.log("writer_input", start, study=study, fraction=fraction, spans=ids, original_chars=original,
          chars=chars, pinned=[k for k in s.evidence if k in pinned], registry=index["registrations"],
          findings=len(records), hint_chars=len(suffix), memory=index if study else None, **detail)
    return set(ids), suffix
