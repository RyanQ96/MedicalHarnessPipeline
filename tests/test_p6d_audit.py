"""Synthetic offline P6.D observations."""

from copy import deepcopy
import json
import unittest

from scripts.p6d_audit import inspect


def source(report, section, text):
    return dict(record_id=report, section=section, view="abstract", title="Study", text=text)


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.p = dict(question="What?", selected=["F1"],
                      findings=[dict(id="F1", source_ids=["S1", "S2"], text="claim")],
                      sources=dict(S1=source("A", "Results", "A ≥ 7."), S2=source("A", "Methods", "Adults"),
                                   S3=source("B", "Results", "Other study.")))
        self.row = dict(id="F1", action="keep", result=dict(source="S1", quote="A ≥ 7."),
                        context=[dict(role="population", source="S2", quote="Adults")],
                        unknown=[], conflict=[])

    def plan(self):
        return inspect("plan", self.p, dict(rows=[self.row]))

    def test_no_final(self):
        for kind in ("plan", "write"):
            summary = inspect(kind, self.p, None)
            self.assertEqual(summary["status"], "no_final")
            self.assertFalse(summary["present"])
            self.assertIsNone(summary["serialized_bytes"])
            self.assertEqual(inspect(kind, self.p, {})["status"], "invalid")
        with self.assertRaises(ValueError):
            inspect("other", self.p, None)

    def test_order_and_quote(self):
        a = self.plan()
        self.assertEqual(a["order"][0]["fields"], list(self.row))
        self.assertEqual((a["informative"], a["context"]["valid"], a["result"]["valid"]), (1, 1, 1))
        self.assertNotIn("Adults", json.dumps(a))
        self.assertGreater(a["serialized_bytes"], a["serialized_chars"])
        self.row["result"]["quote"] = "invented"
        b = self.plan()
        self.assertEqual(b["actions"], dict(keep=1))
        self.assertEqual(b["validated_actions"], dict(unknown=1))
        self.assertEqual(b["invalid_quote"], 1)
        self.assertNotIn("invented", json.dumps(b))

    def test_wrong_study_and_methods(self):
        self.row["context"] = [dict(role="study", source="S3", quote="Other study.")]
        a = self.plan()
        self.assertFalse(a["valid"])
        self.assertEqual(a["invalid_provenance"], 1)
        self.assertEqual(a["context"]["exact"], 1)
        self.row.update(result=dict(source="S2", quote="Adults"), context=[])
        a = self.plan()
        self.assertEqual((a["unknown"], a["result"]["nonresult"]), (1, 1))
        self.row["result"]["source"] = "X"
        self.assertEqual(self.plan()["result"]["unknown_source"], 1)

    def test_no_truncation(self):
        value = dict(sentences=[dict(text="Private.", source_ids=["S1", "S1"]) for _ in range(10)])
        saved = deepcopy(value)
        a = inspect("write", self.p, value)
        self.assertTrue(a["at_10"] and a["io_valid"])
        self.assertEqual((a["duplicate_sentences"], a["duplicate_rows"], a["repeated_ids"]), (9, 9, 10))
        self.assertEqual(saved, value)
        self.assertNotIn("Private.", json.dumps(a))
        value["sentences"].append(dict(text="Private.", source_ids=["S2"]))
        b = inspect("write", self.p, value)
        self.assertTrue(b["over_10"])
        self.assertFalse(b["io_valid"])
        self.assertEqual((b["n"], b["duplicate_sentences"], b["duplicate_rows"], b["cited_unique"]),
                         (11, 10, 9, 2))

    def test_broken_writer_links(self):
        value = dict(sentences=[dict(text="A", source_ids=[]),
                                dict(text="B", source_ids=["S1", "unknown", ""])])
        a = inspect("write", self.p, value)
        self.assertEqual((a["missing_ids"], a["unknown_ids"], a["cited_unique"]), (2, 1, 1))
        self.assertFalse(a["valid"])
        self.assertTrue(a["nonempty"])
