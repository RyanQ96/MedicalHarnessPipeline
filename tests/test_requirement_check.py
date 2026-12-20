"""Offline checks of proposed links between scientific requests and evidence."""
from unittest import TestCase
from unittest.mock import Mock, patch

from medharness import requirement_check as check


def response(raw, error=None):
    return raw, {"error": error}


def judgment(slot, line, quote, status="MATCH"):
    return dict(slot=slot, line=line, quote=quote, status=status)


class RequirementCheckTest(TestCase):
    def setUp(self):
        self.model = Mock()
        self.ids = ["1#a5", "1#a1"]
        self.texts = ["Response at week 8 was 63%.", "Adults received the study drug."]
        self.request = [dict(field="endpoint", phrase="Response"),
                        dict(field="time", phrase="week 8"),
                        dict(field="population", phrase="Adults")]
        self.slots = dict(enumerate(self.request, 1))
        self.raw = dict(slots=[judgment(1, 1, "Response"), judgment(2, 1, "week 8"),
                               judgment(3, 2, "Adults")],
                        joint="MATCH", anchor="Response at week 8 was 63%.")

    def evaluate(self, **changes):
        return check.assess(dict(self.raw, **changes), self.slots, self.ids, self.texts)

    def test_exact_offsets_for_anchor_and_context(self):
        state, fields, anchor = self.evaluate()
        self.assertEqual(state, "MATCH")
        self.assertEqual(anchor["source"], self.ids[0])
        self.assertEqual(fields[2]["proof"]["source"], self.ids[1])
        for evidence in [anchor, *(f["proof"] for f in fields)]:
            text = self.texts[self.ids.index(evidence["source"])]
            self.assertEqual(text[evidence["start"]:evidence["end"]], evidence["quote"])
        self.assertEqual(fields[1]["proof"], dict(source="1#a5", start=12, end=18, quote="week 8"))

    def test_proof_must_be_literal_and_on_the_named_line(self):
        for line, quote in [(0, "Adults"), (3, "Adults"), (True, "Response"), (1, "Adults"),
                            (2, "adults"), (2, "Adult participants"), (2, " "), (2, None)]:
            with self.subTest(line=line, quote=quote):
                self.assertIsNone(check.locate(self.texts, self.ids, line, quote))
                for status in ("MATCH", "MISMATCH"):
                    state, rows, _ = self.evaluate(slots=self.raw["slots"][:2] +
                                                   [judgment(3, line, quote, status)])
                    self.assertEqual(state, "UNKNOWN")
                    self.assertEqual(rows[2]["status"], "UNKNOWN")
                    self.assertIsNone(rows[2]["proof"])

    def test_missing_duplicate_and_unknown_slots_do_not_close(self):
        complete = self.raw["slots"]
        for rows in [complete[:2], complete + [complete[0]],
                     complete + [judgment(1, 2, "Adults", "MISMATCH")],
                     complete[:2] + [judgment(3, 0, "", "UNKNOWN")],
                     complete[:2] + [judgment(3, 2, "Adults", "UNKNOWN")],
                     complete[:2] + [judgment(3, 2, "Adults", "unexpected")],
                     complete + [judgment(4, 1, "63%")],
                     complete + [judgment(True, 1, "63%")]]:
            with self.subTest(rows=rows):
                self.assertEqual(self.evaluate(slots=rows)[0], "UNKNOWN")

    def test_explicit_conflict_overrides_unresolved_slot(self):
        state, rows, _ = self.evaluate(slots=[judgment(3, 2, "Adults", "MISMATCH")])
        self.assertEqual(state, "MISMATCH")
        self.assertEqual([row["status"] for row in rows], ["UNKNOWN", "UNKNOWN", "MISMATCH"])

    def test_individually_supported_slots_need_one_result_anchor(self):
        for anchor in ("", "Adults", "week 9", None):
            with self.subTest(anchor=anchor):
                state, rows, proof = self.evaluate(anchor=anchor)
                self.assertEqual(state, "UNKNOWN")
                self.assertTrue(all(row["status"] == "MATCH" for row in rows))
                self.assertIsNone(proof)
        self.assertEqual(self.evaluate(joint="UNKNOWN")[0], "UNKNOWN")
        self.assertEqual(self.evaluate(joint="MISMATCH")[0], "MISMATCH")

    def test_cross_arm_association_can_fail_with_literal_matches(self):
        sentence = "At week 2 the low dose produced 8 responses and at week 8 the high dose produced 12."
        slots = {1: dict(field="time", phrase="week 8"), 2: dict(field="dose", phrase="low dose")}
        raw = dict(slots=[judgment(1, 1, "week 8"), judgment(2, 1, "low dose")],
                   joint="MISMATCH", anchor="at week 8 the high dose produced 12")
        state, rows, _ = check.assess(raw, slots, ["1#a7"], [sentence])
        self.assertTrue(all(row["status"] == "MATCH" for row in rows))
        self.assertEqual(state, "MISMATCH")

    @patch.object(check, "_ask_json")
    def test_plan_sees_question_only_and_preserves_requested_unknown(self, ask):
        question = "Adults. Response at week 8 with what confidence interval?"
        slots = self.request + [dict(field="uncertainty", phrase="confidence interval")]
        ask.return_value = response({"requests": [{"slots": slots + [slots[0]]}, {"slots": slots}]})
        requests, event = check.plan(self.model, question)
        self.assertIsNone(event["error"])
        self.assertEqual(ask.call_args.args[3], {"question": question})
        self.assertEqual(requests, [slots])

    @patch.object(check, "_ask_json")
    def test_plan_rejects_unasked_values_and_empty_requests(self, ask):
        question = "In 2020, what was the response and confidence interval?"
        clinical = dict(field="endpoint", phrase="response")
        for invalid in [[clinical, dict(field="uncertainty", phrase="95%")],
                        [clinical, dict(field="study", phrase="PMID 123456")],
                        [clinical, dict(field="guess", phrase="2020")],
                        [dict(field="publication", phrase="2020")], []]:
            with self.subTest(invalid=invalid):
                ask.return_value = response({"requests": [{"slots": invalid}]})
                requests, event = check.plan(self.model, question)
                self.assertEqual(requests, [])
                self.assertTrue(event["error"])

    @patch.object(check, "_ask_json")
    def test_blind_binding_only_receives_lines_and_validates_ids(self, ask):
        bound = dict(dict.fromkeys(check.ROLES, 0), bound=True, outcome=1, population=2)
        ask.return_value = response(bound)
        self.assertTrue(check.bind(self.model, self.texts)[0])
        self.assertEqual(ask.call_args.args[3], {"lines": {1: self.texts[0], 2: self.texts[1]}})
        for invalid in (-1, 3, True, "1", None):
            with self.subTest(invalid=invalid):
                ask.return_value = response(dict(bound, outcome=invalid))
                self.assertFalse(check.bind(self.model, self.texts)[0])
        ask.return_value = response(bound, "incomplete")
        self.assertFalse(check.bind(self.model, self.texts)[0])

    @patch.object(check, "_ask_json")
    def test_local_publication_metadata_is_separate_and_cannot_repair_a_link(self, ask):
        slot = dict(field="publication", phrase="published in 2020")
        for year, status in [(2020, "MATCH"), (2021, "MISMATCH"), (None, "UNKNOWN")]:
            with self.subTest(year=year):
                ask.return_value = response(self.raw)
                edge = check.match(self.model, [slot, *self.request], self.ids, self.texts,
                                   year, conflict=False)
                self.assertEqual(ask.call_args.args[3], {"request": self.slots,
                                                         "lines": dict(enumerate(self.texts, 1))})
                self.assertEqual(edge["B"], status)
                self.assertEqual(edge["C"], status)
                self.assertEqual(edge["metadata"][0]["indexed_year"], year)
        for phrase in ("since 2020", "before 2020", "2019 through 2020", "published recently"):
            self.assertEqual(check.year_check(dict(slot, phrase=phrase), 2020), "UNKNOWN")
        ask.return_value = response(dict(self.raw, joint="UNKNOWN"))
        edge = check.match(self.model, [slot, *self.request], self.ids, self.texts, 2020)
        self.assertEqual(edge["B"], "UNKNOWN")

    @patch.object(check, "_ask_json")
    def test_conflict_review_cannot_promote_unresolved_or_contradicted_links(self, ask):
        for joint, error, expected in [("UNKNOWN", None, "UNKNOWN"),
                                       ("MISMATCH", None, "MISMATCH"),
                                       ("MATCH", "incomplete", "UNKNOWN")]:
            with self.subTest(joint=joint, error=error):
                ask.reset_mock()
                ask.return_value = response(dict(self.raw, joint=joint), error)
                edge = check.match(self.model, self.request, self.ids, self.texts, None)
                self.assertEqual((edge["B"], edge["C"]), (expected, expected))
                ask.assert_called_once()
                self.assertNotIn("conflict", edge)

    @patch.object(check, "_ask_json")
    def test_conflict_shadow_veto_requires_local_literal_evidence(self, ask):
        for status, line, quote, error, expected in [
                ("MATCH", 0, "", None, "MATCH"), ("UNKNOWN", 0, "", None, "UNKNOWN"),
                ("MISMATCH", 2, "Adults", None, "MISMATCH"),
                ("MISMATCH", 1, "Adults", None, "UNKNOWN"),
                ("MISMATCH", 2, "Children", None, "UNKNOWN"),
                ("MATCH", 0, "", "truncated", "UNKNOWN")]:
            with self.subTest(status=status, quote=quote, line=line, error=error):
                ask.reset_mock()
                ask.side_effect = [response(self.raw),
                                   response(dict(status=status, line=line, quote=quote), error)]
                edge = check.match(self.model, self.request, self.ids, self.texts, None)
                self.assertEqual(edge["B"], "MATCH")
                self.assertEqual(edge["C"], expected)
                self.assertEqual([c.args[1] for c in ask.call_args_list], ["field_match", "conflict"])
                self.assertEqual(ask.call_args_list[0].args[3], ask.call_args_list[1].args[3])
                if expected == "MISMATCH":
                    self.assertEqual(edge["conflict"]["source"], self.ids[1])

    @patch.object(check, "_ask_json")
    def test_invalid_input_aborts_before_matching(self, ask):
        for ids, texts in [([], []), (self.ids[:1], self.texts), ([self.ids[0]] * 2, self.texts)]:
            with self.assertRaises(ValueError):
                check.match(self.model, self.request, ids, texts, None)
        with self.assertRaises(ValueError):
            check.match(self.model, [dict(field="publication", phrase="2019")], self.ids,
                        self.texts, 2019)
        ask.assert_not_called()
