"""Invented studies and scripted replies. These tests exercise delivery, not model accuracy."""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from medharness import export, full_writer
from medharness.pipeline import Harness, State


NORTH = (
    "In North adults at week 8, relapse was numerically lower on amber than placebo "
    "(HR 0.76, 95% CI 0.54 to 1.08), without a significant difference."
)
SOUTH = "In South adolescents at week 12, relapse was lower on teal than usual care (HR 0.52)."
BOTH = (
    "North found no significant relapse difference in adults at week 8 on amber versus placebo, "
    "while South reported less relapse on teal versus usual care in adolescents at week 12."
)


def checkpoint():
    s = State("synthetic", "Compare relapse in North and South and describe uncertainty.")
    for key, title, finding, setting in [
        (
            "101",
            "North",
            "Relapse on amber versus placebo had HR 0.76 (95% CI 0.54 to 1.08), "
            "a nonsignificant reduction.",
            "North enrolled adults and assessed relapse at week 8.",
        ),
        (
            "202",
            "South",
            "Relapse on teal was lower than on usual care (HR 0.52).",
            "South enrolled adolescents and assessed relapse at week 12.",
        ),
    ]:
        doc = dict(key=key, pmid=key, title=title, year=2020, abstract=f"{finding} {setting}")
        s.docs[key] = doc
        lines = Harness.spans_of(None, doc)
        s.spans.update({v["id"]: v for v in lines})
        ids = [v["id"] for v in lines if v["view"] == "abstract"]
        s.answer.append(dict(text=finding, spans=ids))
        s.evidence.extend(ids)
    return s


