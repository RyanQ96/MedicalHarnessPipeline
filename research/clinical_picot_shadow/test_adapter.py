"""Synthetic sorting machines only. Run from this directory."""
from copy import deepcopy
from dataclasses import asdict
import json
import unittest

from adapter import Arm, Binding, Estimate, Hint, body_outcome, fingerprint, project, relation


def fixture(key="paper"):
    lines = ["GEAR sorting project", "Small bins used randomly allocated red or blue gates. LOG7",
             "At one hour 4/8 red and 3/9 blue bins were full.",
             "Large bins took 20 seconds to sort without a comparator.",
             "A review found 5/8 red bins full at two hours."]
    ids = [f"{key}#{i}" for i in range(len(lines))]
    spans = {sid: dict(key=key, id=sid, text=text, view="abstract" if i else "title")
             for i, (sid, text) in enumerate(zip(ids, lines))}
    t, m, a, b, c = ids
    edges = dict(identity=[t], population=[m], intervention=[m], comparator=[m])
    event = dict(stage="study_map", key=key, name="GEAR", sources=ids, edges=edges,
                 registrations={"LOG7": [m, m]}, findings=[
                     dict(text="Small bin fullness at one and two hours.", result=[a, c],
                          context=[m, t], bindings=deepcopy(edges)),
                     dict(text=lines[3], result=[b], context=[], bindings={})])
    return event, spans, {sid: fingerprint(sp) for sid, sp in spans.items()}


def run(data, question="q"):
    event, spans, pins = data
    return project(event, spans, fingerprints=pins, question_id=question)


