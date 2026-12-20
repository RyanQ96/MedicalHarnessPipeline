"""Offline, invented records. No fixtures, model service, index or answer key."""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from medharness import _writer_contract, export, full_writer
from medharness import report_contract as handoff
from medharness.pipeline import State, Harness


def side(**fields):
    return [dict(field=k, phrase=v) for k, v in fields.items()]


QUESTION = "Compare North original report hazard ratio and South extended follow-up acceleration factor."
SIDES = [
    side(study="North", publication="original report", statistic="hazard ratio"),
    side(study="South", publication="extended follow-up", statistic="acceleration factor"),
]


def sample():
    s = State("synthetic", QUESTION)
    for k, title, text in [
        ("101", "North original trial report", "North mortality HR 0.76."),
        ("202", "South extended follow-up", "South mortality acceleration factor was 0.76."),
    ]:
        s.docs[k] = dict(
            key=k, pmid=k, title=title, year=2019, abstract=text + " Both groups enrolled adults."
        )
        lines = list(Harness.spans_of(None, s.docs[k]))
        s.spans.update({v["id"]: v for v in lines})
        paths = [v["id"] for v in lines if v["view"] != "title"]
        assert len(paths) == 2
        row = dict(text=text, spans=paths)
        s.answer.append(row)
        s.evidence.extend(paths)
        read = dict(key=k, sources=[v["id"] for v in lines], error=None)
        check = dict(
            key=k,
            candidate=deepcopy(row),
            accepted=True,
            error=None,
            flags=[],
            response=dict(supported=True),
            result_ids=paths[:1],
        )
        if k == "101":
            s.events += [
                dict(read, stage="report_read"),
                dict(check, stage="report_check", context_ids=paths[1:]),
            ]
        else:
            s.events += [
                dict(read, stage="study_map", findings=[], edges={}),
                dict(check, stage="study_check"),
            ]
    s.events.append(dict(stage="scope_pool", candidates={}, eligible=[], facets=[]))
    return s


def first(s, slots=SIDES):
    return handoff.build(s, slots)["rows"][0]


def change(s, *, source=None, claim=None):
    if source is not None:
        s.docs["101"]["abstract"] = source + " Both groups enrolled adults."
        s.spans["101#a0"]["text"] = source
    if claim is not None:
        s.events[1]["candidate"]["text"] = s.answer[0]["text"] = claim


