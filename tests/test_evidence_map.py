from copy import deepcopy
from unittest import TestCase

from medharness import evidence_map, result_memory
from scripts.ef_map import counts


def example():
    methods = dict(id="1#a0", key="1", view="abstract", text="Adults received therapy.")
    result = dict(id="1#a1", key="1", view="abstract", text="Mortality was lower at week 6.")
    other = dict(id="2#a0", key="2", view="abstract", text="Mortality was lower at week 6.")
    sids = [result["id"], methods["id"]]
    claim = dict(text="In adults, mortality was lower at week 6.", spans=sids)
    extracted = result_memory.validate([dict(line=1, quote=result["text"], outcome="Mortality",
                                            timing="week 6", effect="lower")], [result])
    events = [
        dict(stage="plan", plan=dict(facets=["week 12 mortality"])),
        dict(stage="select", spans=sids),
        dict(stage="result_memory", key="1", sources=sids, results=extracted),
        dict(stage="question_links", sources=sids, links=[dict(request="week 12", result=1, population=2)]),
        dict(stage="study_map", key="1", sources=sids, edges=dict(population=["1#a0"]),
             findings=[dict(result=["1#a1"], context=["1#a0"])]),
        dict(stage="study_check", key="1", accepted=True, response=dict(supported=True),
             result_ids=["1#a1"], candidate=claim),
        dict(stage="scope_review", response=dict(facets=[dict(part="mortality", ids=["C1"]),
                                                          dict(part="week 12", ids=[])])),
        dict(stage="scope_pool", candidates=dict(C1=claim), eligible=["C1"], facets=[]),
    ]
    return dict(qid="example", question="What was mortality at week 12?", events=events,
                docs={k: dict(key=k, pmid=k, year=2018) for k in ("1", "2")},
                spans={x["id"]: x for x in (methods, result, other)})


class EvidenceMapTest(TestCase):
    def test_preserve_unresolved_without_importing_requested_time(self):
        t = example()
        original = deepcopy(t)
        view = evidence_map.build(t)
        self.assertEqual(view["reports"]["1"]["quotes"][0]["fields"]["timing"]["text"], "week 6")
        self.assertEqual(view["question_links"][0]["request"], "week 12")
        self.assertEqual(view["parts"][1]["state"], "unresolved")
        self.assertEqual(view["checks"][0]["cited_role_hints"], {"population": ["1#a0"]})
        self.assertEqual(view["candidates"]["C1"]["report_checks"], [6])
        self.assertEqual(counts(view)["unresolved_parts"], 1)
        self.assertEqual(view["conflict_status"], "unassessed")
        view["spans"]["1#a0"]["text"] = "untrusted edit"
        self.assertEqual(original, t)

    def test_prefix_ignores_final_answer_and_later_corrections(self):
        t = example()
        before = evidence_map.build(t)
        t.update(answer=[dict(text="Other report", spans=["2#a0"])], evidence=["2#a0"])
        t["events"].extend([dict(stage="select", spans=["2#a0"]), dict(stage="scope_pool")])
        self.assertEqual(evidence_map.build(t), before)
        self.assertNotIn("2#a0", before["spans"])

    def test_same_line_or_reordered_citations_cannot_inherit_proof(self):
        t = example()
        pool = t["events"][-1]
        row = pool["candidates"]["C1"]
        pool["candidates"]["C2"] = dict(row, spans=row["spans"][::-1])
        pool["candidates"]["C3"] = dict(row, text="Mortality was lower at week 12.")
        t["events"].insert(-1, dict(stage="claim_decision", sentence_id="D2", result=pool["candidates"]["C2"]))
        records = evidence_map.build(t)["candidates"]
        self.assertEqual(records["C2"]["report_checks"], [])
        self.assertEqual(records["C2"]["claim_decisions"][0]["id"], "D2")
        self.assertEqual(records["C3"]["report_checks"], [])

    def test_no_inherited_condition_from_same_report(self):
        t = example()
        t["events"][5]["candidate"] = dict(text="Mortality was lower.", spans=["1#a1"])
        view = evidence_map.build(t)
        self.assertEqual(view["checks"][0]["cited_role_hints"], {})
        self.assertEqual(view["checks"][0]["uncited_roles"], ["population"])
        self.assertFalse(view["parts"][0]["with_report_checks"])

    def test_invalid_links_and_unsupported_acceptance_fail_closed(self):
        for stage, patch in [(3, dict(sources=["1#a1", "2#a0"])), (4, dict(edges=dict(population=["2#a0"]))),
                             (5, dict(result_ids=["2#a0"])), (5, dict(response=dict(supported=False)))]:
            with self.subTest(stage=stage, patch=patch), self.assertRaises(ValueError):
                t = example()
                t["events"][stage].update(patch)
                evidence_map.build(t)
        t = example()
        t["spans"]["1#a1"]["text"] = "Mortality was lower at week 12."
        with self.assertRaisesRegex(ValueError, "Stale"):
            evidence_map.build(t)

    def test_publication_is_a_separate_join(self):
        t = example()
        t["docs"]["1"]["year"] = None
        self.assertIsNone(evidence_map.build(t)["reports"]["1"]["publication"]["indexed_report_year"])
        t["docs"]["1"]["pmid"] = "2"
        with self.assertRaises(ValueError):
            evidence_map.build(t)

    def test_draft_only_tracks_check_origin_even_if_alternative_exists(self):
        t = example()
        pool = t["events"][-1]
        row = dict(text="Different claim", spans=["1#a1"])
        pool["candidates"]["C2"] = row
        pool["eligible"].append("C2")
        facets = t["events"][-2]["response"]["facets"]
        facets[0]["ids"].append("C2")
        facets[1]["ids"].append("C2")
        t["events"].insert(-1, dict(stage="claim_decision", sentence_id="D1", result=row))
        self.assertEqual(counts(evidence_map.build(t))["parts_only_d_checks"], 1)
        t["events"].insert(-1, dict(stage="claim_decision", sentence_id="A1", result=row))
        self.assertEqual(counts(evidence_map.build(t))["parts_only_d_checks"], 0)

    def test_versionless_passage_needs_matching_accession(self):
        t = example()
        sid = "PMC123:2.s1"
        t["spans"][sid] = dict(id=sid, key="1", view="fulltext", text="Some detail.")
        t["events"][1]["spans"] = [sid]
        t["docs"]["1"]["pmcid"] = "PMC123.2"
        self.assertIn(sid, evidence_map.build(t)["spans"])
        t["docs"]["1"]["pmcid"] = "PMC1234.2"
        with self.assertRaises(ValueError):
            evidence_map.build(t)
