"""Synthetic EF4C accounting checks. The reader sees only unfiltered, non-title lines."""
import json
from unittest import TestCase
from unittest.mock import patch

from medharness.pipeline import Harness, State
from scripts import ef4c_score as score


class AccessibilityTest(TestCase):
    def setUp(self):
        docs = {k: dict(key=k, title=title, abstract=abstract) for k, title, abstract in [
            ("1", "First", "Initial line. Newly reached result."),
            ("2", "Pooled data", "Combined result."),
            ("3", "Third", "New estimate."),
            ("4", "Fourth", "Other observation.")]}
        initial = ["1#t", "1#a0"]
        spans = {sp["id"]: sp for sp in Harness.spans_of(None, docs["1"]) if sp["id"] in initial}
        self.s = State("TEST_01", "Which results?", docs=docs, spans=spans, evidence=initial)
        sources = ["1#a0", "1#a1", "2#a0", "3#a0"]
        observed = dict(name="observed", reopened=[], triggered=True, reread=["1"],
                        reranked=["2", "3"], ranking=["2", "3", "4"], sources=sources,
                        old_top2=["4", "2"], old_sources=["1#a0", "1#a1", "4#a0", "2#a0"])
        self.data = dict(question=self.s.question, initial_sources=initial, window=["1"],
                         pool=["1", "4", "2", "3"], scenarios=[observed], initial=[],
                         anchors={}, time_audit=[])
        self.trace = dict(events=[dict(stage="evidence_ids", sources=["1#a0"]),
                                  dict(stage="resolve_gap", sources=sources.copy()),
                                  dict(stage="evidence_ids", sources=["1#a0", "1#a1"]),
                                  dict(stage="pool_abstention", sources=["2#a0"]),
                                  dict(stage="evidence_ids", sources=["3#a0"])])
        groups = [["1#a0", "1#a1"], ["2#a0"], ["3#a0"], ["4#a0"], ["1#t", "1#a0"]]
        self.ref = dict(question=self.s.question, nuggets=[
            dict(id=f"n{i}", source_pmid=g[-1].split("#")[0], source_span_ids=g)
            for i, g in enumerate(groups, 1)])

    def evaluate(self):
        with patch.object(score, "checkpoint", return_value=self.s), patch.object(
                score.Path, "read_text", return_value=json.dumps({self.s.qid: {"targets": []}})):
            return score.evaluate(self.s.qid, self.data, self.trace, self.ref)

    def test_reread_and_new_reports_preserve_the_first_window(self):
        result = self.evaluate()
        self.assertEqual(result["first"], dict(direct=["1.5"], bundles=[]))
        row = result["scenarios"][0]
        self.assertEqual(row["reread"], dict(direct=["1.1", "1.5"], bundles=["1.1"]))
        self.assertEqual(row["final"], dict(direct=["1.1", "1.3", "1.5"], bundles=["1.1", "1.3"]))
        self.assertEqual(row["old"]["direct"], ["1.1", "1.4", "1.5"])
        self.assertIn("1.2", row["prefilter"]["direct"])
        self.assertEqual(row["skipped"], ["2"])
        self.assertEqual(row["incremental_by_paper"], {"1": 1, "2": 1, "3": 1})
        self.assertEqual((row["additional"], row["additional_after"]), (3, 2))

    def test_changed_recovery_order_rejected_even_with_same_union(self):
        self.trace["events"][1]["sources"].reverse()
        with self.assertRaisesRegex(ValueError, "recorded input lines"):
            self.evaluate()

    def test_changed_reader_exposure_rejected_even_with_same_recovery(self):
        self.trace["events"].pop()
        with self.assertRaisesRegex(ValueError, "recorded input lines"):
            self.evaluate()

    def test_missing_recorded_trigger_rejected(self):
        self.trace["events"].pop(1)
        with self.assertRaisesRegex(ValueError, "recorded input lines"):
            self.evaluate()