class Projection(unittest.TestCase):
    def test_pure_reusable_hints_not_bindings(self):
        data = fixture()
        before = deepcopy(data)
        report = run(data)
        self.assertEqual(data, before)
        self.assertEqual(report, run(data))
        self.assertEqual(report.registration_hints, (Hint("LOG7", ("paper#1",)),))
        first, second = report.results
        self.assertEqual(first.role_hints, report.role_hints)
        self.assertEqual(second.role_hints, ())
        self.assertNotEqual(first.result_id, second.result_id)
        self.assertNotEqual(first.result_id, run(data, "q2").results[0].result_id)
        for row in report.results:
            self.assertEqual(row.field("population").state, "unknown")
            self.assertEqual(row.field("study_family").state, "unknown")
            self.assertFalse(row.estimates)
        self.assertNotIn("Small bins used", json.dumps(asdict(report)))
        data[0]["edges"]["population"].clear()
        data[1]["paper#2"]["text"] = "changed"
        self.assertEqual(report, run(before))

    def test_bad_sources_and_hints(self):
        for case in ("mixed", "fake", "wrong_id", "bad_prefix", "drift", "bad_pin", "embedded",
                     "title", "context", "role", "extra_role", "registration", "duplicate", "unlisted"):
            with self.subTest(case=case), self.assertRaises(ValueError):
                data = fixture()
                e, spans, pins = data
                row = e["findings"][1]
                sp = spans["paper#3"]
                if case == "mixed":
                    sp["key"] = "other"
                    pins[sp["id"]] = fingerprint(sp)
                elif case == "fake":
                    del pins[sp["id"]]
                elif case == "wrong_id":
                    sp["id"] = "paper#999"
                    pins["paper#3"] = fingerprint(sp)
                elif case == "bad_prefix":
                    sp["id"] = "foreign#3"
                    spans[sp["id"]] = spans.pop("paper#3")
                    pins[sp["id"]] = fingerprint(sp)
                    e["sources"][3] = row["result"][0] = sp["id"]
                elif case == "drift":
                    sp["text"] += " "
                elif case == "bad_pin":
                    pins[sp["id"]] = pins["paper#2"]
                elif case == "embedded":
                    sp["fingerprint"] = "0" * 64
                elif case == "title":
                    sp["view"] = "title"
                    pins[sp["id"]] = fingerprint(sp)
                elif case == "context":
                    row["context"] = ["paper#404"]
                elif case == "role":
                    e["edges"]["conditions"] = ["paper#404"]
                elif case == "extra_role":
                    row["bindings"] = {"population": ["paper#1"]}
                elif case == "registration":
                    e["registrations"]["LOG7"] = ["paper#404"]
                elif case == "duplicate":
                    e["sources"].append(sp["id"])
                elif case == "unlisted":
                    e["sources"].remove(sp["id"])
                run(data)

    def test_failed_is_not_empty_success(self):
        data = fixture()
        data[0]["findings"] = []
        self.assertFalse(run(data).map_failed)
        data[0]["error"] = "mapper unavailable"
        self.assertTrue(run(data).map_failed)
        self.assertEqual(run(data).results, ())

    def test_explicit_inventory_and_estimate_boundaries(self):
        first, other = run(fixture()).results
        a, c = first.result_ids
        m, _ = first.context_ids
        red = Arm((Binding("label", "proposed", (m,), "red"),
                   Binding("denominator", "proposed", (a,), "8")))
        early = Estimate("early", (a,), (m,), (
            Binding("time", "verified", (a,), "one hour", "external-check-1"),
            Binding("analysis_set", "proposed", (m,), "small bins"),
            Binding("design", "proposed", (m,), "randomized"),
            Binding("p", "inapplicable", basis="count inventory")), (red,))
        late = Estimate("late", (c,), bindings=(Binding("design", "proposed", (c,), "review"),))
        annotated = first.with_details(estimates=(early, late))
        self.assertEqual(annotated.estimates[0].arms[0].field("denominator").value, "8")
        self.assertEqual(late.field("time").state, "unknown")
        self.assertEqual(early.field("p").state, "inapplicable")
        self.assertEqual(early.bias["tool_hint"], "RoB 2")
        self.assertEqual(late.bias["tool_hint"], "JBI review")
        self.assertIsNone(annotated.bias["tool_hint"])
        self.assertEqual(early.bias["status"], "unassessed")
        self.assertEqual(first.estimates, ())
        for bad in (Estimate("bad", (m,)), Estimate("bad", other.result_ids),
                    Estimate("bad", (c,), arms=(red,)),
                    Estimate("bad", (a,), bindings=(Binding("ci", "proposed", (c,), "3–4"),))):
            with self.assertRaises(ValueError):
                first.with_details(estimates=(bad,))

    def test_absence_needs_explicit_evidence_and_verification_needs_review(self):
        row = run(fixture()).results[1]
        for b in (Binding("ci", "absent"), Binding("ci", "verified", row.result_ids, "2–4"),
                  Binding("time", "proposed", ("paper#1",), "one hour")):
            with self.assertRaises(ValueError):
                row.with_details(bindings=(b,))
        absent = Binding("comparator", "absent", row.result_ids, basis="external-check-2")
        self.assertEqual(row.with_details(bindings=(absent,)).field("comparator").state, "absent")
        self.assertEqual(row.field("comparator").state, "unknown")

    def test_signals_are_scoped_not_judgements(self):
        row = run(fixture()).results[0]
        m, title = row.context_ids
        design = Binding("design", "proposed", (m,), "randomized")
        signal = Binding("randomization", "proposed", (m,), "randomly allocated gates")
        annotated = row.with_details(bindings=(design,), signals=(signal,))
        self.assertEqual(annotated.bias["signal_slots"]["randomization"], "proposed")
        self.assertEqual(annotated.bias["status"], "unassessed")
        with self.assertRaises(ValueError):
            row.with_details(signals=(signal,))
        for b in (Binding("analysis_set", "proposed", (title,), "all bins"),
                  Binding("estimate", "proposed", (m,), "8")):
            with self.assertRaises(ValueError):
                row.with_details(bindings=(b,))

    def test_bilateral_is_not_synthesis_or_independence(self):
        left, same_report = run(fixture()).results
        right = run(fixture("companion")).results[0]
        pair = relation(left, right)
        self.assertEqual(pair["proposed_compatibility"], "unresolved")
        self.assertEqual(pair["proposed_study_overlap"], "unknown")
        self.assertNotEqual(pair["left"]["result_ids"], pair["right"]["result_ids"])
        pair = relation(left, right, compatibility="compatible", study_overlap="same",
                        rationale="same gates and window; companion report")
        self.assertEqual(pair["verification"], "unassessed")
        self.assertEqual(pair["synthesis"], "unassessed")
        with self.assertRaises(ValueError):
            relation(left, same_report)
        with self.assertRaises(ValueError):
            relation(left, right, compatibility="compatible")
        with self.assertRaises(ValueError):
            relation(left, run(fixture("another"), "q2").results[0])
        body = body_outcome("q", "sorting", "fullness")
        self.assertEqual(set(body["domains"].values()), {"unassessed"})
        self.assertNotIn("grade", body)


if __name__ == "__main__":
    unittest.main()
