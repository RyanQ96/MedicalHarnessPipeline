"""Official Task 2 submission rows (shape of PM_PMC_Task2_Sample_Submission) + pre-submission checks.

One reference per cited article; its ref_excerpt is the cited source sentences joined by " ... ",
so every excerpt piece is a verbatim substring of the article's title/abstract/full-text passage.
"""
from . import pilot


def record_id(doc):
    ids = []
    if doc.get("pmid"):
        ids.append(f"PMID: {doc['pmid']}")
    if doc.get("pmcid"):
        ids.append(f"PMCID: {doc['pmcid']}")
    return ", ".join(ids)


def citation(doc):
    au = doc.get("authors") or []
    authors = ", ".join(au[:3]) + (", et al" if len(au) > 3 else "")
    parts = [authors, (doc.get("title") or "").rstrip("."), doc.get("journal"), str(doc.get("year") or "")]
    return ". ".join(p for p in parts if p) + f". {record_id(doc)}."


def _with_marker(text, nums):
    marker = f"[{', '.join(nums)}]"
    return f"{text[:-1]} {marker}." if text.endswith(".") else f"{text} {marker}"


def render(s, team_id, submission_id, citation_field="record_id"):
    refs = {}  # article key -> reference number (order of first citation)
    entries, body = [], []
    for i, a in enumerate(s.answer, 1):
        nums = []
        for sid in a["spans"]:
            num = refs.setdefault(s.spans[sid]["key"], str(len(refs) + 1))
            if num not in nums:
                nums.append(num)
        entries.append({f"sentence{i}": {"text": a["text"], "supported_citations": nums}})
        body.append(_with_marker(a["text"], nums))
    references, lines = [], []
    for key, num in refs.items():
        cited = dict.fromkeys(sid for a in s.answer for sid in a["spans"] if s.spans[sid]["key"] == key)
        doc = s.docs[key]
        references.append({"reference_id": num, "ref_excerpt": " ... ".join(s.spans[sid]["text"] for sid in cited),
                           citation_field: record_id(doc)})
        lines.append(f"[{num}] {citation(doc)}")
    response = " ".join(body) + ("\nReferences\n" + "\n".join(lines) if lines else "")
    return dict(metadata=dict(team_id=team_id, submission_id=submission_id, info_need_id=s.qid, info_need=s.question),
                response_str=response, sentences=entries, references=references)


def empty_row(qid, question, team_id, submission_id):
    return dict(metadata=dict(team_id=team_id, submission_id=submission_id, info_need_id=qid, info_need=question),
                response_str="", sentences=[], references=[])


def verbatim_issues(s):
    """Excerpt pieces that are not substrings of their article's stored text (should never happen)."""
    bad = []
    for a in s.answer:
        for sid in a["spans"]:
            sp, doc = s.spans[sid], s.docs[s.spans[sid]["key"]]
            source = " ".join([doc.get("title") or "", doc.get("abstract") or ""] +
                              [p["text"] for p in doc.get("passages", {}).values()])
            if sp["text"] not in source:
                bad.append(sid)
    return bad


def audit(rows):
    return pilot.audit(rows)
