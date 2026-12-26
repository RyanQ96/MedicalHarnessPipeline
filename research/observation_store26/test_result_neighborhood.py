"""S38 offline tests with fictional paper glider and boat races."""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from medharness import _writer_contract as writer, full_writer
from medharness.pipeline import Harness, State
from research.observation_store26 import recite_lineage, result_neighborhood
from research.observation_store26.test_recite_lineage import (
    CURRENT, NOTE, OLD, SAIL, TURN, WIND, check, finding, recite, report, serialized,
)


FLIGHT, SPEED, TIME, ALL, SMALL, LATE, TWIN = (f"glide#a{i}" for i in range(7))
PAGE = "log:conditions.s0"
DISTANCES = ("At noon, red vs blue distances were 8 vs 6 m among all gliders "
             "and 5 vs 7 m among small gliders.")
SPEEDS = ("Red and blue speeds were 4 m/s (CI 3–5) and 2 m/s (CI 1–3), respectively, "
          "with paired difference 2 m/s (CI 0–4).")


def wire(data, arm):
    return writer.wire("write", writer.WRITE, data, writer.schema(data, arm))


class NeighborhoodTests(unittest.TestCase):
    def setUp(self):
        s = self.state = State("toy", "How did the paper gliders fly?")
        doc = s.docs["glide"] = dict(
            key="glide", pmid="glide", pmcid="log", year=2033, title="Glider races",
            abstract="\n".join([DISTANCES, SPEEDS, "Flight time was 4 seconds.",
                                "All included every launch.", "Small meant a short wing.",
                                "The second round began at dusk.", DISTANCES]),
            passages={"log:conditions": dict(section="Course", text="The small course was flat.")})
        s.spans.update({sp["id"]: sp for sp in Harness.spans_of(None, doc)})
        s.evidence = list(s.spans)
        self.candidates, self.kept, self.recites = {}, [], []

    def add(self, cid, *path, n=1, visible=True, text=None, stage="study_check"):
        row = self.candidates[cid] = finding(text or f"Race note {len(self.candidates)}.", *path)
        if visible:
            self.state.answer.append(deepcopy(row))
            self.kept.append(cid)
        if n:
            self.state.events.append(check(row, self.state.spans[path[0]]["key"], n, stage))
        return row

    def args(self, **changes):
        args = dict(state=self.state, candidates=self.candidates, eligible=list(self.candidates),
                    selected=self.kept, retained=self.kept, recites=self.recites)
        return dict(args, **changes)

    def project(self, **changes):
        args = self.args(**changes)
        before = repr(args)
        base = recite_lineage.project(**args)
        actual = result_neighborhood.project(**args)
        self.assertEqual(repr(args), before)
        data, _, _, _, _, audit = actual
        plain = data.copy()
        if audit:
            extra = plain.pop("result_neighborhoods")
            self.assertEqual(list(extra), ["guide", "rows"])
            self.assertEqual(len(extra["rows"]), len(audit))
        self.assertEqual(serialized((plain, *actual[1:5])), serialized(base))
        if data["cards"]:
            for arm in ("A", "B"):
                self.assertEqual(wire(plain, arm), wire(base[0], arm))
                self.assertEqual(writer.schema(data, arm), writer.schema(base[0], arm))
        return actual

    def assert_rows(self, output, *expected):
        data, aliases, _, _, _, audit = output
        labels = {sid: name for name, sid in aliases.items()}
        rows, records = [], []
        for sid, members in expected:
            paths, cids = [], []
            for uid, cid, n in members:
                ids = [labels[i] for i in self.candidates[cid]["spans"]]
                paths.append(dict(card=uid, result_source_ids=ids[:n], context_source_ids=ids[n:]))
                cids.append(cid)
            rows.append(dict(result_source_id=labels[sid], paths=paths))
            records.append(dict(result_source_id=labels[sid], sid=sid, cids=cids))
        self.assertEqual(data["result_neighborhoods"]["rows"], rows)
        self.assertEqual(audit, records)

    def test_populations_on_one_line_companion_renumbering_and_private_audit(self):
        self.add("private-all", FLIGHT, ALL, text="Only the first group flew.")
        self.add("private-small", FLIGHT, SMALL, PAGE, visible=False, stage="report_check")
        self.add("private-unknown", FLIGHT, LATE, visible=False, n=0)
        output = self.project()
        data, aliases, _, companions, _, _ = output
        self.assertEqual([a["card"] for a in companions], ["U2", "U3"])
        self.assertNotEqual(full_writer.project(self.state)[0]["cards"][0], data["cards"][0])
        self.assert_rows(output, (FLIGHT, [("U1", "private-all", 1), ("U2", "private-small", 1)]))
        view = data["result_neighborhoods"]
        anchor = view["rows"][0]["result_source_id"]
        self.assertEqual(data["sources"][anchor]["text"], DISTANCES)
        self.assertEqual(aliases[anchor], FLIGHT)
        for term in ("original", "fallible", "several observations", "populations", "order",
                     "paired statistics", "uncertainty", "conditions", "selected", "unsupported",
                     "agreement or difference", "significance"):
            self.assertIn(term, view["guide"])
        for hidden in ("private-", FLIGHT, PAGE, "accepted", "report_check", "anchors"):
            self.assertNotIn(hidden, writer.line(data))
        # The same excerpt does not grant U1 access to U2's conditions.
        for uid, cid in (("U1", "private-all"), ("U2", "private-small")):
            draft = dict(sentences=[dict(uses=[uid], text="A race note.")])
            expanded, = full_writer.expand(data, draft)
            self.assertEqual([aliases[x] for x in expanded["source_ids"]],
                             self.candidates[cid]["spans"])

    def test_multiple_estimates_independent_neighbors_and_dual_roles(self):
        self.add("one", SPEED, FLIGHT, ALL, n=2)
        self.add("two", FLIGHT, TIME, SPEED, n=2)
        self.add("three", TIME, SMALL)
        self.add("four", SPEED, SMALL)
        self.add("five", SPEED)
        # U2 cites SPEED only as context. U3 cannot reach FLIGHT through TIME.
        output = self.project(selected=self.kept[::-1], retained=self.kept[::-1])
        self.assert_rows(output,
                         (SPEED, [("U1", "one", 2), ("U4", "four", 1), ("U5", "five", 1)]),
                         (FLIGHT, [("U1", "one", 2), ("U2", "two", 2)]),
                         (TIME, [("U2", "two", 2), ("U3", "three", 1)]))
        view = output[0]["result_neighborhoods"]
        label = view["rows"][0]["result_source_id"]
        self.assertEqual(output[0]["sources"][label]["text"], SPEEDS)
        self.assertNotIn("m/s", json.dumps(view))
        self.assertEqual(serialized(self.project()), serialized(output))

    def test_equal_paths_need_a_different_path_and_keep_numeric_u_order(self):
        self.add("first", FLIGHT, ALL)
        self.add("second", FLIGHT, ALL, n=2)
        self.assertEqual(self.project()[-1], [])
        for i in range(7):
            self.add(f"other{i}", TIME, n=0)
        self.add("last", FLIGHT, SMALL)
        self.assert_rows(self.project(), (FLIGHT, [
            ("U1", "first", 1), ("U2", "second", 2), ("U10", "last", 1)]))

    def test_equal_text_graph_only_and_failed_checks_never_supply_a_path(self):
        self.add("base", FLIGHT, ALL, text="A lead.")
        self.add("copy", TWIN, SMALL, text="A lead.")
        self.add("unverified", FLIGHT, SMALL, n=0)
        s = self.state
        s.events.append(dict(stage="study_map", key="glide", sources=[FLIGHT],
                             findings=[dict(result=[FLIGHT])], edges={}))
        self.assertEqual(s.spans[TWIN]["text"], s.spans[FLIGHT]["text"])
        self.assertEqual(self.project()[-1], [])
        row = self.add("neighbor", FLIGHT, SMALL)
        good = s.events.pop()
        for change in (dict(accepted=False), dict(repair=True), dict(error="failed"),
                       dict(result_ids=[SMALL]), dict(context_ids=[]), dict(key="lake"),
                       dict(candidate=finding(row["text"], SMALL, FLIGHT)),
                       dict(candidate=finding("Changed.", FLIGHT, SMALL))):
            with self.subTest(change=change):
                s.events.append(dict(good, **change))
                self.assertEqual(self.project()[-1], [])
                s.events.pop()
        s.events.extend([good, deepcopy(good)])
        self.assertEqual(self.project()[-1], [])
        s.events.pop()
        self.assert_rows(self.project(), (FLIGHT, [("U1", "base", 1), ("U4", "neighbor", 1)]))

    def test_visible_extras_rejected_and_unselected_candidates(self):
        self.add("kept", FLIGHT, ALL)
        self.add("visible", FLIGHT, SMALL)
        self.add("vetoed", FLIGHT, TIME, visible=False)
        self.add("outside", FLIGHT, PAGE, visible=False)
        self.add("no-new-source", FLIGHT, visible=False)
        self.add("context-only", TIME, FLIGHT, visible=False)
        args = dict(eligible=[cid for cid in self.candidates if cid != "outside"],
                    selected=["kept", "vetoed"], retained=["kept"])
        output = self.project(**args)
        self.assertEqual([a["cid"] for a in output[3]], ["context-only"])
        self.assertEqual(output[-1], [])
        self.state.evidence.remove(TIME)
        self.assertEqual(self.project(**args)[3:], ([], [], []))

    def test_mixed_and_repaired_slots_excluded_even_with_exact_checks(self):
        s = self.state
        s.events = [report(s, k, f"NCT9900000{i}") for i, k in enumerate(("bay", "lake"), 1)]
        s.evidence = list(s.spans)
        self.add("mixed", CURRENT, TURN)
        lead = self.add("lead", WIND, CURRENT, n=2)
        self.add("donor", TURN, SAIL, NOTE, n=2)
        self.add("second", CURRENT, OLD)
        self.add("third", TURN, "lake#a3")
        self.recites = [recite("private-draft", lead, OLD, SAIL)]
        output = self.project()
        self.assertEqual(output[2], [1])
        self.assertEqual([a["card"] for a in output[4]], ["U1"])
        self.assert_rows(output, (TURN, [("U2", "donor", 2), ("U4", "third", 1)]))
        self.assertNotIn("private-draft", writer.line(output[0]))
        # Without the last retained neighbor, the S37 repair remains byte-identical.
        repaired = self.project(retained=self.kept[:-1])
        self.assertEqual(repaired[4:], (output[4], []))
        self.assert_rows(self.project(recites=[]),
                         (CURRENT, [("U1", "lead", 2), ("U3", "second", 1)]),
                         (TURN, [("U2", "donor", 2), ("U4", "third", 1)]))

        self.add("extra", TURN, "lake#a5", visible=False)
        combined = self.project()
        self.assertTrue(combined[3] and combined[4])
        self.assert_rows(combined, (TURN, [
            ("U2", "donor", 2), ("U4", "third", 1), ("U5", "extra", 1)]))

    def test_companions_can_share_their_own_result_but_never_inherit_the_anchor(self):
        self.add("kept", FLIGHT, ALL)
        self.add("early", SPEED, FLIGHT, SMALL, visible=False)
        self.add("late", SPEED, FLIGHT, LATE, visible=False)
        output = self.project()
        self.assertEqual([a["anchors"] for a in output[3]], [{"kept": [FLIGHT]}] * 2)
        self.assert_rows(output, (SPEED, [("U2", "early", 1), ("U3", "late", 1)]))
        self.state.events[-1]["accepted"] = False
        self.assertEqual(self.project()[-1], [])

    def test_mapping_corruption_raises_even_for_identical_excerpts(self):
        self.add("kept", FLIGHT, ALL)
        self.add("twin", TWIN, ALL)
        self.add("companion", FLIGHT, SMALL, visible=False)
        args = self.args()
        before = repr(args)
        base = recite_lineage.project(**args)
        labels = {sid: name for name, sid in base[1].items()}
        a, b = labels[FLIGHT], labels[TWIN]
        corruptions = [
            lambda d, m, c: m.update({b: FLIGHT}),
            lambda d, m, c: m.update({a: TWIN, b: FLIGHT}),
            lambda d, m, c: m.pop(a),
            lambda d, m, c: d["sources"].pop(a),
            lambda d, m, c: d["sources"][a].update(text="Different."),
            lambda d, m, c: d["cards"][1].update(id="U1"),
            lambda d, m, c: d["cards"][0]["source_ids"].pop(),
            lambda d, m, c: d["cards"][0].update(source_ids=[]),
            lambda d, m, c: d["cards"][-1]["source_ids"].reverse(),
            lambda d, m, c: d["cards"].pop(),
            lambda d, m, c: c[0].update(card="U1"),
            lambda d, m, c: c[0].update(cid="twin"),
            lambda d, m, c: c[0]["anchors"].clear(),
        ]
        for i, corrupt in enumerate(corruptions):
            bad = deepcopy(base)
            corrupt(bad[0], bad[1], bad[3])
            with self.subTest(i=i), patch.object(recite_lineage, "project", return_value=bad):
                with self.assertRaises(ValueError):
                    result_neighborhood.project(**args)
                self.assertEqual(repr(args), before)

    def test_empty_noop_and_absent_paths(self):
        self.assertEqual(self.project()[-1], [])
        self.add("kept", FLIGHT, ALL)
        self.add("neighbor", FLIGHT, PAGE)
        for source in (FLIGHT, ALL, PAGE):
            with self.subTest(source=source), self.assertRaises(ValueError):
                s = deepcopy(self.state)
                del s.spans[source]
                result_neighborhood.project(**self.args(state=s))
        self.state.answer.pop()
        with self.assertRaises(ValueError):
            result_neighborhood.project(**self.args())

    def test_view_and_audit_are_detached_from_each_other_inputs_and_fallback(self):
        self.add("base", SPEED, FLIGHT, ALL, n=2)
        self.add("extra", FLIGHT, SPEED, SMALL, visible=False, n=2)
        args = self.args()
        before = repr(args)
        base = recite_lineage.project(**args)
        original = serialized(base)
        with patch.object(recite_lineage, "project", return_value=base):
            data, _, _, _, _, audit = result_neighborhood.project(**args)
        first, second = data["result_neighborhoods"]["rows"]
        other = deepcopy(second)
        first["paths"][0]["result_source_ids"].clear()
        first["paths"][1]["context_source_ids"].clear()
        audit[0]["cids"].clear()
        self.assertEqual(second, other)
        self.assertEqual(audit[1]["cids"], ["base", "extra"])
        self.assertEqual(serialized(base), original)
        data["cards"][0]["source_ids"].clear()
        data["sources"].clear()
        self.assertEqual(repr(args), before)
        self.assertEqual(serialized(recite_lineage.project(**args)), original)


if __name__ == "__main__":
    unittest.main()
