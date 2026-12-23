"""Synthetic regression only. No recorded responses, model calls or file reads."""
import json
from copy import deepcopy
from itertools import combinations, permutations, product
from unittest import TestCase

from outcome_bridge import Invalid, diagnose, prepare
from test_outcome_bridge import fixture, link, response, sentence


def case(links, *uses):
    return response(links, [sentence(list(u), "Unverified prose.") for u in uses])[0]


class RoutingTests(TestCase):
    def setUp(self):
        # Local IDs collide across owners. Only Z can carry all of A and B.
        self.paths = {"R": {"A": ["1", "2"], "B": ["2", "3"],
                            "Z": ["3", "1", "2", "4"], "D": ["5"]},
                      "S": {"C": ["1"], "E": ["2"]},
                      "T": {"F": ["1", "2", "3"]}}
        self.active = tuple(k for cards in self.paths.values() for k in cards)
        self.plan = link(["A", "B"], ["C"], "qualified")
        self.short = link(["A"], ["C"], "parallel")

    def audit(self, data, active=None):
        return diagnose(data, active_ids=self.active if active is None else active,
                        paths_by_report=self.paths)

    def test_redundant_third_card_and_superset_not_named_in_map(self):
        data = case([self.plan], "CZ")
        before = deepcopy((data, self.paths))
        result, = self.audit(data)
        self.assertEqual((data, self.paths), before)
        self.assertEqual(result["left"], dict(report="R", planned_lines=["1", "2", "3"],
                                              missing_lines=[], coverage="full"))
        self.assertEqual(result["right"]["planned_lines"], ["1"])
        self.assertEqual(result["full_rows"], [0])
        self.assertEqual(result["example_pair"], ["Z", "C"])
        self.assertEqual(result["budget"], "fits")
        self.assertEqual(result["expression"], "unknown")
        self.assertIsNone(result["review"])
        self.paths["R"]["B"] = ["2"]
        nested, = self.audit(case([self.plan], "AC"), active=("A", "B", "C"))
        self.assertEqual(nested["full_rows"], [0])
        self.assertEqual(nested["example_pair"], ["A", "C"])

    def test_split_when_fit_and_genuinely_over_budget(self):
        data = case([self.plan], "AB", "C")
        fit, = self.audit(data)
        self.assertEqual(fit["budget"], "fits")
        self.assertEqual(fit["both_report_rows"], [])
        self.assertEqual(fit["full_rows"], [])
        self.assertEqual(fit["review"], "check_joint_expression")
        # Inactive Z and active F from a third report cannot solve the budget.
        over, = self.audit(data, active=("A", "B", "C", "F"))
        self.assertEqual(over["budget"], "over_budget")
        self.assertIsNone(over["example_pair"])
        self.assertIsNone(over["review"])
        self.assertEqual([over[s]["coverage"] for s in ("left", "right")], ["full", "full"])

    def test_two_planned_cards_in_separate_sentences(self):
        result, = self.audit(case([self.short], "A", "C"))
        self.assertEqual(result["budget"], "fits")
        self.assertEqual(result["full_rows"], [])
        self.assertEqual(result["review"], "check_joint_expression")
        singles = [link(["A"]), link(["C"], outcome="Independent reading")]
        self.assertEqual(self.audit(case(singles, "AC")), [])

    def test_no_union_between_rows_even_with_both_reports_in_each(self):
        result, = self.audit(case([self.plan], "AC", "BC"))
        self.assertEqual(result["both_report_rows"], [0, 1])
        self.assertEqual(result["full_rows"], [])
        self.assertEqual(result["left"]["missing_lines"], [])
        self.assertEqual(result["review"], "check_joint_expression")
        one, = self.audit(case([self.plan], "AC"), active=("A", "B", "C"))
        self.assertEqual(one["left"]["missing_lines"], ["3"])
        self.assertEqual(one["left"]["coverage"], "partial")
        self.assertEqual(one["budget"], "over_budget")
        self.assertIsNone(one["review"])

    def test_absent_side_even_over_budget_and_unrelated_card_same_owner(self):
        result, = self.audit(case([self.plan], "AE", "B"), active=("A", "B", "C", "E"))
        self.assertEqual(result["both_report_rows"], [0])
        self.assertEqual(result["full_rows"], [])
        self.assertEqual(result["right"]["coverage"], "absent")
        self.assertEqual(result["right"]["missing_lines"], ["1"])
        self.assertEqual(result["budget"], "over_budget")
        self.assertEqual(result["review"], "check_absent_side")
        none, = self.audit(case([self.short], "F"))
        self.assertEqual(none["review"], "check_absent_side")
        self.assertEqual(none["left"]["coverage"], none["right"]["coverage"])
        self.assertEqual(none["left"]["coverage"], "absent")

    def test_distinct_outcomes_same_reports_same_sentence_and_repeated_label(self):
        other = link(["D"], ["C"], "uncertain", "Drift")
        reused = link(["A"], ["C"], "opposed", "Second endpoint")
        links = [link(["D"]), self.short, other, self.plan, reused]
        results = self.audit(case(links, "CA"))
        self.assertEqual([r["map_index"] for r in results], [1, 2, 3, 4])
        self.assertEqual([r["full_rows"] for r in results], [[0], [], [], [0]])
        self.assertEqual([r["review"] for r in results],
                         [None, "check_absent_side", "check_joint_expression", None])
        self.assertTrue(all(r["expression"] == "unknown" for r in results))
        self.assertEqual(results[0]["outcome"], results[2]["outcome"])

    def test_unknown_paths_are_never_turned_into_negative_proof(self):
        data = case([self.plan], "A", "C")
        for bad in (None, [], ["1", "1"], [" "], "1", [None]):
            self.paths["R"]["B"] = bad
            result, = self.audit(data)
            self.assertEqual(result["budget"], "unknown")
            self.assertEqual(result["left"]["coverage"], "unknown")
            self.assertIsNone(result["left"]["planned_lines"])
            self.assertIsNone(result["full_rows"])
            self.assertIsNone(result["review"])
        del self.paths["R"]["B"]
        self.assertIsNone(self.audit(data)[0]["review"])
        self.paths["R"]["B"] = ["3"]
        self.paths["T"]["B"] = ["3"]
        self.assertEqual(self.audit(data)[0]["budget"], "unknown")
        del self.paths["T"]["B"]
        del self.paths["R"]["Z"]
        # Missing alternative prevents an impossibility proof. Actual paths remain known.
        r, = self.audit(data)
        self.assertEqual(r["budget"], "unknown")
        self.assertEqual(r["full_rows"], [])
        self.assertIsNone(r["review"])
        # Missing used card prevents a loss claim, even when a valid pair is known.
        r, = self.audit(case([self.short], "ZC"))
        self.assertEqual(r["budget"], "fits")
        self.assertIsNone(r["full_rows"])
        self.assertEqual(r["left"]["coverage"], "unknown")
        self.assertIsNone(r["review"])

    def test_no_false_hit_from_equal_text_or_copied_title(self):
        payload, draft = fixture()
        payload["sources"]["d"]["text"] = payload["sources"]["e"]["text"]
        req = prepare(payload, draft, variant="map")
        raw = json.dumps([case([link(["E"], ["P"], "parallel")], ["D", "P"])])
        result, = req.decode_with_diagnostics(raw)[2]
        self.assertEqual(result["left"]["coverage"], "absent")
        self.assertEqual(result["full_rows"], [])
        self.assertEqual(result["review"], "check_absent_side")

    def test_request_preserves_exact_binding_and_original_title_path(self):
        payload, draft = fixture()
        for v in ("map", "witness"):
            req = prepare(payload, draft, variant=v)
            original = (req.system, req.user, req.schema)
            data = case([link(["V", "E"], ["P"], "parallel")], "PV", "E")
            data["sentences"][0]["text"] = "This attributes the result incorrectly."
            raw = json.dumps([data])
            normal = req.decode(raw)
            annotated = req.decode_with_diagnostics(raw)
            self.assertEqual(annotated[:2], normal)
            self.assertEqual(normal[1][0]["source_ids"], ["p", "v", "g", "t"])
            result, = annotated[2]
            self.assertEqual(result["left"]["planned_lines"], ["e", "g", "t", "v"])
            self.assertEqual(result["budget"], "over_budget")
            self.assertEqual(result["full_rows"], [])
            self.assertEqual(result["expression"], "unknown")
            self.assertEqual(req.decode(raw), normal)
            self.assertEqual((req.system, req.user, req.schema), original)
            grouped = {"first": {"V": ["v", "g", "t"], "E": ["e", "g"], "D": ["d"]},
                       "second": {"P": ["p"]}}
            self.assertEqual(annotated[2], diagnose(data, active_ids=list("VEPD"), paths_by_report=grouped))
        self.assertIsNone(prepare(payload, draft))

    def test_invalid_raw_still_rejected_without_partial_diagnostics(self):
        req = prepare(*fixture(), variant="map")
        valid = case([link(["E"], ["P"], "parallel")], "EP")
        for raw in [json.dumps([case([link(["E"], ["V"], "parallel")], "EV")]),
                    json.dumps([case([link(["E"], ["P"], "qualified")], "PEV")]),
                    json.dumps([case([link(["E"], ["P"], "qualified")], "PX")]),
                    json.dumps([case([link(["E"], ["P"], "qualified")], "PP")]),
                    json.dumps([valid]).replace('"map":', '"map":[], "map":'),
                    "[]", ""]:
            for method in (req.decode, req.decode_with_diagnostics):
                with self.assertRaises(Invalid):
                    method(raw)

    def test_permutations_preserve_scope_and_positions(self):
        for left, uses, order, reverse in product(permutations("AB"), permutations("ZC"),
                                                   permutations(range(3)), (False, True)):
            sides = (left, ["C"]) if not reverse else (["C"], left)
            data = case([link(*sides, relation="opposed")],
                        *[("A", uses, "C")[n] for n in order])
            grouping = {r: {k: path[::-1] for k, path in reversed(list(cards.items()))}
                        for r, cards in reversed(list(self.paths.items()))}
            result, = diagnose(data, active_ids=self.active[::-1], paths_by_report=grouping)
            self.assertEqual(result["full_rows"], [order.index(1)])
            self.assertEqual(result["example_pair"], ["C", "Z"] if reverse else ["Z", "C"])
            self.assertEqual(result["budget"], "fits")
            self.assertIsNone(result["review"])

    def test_two_slot_result_against_independent_enumeration(self):
        # Three nonempty source subsets, two owners sharing local ID values.
        options = (["x"], ["y"], ["x", "y"])
        for a, b, c, alt in product(options, repeat=4):
            groups = {"R": {"A": a, "B": b, "Z": alt}, "S": {"C": c}}
            owned = {k: {(r, s) for s in path}
                     for r, cards in groups.items() for k, path in cards.items()}
            target = owned["A"] | owned["B"] | owned["C"]
            for ids in (["A", "B", "C"], ["A", "B", "C", "Z"]):
                pairs = [pair for pair in combinations(ids, 2)
                         if target <= owned[pair[0]] | owned[pair[1]]]
                result, = diagnose(case([self.plan], "AC"), active_ids=ids, paths_by_report=groups)
                self.assertEqual(result["budget"], "fits" if pairs else "over_budget")
                if pairs:
                    self.assertIn(set(result["example_pair"]), [set(p) for p in pairs])
                self.assertEqual(result["full_rows"], [0] if ("A", "C") in pairs else [])

    def test_unrelated_missing_mapping_keeps_proven_hits_and_no_extra_hints(self):
        del self.paths["R"]["Z"]
        for order in ("ZA", "AZ"):
            result, = self.audit(case([self.short], order, "CA"))
            self.assertEqual(result["full_rows"], [1])
            self.assertEqual(result["unknown_rows"], [0])
            self.assertEqual(result["left"]["coverage"], "full")
            self.assertIsNone(result["review"])
            partial, = self.audit(case([self.short], order))
            self.assertEqual(partial["left"]["coverage"], "full")
            self.assertEqual(partial["right"]["coverage"], "unknown")
            self.assertIsNone(partial["full_rows"])
            self.assertIsNone(partial["review"])

    def test_external_input_contract_and_inconsistent_owner(self):
        for bad in [case([link(["A"], ["C"], "single")], "AC"),
                    case([link(["A"], ["A"], "qualified")], "A"),
                    case([self.short, self.short], "AC"), case([self.short], "AZC")]:
            with self.assertRaises(Invalid):
                self.audit(bad)
        for active in [[], ["A", "A", "C"], ["A"], "AC"]:
            with self.assertRaises(Invalid):
                self.audit(case([self.short], "AC"), active)
        self.paths["R"]["C"] = self.paths["S"].pop("C")
        result, = self.audit(case([self.short], "AC"))
        self.assertEqual(result["budget"], "unknown")
        self.assertIsNone(result["full_rows"])
        self.assertIsNone(result["review"])
