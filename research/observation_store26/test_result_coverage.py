"""Fictional cart logs, with independent speed and noise observations."""

from copy import deepcopy
import json
import unittest

from .result_coverage import project


def row(text, *ids):
    return dict(text=text, spans=list(ids))


def finding(text, result, *context):
    return dict(text=text, result=result, context=list(context))


def window(stage, key, **data):
    return dict(stage=stage, key=key, sources=[key + s for s in "1234"], **data)


def read(key):
    return window("report_read", key)


def node(key, *items, **fields):
    return window("study_map", key, findings=list(items), **fields)


def pick(*ids):
    return dict(stage="study_pick", selected=list(ids))


def check(key, candidate, accepted, cid=None, size=1, repair=False):
    event = dict(stage="report_check", key=key, candidate=candidate, accepted=accepted,
                 result_ids=candidate["spans"][:size])
    if cid:
        event.update(stage="study_check", candidate_id=cid, repair=repair)
    else:
        event["context_ids"] = candidate["spans"][size:]
    return event


def pool(papers, candidates, eligible):
    return dict(stage="scope_pool", new_reports=papers, candidates=candidates, eligible=eligible)


def spans():
    return {k+s: dict(id=k+s, key=k, view="abstract") for k in "ABCD" for s in "1234"}


def fixture():
    speed = row("Red cart moved faster.", "A1", "A2")
    noise = row("Blue cart ran quietly.", "B1", "B3")
    turn = row("Green cart turned left.", "C2")
    slate = ["A", "D", "C", "B"]
    events = [
        window("result_memory", "A", results=[dict(span=s) for s in ["A1", "A1", "A4"]]),
        read("A"), check("A", speed, True),
        read("B"), check("B", row("Blue cart sped up.", "B2"), False),
        node("A", finding("Red cart moved faster.", ["A1"], "A2"),
             finding("Red cart rattled.", ["A1"], "A3"), finding("Red cart turned.", ["A2"]),
             edges={"conditions": ["A3"]}),
        node("B", finding("Blue cart ran quietly.", ["B1"]), finding("Blue cart skidded.", ["B2"])),
        pick("P1R2", "P2R2"),
        check("A", row("Red cart rattled.", "A1", "A3"), False, "P1R2"),
        check("B", row("Blue cart skidded.", "B2"), False, "P2R2"),
        dict(stage="scope_selection", papers=slate),
        read("C"), check("C", row("Green cart stopped.", "C1"), True),
        node("C", finding("Green cart stopped.", ["C1"]), finding("Green cart turned left.", ["C2"])),
        pick("U3R0", "U2R1"), check("B", noise, True, "U3R0"), check("C", turn, True, "U2R1"),
        dict(stage="scope_review"),
        pool(slate, dict(C1=speed, C2=noise, C3=turn, C4=row("The track was level.", "A3")),
             ["C1", "C2", "C3"]),
        dict(stage="scope_pick"), dict(stage="scope_revision"), dict(stage="scope_appeal"),
        dict(stage="scope_merge", selected=["C1", "C2"], answer=[speed, noise], fallback=False),
        dict(stage="full_writer", original=[speed, noise, turn], first_draft=[speed, noise],
             candidate=[noise, turn], final_indices=[2], admitted=[turn], fallback=False)
    ]
    return deepcopy(events), spans()


