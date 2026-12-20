"""Small, synthetic W14-style traces. No models, identifiers or archived data needed."""
from copy import deepcopy
from unittest import TestCase

from scripts.p2_checkpoint import anchor_ids, extract


def trace():
    one = dict(text="First observation.", spans=["31#a", "31#t"])
    two = dict(text="Second observation.", spans=["31#b"])
    candidates = {"C1": one, "C2": two}
    facets = [dict(part="Findings", ids=["C1", "C2"])]
    events = []

    def add(stage, **fields):
        events.append(dict(stage=stage, seconds=0, usage=None, **fields))

    for row in candidates.values():
        add("study_check", accepted=True, candidate=deepcopy(row))
    add("study_merge", answer=[one])
    add("scope_selection", papers=["31"])
    add("scope_review", response=dict(facets=facets))
    add("scope_pool", candidates=candidates, eligible=["C1", "C2"], facets=facets, new_reports=["31"])
    add("scope_pick", response=dict(ids=["C1", "C2"]))
    violations = [dict(id=k, reason="out of scope") for k in candidates]
    add("scope_revision", response=dict(violations=violations))
    add("scope_appeal", response=dict(violations=violations[1:]))
    add("scope_merge", view="G", fallback=False, selected=["C1"], answer=[one], relation=None)
    spans = {k: dict(id=k, key="31", view="title" if k.endswith("t") else "abstract", text=text)
             for k, text in (("31#a", one["text"]), ("31#b", two["text"]), ("31#t", "Trial"))}
    doc = dict(key="31", pmid="31", title="Trial", abstract=one["text"] + " " + two["text"])
    return dict(events=events, spans=spans, docs={"31": doc}, qid="demo", question="What happened?")


class ArchiveControlTest(TestCase):
    def test_only_a_confirmed_block_excludes(self):
        t = trace()
        row = extract(t, 10)
        self.assertEqual(row["blocked"], ["C2"])
        self.assertEqual(row["anchor_ids"], ["C1"])
        self.assertEqual(row["counters"]["replayed"], 0)
        t["answer"] = [{"text": "future", "spans": ["bad"]}]
        self.assertEqual(extract(t, 10), row)

    def test_unchecked_or_reordered_span_is_never_an_anchor(self):
        t = trace()
        t["events"][0]["candidate"]["spans"].reverse()
        row = extract(t, 10)
        self.assertEqual(row["checked"], ["C2"])
        self.assertEqual(row["anchor_ids"], [None])

    def test_ambiguous_or_nonlocal_or_extra_sentences_have_no_anchor(self):
        row = extract(trace(), 10)
        row["answer"].append(dict(text="A new relation", spans=["31#a"]))
        self.assertEqual(anchor_ids(row), ["C1", None])
        row["spans"]["31#t"]["key"] = "32"
        self.assertEqual(anchor_ids(row), [None, None])
        row = extract(trace(), 10)
        row["candidates"]["C3"] = row["candidates"]["C1"]
        self.assertEqual(anchor_ids(row), [None])

    def test_tampered_pool_and_decision_fail_closed(self):
        t = trace()
        t["events"][5]["eligible"].reverse()
        with self.assertRaisesRegex(ValueError, "ordered eligibility"):
            extract(t, 10)
        t = trace()
        t["events"][-1]["selected"].append("C2")
        with self.assertRaisesRegex(ValueError, "selection after appeal"):
            extract(t, 10)
        t = trace()
        t["events"][-1]["answer"] = []
        with self.assertRaisesRegex(ValueError, "terminal merge"):
            extract(t, 10)