class Lineage(unittest.TestCase):
    def test_real_readers_with_synthetic_callbacks(self):
        from types import SimpleNamespace
        from medharness import report_reader, study_binding

        s = sample()
        llm = object()
        h = SimpleNamespace(cfg={}, llm=llm)
        item = dict(text=s.answer[0]["text"], result=[2], context=[3])
        lines = [s.spans[k] for k in s.events[0]["sources"]]
        with patch.object(
            report_reader,
            "_ask",
            side_effect=[(dict(findings=[item]), None, None), (dict(supported=True), None, None)],
        ):
            reports = report_reader.inspect_report(h, llm, s.question, lines)
        item = dict(text=s.answer[1]["text"], result=[2], context=[3])
        lines = [s.spans[k] for k in s.events[2]["sources"]]
        graph = study_binding.graph(lines, dict(findings=[item]))
        with patch.object(study_binding, "ask", return_value=(dict(supported=True), None, None)):
            check = study_binding.check(llm, graph, graph["findings"][0], s.spans, "synthetic")
        s.events = reports + [dict(stage="study_map", **graph), check]
        self.assertEqual([r["kind"] for r in handoff.build(s)["rows"]], ["bound", "bound"])

    def test_stale_address_and_edited_claim_are_not_proofs(self):
        s = sample()
        s.spans["101#a0"]["text"] = "North mortality HR 0.72."
        with self.assertRaisesRegex(ValueError, "stale"):
            handoff.project(s)

    def test_reject_post_writer_state(self):
        s = sample()
        s.events.append(dict(stage="full_writer", fallback=True))
        with self.assertRaisesRegex(ValueError, "before full_writer"):
            handoff.project(s)

    def test_empty_and_exact_late_match(self):
        s = sample()
        s.events.append(dict(stage="reconsider_verdict", accept=True, row=s.answer[0]))
        self.assertEqual(first(s)["checks"], [2])
        self.assertEqual(first(s)["late"], [6])
        s.answer = []
        self.assertEqual(handoff.build(s)["rows"], [])
        p, ids, excluded = handoff.project(s)
        self.assertEqual((p["cards"], p["sources"], ids, excluded), ([], {}, {}, []))

    def test_cli_shape_and_blind_boundary(self):
        s = sample()
        extra = dict(cost={}, verbatim_issues=[], untrusted="do not forward")
        copied = handoff.from_trace(dict(s.to_json(), **extra))
        self.assertEqual(copied, s)
        packet = handoff.build(copied)
        self.assertEqual(packet["requests"], [])
        self.assertEqual([r["links"] for r in packet["rows"]], [[], []])
        self.assertEqual(packet["rows"][0]["result"], ["101#a0"])
        self.assertEqual(packet["rows"][1]["context"], ["202#a1"])
        self.assertEqual(packet["rows"][1]["publication"]["pmid"], "202")
        self.assertNotIn(extra["untrusted"], json.dumps(packet))

    def test_trace_is_exact_and_order_sensitive(self):
        s = sample()
        s.answer[0]["spans"].reverse()
        self.assertEqual(first(s)["kind"], "unlinked")
        s = sample()
        s.answer[0]["text"] += " Revised."
        self.assertEqual(first(s)["kind"], "unlinked")
        s = sample()
        s.answer[0]["spans"].append("101#t")
        s.events.append(dict(stage="reconsider_verdict", accept=True, row=s.answer[0]))
        self.assertEqual(first(s)["kind"], "late_only")
        self.assertFalse(first(s)["links"])

    def test_claim_only_and_unattached_recheck(self):
        s = sample()
        s.events[1]["accepted"] = False
        s.events.extend(
            [
                dict(stage="claim_decision", sentence_id="X", result=s.answer[0]),
                dict(stage="recheck_link", request="North", span="101#a0"),
            ]
        )
        self.assertEqual(first(s)["kind"], "claim_only")
        self.assertFalse(first(s)["result"])

    def test_no_cross_report_card_or_unused_leak(self):
        s = sample()
        s.answer[0] = dict(text="Both groups.", spans=["101#a0", "202#a0"])
        packet = handoff.build(s)
        self.assertEqual(packet["unselected_checks"], [2])
        self.assertEqual(packet["rows"][0]["kind"], "cross_report")
        self.assertIsNone(packet["rows"][0]["card_id"])
        p, aliases, excluded = handoff.project(s)
        self.assertEqual(excluded, [1])
        self.assertEqual(p["cards"][0]["id"], "U1")
        self.assertEqual(set(aliases.values()), {"202#a0", "202#a1"})
        self.assertNotIn("North mortality", json.dumps(p))

    def test_same_roles_repeated_vs_inconsistent_roles(self):
        s = sample()
        s.events.insert(2, deepcopy(s.events[1]))
        self.assertEqual(first(s)["checks"], [2, 3])
        self.assertEqual(first(s)["kind"], "bound")
        s.events[2].update(result_ids=["101#a0", "101#a1"], context_ids=[])
        self.assertEqual(first(s)["kind"], "role_conflict")
        self.assertFalse(first(s)["links"])

    def test_no_future_or_union_of_reads(self):
        s = sample()
        s.events[0], s.events[1] = s.events[1], s.events[0]
        with self.assertRaises((KeyError, ValueError)):
            handoff.build(s)
        s = sample()
        s.events[0]["sources"] = ["101#a1"]
        s.events.insert(1, dict(s.events[0], sources=["101#a0"]))
        with self.assertRaises(ValueError):
            handoff.build(s)

    def test_crossed_or_invalid_sources_fail_closed(self):
        for defect in ("foreign", "title", "tampered", "unsupported", "duplicate"):
            with self.subTest(defect=defect):
                s = sample()
                if defect == "foreign":
                    s.events[0]["sources"].append("202#a0")
                if defect == "title":
                    s.events[1]["result_ids"] = ["101#t"]
                    s.events[1]["candidate"]["spans"][0] = "101#t"
                if defect == "tampered":
                    s.spans["101#a0"]["key"] = "202"
                if defect == "unsupported":
                    s.events[1]["response"]["supported"] = False
                if defect == "duplicate":
                    s.answer[0]["spans"].append("101#a0")
                with self.assertRaises(ValueError):
                    handoff.build(s)

    def test_shadow_hook_and_export_control(self):
        for enabled in (True, False):
            h = object.__new__(Harness)
            h.cfg = dict(report_contract=dict(shadow=True)) if enabled else {}
            s = sample()
            h.initial = lambda *args: (s, False)
            before = export.render(s, "synthetic", "dry")
            plain = full_writer.project(s)
            with patch("socket.socket", side_effect=AssertionError("network")):
                actual = h.run(s.qid, s.question)
            self.assertEqual(export.render(actual, "synthetic", "dry"), before)
            self.assertEqual(full_writer.project(actual), plain)
            self.assertEqual(actual.events[-1]["stage"] == "report_contract", enabled)
            if enabled:
                self.assertIsNone(actual.events[-1]["error"])
                json.dumps(actual.to_json())

    def test_bad_trace_does_not_change_fallback(self):
        s = sample()
        s.events[1]["flags"] = ["conflict"]
        original = deepcopy(s.answer)
        handoff.shadow(s)
        self.assertIsNone(s.events[-1]["contract"])
        self.assertEqual(s.answer, original)


