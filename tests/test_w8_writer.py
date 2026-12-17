"""Source isolation, compression and registration safeguards, without model calls."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock, patch

from medharness import focus, result_memory, study_context, study_graph
from medharness.pipeline import Harness, State
from scripts.w8_bounded import bounded_schema
from scripts.w8_replay import restore


class WriterTests(TestCase):
    def setUp(self):
        self.h = Harness.__new__(Harness)
        self.h.llm = Mock()
        self.h.cfg = dict(claim_verification=dict(workers=1, writer_memory=True),
                          verifier={}, result_view=dict(mode="graph"), writer_input=dict(study=True, fraction=.55))
        self.s = State("private-id", "What happened in BETA and ALPHA? Compare Lao and Li study results.",
                       plan=dict(facets=["risk", "treatment"]))
        for key, trial in (("1", "ALPHA"), ("2", "BETA")):
            d = self.h._doc(dict(pmid=key, title="Trial " + key,
                                 abstract=f"METHODS: We randomly assigned adults to treatment or placebo. "
                                 f"Treatment reduced risk by {key}%. {trial} registration NCT12345678. "
                                 "This paper provides additional background."))
            d["authors"] = ["Lao W", "Li J"] if key == "1" else ["Wang J"]
            self.s.docs[key] = d
            for sp in self.h.spans_of(d):
                sid = sp["id"]
                self.s.spans[sid] = sp
                self.s.evidence.append(sid)
                if sp["view"] == "title":
                    continue
                rows = []
                if "reduced" in sp["text"]:
                    rows = result_memory.validate([dict(line=1, quote=sp["text"], outcome="risk",
                                                        effect=f"{key}%")], [sp])
                self.s.events.append(dict(stage="result_memory", key=key, sources=[sid], results=rows))
        self.s.answer = [dict(text="Hidden answer", spans=["1#a1"])]

    def test_shared_registration_cannot_merge_findings(self):
        before = list(self.s.evidence)
        ids, hint = study_graph.writer_input(self.h, self.s)
        event = self.s.events[-1]
        self.assertEqual(set(event["registry"]["NCT12345678"]), {"1", "2"})
        self.assertEqual(event["memory"]["report_findings"], {"1": ["R1"], "2": ["R2"]})
        self.assertEqual([f["effect"] for f in event["memory"]["findings"]], ["1%", "2%"])
        self.assertNotIn("ALPHA", hint)
        self.assertNotIn("Hidden answer", hint)
        self.assertEqual(self.s.evidence, before)
        self.assertTrue(set(event["pinned"]) <= ids)
        self.assertLess(len(ids), len(before))
        self.h.cfg["writer_input"]["study"] = False
        self.assertEqual(study_graph.writer_input(self.h, self.s)[0], ids)
        self.assertEqual(study_graph.writer_input(self.h, self.s)[1], result_memory.hints(self.h, self.s))
        self.h.llm.chat.assert_not_called()

    def test_sparse_ids_are_stable_and_hidden_lines_cannot_be_cited(self):
        visible, _ = study_graph.writer_input(self.h, self.s)
        allowed = f'E{self.s.evidence.index("2#a1")+1}'
        hidden = next(f"E{i}" for i, sid in enumerate(self.s.evidence, 1) if sid not in visible)
        response = dict(sentences=[dict(text="A trial showed a reduction in risk.", evidence=[allowed, hidden])])
        with patch.object(focus, "_ask", return_value=(response, {}, None)) as ask:
            rows = focus.compose(self.h, self.s, "comparison", dict(max_sentences=10))
            prompt = ask.call_args.args[2]
            self.assertIn("[" + allowed + "]", prompt)
            self.assertNotIn("[" + hidden + "]", prompt)
        self.assertEqual(rows[0]["spans"], ["2#a1"])

    def test_no_question_or_cross_paper_registration_transfer(self):
        row = dict(text="In ALPHA, treatment reduced risk by 1%.", spans=["1#a1"])
        self.assertEqual(study_context.enrich(self.h, self.s, row)["spans"], ["1#a1", "1#a0", "1#a2"])
        for ids in [["2#a1"], ["1#a1", "2#a1"], ["1#a1", "2#t"]]:
            self.assertIsNone(study_context.enrich(self.h, self.s, dict(row, spans=ids)))
        self.assertTrue(study_context.unlinked_authors(self.s, dict(text="Lao et al. reported it.", spans=["2#a1"])))
        self.assertTrue(study_context.unlinked_authors(self.s, dict(text="Lao and Li reported it.", spans=["2#a1"])))
        self.assertFalse(study_context.unlinked_authors(self.s, dict(text="Lao and Li reported it.", spans=["1#a1"])))

    def test_no_unverified_context_recovery(self):
        row = dict(text="In ALPHA, treatment reduced risk by 1%.", spans=["1#a1", "1#a0", "1#a2"])
        anchor = self.s.spans["1#a1"]
        with (patch("medharness.study_context.LLM"), patch("medharness.claims._locate") as locate,
              patch("medharness.grounding.verify") as verify):
            locate.return_value = (dict(status="missing"), [anchor], None, None)
            self.assertFalse(study_context.verify_context(self.h, self.s, {"T1": row}))
            verify.assert_not_called()
            locate.return_value = (dict(status="supported"), [anchor], None, None)
            self.assertFalse(study_context.verify_context(self.h, self.s, {"T1": row}))
            verify.assert_not_called()
            locate.return_value = (dict(status="supported"), [anchor, self.s.spans["1#a0"]], None, None)
            verify.return_value = (dict(status="insufficient"), None)
            self.assertFalse(study_context.verify_context(self.h, self.s, {"T1": row}))
            verify.return_value = (dict(status="supported"), None)
            self.assertEqual(study_context.verify_context(self.h, self.s, {"T1": row}), {"T1": row})
            self.assertEqual(len(verify.call_args.args[2]), 3)

    def test_invalid_budget_and_source(self):
        for n in (0, -1, 2):
            with self.assertRaises(ValueError):
                study_graph.select_lines(self.s, {}, [], n)
        records = result_memory.paired_records(self.s.evidence,
                                               result_memory.prepare(self.h, self.s, self.s.evidence))
        records[0][0]["paper"] = "2"
        with self.assertRaises(ValueError):
            study_graph.study_index(self.s, records)
        with self.assertRaises(ValueError):
            bounded_schema(0)
        self.assertEqual(bounded_schema(2)["properties"]["sources"],
                         dict(type="array", maxItems=2, items=dict(type="integer", enum=[1, 2])))

    def test_restore_has_no_final_answers_or_late_verifier_excerpts(self):
        draft = deepcopy(self.s.answer)
        prefix = [dict(stage="compose", answer=draft), dict(stage="focus_papers", kind="comparison"),
                  dict(stage="select", spans=self.s.evidence, retained_for_verification=["1#a1"])]
        self.s.spans["late"] = dict(text="hidden")
        self.s.events = prefix + self.s.events + [dict(stage="focus_write", answer=[]), dict(stage="readback")]
        self.s.answer = [dict(text="Final", spans=["late"])]
        restored, _, _ = restore(self.s.to_json())
        self.assertEqual(restored.answer, draft)
        self.assertNotIn("late", restored.spans)
        self.assertNotIn("readback", [e["stage"] for e in restored.events])

    def test_exclude_other_trials_disease_terms_and_outcome_lines(self):
        reg = dict(text="In COPD, ALPHA-B trial registration NCT12345678.")
        self.assertFalse(study_context._registration(reg, {"ALPHA-A", "COPD"}))
        self.assertTrue(study_context._registration(reg, {"ALPHA-B"}))
        self.assertFalse(study_context._method(dict(text="RESULTS: Survival increased in randomized patients.")))
        with self.assertRaises(ValueError):
            study_context.verify_context(self.h, self.s, {"T1": dict(text="Result", spans=["1#a1", "2#t"])})