class PreserveRevision(unittest.TestCase):
    def exercise(self, draft, revision, *, refuse=(), reject=(), overrides=None, via_run=False):
        # Simulate model content only. The actual Writer builds the requests, validates
        # the replies, selects evidence, applies admission and chooses any fallback.
        h = object.__new__(Harness)
        h.cfg = dict(full_writer=dict(enabled=True, order="uses_first", revision="preserve_comparisons"))
        state = checkpoint()
        before = deepcopy(state)
        requests = {}

        def backend(tag, raw):
            self.assertNotIn(tag, requests)
            data = json.loads(json.loads(raw)["messages"][1]["content"])
            requests[tag] = data
            if tag == "write":
                result = dict(sentences=[dict(uses=cards, text=text) for cards, text in draft])
            elif tag == "complete":
                result = {f"sentence{i}": sentence for i, sentence in enumerate(revision, 1)}
            elif tag == "local":
                result = dict(
                    sentences=[
                        dict(index=c["index"], supported=c["index"] not in refuse, defect="")
                        for c in data["cases"]
                    ]
                )
            elif tag == "whole":
                result = dict(reject=list(reject), residual_safe=True, defect="")
            else:
                self.fail(f"unexpected operation {tag}")
            reply = dict(value=result, finish="stop", prompt=50, completion=30)
            reply.update((overrides or {}).get(tag, {}))
            return reply

        if via_run:
            h.initial = lambda *args: (state, False)

            def mock_transport(cfg, role, raw):
                return backend("complete" if role == "write" and requests else role, raw)

            with patch.object(full_writer, "_local", side_effect=mock_transport):
                self.assertIs(h.run(state.qid, state.question), state)
        else:
            full_writer.deliver(h, state, backend=backend)

        outcome = state.events[-1]
        self.assertEqual(outcome["attempts"], len(requests))
        self.assertEqual(outcome["revision"], "preserve_comparisons")
        self.assertEqual(state.docs, before.docs)
        self.assertEqual(state.spans, before.spans)
        self.assertFalse(export.verbatim_issues(state))
        rendered = export.render(state, "fixture", "dry")
        if outcome["fallback"]:
            self.assertEqual(state.answer, before.answer)
            self.assertEqual(state.evidence, before.evidence)
            self.assertEqual(json.dumps(rendered), json.dumps(export.render(before, "fixture", "dry")))
        else:
            self.assertEqual(state.answer, outcome["admitted"])
            self.assertEqual(
                [r["spans"] for r in outcome["first_draft"]], [r["spans"] for r in outcome["candidate"]]
            )
        return requests, outcome, rendered

    def test_keep_complete_result_and_recover_missing_conditions(self):
        draft = [(["U1"], NORTH), (["U2"], "Relapse was lower on treatment (HR 0.52).")]
        calls, outcome, rendered = self.exercise(draft, [NORTH, SOUTH], via_run=True)
        self.assertEqual(list(calls), ["write", "complete", "local", "whole"])
        self.assertFalse(outcome["fallback"])
        self.assertEqual(outcome["first_draft"][0], outcome["candidate"][0])
        self.assertEqual(outcome["first_draft"][1]["text"], draft[1][1])
        self.assertEqual([r["text"] for r in outcome["admitted"]], [NORTH, SOUTH])
        for i, record_id in enumerate(("PMID: 101", "PMID: 202"), 1):
            position = calls["complete"]["positions"][i - 1]
            self.assertEqual(position["draft"], draft[i - 1][1])
            self.assertEqual([v["record_id"] for v in position["excerpts"]], [record_id] * 2)
            local = next(c for c in calls["local"]["cases"] if c["index"] == i)
            # The verifier payload sorts object keys. Recover the assigned order from the card.
            ids = calls["write"]["cards"][i - 1]["source_ids"]
            self.assertEqual(local["excerpts"], dict(zip(ids, position["excerpts"], strict=True)))
            self.assertEqual(local, calls["whole"]["answer"][i - 1])
            sentence = rendered["sentences"][i - 1][f"sentence{i}"]
            self.assertEqual(sentence["supported_citations"], [str(i)])
            self.assertEqual(sentence["text"], local["text"])
            self.assertEqual(rendered["references"][i - 1]["record_id"], record_id)

    def test_remove_unsubstantiated_qualifier_and_preserve_supported_observation(self):
        claim = SOUTH.replace("relapse", "genetically confirmed relapse")
        _, outcome, rendered = self.exercise([(["U2"], claim)], [SOUTH])
        self.assertEqual(outcome["first_draft"][0]["text"], claim)
        self.assertEqual(outcome["admitted"][0]["text"], SOUTH)
        self.assertNotIn("genetically", rendered["response_str"])
        self.assertEqual([x["record_id"] for x in rendered["references"]], ["PMID: 202"])

    def test_support_votes_cannot_measure_information_retention(self):
        # Each abridgement can still receive support. Keep the before/after evidence
        # for a separate factual coverage comparison, even when both gates pass.
        for reduced in (
            "North compared relapse on amber versus placebo in adults at week 8.",
            "Relapse in North was numerically lower on amber than placebo without a significant difference.",
            "Relapse in North adults at week 8 had HR 0.76 on amber versus placebo.",
        ):
            with self.subTest(reduced=reduced):
                _, outcome, rendered = self.exercise([(["U1"], NORTH)], [reduced])
                self.assertEqual(outcome["first_draft"][0]["text"], NORTH)
                self.assertEqual(outcome["final_indices"], [1])
                self.assertEqual(rendered["sentences"][0]["sentence1"]["text"], reduced)

    def test_wrong_arm_or_inference_removed_on_local_negative(self):
        for bad in (
            NORTH.replace("amber than placebo", "placebo than amber"),
            NORTH.replace("without a significant difference", "with a significant difference"),
            NORTH.replace("North adults", "South adolescents"),
        ):
            with self.subTest(bad=bad):
                calls, outcome, rendered = self.exercise(
                    [(["U1"], NORTH), (["U2"], SOUTH)], [bad, SOUTH], refuse=[1]
                )
                self.assertEqual(outcome["flags"], [[], []])
                self.assertEqual(outcome["candidate"][0]["text"], bad)
                self.assertEqual(outcome["final_indices"], [2])
                self.assertEqual([s["index"] for s in calls["whole"]["answer"]], [2])
                self.assertEqual([v["record_id"] for v in rendered["references"]], ["PMID: 202"])

    def test_contrast_cites_both_reports_in_assigned_order(self):
        calls, outcome, rendered = self.exercise([(["U2", "U1"], BOTH)], [BOTH])
        self.assertEqual(outcome["admitted"][0]["spans"], ["202#a0", "202#a1", "101#a0", "101#a1"])
        self.assertEqual([v["record_id"] for v in rendered["references"]], ["PMID: 202", "PMID: 101"])
        self.assertEqual(rendered["sentences"][0]["sentence1"]["supported_citations"], ["1", "2"])
        self.assertEqual(calls["local"]["cases"], calls["whole"]["answer"])

    def test_unsafe_joint_conclusion_can_fail_even_after_local_acceptance(self):
        bad = "Together these trials prove that teal is superior to amber."
        _, outcome, _ = self.exercise([(["U1", "U2"], BOTH)], [bad], reject=[1])
        self.assertEqual(outcome["kept"], [1])
        self.assertEqual(outcome["final_indices"], [])
        self.assertTrue(outcome["fallback"])

    def test_number_in_other_position_is_unavailable(self):
        calls, outcome, _ = self.exercise(
            [(["U1"], NORTH), (["U2"], SOUTH)], [NORTH.replace("0.76", "0.52"), SOUTH]
        )
        self.assertEqual(outcome["flags"], [["unlocated_number"], []])
        self.assertEqual([r["index"] for r in calls["local"]["cases"]], [2])
        self.assertEqual(outcome["final_indices"], [2])

    def test_forged_card_or_rebinding_cannot_change_delivery(self):
        for cards in (["U9"], ["U1", "U1"]):
            with self.subTest(cards=cards):
                calls, outcome, _ = self.exercise([(cards, NORTH)], [NORTH])
                self.assertEqual(list(calls), ["write"])
                self.assertTrue(outcome["fallback"])
        calls, outcome, _ = self.exercise(
            [(["U1"], NORTH)],
            [NORTH],
            overrides={"complete": dict(value=dict(sentence1=NORTH, uses=["U2"]))},
        )
        self.assertEqual(list(calls), ["write", "complete"])
        self.assertTrue(outcome["fallback"])

    def test_invalid_revision_and_unresolved_checks_keep_exact_original_export(self):
        for tag, override in (
            ("complete", dict(value={})),
            ("complete", dict(value=dict(sentence1="  "))),
            ("complete", dict(finish="length")),
            ("complete", dict(completion=2049)),
            ("local", dict(value=dict(sentences=[]))),
            ("whole", dict(value=dict(reject=[2], residual_safe=True, defect=""))),
            ("whole", dict(value=dict(reject=[], residual_safe=False, defect=""))),
        ):
            with self.subTest(tag=tag, override=override):
                calls, outcome, _ = self.exercise([(["U1"], NORTH)], [NORTH], overrides={tag: override})
                self.assertTrue(outcome["fallback"])
                self.assertEqual(list(calls)[-1], tag)