class Scope(unittest.TestCase):
    def test_matching_original_and_extension_in_one_question(self):
        s = sample()
        rows = handoff.build(s, SIDES)["rows"]
        self.assertEqual([r["links"][i]["status"] for i, r in enumerate(rows)], ["aligned"] * 2)
        for i, r in enumerate(rows):
            link = r["links"][1 - i]
            self.assertEqual(link["fields"]["publication"], "incompatible")
            self.assertEqual(link["fields"]["statistic"], "incompatible")
        # Same value in both reports, only the measure distinguishes the estimates.
        self.assertEqual(rows[0]["observations"][0]["value"], rows[1]["observations"][0]["value"])
        for r in rows:
            (obs,) = r["observations"]
            frag = s.spans[obs["source"]]["text"][obs["start"] : obs["end"]]
            self.assertIn(obs["value"], frag)

    def test_same_study_different_report(self):
        s = sample()
        s.docs["101"]["title"] = "North long-term follow-up"
        link = first(s)["links"][0]
        self.assertEqual(link["fields"]["statistic"], "aligned")
        self.assertEqual(link["fields"]["publication"], "incompatible")
        self.assertEqual(link["status"], "incompatible")
        s.question = "North long-term follow-up HR"
        req = side(study="North", publication="long-term follow-up", statistic="HR")
        self.assertEqual(first(s, [req])["links"][0]["status"], "aligned")

    def test_label_and_point_must_come_from_one_result(self):
        for source, claim, expected in [
            ("North mortality acceleration factor was 0.76.", "North HR 0.76.", "incompatible"),
            ("North HR 0.76.", "North HR 0.67.", "incompatible"),
            ("North HR 0.76.", "North RR 0.76.", "incompatible"),
            ("North HR 0.76.", "North hazard ratio was 0.760.", "aligned"),
            ("North HR 0.8 (95% CI 0.76–0.93).", "North HR 0.76.", "incompatible"),
            ("North mortality was 0.76.", "North HR 0.76.", "unknown"),
            ("North HR 0.76, RR 0.72.", "North HR 0.76.", "unknown"),
            ("North HR 0.76 and at extended follow-up HR 0.91.", "North HR 0.76.", "unknown"),
            ("METHODS: North planned HR 0.76.", "North HR 0.76.", "unknown"),
        ]:
            with self.subTest(source=source, claim=claim):
                s = sample()
                change(s, source=source, claim=claim)
                self.assertEqual(first(s)["links"][0]["status"], expected)

    def test_subjects_not_lent_across_a_joint_result(self):
        s = sample()
        change(s, source="North and South pooled mortality HR 0.76.")
        self.assertEqual(first(s)["links"][0]["status"], "unknown")

    def test_ci_request_is_not_satisfied_by_the_estimate(self):
        s = sample()
        s.question = "North HR with 95% CI"
        req = side(study="North", statistic="HR with 95% CI")
        self.assertEqual(first(s, [req])["links"][0]["status"], "unknown")

    def test_no_measure_from_context(self):
        s = sample()
        change(s, source="North mortality was lower.")
        s.spans["101#a1"]["text"] = "Planned HR 0.76."
        s.docs["101"]["abstract"] = "North mortality was lower. Planned HR 0.76."
        self.assertEqual(first(s)["links"][0]["status"], "unknown")

    def test_no_year_stage_or_subject_fabrication(self):
        s = sample()
        for title in (
            "Randomized study 2019",
            "Primary endpoint after a median follow-up of 2 years",
            "Original report and extended follow-up",
        ):
            s.docs["101"]["title"] = title
            self.assertEqual(first(s)["links"][0]["status"], "unknown")
        s = sample()
        change(s, source="Other participants had HR 0.76.")
        self.assertEqual(first(s)["links"][0]["status"], "unknown")

    def test_absent_unresolved_or_ambiguous_slots(self):
        s = sample()
        with self.assertRaises(ValueError):
            first(s, [side(study="Not a question term")])
        s.question += " North"
        with self.assertRaises(ValueError):
            first(s)
        s = sample()
        extra = SIDES[0] + side(time="original")
        self.assertEqual(first(s, [extra])["links"][0]["status"], "unknown")
        self.assertEqual(first(s, [side(statistic="hazard ratio")])["links"][0]["status"], "unknown")