class Coverage(unittest.TestCase):
    def ok(self, events, source=None):
        output = project(events, spans() if source is None else source)
        self.assertTrue(output["ok"], output)
        self.assertEqual(json.loads(json.dumps(output, allow_nan=False)), output)
        return output

    def invalid(self, events, code, source=None):
        out = project(events, spans() if source is None else source)
        self.assertEqual(set(out), {"ok", "code", "event"})
        self.assertFalse(out["ok"])
        self.assertEqual(out["code"], code)

    def test_timeline(self):
        out = self.ok(*fixture())
        self.assertEqual(out["missing"], [])
        self.assertEqual(out["represented"], ["A", "C"])
        self.assertEqual(out["reports"]["A"]["accepted_before_u"], [3])
        self.assertTrue(out["reports"]["A"]["suppressed"])
        self.assertFalse(out["reports"]["C"]["prior"])
        self.assertFalse(out["reports"]["C"]["suppressed"])
        self.assertEqual(out["reports"]["D"]["slot"], 1)
        self.assertNotIn("map", out["reports"]["D"])
        self.assertEqual(list(out["options"]), ["P1R1", "P1R2", "P1R3", "P2R1", "P2R2",
                                               "U2R0", "U2R1", "U3R0", "U3R1"])
        self.assertEqual(out["addresses"]["C2"]["P"], [])
        self.assertEqual(out["addresses"]["B1"]["U"], ["U3R0"])
        self.assertFalse(out["options"]["P2R1"]["selected"])
        self.assertEqual(out["options"]["U3R0"]["first"], 16)
        self.assertEqual(out["findings"]["M7R1"]["context"], [])
        self.assertEqual(out["checks"]["16"]["context"], ["B3"])
        self.assertEqual(out["addresses"]["B1"]["study_accepted"], [16])
        self.assertEqual(out["addresses"]["A4"]["memory"], [1])

    def test_shared_source_and_context(self):
        out = self.ok(*fixture())
        a = out["addresses"]["A1"]
        self.assertEqual(a["memory"], [1, 1])
        self.assertEqual(a["mapped"], ["M6R1", "M6R2"])
        self.assertEqual(a["report_accepted"], [3])
        self.assertEqual(a["study_accepted"], [])
        self.assertFalse(out["checks"]["9"]["accepted"])
        self.assertEqual(out["findings"]["M6R2"]["context"], ["A3"])
        b = out["addresses"]["A2"]
        self.assertEqual(b["suppressed"], ["M6R3"])
        self.assertFalse(b["checks"])
        self.assertEqual(b["occurs"]["eligible"], ["C1"])
        self.assertFalse(b["as_result"])
        self.assertEqual(a["as_result"]["eligible"], ["C1"])
        self.assertNotIn("A3", out["addresses"])
        self.assertEqual(out["reports"]["A"]["edges"], {"conditions": ["A3"]})
        self.assertFalse(out["reports"]["B"]["roles_logged"])

    def test_scope_loss_and_independent_writer_stages(self):
        out = self.ok(*fixture())
        c = out["addresses"]["C2"]
        self.assertEqual(c["occurs"], dict(pool=["C3"], eligible=["C3"], original=[3],
                                           candidate=[2], delivered=[1]))
        self.assertEqual(out["counts"]["occurrences"]["retained"], 3)
        self.assertEqual(out["counts"]["occurrences"]["delivered"], 1)
        self.assertEqual(out["changes"]["retained"], dict(lost=["C2"], added=[]))
        self.assertEqual(out["changes"]["original"], dict(lost=[], added=["C2"]))
        self.assertEqual(out["changes"]["delivered"]["lost"], ["B1"])
        self.assertFalse(out["scope_fallback"])
        self.assertFalse(out["writer_fallback"])
        self.assertEqual(out["paths"]["delivered"]["1"]["row_checks"], [17])

    def test_path_only_and_disputed_role(self):
        events, source = fixture()
        events[-1]["original"][0] = row("Red cart changed speed.", "A1", "A2")
        events[-1]["original"][1] = dict(spans=["B1", "B3"])
        out = self.ok(events, source)
        for item in out["paths"]["original"].values():
            self.assertTrue(item["path_checks"])
        self.assertFalse(out["paths"]["original"]["1"]["row_checks"])
        self.assertNotIn("result", out["paths"]["original"]["2"])
        events.insert(3, check("A", events[2]["candidate"], True, size=2))
        item = self.ok(events)["paths"]["pool"]["C1"]
        self.assertEqual(item["row_checks"], [3, 4])
        self.assertFalse(item["roles_known"])
        self.assertNotIn("result", item)

    def test_repairs_subset_and_independent_report_retry(self):
        events = [dict(stage="skip"), read("A"), check("A", row("No skid.", "A4"), False),
                  node("A", finding("Faster.", ["A1", "A2"])), pick("P1R1"),
                  check("A", row("Faster.", "A1", "A2"), False, "P1R1", size=2),
                  dict(stage="study_repair", candidate_id="P1R1", key="A", submitted=True),
                  check("A", row("Faster on flat track.", "A2", "A3"), True, "P1R1", repair=True),
                  check("A", row("One skid.", "A4"), True, "L2", repair=True),
                  pool(["A"], {}, [])]
        out = self.ok(events)
        self.assertEqual(out["reports"]["A"]["accepted_before_u"], [8, 9])
        self.assertEqual(out["options"]["P1R1"]["first"], 6)
        self.assertEqual(out["repairs"]["P1R1"]["check"], 8)
        self.assertEqual(out["checks"]["6"]["result"], ["A1", "A2"])
        self.assertEqual(out["checks"]["8"]["context"], ["A3"])
        self.assertFalse(out["addresses"]["A1"]["study_accepted"])
        self.assertEqual(out["addresses"]["A4"]["study_accepted"], [9])
        events[7]["result_ids"] = ["A3"]
        events[7]["candidate"]["spans"] = ["A3"]
        self.invalid(events, "repair_result")

    def test_empty_initial_map_and_only_late_pick(self):
        events = [read("A"), node("A", error=True), dict(stage="scope_selection", papers=["A", "B"]),
                  read("B"), node("B", finding("Slow.", ["B1"])), pick("U1R0"),
                  check("B", row("Slow.", "B1"), False, "U1R0"), pool(["A", "B"], {}, [])]
        out = self.ok(events)
        self.assertEqual(out["errors"], [2])
        self.assertEqual(list(out["options"]), ["U1R0"])
        self.assertNotIn("P_pick", out["missing"])
        events[1].pop("error")
        events[1]["edges"] = {}
        self.assertTrue(self.ok(events)["reports"]["A"]["roles_logged"])

    def test_empty_node_shifts_p_and_no_marker(self):
        events, source = fixture()
        del events[10]
        self.assertEqual(self.ok(events)["options"]["U2R1"]["first"], 16)
        events = [read("A"), read("B"), node("A"), node("B", finding("Slow.", ["B1"])),
                  pick("P2R1"), check("B", row("Slow.", "B1"), True, "P2R1")]
        self.assertEqual(self.ok(events)["options"]["P2R1"]["first"], 6)

    def test_fallback_delivery(self):
        events, source = fixture()
        events[-2].update(selected=[], fallback=True)
        events[-1].update(first_draft=[], admitted=[], final_indices=[], fallback=True)
        out = self.ok(events, source)
        self.assertTrue(out["scope_fallback"] and out["writer_fallback"])
        self.assertEqual(out["paths"]["original"], out["paths"]["delivered"])
        self.assertNotEqual(out["paths"]["candidate"], out["paths"]["delivered"])
        self.assertEqual(out["paths"]["first_draft"], {})

    def test_missing_and_failed_stages(self):
        events, _ = fixture()
        out = self.ok(events[:7])
        self.assertIn("P_pick", out["missing"])
        self.assertIn("full_writer", out["missing"])
        self.assertNotIn("selected", out["options"]["P1R1"])
        self.assertNotIn("delivered", out["paths"])
        self.assertFalse(out["changes"])
        self.assertIn("study_check", self.ok(events[:8])["missing"])
        failed = self.ok(events[:7] + [dict(pick(), error=True)])
        self.assertEqual(failed["errors"], [8])
        self.assertNotIn("selected", failed["options"]["P1R1"])
        events[8]["error"] = True
        events[-1].pop("first_draft")
        out = self.ok(events)
        self.assertIn("first_draft", out["missing"])
        self.assertNotIn("candidate", out["changes"])
        self.assertIn(9, out["errors"])
        self.assertFalse(out["checks"]["9"]["accepted"])
        self.assertIn("scope_pool", self.ok([])["missing"])

    def test_no_guessing_on_truncation_or_empty_writer(self):
        events, _ = fixture()
        prefix = self.ok(events[:14])
        self.assertNotIn("new_reports", prefix)
        self.assertEqual(prefix["addresses"]["C2"]["U"], [])
        self.invalid(events[:17], "missing_u_slate")
        self.assertEqual(project(events[:17], spans())["event"], 15)
        events[-1].update(candidate=[], admitted=[], final_indices=[], fallback=True)
        out = self.ok(events)
        self.assertIn("candidate", out["missing"])
        self.assertNotIn("candidate", out["counts"]["occurrences"])
        self.assertNotIn("delivered", out["changes"])
        self.assertEqual(out["paths"]["delivered"], out["paths"]["original"])

    def test_independent_u_after_failed_p_with_all_text_removed(self):
        events, _ = fixture()
        events[14]["selected"].append("U3R1")
        events.insert(17, check("B", row("Blue cart skidded.", "B2"), True, "U3R1"))
        for event in events:
            for item in event.get("findings", []):
                item.pop("text")
            for field in ("candidate", "original", "first_draft", "answer", "admitted"):
                rows = event.get(field, [])
                for item in rows if isinstance(rows, list) else [rows]:
                    item.pop("text", None)
            for item in event.get("candidates", {}).values():
                item.pop("text", None)
        out = self.ok(events)
        self.assertNotIn("B", out["represented"])
        self.assertEqual(out["addresses"]["B2"]["checks"], [5, 10, 18])
        self.assertEqual(out["addresses"]["B2"]["study_accepted"], [18])
        self.assertFalse(out["checks"]["10"]["accepted"])
        self.assertTrue(out["checks"]["18"]["accepted"])
        self.assertEqual(out["paths"]["pool"]["C1"]["path_checks"], [3])
        self.assertFalse(out["paths"]["pool"]["C1"]["roles_known"])
        self.assertFalse(out["addresses"]["A1"]["as_result"])

    def test_explicit_roles_and_rejected_check(self):
        events, _ = fixture()
        events[5]["findings"][1]["bindings"] = {"conditions": ["A3"]}
        out = self.ok(events)
        self.assertEqual(out["findings"]["M6R2"]["bindings"], {"conditions": ["A3"]})
        self.assertFalse(out["checks"]["9"]["error"])
        self.assertNotIn("A3", out["addresses"])
        events[5]["findings"][1]["bindings"] = {"conditions": ["A2"]}
        self.invalid(events, "binding_path")

    def test_relation_is_its_own_path(self):
        events, _ = fixture()
        relation = row("Two carts moved.", "B1", "B3", "A1", "A2")
        events[-2]["answer"].append(relation)
        events[-2]["relation"] = relation
        out = self.ok(events)
        self.assertEqual(out["addresses"]["A1"]["occurs"]["retained"], [1, 3])
        self.assertEqual(out["addresses"]["A1"]["as_result"]["retained"], [1])
        relation["spans"].append("A4")
        self.invalid(events, "merge_relation")

    def test_closed_failures(self):
        changes = [(7, dict(selected=["P2R3"]), "unknown_selection"),
                   (14, dict(selected=["U0R0"]), "unknown_selection"),
                   (15, dict(candidate_id="U2R1"), "check_selection_order"),
                   (15, dict(result_ids=["B2"], candidate=row("Blue cart ran quietly.", "B2")), "alias_result"),
                   (8, dict(candidate=row("Red cart rattled.", "A1")), "alias_context"),
                   (8, dict(accepted=1), "invalid_accepted"),
                   (8, dict(repair="no"), "invalid_repair"),
                   (2, dict(error=True), "inconsistent_accept"),
                   (2, dict(result_ids=[]), "invalid_result"),
                   (2, dict(context_ids=[]), "check_path"),
                   (5, dict(edges={"conditions": ["B1"]}), "role_window"),
                   (5, dict(sources=["A1"]), "map_window"),
                   (18, dict(eligible=["C9"]), "unknown_eligible"),
                   (18, dict(new_reports=["B"]), "slate_mismatch"),
                   (-2, dict(selected=["C4"]), "merge_selection"),
                   (-1, dict(final_indices=[1]), "admission_path"),
                   (-1, dict(final_indices=[True]), "invalid_final_indices")]
        for i, fields, code in changes:
            with self.subTest(code=code):
                events, _ = fixture()
                events[i].update(fields)
                self.invalid(events, code)
        events, source = fixture()
        self.invalid(events + [events[-1]], "suffix_order")
        self.invalid(events[:9] + events[10:], "missing_check_before_pool")
        source["B1"]["key"] = "C"
        self.invalid(events, "cross_report", source)
        self.invalid(None, "invalid_events")
        self.invalid([None], "malformed_event")

    def test_detached_deterministic_no_prose(self):
        events, source = fixture()
        events[8].update(flags=["cart slipped"], error="cart error")
        before = deepcopy((events, source))
        out = self.ok(events, source)
        self.assertEqual(out, project(events, source))
        self.assertNotIn("cart", json.dumps(out))
        out["reports"]["A"]["edges"]["conditions"].clear()
        out["paths"]["pool"]["C1"]["spans"].clear()
        out["findings"]["M6R1"]["result"].clear()
        self.assertEqual((events, source), before)


if __name__ == "__main__":
    unittest.main()
