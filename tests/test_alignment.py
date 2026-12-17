import copy
import json
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from unittest.mock import Mock, patch

from medharness import alignment as al
from medharness.evaluate import read_jsonl
from scripts import alignment_audit as audit

PAYLOAD = al.match_input("What changed?", "A and B changed.", ["A rose.", "B fell."],
                         ["Source name."], ["A rose.", "B fell.", "Other."])
MATCH = dict(r1=dict(ids=[1], status="met", quote="A rose"),
             r2=dict(ids=[2], status="met", quote="B fell"), joint="coherent", reason="Same cohort.")
YES = dict(decision=True, anchored=True, quote='A rose.')
NO = dict(decision=False, anchored=True)


def model(*outputs):
    m = Mock()
    m.chat.side_effect = [(x, dict(finish="stop")) for x in outputs]
    return m


class AlignmentTest(unittest.TestCase):
    def test_reference_frozen_and_complete(self):
        gold = read_jsonl("eval/demo_gold_v2.jsonl")
        specs = read_jsonl("eval/demo_alignment.jsonl")
        rules = al.demo_rubric(gold, specs)
        self.assertEqual(len(rules), 40)
        self.assertEqual(sum(len(s["atoms"]) for s in rules.values()), 84)
        for r in rules.values():
            al.match_input(**r, sentences=[])
        with self.assertRaises(ValueError):
            al.demo_rubric(gold, specs[:-1])
        with self.assertRaises(ValueError):
            al.demo_rubric(gold, specs + specs[:1])
        with self.assertRaises(ValueError):
            al.demo_rubric(gold[::-1], specs)

    def test_controls_are_balanced_and_labels_are_private(self):
        for filename, count in [("alignment_controls", 24), ("alignment_transfer", 20)]:
            pairs = defaultdict(list)
            for row in read_jsonl(f"eval/{filename}.jsonl"):
                pairs[row["pair_id"]].append(row)
                self.assertIs(type(row["expected"]), bool)
            self.assertEqual(len(pairs), count)
            for a, b in pairs.values():
                self.assertNotEqual(a["expected"], b["expected"])
                self.assertNotEqual(a["sentences"], b["sentences"])
                for k in ("atoms", "nugget", "question", "optional", "category"):
                    self.assertEqual(a[k], b[k])
        rules = al.demo_rubric(read_jsonl("eval/demo_gold_v2.jsonl"), read_jsonl("eval/demo_alignment.jsonl"))
        for _, payload, support in audit.controls(rules):
            for s in support:
                self.assertEqual(set(s), {"claim", "excerpts"})
            if payload:
                self.assertEqual(set(payload), {"question", "reference", "required", "optional", "sentences"})
                self.assertEqual(set(al.verify_input(payload)), {"question", "premise", "target"})

    def test_all_checks_required_and_sentences_jointly_supported(self):
        r = al.match(model(MATCH), PAYLOAD)
        self.assertEqual(r["sentences"], [1, 2])
        self.assertTrue(al.combine(r, [YES, YES, NO])["covered"])
        self.assertFalse(al.combine(r, [YES, NO, YES])["covered"])
        self.assertFalse(al.combine(r, [YES, dict(YES, anchored=False), YES])["covered"])
        for change in (dict(joint="incompatible"), dict(joint="conflict"),
                       dict(r1=dict(MATCH["r1"], status="partial")),
                       dict(r1=dict(MATCH["r1"], status="contradicts")),
                       dict(r1=dict(MATCH["r1"], quote="B fell"))):
            r = al.match(model(dict(MATCH, **change)), PAYLOAD)
            self.assertFalse(al.combine(r, [YES] * 3)["covered"])

    def test_never_trust_missing_or_fabricated_ids(self):
        for i in [True, "1", 0, -1, 4]:
            with self.assertRaises(ValueError):
                al.match(model(dict(MATCH, r1=dict(MATCH["r1"], ids=[i]))), PAYLOAD)
        for r in [None, {}, dict(MATCH, r2=None), dict(MATCH, joint="invalid")]:
            with self.assertRaises(ValueError):
                al.match(model(r), PAYLOAD)
        self.assertFalse(al.support(model(), dict(claim="A.", excerpts=[]))["decision"])
        self.assertFalse(al.verify(model(), al.verify_input(PAYLOAD, [NO] * 3))["decision"])

    def test_verification_sees_only_premise_and_required_target(self):
        p = al.verify_input(PAYLOAD, [YES, dict(YES, anchored=False), YES])
        self.assertEqual(p, dict(premise=["A rose.", "Other."], question="What changed?", target="A rose.\nB fell."))
        m = model(dict(YES, focus="B fell", quote="B fell", reason="test"))
        self.assertFalse(al.verify(m, p)["anchored"])
        self.assertEqual(json.loads(m.chat.call_args.args[0][1]["content"]), p)
        with self.assertRaises(ValueError):
            al.verify_input(PAYLOAD, [YES])
        with self.assertRaises(ValueError):
            al.verify(model(None, None), p)

    def test_support_must_track_submitted_citation_and_exact_sentence(self):
        trace = dict(qid="q", question="?", docs={"k": dict(pmid="1")},
                     answer=[dict(text="A", spans=["a"])], spans={"a": dict(text="only A", key="k")})
        answer = dict(metadata=dict(info_need_id="q", info_need="?"),
                      sentences=[{"sentence1": dict(text="A", supported_citations=["1"])}],
                      references=[dict(reference_id="1", record_id="PMID: 1", ref_excerpt="only A ... B")])
        self.assertEqual(audit.reviewed_sentences(answer, trace), [dict(claim="A", excerpts=["only A"])])
        for k, v in (("record_id", "PMID: 2"), ("ref_excerpt", "only B")):
            bad = copy.deepcopy(answer)
            bad["references"][0][k] = v
            with self.assertRaises(ValueError):
                audit.reviewed_sentences(bad, trace)
        trace["answer"][0]["text"] = "B"
        with self.assertRaises(ValueError):
            audit.reviewed_sentences(answer, trace)

    def test_verification_requires_both_passes_and_reuses_identical_requests(self):
        tasks = [dict(claim=t, excerpts=[t]) for t in PAYLOAD["sentences"].values()]
        records = [(dict(arm="test", id=str(i)), PAYLOAD, tasks) for i in range(2)]
        for first, second in [(YES, NO), (NO, YES), (YES, YES)]:
            with (tempfile.TemporaryDirectory() as d, patch.object(al, "support", side_effect=[YES, YES, NO]),
                  patch.object(al, "match", return_value=dict(match="full", anchored=True, sentences=[1, 2])),
                  patch.object(al, "verify", side_effect=[first, second]) as verify):
                for _ in range(2):
                    rows = audit.run(records, dict(model="stub", base_url="unused"), Path(d), 1)
                    for r in rows:
                        self.assertTrue(r["covered"])
                        self.assertEqual(r["grounded"], first["decision"] and second["decision"])
                self.assertEqual(verify.call_count, 2)

    def test_question_ablation_removes_only_the_question_in_verification(self):
        from scripts.alignment_wording import original
        records = [(dict(arm="test", id="1"), PAYLOAD, [])]
        a, b, tasks = next(original(records))
        self.assertEqual(b["required"], {"r1": PAYLOAD["reference"]})
        self.assertEqual(b["sentences"], PAYLOAD["sentences"])
        with (tempfile.TemporaryDirectory() as d,
              patch.object(al, "match", return_value=dict(match="full", anchored=True, sentences=[1, 2])),
              patch.object(al, "verify", return_value=YES) as verify):
            audit.run([(a, b, tasks)], dict(model="stub", base_url="unused"), Path(d), 1, hide_question=True)
            self.assertEqual(verify.call_args.args[1],
                             dict(target=PAYLOAD["reference"], premise=list(PAYLOAD["sentences"].values())))

    def test_focus_and_premise_locations_are_distinct(self):
        records = [(dict(arm="test", id="1"), PAYLOAD, [])]
        with (tempfile.TemporaryDirectory() as d,
              patch.object(al, "match", return_value=dict(match="partial", anchored=True, sentences=[1])),
              patch.object(al, "verify", return_value=dict(YES, anchored=False))):
            row, = audit.run(records, dict(model="stub", base_url="unused"), Path(d), 1)
            self.assertFalse(row["verified"])
            self.assertTrue(row["answer_quote"])
            self.assertNotIn("grounded_quote", row)

    def test_error_is_visible_and_never_reused_as_negative(self):
        records = [(dict(arm="test", id="1"), PAYLOAD, [])]
        with (tempfile.TemporaryDirectory() as d,
              patch.object(al, "match", return_value=dict(match="partial", anchored=True, sentences=[1])),
              patch.object(al, "verify", side_effect=[ValueError(), ValueError(), YES])):
            cfg = dict(model="stub", base_url="unused")
            row, = audit.run(records, cfg, Path(d), 1)
            self.assertTrue(row["verify_invalid"])
            self.assertNotIn("verified", row)
            row, = audit.run(records, cfg, Path(d), 1)
            self.assertTrue(row["verified"])

    def test_empty_submission_stays_in_grounded_denominator(self):
        q = al.match_input("Question?", "Fact.", ["Fact."], [], [])
        records = [(dict(arm="empty", id="n1", answer_hash="example"), q, [])]
        with tempfile.TemporaryDirectory() as d:
            r, = audit.run(records, dict(model="stub", base_url="unused"), Path(d), 1)
        self.assertFalse(r["grounded_quote"])
        self.assertFalse(r["covered"])
