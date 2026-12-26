"""CPU-only S33 controls on the fictional S32 tile workshop."""

from copy import deepcopy
from itertools import product
import json
import unittest

from medharness import _writer_contract as wc, full_writer

from . import adapter, choices, orphan_decisions as s33, orphan_map as s32
from .test_orphan_map import GLOSS, TILT, control, fixture, inputs, pick


ABSTAIN = ("other_scope", "not_requested", "not_result", "uncertain")


def decide(review, *rows):
    decisions = {lead: dict(disposition="uncertain", context=[]) for lead in review.data["leads"]}
    for row in rows:
        decisions[row["lead"]] = dict(disposition="select", context=deepcopy(row["context"]))
    return dict(decisions=decisions)


def single(size):
    return fixture(["x" * size], [0], ["tile#a0"])


class OrphanDecisions(unittest.TestCase):
    def setUp(self):
        self.args = fixture()
        self.original = s32.offer(*self.args[:3])
        self.review = s33.offer(*self.args[:3])
        self.sent = self.review.wire
        self.reply = decide(self.review, TILT, GLOSS)
        self.reply["decisions"]["a3"]["disposition"] = "other_scope"
        self.before = deepcopy((self.args, self.review, self.reply))

    def tearDown(self):
        self.assertEqual((self.args, self.review, self.reply), self.before)

    def unchanged(self, args, sent, reply, reason):
        before = deepcopy((args, reply))
        expected = control(args)
        actual = s33.prepare(*args, sent, reply)
        self.assertIs(type(actual), s32.Projection)
        self.assertIs(actual.native, args[1])
        self.assertEqual(actual.audit, dict(status="no_op", reason=reason, cards=[]))
        self.assertEqual(actual.request.wire, expected.wire)
        self.assertEqual(actual.request, expected)
        self.assertEqual((args, reply), before)

    def invalid(self, reply):
        with self.assertRaises(ValueError):
            s33.translate(self.review, reply)
        self.unchanged(self.args, self.sent, reply, "invalid_reply")

    def test_only_response_instructions_and_schema_change(self):
        self.assertEqual(self.review.data, self.original.data)
        self.assertEqual(self.sent, wc.wire("local", *self.review))
        old, new = json.loads(self.original.wire), json.loads(self.sent)
        for body in (old, new):
            body["messages"][0].pop("content")
            body["response_format"]["json_schema"].pop("schema")
        self.assertEqual(new, old)
        rules = self.original.system.rsplit("\n\n", 1)[0]
        self.assertEqual(self.review.system.split("\n\nReturn JSON")[0], rules)
        self.assertNotIn("Omit ambiguous", self.review.system)
        ctx = self.original.schema["properties"]["results"]["items"]["properties"]["context"]
        fields = {lead: wc.obj(disposition=adapter._enum(("select", *ABSTAIN)), context=ctx)
                  for lead in ("a3", "a10", "a7")}
        self.assertEqual(self.review.schema, wc.obj(decisions=wc.obj(**fields)))
        self.assertEqual(self.review, s33.offer(*self.args[:3]))

    def test_all_abstentions_are_valid(self):
        for kind in ABSTAIN:
            reply = decide(self.review)
            for decision in reply["decisions"].values():
                decision["disposition"] = kind
            self.assertEqual(s33.translate(self.review, reply), dict(results=[]))
            self.unchanged(self.args, self.sent, reply, "abstain")

    def test_every_subset_matches_independent_s32_projection(self):
        # Includes self-contained leads, shared context and an unselected lead as context.
        for mask in product((False, True), repeat=3):
            with self.subTest(mask=mask):
                rows = [row for row, keep in zip((pick("a3"), TILT, GLOSS), mask) if keep]
                expected = dict(results=rows)
                reply = decide(self.review, *rows)
                reply["decisions"] = dict(reversed(reply["decisions"].items()))
                self.assertEqual(s33.translate(self.review, reply), expected)
                old = s32.prepare(*self.args, self.original.wire, expected)
                new = s33.prepare(*self.args, self.sent, reply)
                self.assertEqual(new.audit["status"], "proposed" if rows else "no_op")
                self.assertEqual(new.request.wire, old.request.wire)
                self.assertEqual(new, old)
                self.assertEqual(new.request.data["anchors"], control(self.args).data["anchors"])
                for decision in reply["decisions"].values():
                    decision["context"].reverse()
                self.assertEqual(s33.prepare(*self.args, self.sent, reply), old)

    def test_same_report_numeric_anchors_stay_on_the_original_path(self):
        state = deepcopy(self.args[0])
        text = "Reed gloss was 41% and tilt held at 41%."
        state.docs["reed"]["abstract"] = state.spans["reed#a0"]["text"] = text
        state.answer[0]["text"] = text
        args = inputs(state)
        prior = control(args).data["anchors"]
        self.assertEqual([a["result"] for a in prior], ["S1", "S1", "S3"])
        self.assertNotEqual(prior[0]["at"], prior[1]["at"])
        result = s33.prepare(*args, s33.offer(*args[:3]).wire, self.reply)
        self.assertEqual(result.audit["status"], "proposed")
        self.assertEqual(result.request.data["anchors"], prior)
        self.assertEqual(result, s32.prepare(*args, s32.offer(*args[:3]).wire,
                                             dict(results=[TILT, GLOSS])))

    def test_no_mutation_or_shared_translated_paths(self):
        rows = s33.translate(self.review, self.reply)
        self.assertEqual(rows, dict(results=[TILT, GLOSS]))
        rows["results"][0]["context"][0]["role"] = "time"
        rows["results"][1]["context"].clear()
        result = s33.prepare(*self.args, self.sent, self.reply)
        result.request.data["anchors"].clear()
        result.native[0]["cards"][0]["source_ids"].clear()
        result.native[1].clear()
        result.audit["cards"][0]["context"].clear()
        self.assertEqual(s33.translate(self.review, self.reply), dict(results=[TILT, GLOSS]))
        self.assertEqual(s33.offer(*self.args[:3]).wire, self.sent)

    def test_translation_rejects_changed_labels_or_widened_enums(self):
        repeated = deepcopy(self.review)
        repeated.data["leads"].append("a3")
        edited = deepcopy(self.review)
        fields = edited.schema["properties"]["decisions"]["properties"]["a3"]["properties"]
        fields["disposition"]["enum"].append("skip")
        reply = deepcopy(self.reply)
        reply["decisions"]["a3"]["disposition"] = "skip"
        self.assertTrue(adapter._matches(edited.schema, reply))
        with self.assertRaises(ValueError):
            s33.translate(edited, reply)
        for review in (None, self.original, repeated, self.review._replace(data={})):
            with self.assertRaises(ValueError):
                s33.translate(review, self.reply)

    def test_malformed_or_incomplete_reply_loses_every_selection(self):
        decisions = self.reply["decisions"]
        for reply in (None, [], {}, dict(results=[GLOSS]), dict(decisions=None),
                      dict(self.reply, reasoning="extra"), dict(decisions=dict(decisions, a0={})),
                      dict(decisions={k: v for k, v in decisions.items() if k != "a3"}),
                      dict(decisions=list(decisions.items()) + [("a7", decisions["a7"])])):
            self.invalid(reply)
        # Once a JSON decoder overwrites a repeated key, no dict consumer can detect it.
        raw = json.dumps(self.reply).replace('"a3":', '"a3": {}, "a3":')
        with self.assertRaises(ValueError):
            json.loads(raw, object_pairs_hook=full_writer._unique)

        valid = decisions["a7"]
        for entry in (None, {}, dict(context=[]), dict(disposition="select"),
                      dict(valid, disposition=True), dict(valid, disposition="skip"),
                      dict(valid, lead="a7"), dict(valid, context=()), dict(valid, context=None),
                      *(dict(valid, disposition=kind) for kind in ABSTAIN)):
            with self.subTest(entry=entry):
                self.invalid(dict(decisions=dict(decisions, a7=entry)))

    def test_context_addresses_roles_and_bounds(self):
        # Fail even with a valid selection elsewhere in the reply.
        bad = [("a7", "time"), ("a1", "time"), ("a2", "value"), ("reed#a0", "time"),
               ("tile#a0", "arms"), ("S1", "time"), (False, "arms"), ("a0", 1)]
        for context in (*([dict(line=line, role=role)] for line, role in bad),
                        [dict(line="a0", role="time", text="new")], [dict(line="a2")],
                        [dict(line="a0", role="time"), dict(line="a0", role="identity")],
                        [dict(line="a0", role="time")] * 2, [dict(line="a0", role="time")] * 6):
            with self.subTest(context=context):
                reply = deepcopy(self.reply)
                reply["decisions"]["a7"]["context"] = context
                self.invalid(reply)

    def test_complete_window_and_maximum_context(self):
        lines = [f"Tile {i} stayed blue." for i in range(25)]
        args = fixture(lines, range(24), [f"tile#a{i}" for i in range(24)])
        review = s33.offer(*args[:3])
        row = pick("a23", *((f"a{i}", "time") for i in range(23)))
        reply = decide(review, row)
        self.assertEqual(s33.translate(review, reply), dict(results=[row]))
        self.assertEqual(s33.prepare(*args, review.wire, reply).audit["status"], "proposed")
        oversized = fixture(lines, range(25))
        self.assertIsNone(s33.offer(*oversized[:3]))
        self.unchanged(oversized, None, None, "window_too_large")

    def test_exact_s33_wire_before_translation_and_reordered_inputs(self):
        edited = deepcopy(self.review)
        edited.schema["properties"]["decisions"]["required"].reverse()
        for sent in (None, self.original.wire, self.args[3], bytearray(self.sent),
                     self.sent + b" ", edited.wire):
            self.unchanged(self.args, sent, self.reply, "stale_offer")
        self.unchanged(self.args, self.original.wire, dict(results=[GLOSS]), "stale_offer")
        args = deepcopy(self.args)
        args[0].evidence.reverse()
        self.assertEqual(s33.offer(*args[:3]).wire, self.sent)
        args[2].reverse()
        review = s33.offer(*args[:3])
        self.assertEqual(review.data["leads"], ["a7", "a10", "a3"])
        self.unchanged(args, self.sent, self.reply, "stale_offer")
        self.assertEqual(s33.translate(review, self.reply), dict(results=[GLOSS, TILT]))
        self.assertEqual(s33.prepare(*args, review.wire, self.reply),
                         s33.prepare(*self.args, self.sent, self.reply))
        args[0].docs["tile"]["year"] += 1
        self.unchanged(args, review.wire, self.reply, "stale_offer")

    def test_no_menu_stale_observation_or_partial_selection(self):
        state, native, leads, wire, selection = self.args
        for bad, reason in (([], "no_menu"), (leads * 2, "invalid_input"),
                            (["reed#a0"], "already_represented"),
                            (["tile#a7", "flax#a0"], "invalid_input")):
            args = state, native, bad, wire, selection
            self.assertIsNone(s33.offer(*args[:3]))
            self.unchanged(args, self.sent, self.reply, reason)
        self.unchanged((*self.args[:3], wire + b" ", selection), self.sent, self.reply,
                       "stale_observation")
        partial = dict(selection, labels=[dict(candidate="V1", arms=[], measure="", time="",
                                               analysis="", endpoint="missing label")])
        self.assertTrue(choices.validate(state, native, wire, partial)["invalid"])
        self.unchanged((*self.args[:4], partial), self.sent, self.reply, "invalid_selection")
        skip = dict(decisions=dict.fromkeys(selection["decisions"], "skip"), labels=[])
        result = s33.prepare(*self.args[:4], skip, self.sent, self.reply)
        self.assertEqual(result.audit["status"], "proposed")
        self.assertNotIn("anchors", result.request.data)
        empty = deepcopy(state)
        empty.answer[:] = [dict(text="Reed workshop.", spans=["reed#t"])]
        self.assertIsNone(s33.offer(*inputs(empty)[:3]))
        self.unchanged(inputs(empty), self.sent, self.reply, "no_observation_menu")

    def test_requires_original_native_and_pre_w1_control(self):
        for edit in (lambda state, native: state.events.append(dict(stage="full_writer_write")),
                     lambda state, native: native[1].update(S1="tile#a7"),
                     lambda state, native: native[2].clear()):
            args = deepcopy(self.args)
            edit(*args[:2])
            self.assertIsNone(s33.offer(*args[:3]))
            with self.assertRaises(ValueError):
                s33.prepare(*args, self.sent, self.reply)

    def test_exact_local_budget_including_new_schema(self):
        limit = 32768 - wc.CAP["local"] - 1024
        size = 1 + limit - len(s33.offer(*single(1)[:3]).wire)
        fit = s33.offer(*single(size)[:3])
        self.assertEqual(len(fit.wire), limit)
        args = single(size + 1)
        self.assertIsNotNone(s32.offer(*args[:3]))
        self.assertIsNone(s33.offer(*args[:3]))
        self.unchanged(args, fit.wire, decide(fit, pick("a0")), "review_budget")
        self.unchanged((*args[:3], None, None), None, None, "stale_observation")
        self.unchanged(single(limit), None, None, "review_budget")

    def test_actual_writer_budget_and_overflow(self):
        def propose(args):
            review = s33.offer(*args[:3])
            return s33.prepare(*args, review.wire, decide(review, pick("a0")))

        limit = 32768 - wc.CAP["write"] - 1024
        size = 1 + (limit - len(propose(single(1)).request.wire)) // 2
        fit = propose(single(size))
        self.assertEqual(fit.audit["status"], "proposed")
        self.assertIn(len(fit.request.wire), (limit - 1, limit))
        args = single(size + 1)
        review = s33.offer(*args[:3])
        self.unchanged(args, review.wire, decide(review, pick("a0")), "writer_budget")
