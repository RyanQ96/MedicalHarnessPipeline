"""Regression checks for the independent trace audit."""
import unittest
from scripts.w11_audit import check_node, check_transition, check_repair, audit


class TestAudit(unittest.TestCase):
    def test_role_and_report(self):
        node = dict(key="X", sources=["s1", "s2"], name="test",
                    edges=dict(identity=["s1"]), registrations={},
                    findings=[dict(result=["s2"], context=["s1"], bindings=dict(identity=["s1"]))])
        spans = {"s1": dict(key="X", text="a test"), "s2": dict(key="X")}
        check_node(node, spans)
        node["findings"][0]["context"] = []
        with self.assertRaisesRegex(ValueError, "Dangling"):
            check_node(node, spans)
        spans["s2"]["key"] = "Y"
        with self.assertRaisesRegex(ValueError, "Mixed"):
            check_node(node, spans)

    def test_answer(self):
        initial = dict(answer=["alpha"], events=[1])
        merge = dict(stage="study_merge", selected=["F2"], options=dict(F1="alpha", F2="beta"), answer=["beta"])
        t = dict(answer=["beta"], events=[1, dict(stage="study_check", accepted=True, candidate="beta"), merge])
        check_transition(initial, t)
        t["events"][1]["accepted"] = False
        with self.assertRaisesRegex(ValueError, "Unchecked"):
            check_transition(initial, t)
        t["events"][0] = 2
        with self.assertRaisesRegex(ValueError, "prefix"):
            check_transition(initial, t)

    def test_retry(self):
        original = dict(key="X", accepted=False, result_ids=[1, 2])
        check_repair(dict(stage="study_check", key="X", result_ids=[1]), original)
        for key, ids in [("Y", [1]), ("X", [2, 3]), ("X", [])]:
            with self.assertRaises(ValueError):
                check_repair(dict(stage="study_check", key=key, result_ids=ids), original)

    def test_missing_recheck(self):
        t = dict(spans={"s": dict(key="x")}, events=[
            dict(stage="study_map", key="x", name="", sources=["s"], edges={}, registrations={}, findings=[]),
            dict(stage="report_check", key="x", accepted=False),
            dict(stage="study_repair", candidate_id="L1", key="x", submitted=True)])
        with self.assertRaisesRegex(ValueError, "Repair count"):
            audit(t)


class ReleasedEvidence(unittest.TestCase):
    def test_target_rows(self):
        import csv
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1] / "docs/results/w11"
        summary = json.loads((root / "summary.json").read_text())
        with (root / "availability.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 96)
        self.assertEqual(len({row["target"] for row in rows}), 96)
        for arm in "ABGD":
            expected = {key for q in summary["rows"] for key in q[arm]["credited"]}
            self.assertEqual({row["target"] for row in rows if row[arm] == "1"}, expected)
        counts = json.loads((root / "audit.json").read_text())["total"]
        self.assertEqual(counts["submitted"], summary["totals"]["D"]["repair_proposed"])
        self.assertEqual(counts["repair_accepted"], summary["totals"]["D"]["repair_accepted"])
        self.assertEqual(counts["maps"], summary["totals"]["D"]["mapped"])

    def test_alternate_source(self):
        from scripts.w11_losses import diagnose
        n = dict(source_pmid="A", source_span_ids=["A#a1"])
        t = dict(docs={"A": {}, "B": {}}, events=[], answer=[dict(spans=["B#a1"])])
        self.assertEqual(diagnose(t, n), "outside reread")
        t["events"].append(dict(stage="study_map", key="A", sources=["A#a1"], findings=[]))
        self.assertEqual(diagnose(t, n), "available to reader")
        t["answer"].append(dict(spans=["A#a1"]))
        self.assertEqual(diagnose(t, n), "lines in final citations")
