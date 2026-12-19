"""CPU checks for frozen retrieval, checkpointing and selecting an update window."""
import copy
import unittest
from unittest.mock import Mock, patch

from medharness import expansion, study
from medharness.pipeline import Harness, State
from medharness.selection import complementary_order, trial_order
from scripts.replay_edits import replay
from scripts.trace_windows import expansion_spans


class ExpansionTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness.__new__(Harness)
        self.h.llm, self.h.pubmed, self.h.pmc = Mock(), Mock(), None
        self.h.cfg = dict(retrieval=dict(k_per_query=10), compose={}, expansion=dict(spans=3, per_doc=1),
                          revision=dict(max_sentences=3))
        self.s = State("Q", "Does treatment improve outcomes since 2020?",
                       plan=dict(queries=["treatment outcomes"], facets=[], min_year=2020))

    def article(self, key, **more):
        fields = dict(pmid=key, year=2022, title=f"Treatment in sample {key}.",
                      abstract=f"Treatment significantly improved outcomes in sample {key}.")
        return self.h._doc({**fields, **more})

    def test_search_proposals_are_bounded_and_deduplicated(self):
        probes = ["outcomes treatment", "PMID: 23456789 study", "https://example.org medicine",
                  "narrow question", "related concept", "concept related", "control arm"]
        result = {"searches": [dict(query=q, gap="check") for q in probes]}
        self.h.llm.chat.return_value = result, {"finish": "stop"}
        leads, _ = expansion.expand(self.h.llm, self.s.question, self.s.plan["queries"], dict(limit=2))
        self.assertEqual([x["query"] for x in leads], ["narrow question", "related concept"])
        self.h.llm.chat.return_value = result, {"finish": "length"}
        self.assertEqual(expansion.expand(self.h.llm, self.s.question, [], {})[0], [])

    def test_dense_only_eligible_snapshot_rows_count(self):
        self.h.cfg["dense"] = dict(k=1, year_overfetch=5, weight=2.0)
        self.h.dense = Mock()
        self.h.dense.search.return_value = ["missing", "old", "withdrawn", "ok", "extra"]
        self.h.pubmed.get.side_effect = [None, self.article("old", year=2018),
                                         self.article("withdrawn", pub_types=["Retracted Publication"]),
                                         self.article("ok")]
        with patch("medharness.index.year_range"):
            self.h.retrieve(self.s, [], tag="SEARCH_EXPANDED")
        self.h.dense.search.assert_called_once_with(self.s.question, 5)
        self.assertEqual(self.s.events[0]["dense_hits"], ["ok"])
        self.assertEqual(list(self.s.docs), ["ok"])
        self.assertAlmostEqual(self.s.docs["ok"]["rrf"], 2 / 61)

    def test_window_preserves_citations_and_caps_fresh_spans(self):
        s = self.s
        for key in ("a", "b", "c"):
            s.docs[key] = self.article(key)
            s.docs[key]["rounds"] = {"0": 1} if key == "a" else {"1": 1}
        s.docs["b"]["abstract"] += " Other sample B differences were small."
        s.docs["c"]["abstract"] += " Other sample C differences were large."
        s.rounds = [dict(queries=[]), dict(queries=["sample treatment"])]
        source = self.h.spans_of(s.docs["a"])[1]
        s.spans = {source["id"]: source}
        s.answer = [dict(text="Prior claim.", spans=["a#a0"])]
        s.evidence = ["a#a0"]
        details = expansion.update_window(self.h, s, self.h.cfg["expansion"])
        self.assertEqual(details["retained"], ["a#a0"])
        self.assertEqual(len(s.evidence), 3)
        self.assertEqual({s.spans[i]["key"] for i in details["acquired"]}, {"b", "c"})
        self.assertEqual(s.answer[0]["spans"], ["a#a0"])
        selected = list(s.evidence)
        s.evidence.append("later_verifier_citation")
        self.assertEqual(details["spans"], selected)

    def test_old_window_preserves_order_and_separates_later_checks(self):
        event = dict(stage="select", retained=["a"], acquired=["c"], revisited=["b"],
                     spans=["b", "a", "c"])
        decisions = [dict(stage="claim_decision", result=row) for row in
                     (None, dict(spans=["b", "x"]), dict(spans=["x", "y"]))]
        expected = list(event["spans"])
        self.assertEqual(expansion_spans([event, *decisions]), expected)
        event["spans"].extend(["x", "y"])
        before = copy.deepcopy(event)
        self.assertEqual(expansion_spans([event, *decisions]), expected)
        self.assertEqual(event, before)

    def test_window_rejects_missing_or_unexplained_evidence(self):
        event = dict(stage="select", retained=["a"], acquired=["b"], revisited=[],
                     spans=["a", "b", "x"])
        claim = dict(stage="claim_decision", result=dict(spans=["x"]))
        for events in ([], [event, event], [dict(event, acquired=None)],
                       [dict(event, retained=["b"])], [dict(event, spans=["a", "x", "b"])],
                       [event], [claim, event], [event, dict(stage="select"), claim],
                       [event, dict(stage="claim_decision", result=dict(spans=["x", "y"]))]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                expansion_spans(events)

    def test_complementary_slots_reserve_semantic_and_fusion_leaders(self):
        docs = [self.article(k) for k in "abc"]
        self.s.events = [dict(stage="retrieve", rerank=dict(keys=list("abc"), logits=[1, 0, 5]))]
        self.assertEqual([d["key"] for d in complementary_order(docs, self.s)], list("cab"))
        self.s.events[0]["rerank"] = {}
        self.assertEqual(complementary_order(docs, self.s), docs)

    def test_study_ids_always_resolve_to_retrieved_candidates(self):
        self.s.docs = {k: self.article(k) for k in "abc"}
        self.s.events = [dict(stage="retrieve", top=[("a", .3)]),
                         dict(stage="retrieve", top=[("b", .3)], dense_hits=["c"])]
        self.h.llm.chat.return_value = (dict(studies=[dict(article=d, focus="outcome")
                                                       for d in ["D3", "D3", "unknown"]]), {})
        selected, _ = study.choose(self.h.llm, self.s, {})
        self.assertEqual(selected, [dict(key="c", focus="outcome")])
        results = study.read_studies(self.h, self.s, selected, {})
        self.assertEqual([sp["id"] for _, sp in results], ["c#a0"])

    def test_rejected_proposal_restores_prior_evidence_and_is_traced(self):
        s = self.s
        s.answer = [dict(text="Prior claim.", spans=["a#a0"])]
        s.events = [dict(stage="compose", answer=s.answer)]
        draft = copy.deepcopy(s.to_json())
        s.events.append(dict(stage="compose", changes=[dict(op="retract", sentence=1)], seconds=0.2, usage=None))
        s.answer = []
        with patch("medharness.edit_audit.audit", return_value=(
                draft["answer"], None, [dict(index=0, accepted=False)])):
            out = replay(self.h, s.to_json(), draft)
        self.assertEqual(out.answer, draft["answer"])
        self.assertEqual(out.events[-1]["changes"][0]["op"], "keep")
        draft["events"][0]["stage"] = "other"
        with self.assertRaises(ValueError):
            replay(self.h, s.to_json(), draft)

    def test_prior_uncited_study_span_is_revisited(self):
        s = self.s
        doc = self.article("a")
        s.docs = {"a": doc}
        sp = self.h.spans_of(doc)[1]
        s.spans = {sp["id"]: sp}
        s.evidence = [sp["id"]]
        details = expansion.update_window(self.h, s, {}, [dict(key="a", focus="improved")])
        self.assertEqual(details["revisited"], [sp["id"]])
        self.assertEqual(details["acquired"], [])

    def test_trial_reading_only_prioritizes_relevant_original_comparisons(self):
        def trial(key, title):
            return self.article(key, pub_types=["Randomized Controlled Trial"], title=title,
                                abstract="Participants were randomly assigned to two arms.")

        docs = [trial("a", "Treatment subgroup"), trial("b", "Treatment protocol"),
                trial("c", "Treatment"), trial("d", "Medication")]
        ranked, ids = trial_order(docs, "Which trials compared treatment and medication?")
        self.assertEqual(ids, {"c", "d"})
        self.assertEqual({d["key"] for d in ranked[:2]}, ids)
        for q in ("What did the pooled randomized trials find?", "How effective is treatment?"):
            self.assertEqual(trial_order(docs, q), (docs, set()))
