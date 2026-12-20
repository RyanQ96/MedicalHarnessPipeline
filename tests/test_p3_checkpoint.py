"""Synthetic checks for archive order, single-paper expansion and official output."""
from copy import deepcopy
from unittest import TestCase

from scripts.p3_checkpoint import evidence, pair, render_bytes


def fixture():
    docs = {k: dict(key=k, pmid=k, title="Study " + k) for k in ("31", "72")}
    spans = {}
    records = {}
    for cid, ids in (("A", ["31#a"]), ("B", ["72#b", "72#t"]), ("C", ["31#c", "31#t"]),
                     ("D", ["31#d", "72#x"]), ("E", ["31#e", "31#c"])):
        records[cid] = dict(text="Finding " + cid, spans=ids)
        for sid in ids:
            spans[sid] = dict(key=sid.split("#")[0], view="title" if sid.endswith("t") else "abstract", text=sid)
    relation = dict(text="Comparison.", spans=["72#b", "72#t", "31#a"])
    events = dict(scope_merge=dict(relation=deepcopy(relation)),
                  contrast_check=dict(response=dict(supported=True)),
                  contrast=dict(response=dict(left="B", right="A", text="Comparison.")))
    row = dict(qid="test", question="Findings?", docs=docs, spans=spans, candidates=records,
               eligible=list(records), selected=list(records), checked=["A"], blocked=[],
               answer=[*records.values(), relation], export_metadata=dict(team_id="team", submission_id="trial"))
    return row, events


class PairTest(TestCase):
    def test_original_order_and_non_title_first_occurrence(self):
        row, events = fixture()
        row["pair"] = pair(row, events)
        self.assertEqual(row["pair"], ["B", "A"])
        original = deepcopy(row)
        self.assertEqual(evidence(row), [["72#b", "72#t"], ["31#a"]])
        left, right = evidence(row, expanded=True)
        self.assertEqual([left, right], [["72#b", "72#t"], ["31#a", "31#c", "31#e"]])
        changed = row["answer"][:-1] + [dict(row["answer"][-1], spans=left + right)]
        self.assertEqual(render_bytes(row, changed), render_bytes(row, row["answer"]))
        self.assertEqual(row, original)

    def test_no_accepted_comparison_has_no_pair(self):
        row, events = fixture()
        row["answer"].pop()
        events["scope_merge"]["relation"] = None
        row["pair"] = pair(row, events)
        self.assertIsNone(row["pair"])
        self.assertEqual(evidence(row, True), [])

    def test_endpoint_order_and_acceptance_must_match(self):
        row, events = fixture()
        events["contrast"]["response"].update(left="A", right="B")
        with self.assertRaisesRegex(ValueError, "comparison citations"):
            pair(row, events)
        row, events = fixture()
        events["contrast_check"]["response"]["supported"] = False
        with self.assertRaisesRegex(ValueError, "accepted comparison"):
            pair(row, events)
        row, events = fixture()
        row["blocked"] = ["B"]
        with self.assertRaisesRegex(ValueError, "blocked"):
            pair(row, events)

    def test_ambiguous_or_misbound_endpoint_fails(self):
        row, events = fixture()
        row["answer"].insert(2, deepcopy(row["candidates"]["B"]))
        with self.assertRaisesRegex(ValueError, "unique endpoint"):
            pair(row, events)
        row, events = fixture()
        row["docs"]["72"]["pmid"] = "31"
        with self.assertRaisesRegex(ValueError, "PMIDs"):
            pair(row, events)