class Writer(unittest.TestCase):
    def test_real_wire_without_inference(self):
        s = sample()
        p, aliases, excluded = handoff.project(s, SIDES)
        original, old_aliases, old_excluded = full_writer.project(s)
        self.assertEqual(
            (aliases, excluded, p["sources"]), (old_aliases, old_excluded, original["sources"])
        )
        wire = _writer_contract.wire("write", _writer_contract.WRITE, p, _writer_contract.schema(p, "B"))
        body = json.loads(wire)
        actual = json.loads(body["messages"][1]["content"])
        for i, card in enumerate(actual["cards"]):
            side = card["provenance"]
            self.assertEqual(side["result"] + side["context"], card["source_ids"])
            self.assertEqual(side["links"][i]["status"], "aligned")
        self.assertEqual(full_writer.project(s)[0], original)

    def test_shadow_cannot_change_frozen_writer_calls_or_export(self):
        def run(enabled):
            s = sample()
            h = object.__new__(Harness)
            h.cfg = dict(
                full_writer=dict(enabled=True, order="uses_first", revision="complete_comparisons"),
                report_contract=dict(shadow=enabled),
            )
            h.initial = lambda *args: (s, False)
            calls = []

            def synthetic(cfg, tag, raw):
                calls.append(raw)
                values = [
                    dict(sentences=[dict(uses=["U1"], text="North mortality HR 0.76.")]),
                    dict(sentence1="North mortality HR 0.76."),
                    dict(sentences=[dict(index=1, supported=True, defect="")]),
                    dict(reject=[], residual_safe=True, defect=""),
                ]
                return dict(prompt=3, completion=1, finish="stop", value=values[len(calls) - 1])

            with patch.object(full_writer, "_local", side_effect=synthetic):
                actual = h.run(s.qid, s.question)
            self.assertEqual(len(calls), 4)
            self.assertFalse(s.events[-1]["fallback"])
            return calls, export.render(actual, "synthetic", "dry")

        self.assertEqual(run(False), run(True))

    def test_comparison_does_not_pool_sides(self):
        p = handoff.project(sample(), SIDES)[0]

        def check(*cards):
            return handoff.comparison(p, list(cards), ["R1", "R2"])

        good = check("U1", "U2")
        self.assertTrue(good["ready_for_review"])
        self.assertEqual(good["relation"], "unassessed")
        self.assertFalse(check("U2", "U1")["ready_for_review"])
        self.assertEqual(check("U1")["sides"][1]["reason"], "missing_side")
        with self.assertRaises(ValueError):
            check("U1", "U1")
        with self.assertRaises(ValueError):
            check("U1", "U3")

    def test_same_report_cannot_prove_independence(self):
        s = sample()
        s.answer.append(deepcopy(s.answer[0]))
        p = handoff.project(s, [SIDES[0], SIDES[0]])[0]
        pair = handoff.comparison(p, ["U1", "U3"], ["R1", "R2"])
        self.assertFalse(pair["different_reports"])
        self.assertFalse(pair["ready_for_review"])


if __name__ == "__main__":
    unittest.main()
