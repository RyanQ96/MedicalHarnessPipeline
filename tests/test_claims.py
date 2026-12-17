"""Exercise the full claim-check path without a model or a local corpus."""
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from medharness import adaptive, claims, export
from medharness.pipeline import Harness, State


def status(value):
    return dict(status=value, repair="", flags=[], issue=""), None


def pick(anchor=1, context=(), narrower="", verdict="supported"):
    return dict(anchor=anchor, context=list(context), status=verdict, narrower=narrower, missing=""), {}


class ClaimChecks(TestCase):
    def setUp(self):
        self.h = Harness.__new__(Harness)
        self.h.cfg = dict(claim_verification=dict(workers=1), compose=dict(max_sentences=2),
                          verifier=dict(model="stub", base_url="local"))
        self.h.pmc = None
        self.h.llm = Mock()
        self.s = State("anon", "Which outcomes?")
        self.add("1", ["Adults received therapy (TH).", "At age ≥65 years stroke risk rose.",
                       "In participants receiving XYZ, fracture risk was 10% lower."])
        self.item = dict(text="Starting TH at age 65 or older increased stroke risk.", spans=["1#a1"])
        self.verifier = Mock()

    def add(self, key, lines):
        doc = dict(key=key, pmid=key, abstract="\n".join(lines), passages={})
        self.s.docs[key] = doc
        target = self.h.spans_of(doc)[1]
        self.s.spans[target["id"]] = target
        self.s.evidence.append(target["id"])

    def check(self):
        with patch("medharness.result_memory.prepare", return_value={}):
            return claims.check(self.h, self.s, {"A1": self.item}, self.verifier)["A1"]

    def test_direct_numbers_no_readback(self):
        self.item["text"] = "At age 65 or older stroke risk rose."
        self.verifier.chat.return_value = (dict(status="supported", issue="", repair=""), {})
        self.assertEqual(self.check(), self.item)
        self.assertEqual(self.s.events[-1]["action"], "accept")
        self.h.llm.chat.assert_not_called()

    def test_recite_uses_only_matched_excerpts(self):
        self.h.llm.chat.return_value = pick(context=[2])
        with patch("medharness.grounding.verify", return_value=status("supported")) as verify:
            result = self.check()
        self.assertEqual(result, dict(self.item, spans=["1#a1", "1#a0"]))
        self.assertEqual(self.s.evidence, result["spans"])
        self.assertNotIn("XYZ", str(verify.call_args))
        self.assertEqual(self.s.events[-1]["action"], "recite")
        self.s.answer = [result]
        self.assertFalse(export.verbatim_issues(self.s))
        self.assertIn("Adults received", export.render(self.s, "team", "run")["references"][0]["ref_excerpt"])

    def test_cannot_move_drug_or_percentage_between_outcomes(self):
        cited = self.h.spans_of(self.s.docs["1"])[1:]
        flags = claims._guard("XYZ increased stroke risk by 10% at age 65 or older.", cited)
        self.assertIn("unlinked_name:XYZ", flags)
        self.assertIn("estimate_outside_result", flags)
        self.item["text"] = "At age 65 or older XYZ increased stroke risk."
        self.h.llm.chat.return_value = pick(context=[2, 3])
        self.assertIsNone(self.check())
        self.verifier.chat.assert_not_called()

    def test_unusable_links_and_cross_document_context(self):
        lines = [dict(id=k, key=k, text="Symptoms improved.") for k in ("one", "two")]
        for response in (pick(0), pick(3), pick(True), pick(1, [2]), pick(1, [4])):
            self.h.llm.chat.return_value = response
            self.assertFalse(claims._locate(self.h.llm, "Symptoms improved.", lines, {})[1])

    def test_independent_predicates_require_separate_and_joint_checks(self):
        self.add("2", ["Children received therapy.", "In children, fever resolved after therapy."])
        self.item = dict(text="At age 65 or older stroke risk rose and in children fever resolved after therapy.",
                         spans=["1#a1", "2#a1"])
        self.h.llm.chat.side_effect = [pick(1), pick(2)]
        with patch("medharness.grounding.verify", side_effect=[status("supported"), status("supported"),
                                                             status("contradicted")]) as verify:
            self.assertIsNone(self.check())
        self.assertEqual(verify.call_count, 3)

    def test_revision_preserves_relation_and_must_pass_new_verification(self):
        self.item["text"] = "Starting XYZ at age 65 or older increased stroke risk."
        narrower = "Starting TH at age 65 or older increased stroke risk."
        for valid, final in [(False, "supported"), (True, "partial"), (True, "supported")]:
            self.s.events.clear()
            self.h.llm.chat.return_value = pick(1, [2], narrower, "missing")
            self.verifier.chat.return_value = dict(valid=valid), {}
            with patch("medharness.grounding.verify", return_value=status(final)) as verify:
                answer = self.check()
            self.assertEqual(bool(answer), valid and final == "supported")
            self.assertEqual(verify.call_count, int(valid))
            if valid:
                self.assertEqual(verify.call_args.args[1], narrower)
            if answer:
                self.assertEqual(self.s.events[-1]["action"], "narrow")

    def test_failed_readback_cannot_bypass_independent_verdict(self):
        for verdict in ["contradicted", "unavailable"]:
            self.h.llm.chat.return_value = pick(1, [2], "Therapy increased the risk of stroke.")
            with patch("medharness.grounding.verify", return_value=status(verdict)) as verify:
                self.assertIsNone(self.check())
            self.assertEqual(verify.call_count, 1)

    def test_no_fallback_to_unverified_draft(self):
        self.s.answer = [self.item]
        with patch("medharness.result_memory.prepare", return_value={}), patch(
                "medharness.grounding.verify", return_value=status("unavailable")):
            self.h.llm.chat.return_value = pick(1, [2])
            adaptive.reconcile(self.h, self.s, [self.item], preserve_order=True)
        self.assertTrue(self.s.events[-1]["verifier_unavailable"])
        self.assertEqual(self.s.answer, [])

    def test_different_defined_endpoints(self):
        defs = claims._defined_names([dict(text="Monitor acute liver failure (ALF) and acute liver injury (ALI).")])
        self.assertTrue(claims._wrong_expansion("Acute liver injury declined.", "ALF declined.", defs))
        self.assertFalse(claims._wrong_expansion("Acute liver failure declined.", "ALF declined.", defs))

    def test_no_extra_source_sent_to_verifier(self):
        self.h.llm.chat.return_value = pick(context=[2])
        self.verifier.chat.return_value = (dict(status="supported", issue="", repair=""), {})
        self.check()
        payload = json.loads(self.verifier.chat.call_args.args[0][1]["content"])
        self.assertEqual(len(payload["excerpts"]), 2)
        self.assertNotIn(self.s.question, str(payload))
