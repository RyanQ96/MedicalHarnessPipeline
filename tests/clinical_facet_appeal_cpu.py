"""Synthetic scope_synthesis.finish controls. Run with python3 -ISB."""

import hashlib
import json
import sys
import unittest
from copy import deepcopy
from itertools import product
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.modules["tantivy"] = ModuleType("tantivy")  # No index or third-party imports.

from medharness import scope_synthesis as scope
from medharness.pipeline import Harness, State
from medharness.study_binding import graph


def fixture(second="adults with violet syndrome"):
    state = State("synthetic", "Compare the week 8 pulse score in the QVEX and JAZU trials "
                  "of tint versus sham in adults with violet syndrome.")
    pool, nodes, facets = {}, {}, []
    for n, (trial, group) in enumerate([("QVEX", "adults with violet syndrome"), ("JAZU", second)], 1):
        key, cid = f"9000000000{n}", f"C{n}"
        method = f"Methods: We randomly assigned {group} to tint or sham."
        result = f"At week 8 the pulse score was {n + 2} points lower with tint than sham."
        registration = f"Trial registration: {trial} trial (NCT9900000{n})."
        doc = state.docs[key] = dict(key=key, pmid=key, year=2000 + n, title=f"{trial} trial in {group}",
                                     abstract="\n".join([method, result, registration]))
        lines = Harness.spans_of(None, doc)
        state.spans.update({sp["id"]: sp for sp in lines})
        nodes[key] = graph(lines, dict(name=trial, identity=1, population=2, comparator=2, intervention=2))
        pool[cid] = dict(text=result, spans=[key + "#a1", key + "#a0"])
        facets.append(dict(part="FACET_ONLY " + trial, ids=[cid]))
    state.events.append(dict(stage="scope_pool", candidates=pool, eligible=list(pool), facets=facets))
    return state, (pool, nodes, facets)


def objections(*ids, reason="REVISION_ONLY"):
    return dict(violations=[dict(id=cid, reason=reason) for cid in ids])


class Finish(unittest.TestCase):
    def exercise(self, *, revision, appeal=None, picks=("C1", "C2"), second=None, guard=True,
                 limit=2, compare=False, example=None, module=scope, **flags):
        s, shared = example or (fixture() if second is None else fixture(second))
        pool, nodes, _ = shared
        s.answer = list(pool.values())  # exercise fallback's removal of earlier rows too
        cfg = dict(focus=dict(max_sentences=limit), verifier=dict(model="script"),
                   scope_synthesis=dict(guard_challenged_fills=guard, **flags))
        before = deepcopy((shared, s.spans, s.docs))
        pre = deepcopy(s)
        calls = []
        script = [dict(ids=list(picks)), revision]
        if appeal is not None:
            script.append(appeal)
        if compare:
            script.append(dict(left="C1", right="C2", kind="none", text=""))

        def chat(messages, schema, max_tokens, *, independent=False):
            self.assertEqual(independent, len(calls) == 2 and appeal is not None)
            calls.append((messages, schema, max_tokens))
            reply = script.pop(0)
            if isinstance(reply, RuntimeError):
                raise reply
            return reply, dict(finish="stop")

        picker = SimpleNamespace(chat=chat)
        verifier = SimpleNamespace(chat=lambda *a, **kw: chat(*a, independent=True, **kw))
        with (patch.object(scope.LLM, "chat", side_effect=AssertionError("Unexpected transport")),
              patch.object(module, "LLM", return_value=verifier) as constructor):
            module.finish(SimpleNamespace(llm=picker, cfg=cfg), s, shared, "G")
            if appeal is None:
                constructor.assert_not_called()
            else:
                constructor.assert_called_once_with(**cfg["verifier"])
        self.assertFalse(script)
        self.assertEqual(before, (shared, s.spans, s.docs))
        stages = ["scope_pick", "scope_revision"] + (["scope_appeal"] if appeal is not None else [])
        limits = [380, 540] + ([1600] if appeal is not None else [])
        if compare:
            stages.append("contrast")
            limits.append(480)
        self.assertEqual([e["stage"] for e in s.events], ["scope_pool", *stages, "scope_merge"])
        self.assertEqual([c[2] for c in calls], limits)
        pre.events = deepcopy(s.events[:3])  # no appeal or merge available to reconstruction
        original = deepcopy((pre, shared))
        pair = scope.reconstruct_appeals(pre, pool, nodes, max_sentences=limit)
        self.assertEqual(original, (pre, shared))
        if appeal is None:
            self.assertIsNone(pair)
        else:
            arm = "treatment" if flags.get("facet_appeal") is True else "control"
            req = pair[arm]
            expected = [dict(role="system", content=req["system"]),
                        dict(role="user", content=json.dumps(req["data"], ensure_ascii=False))]
            self.assertEqual(calls[2], (expected, req["schema"], req["limit"]))
            self.assertEqual(calls[1][1], calls[2][1])
        return calls, s.events[-1], s, pool

    def test_off_and_single_objection(self):
        args = dict(revision=objections("C2"), appeal=objections())
        baseline, merge, _, _ = self.exercise(**args)
        # Original pick, revision and appeal messages, schemas and limits on this fixture.
        self.assertEqual(hashlib.sha256(json.dumps(baseline).encode()).hexdigest(),
                         "d9790bdc81d483010cbf4e72e92dcd73943e8eec015336549b305f04fbca11b2")
        for flag in (False, None, 1, "true", {"on": True}):
            calls, result, _, _ = self.exercise(**args, facet_appeal=flag)
            self.assertEqual(calls, baseline)
            self.assertEqual(result["selected"], merge["selected"])
        calls, result, state, pool = self.exercise(**args, facet_appeal=True)
        self.assertEqual(calls[:2], baseline[:2])
        self.assertNotEqual(calls[2][0][0], baseline[2][0][0])
        self.assertEqual(result["selected"], ["C1", "C2"])
        self.assertFalse(result["fallback"])
        self.assertEqual(state.answer, list(pool.values()))
        self.assertEqual(state.evidence, [i for row in pool.values() for i in row["spans"]])
        data = json.loads(calls[2][0][1]["content"])
        self.assertEqual(list(data["proposals"]), ["C2"])
        self.assertEqual(data["proposals"]["C2"]["text"], pool["C2"]["text"])
        self.assertIn(state.spans[pool["C2"]["spans"][1]]["text"], str(data))
        self.assertIn(state.spans["90000000002#a2"]["text"], str(data))
        self.assertNotIn("90000000002#a2", state.evidence)
        self.assertNotIn("90000000001", str(data))
        self.assertNotIn("REVISION_ONLY", str(data))
        self.assertNotIn("FACET_ONLY", str(data))
        self.assertEqual(calls, self.exercise(revision=objections("C2", reason="different"),
                                              appeal=objections(), facet_appeal=True)[0])

    def test_repeating_the_other_study_objection_still_blocks(self):
        # Change the scripted second decision only. No conditional transport or forced rescue.
        first = objections("C2", reason="Does not also report QVEX")
        repeated = self.exercise(revision=first, appeal=first)
        enabled = self.exercise(revision=first, appeal=first, facet_appeal=True)
        cleared = self.exercise(revision=first, appeal=objections(), facet_appeal=True)
        self.assertEqual(repeated[1]["selected"], ["C1"])
        self.assertEqual(enabled[1]["selected"], ["C1"])
        self.assertEqual(cleared[1]["selected"], ["C1", "C2"])
        self.assertEqual(enabled[0], cleared[0])
        self.assertNotIn("Does not also report QVEX", str(enabled[0][2]))

    def test_demonstrable_mismatch_still_removed(self):
        for group in ("children with violet syndrome", "adults with amber syndrome"):
            with self.subTest(group=group):
                calls, merge, state, pool = self.exercise(
                    second=group, revision=objections("C2"),
                    appeal=objections("C2", "C1", reason="Different population"), facet_appeal=True)
                self.assertIn(f"Methods: We randomly assigned {group}", calls[2][0][1]["content"])
                self.assertEqual(merge["selected"], ["C1"])  # no first veto for C1
                self.assertEqual(state.answer, [pool["C1"]])

    def test_all_blocked_fallback(self):
        calls, merge, state, _ = self.exercise(
            picks=("C2", "C1"), revision=objections("C1", "C2", "C99"),
            appeal=objections("C1", "C2", reason="Wrong endpoint"), facet_appeal=True)
        self.assertEqual(list(json.loads(calls[2][0][1]["content"])["proposals"]), ["C2", "C1"])
        self.assertTrue(merge["fallback"])
        self.assertEqual(merge["selected"], [])
        self.assertEqual(state.answer, [])

    def test_downstream_comparison_unchanged(self):
        args = dict(revision=objections("C2"), appeal=objections(), limit=3, compare=True)
        baseline, _, _, _ = self.exercise(**args)
        treatment, _, _, _ = self.exercise(**args, facet_appeal=True)
        self.assertEqual(treatment[3:], baseline[3:])

    def test_challenged_fill(self):
        args = dict(picks=("C1",), revision=objections("C2"), appeal=objections())
        calls, guarded, _, _ = self.exercise(**args, facet_appeal=True)
        picked, _, _, _ = self.exercise(revision=objections("C2"), appeal=objections(), facet_appeal=True)
        self.assertEqual(calls[2], picked[2])  # no fill or picker decision in the appeal
        self.assertEqual(guarded["withheld_fills"], ["C2"])
        self.assertEqual(guarded["selected"], ["C1"])
        unguarded_calls, unguarded, _, _ = self.exercise(**args, guard=False, facet_appeal=True)
        self.assertEqual(unguarded_calls, calls)
        self.assertEqual(unguarded["selected"], ["C1", "C2"])
        _, merge, state, _ = self.exercise(picks=(), revision=objections("C1", "C2"),
                                            appeal=objections(), facet_appeal=True)
        self.assertTrue(merge["fallback"])
        self.assertEqual(merge["withheld_fills"], ["C1", "C2"])
        self.assertEqual(state.answer, [])

    def test_blank_or_failed_appeal_is_no_second_veto(self):
        for reply in (objections("C2", reason="  "), RuntimeError("transport failure")):
            _, merge, _, _ = self.exercise(revision=objections("C2"), appeal=reply, facet_appeal=True)
            self.assertEqual(merge["selected"], ["C1", "C2"])

    def test_no_appeal(self):
        for reply in (objections(), objections("C99"), objections("C2", reason=" "),
                      RuntimeError("revision failure")):
            baseline, _, _, _ = self.exercise(revision=reply)
            calls, merge, _, _ = self.exercise(revision=reply, facet_appeal=True)
            self.assertEqual(calls, baseline)
            self.assertEqual(merge["selected"], ["C1", "C2"])
        # C2 is in the input pool but excluded by the sentence budget.
        _, merge, _, _ = self.exercise(revision=objections("C2"), limit=1, facet_appeal=True)
        self.assertEqual(merge["selected"], ["C1"])

    def test_empty_pool(self):
        s, _ = fixture()
        h = SimpleNamespace(cfg=dict(scope_synthesis=dict(facet_appeal=True), focus=dict(max_sentences=2)))
        with patch.object(scope, "LLM", side_effect=AssertionError):
            scope.finish(h, s, ({}, {}, []), "G")
        self.assertEqual(s.events[-1]["stage"], "scope_merge")
        self.assertTrue(s.events[-1]["fallback"])

    def test_same_id_double_veto_for_ambiguous_or_conflicting_records(self):
        for issue in ("stale", "mixed", "no_map", "year", "dose"):
            with self.subTest(issue=issue):
                s, shared = fixture()
                pool, nodes, _ = shared
                key = "90000000002"
                if issue == "stale":
                    s.spans[key + "#a1"]["text"] = "STALE_VALUE"
                elif issue == "mixed":
                    pool["C2"]["spans"].append("90000000001#a1")
                elif issue == "no_map":
                    nodes.clear()
                elif issue == "year":
                    s.question += " Use only reports published in 2001."
                else:
                    s.question += " Restrict to the 8 mg dose."
                calls, merge, state, _ = self.exercise(
                    example=(s, shared), revision=objections("C2"),
                    appeal=objections("C2", reason="Scripted objection"), facet_appeal=True)
                self.assertEqual(merge["selected"], ["C1"])
                self.assertEqual(state.answer, [pool["C1"]])
                self.assertNotIn("STALE_VALUE", calls[2][0][1]["content"])


FUNDED = "(Funded by the Virela Foundation and others; QVEX-7 ClinicalTrials.gov number, NCT99000007.)"
REG_ID = "90000000007#a5"
INSTITUTE = "Regional Health, Care, and Safety Institute"
BOTH = ("(Funded by the Regional Health, Care, and Safety Institute and others; "
        "HARBOR ClinicalTrials.gov number, NCT00000001.).")
PUNCTUATION = {
    "commas": BOTH[:-1],
    "two periods": BOTH.replace(INSTITUTE, "Regional Health Institute"),
    "both": BOTH,
}


def funded_finish(*, veto=False, enabled=True, line=FUNDED, name="QVEX-7"):
    """Four picked findings in one paper. Only the first originally cites the identity line."""
    s = State("synthetic", f"Compare week 8 scores in {name} and JAZU.")
    key = "90000000007"
    results = [f"At week 8 the {color} score fell by {i} points."
               for i, color in enumerate(("violet", "amber", "indigo", "blue"), 1)]
    doc = s.docs[key] = dict(key=key, pmid=key, title="Four scores after tint therapy", year=2004,
                             abstract="\n".join(["Methods: We enrolled adults.", *results, line]))
    lines = Harness.spans_of(None, doc)
    s.spans.update({sp["id"]: sp for sp in lines})
    nodes = {key: graph(lines, dict(name=name, identity=7, population=2))}
    pool = {f"C{i}": dict(text=text, spans=[f"{key}#a{i}", key + "#a0"])
            for i, text in enumerate(results, 1)}
    pool["C1"]["spans"].append(REG_ID)
    facets = [dict(part="Score", ids=[i]) for i in pool]
    s.events.append(dict(stage="scope_pool", candidates=pool, eligible=list(pool), facets=facets))
    return Finish().exercise(example=(s, (pool, nodes, facets)), picks=list(pool),
                             revision=objections(*pool), appeal=objections(*pool) if veto else objections(),
                             limit=4, facet_appeal=enabled)


def funded_reports(calls):
    data = json.loads(calls[2][0][1]["content"])
    return [item["reports"][0] for item in data["proposals"].values()]


class Funding(unittest.TestCase):
    def test_four_picks_through_merge(self):
        calls, merge, s, pool = funded_finish()
        control, _, _, _ = funded_finish(enabled=False)
        self.assertEqual(control[:2], calls[:2])
        self.assertEqual(control[2][1:], calls[2][1:])
        self.assertNotIn(FUNDED, control[2][0][1]["content"])
        self.assertEqual(merge["selected"], list(pool))
        self.assertEqual(s.answer, list(pool.values()))
        self.assertEqual([REG_ID in r["spans"] for r in s.answer], [True, False, False, False])
        reports = funded_reports(calls)
        self.assertEqual(reports[0]["evidence"][REG_ID], FUNDED)
        self.assertNotIn("report_context", reports[0])
        for r in reports[1:]:
            self.assertNotIn(REG_ID, r["evidence"])
            self.assertEqual(r.get("report_context"), {REG_ID: FUNDED})
        repeated, blocked, state, _ = funded_finish(veto=True)
        self.assertEqual(calls, repeated)
        self.assertTrue(blocked["fallback"])
        self.assertEqual(state.answer, [])

    def context(self, line=FUNDED, name="QVEX-7", *, title="Pulse changes", claim=None, extra="", edit=None):
        s, pool, nodes = prefix()
        key = "90000000002"
        result = "The pulse score fell at week 8."
        doc = s.docs[key]
        doc.update(title=title, abstract="\n".join([result, line, extra]))
        lines = Harness.spans_of(None, doc)
        s.spans.update({sp["id"]: sp for sp in lines})
        pool["C2"].update(text=claim or result, spans=[key + "#a0"])
        node = nodes[key] = graph(lines, dict(name=name, identity=3))
        if edit:
            edit(node)
        item = pair(s, pool, nodes)["treatment"]["data"]["proposals"]["C2"]
        report, = item["reports"]
        self.assertEqual(report["evidence"], {key + "#a0": result})
        return report.get("report_context", {})

    def test_institution_and_sentence_punctuation(self):
        for case, line in PUNCTUATION.items():
            with self.subTest(case=case):
                calls, merge, state, pool = funded_finish(line=line, name="HARBOR")
                self.assertEqual(merge["selected"], list(pool))
                self.assertEqual(state.answer, list(pool.values()))
                for pos, report in enumerate(funded_reports(calls)):
                    self.assertEqual(REG_ID in report["evidence"], pos == 0)
                    self.assertEqual(report.get("report_context", {}), {} if pos == 0 else {REG_ID: line})
                    self.assertEqual(REG_ID in state.answer[pos]["spans"], pos == 0)
                repeated, blocked, after, _ = funded_finish(line=line, name="HARBOR", veto=True)
                self.assertEqual(calls, repeated)
                self.assertTrue(blocked["fallback"])
                self.assertEqual(after.answer, [])

    def test_single_institution_with_and_without_optional_words(self):
        for sponsor in ("Coastal Air, Water and Climate Council", "Institute of Air, Water, and Climate",
                        "Coastal Air and Water Council", "Coastal Climate Council"):
            line = BOTH.replace(INSTITUTE + " and others", sponsor)
            with self.subTest(sponsor=sponsor):
                self.assertEqual(self.context(line, "HARBOR", claim="In HARBOR, 15 adults improved."),
                                 {"90000000002#a1": line})
        for sponsor in ("Health, Care, and Safety", "Health, , and Safety Institute",
                        "Regional Health,, Care, and Safety Institute", "Regional Health and",
                        "Care Trust and Safety Institute", "Air Trust, Care Council, and Safety Institute",
                        "Regional Health, JAZU, and Safety Institute", "Air, Water, and JAZU Trial Institute",
                        "Climate, Safety Institute and", "Training. More Text", "Air, Lab Inc., and Health Institute"):
            with self.subTest(sponsor=sponsor):
                self.assertFalse(self.context(BOTH.replace(INSTITUTE + " and others", sponsor), "HARBOR"))

    def test_punctuation_does_not_relax_identity_or_sentence_boundaries(self):
        for line in (BOTH.replace("HARBOR ", ""), BOTH.replace("HARBOR", "HARBOR and JAZU"),
                     BOTH.replace("HARBOR", "HARBOR I and II"), BOTH.replace("HARBOR", "HARBOR-8"),
                     BOTH.replace("HARBOR", "other trial HARBOR"), BOTH.replace("HARBOR", "HARBOR [2]"),
                     BOTH.replace("NCT00000001", "NCT00000001, NCT00000002"),
                     BOTH.replace("NCT00000001", ""), BOTH.replace(".)", "..)"), BOTH + ".",
                     BOTH + " further results followed.", BOTH.replace(";", ". mortality fell;"),
                     BOTH.replace(";", "; prior study;"), "Reference 4 " + BOTH):
            with self.subTest(line=line):
                self.assertFalse(self.context(line, "HARBOR"))
        self.assertFalse(self.context(BOTH, "HARBOR", edit=lambda n: n.update(edges={})))
        self.assertFalse(self.context(BOTH, "HARBOR", edit=lambda n: n.update(name="HARBOR II")))
        self.assertFalse(self.context(BOTH, "HARBOR", extra="Registered as NCT00000001."))
        self.assertFalse(self.context(BOTH, "HARBOR", claim="The JAZU trial reported a difference."))

    def test_coordinated_studies_and_elided_versions(self):
        line = BOTH.replace("HARBOR", "HARBOR I")
        for label in ("HARBOR I and II", "HARBOR I/II", "HARBOR I, II", "HARBOR I & II",
                      "HARBOR I vs JAZU", "JAZU and HARBOR I", "HARBOR II", "HARBOR"):
            with self.subTest(label=label):
                self.assertFalse(self.context(line, "HARBOR I", title=label + " trial"))
                self.assertFalse(self.context(line, "HARBOR I", claim=label + " reported lower scores."))
        for name, label in (("HARBOR 1", "HARBOR 1 and 2"), ("HARBOR-7", "HARBOR-7 and -8")):
            self.assertFalse(self.context(BOTH.replace("HARBOR", name), name, title=label))
        self.assertTrue(self.context(BOTH, "HARBOR", claim="In HARBOR, RST decreased."))
        self.assertTrue(self.context(line, "HARBOR I", claim="In HARBOR I, 16% reported less pain."))
        self.assertEqual(self.context(line, "HARBOR I", title="The HARBOR I trial"),
                         {"90000000002#a1": line})

    def test_registration_forms_and_full_name(self):
        for name, line in (
            ("QVEX-7", FUNDED),
            ("XORIN II", "(Funded by Fable Labs; XORIN II ClinicalTrials.gov number, NCT99000007 .)"),
            ("VALE", "(Supported by the Linden Institute; VALE trial registration: ISRCTN99000007)."),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.context(line, name), {"90000000002#a1": line})
        for name in ("", "QVEX", "QVEX-70", "qvex-7", "Different"):
            self.assertFalse(self.context(edit=lambda n: n.update(name=name)))
        self.assertFalse(self.context(FUNDED.replace("QVEX-7", "QVEX II"), "QVEX"))

    def test_identity_and_registration_must_share_one_pointer(self):
        for edit in (
            lambda n: n.update(edges={}),
            lambda n: n["edges"].update(identity=["90000000002#a0"]),
            lambda n: n["edges"]["identity"].append("90000000002#a0"),
            lambda n: n.update(registrations={"NCT99000007": ["90000000002#a0"]}),
            lambda n: n["registrations"].clear(),
            lambda n: n["sources"].remove("90000000002#a1"),
        ):
            self.assertFalse(self.context(edit=edit))
        for code in ("NCT99000007", "NCT99000008"):
            self.assertFalse(self.context(extra="Another registration: " + code + "."))

    def test_no_embedded_citations_other_trials_or_results(self):
        for bad in (
            "See reference 8 " + FUNDED, FUNDED + " [8]", FUNDED + " Further details.",
            FUNDED.replace("Funded by", "As cited in"), FUNDED.replace("QVEX-7", "related trial QVEX-7"),
            FUNDED.replace("QVEX-7", "JAZU and QVEX-7"), FUNDED.replace("QVEX-7", "QVEX-7 and II"),
            FUNDED.replace("Virela Foundation", "JAZU trial"), FUNDED.replace(";", ". The study ended;"),
            FUNDED.replace(";", "; JAZU registration: NCT99000008;"),
            FUNDED.replace(";", "; 3 deaths;"), FUNDED.replace(".)", ", reducing events by 8%.)"),
            FUNDED.replace(".)", ". events decreased.)"), FUNDED.replace(".)", ", NCT99000007.)"),
            FUNDED.replace("NCT", "ISRCTN"), FUNDED.replace("by the", "by the previous trial and the"),
        ):
            with self.subTest(bad=bad):
                self.assertFalse(self.context(bad))

    def test_conflicting_candidate_or_source(self):
        self.assertFalse(self.context(claim="JAZU: the score fell."))
        for other in ("The JAZU trial", "The JAZU study", "The QVEX trial", "QVEX-70", "QVEX II",
                      "In JAZU, treatment", "In the JAZU group, treatment", "JAZU showed benefit and"):
            with self.subTest(other=other):
                self.assertFalse(self.context(claim=other + " showed lower pulse scores."))
                self.assertFalse(self.context(title=other + " in adults"))


def prefix():
    s, (pool, nodes, _) = fixture()
    s.events.extend([dict(stage="scope_pick", response=dict(ids=["C1", "C2"])),
                     dict(stage="scope_revision", response=objections("C2"))])
    return s, pool, nodes


def pair(s, pool, nodes):
    return scope.reconstruct_appeals(s, pool, nodes, max_sentences=2)


class Binding(unittest.TestCase):
    def setUp(self):
        self.s, self.pool, self.nodes = prefix()
        self.key = "90000000002"
        self.row = self.pool["C2"]
        self.doc = self.s.docs[self.key]
        self.doc["title"] = "Pulse score in a blinded comparison"
        self.row["spans"] = [self.key + "#a1"]
        self.remap()

    def remap(self):
        lines = Harness.spans_of(None, self.doc)
        self.s.spans.update({sp["id"]: sp for sp in lines})
        self.node = self.nodes[self.key] = graph(lines, dict(
            name="JAZU", identity=4, population=2, intervention=2, comparator=2, conditions=2))

    def proposal(self):
        data = pair(self.s, self.pool, self.nodes)["treatment"]["data"]
        self.assertEqual(list(data["proposals"]), ["C2"])
        return data["proposals"]["C2"]

    def test_uncited_context_is_literal_and_separate(self):
        report, = self.proposal()["reports"]
        self.assertEqual(report["evidence"], {self.key + "#a1": self.row["text"]})
        self.assertEqual(report["report_context"], {
            self.key + suffix: self.s.spans[self.key + suffix]["text"] for suffix in ("#a2", "#a0")})
        self.assertEqual(report["indexed_report_year"], 2002)
        self.assertEqual(report["title"], self.doc["title"])
        self.assertNotIn("study", report)
        self.assertNotIn("registrations", report)
        self.assertEqual(self.row["spans"], [self.key + "#a1"])

    def test_identity_without_registration(self):
        self.doc["abstract"] = self.doc["abstract"].split("Trial registration:")[0] + "This trial was named JAZU."
        self.remap()
        self.assertEqual(self.proposal()["reports"][0]["report_context"][self.key + "#a2"],
                         "This trial was named JAZU.")

    def test_printed_registration_and_no_assumed_version(self):
        self.doc["abstract"] = self.doc["abstract"].replace("Trial registration: JAZU trial",
                                                            "JAZU-80 trial registration:")
        self.remap()
        report, = self.proposal()["reports"]
        self.assertEqual(report["report_context"][self.key + "#a2"],
                         "JAZU-80 trial registration: (NCT99000002).")
        self.row["text"] = "In JAZU-8, the pulse score fell."
        self.assertNotIn("report_context", self.proposal()["reports"][0])

    def test_no_verifier_or_predicted_input(self):
        baseline = self.proposal()
        self.node.update(name="GUESS", findings=[dict(text="INVENTED")], response="EARLIER")
        self.s.events[-1].update(response=objections("C2", reason="Initial exclusion"), decision="VETO")
        self.s.events[-2]["response"]["ids"] = ["C1"]  # now a fill, same payload
        self.s.events[0]["facets"][1]["part"] = "FACET_GUESS"
        self.s.events.insert(0, dict(stage="study_check", accepted=True, response=dict(reason="EARLIER")))
        self.s.answer = [dict(text="UNRELATED", spans=[])]
        self.s.evidence = ["90000000001#a2"]
        self.assertEqual(self.proposal(), baseline)
        self.assertIn("GUESS", str(pair(self.s, self.pool, self.nodes)["control"]))
        self.assertEqual(set(pair(self.s, self.pool, self.nodes)["treatment"]["data"]), {"question", "proposals"})

    def test_unresolved_map_never_augments_an_intact_original(self):
        for defect in ("missing", "foreign", "membership", "registration", "edge", "stale", "changed_id"):
            with self.subTest(defect=defect):
                self.remap()
                if defect == "missing":
                    self.nodes.pop(self.key)
                elif defect == "foreign":
                    self.node["key"] = "90000000001"
                elif defect == "membership":
                    self.node["sources"].remove(self.row["spans"][0])
                elif defect == "registration":
                    self.node["registrations"] = {"NCT99000002": [self.key + "#a0"]}
                elif defect == "edge":
                    self.node["edges"]["identity"] = ["90000000001#a2"]
                elif defect == "stale":
                    self.s.spans[self.key + "#a2"]["text"] = "Trial registration: NCT99000001."
                else:
                    self.s.spans[self.key + "#a0"]["id"] = "90000000001#a0"
                report, = self.proposal()["reports"]
                self.assertNotIn("report_context", report)
                self.assertEqual(list(report["evidence"].values()), [self.row["text"]])

    def test_stale_original_does_not_rebind(self):
        for defect in ("key", "pmid", "id", "offset", "text", "view"):
            with self.subTest(defect=defect):
                s, pool, nodes = prefix()
                doc = s.docs[self.key]
                sp = s.spans[self.key + "#a1"]
                if defect == "key":
                    del doc["key"]
                elif defect == "pmid":
                    doc["pmid"] = "90000000001"
                elif defect == "id":
                    sp["id"] = "90000000001#a1"
                elif defect == "view":
                    del sp["view"]
                elif defect == "offset":
                    doc["abstract"] = "Extra line.\n" + doc["abstract"]
                else:
                    sp["text"] = "Contaminated evidence."
                item = pair(s, pool, nodes)["treatment"]["data"]["proposals"]["C2"]
                self.assertEqual(item, dict(text=pool["C2"]["text"], reports=[], incomplete=True))

    def test_multiple_studies_or_versions_no_extra_context(self):
        abstract = self.doc["abstract"]
        for extra in ("Pooled analysis.", "Data from QVEX and JAZU trials.",
                      "The QVEX trial also enrolled adults.", "Trial registration: ISRCTN99000003.",
                      "JAZU-18 and JAZU-180 shared a protocol."):
            with self.subTest(extra=extra):
                self.doc["abstract"] = abstract + "\n" + extra
                self.remap()
                self.assertNotIn("report_context", self.proposal()["reports"][0])

    def test_mixed_original_separates_reports(self):
        self.row["spans"].append("90000000001#a1")
        reports = self.proposal()["reports"]
        self.assertEqual([r["pmid"] for r in reports], [self.key, "90000000001"])
        for r in reports:
            self.assertNotIn("report_context", r)
            self.assertEqual(list(r["evidence"]), [r["pmid"] + "#a1"])

    def test_dates_effects_and_identifiers_never_join(self):
        result = "In 2002 participants enrolled in 1998 the estimate was 0.08 (95% CI 0.04 to 0.18)."
        self.doc.update(year=2013, abstract="\n".join([
            "Of those randomly assigned, 8 deaths occurred at 8 mg.", result,
            "Prior work was registered as NCT99000008.", "Methods: 8 mg reduced events (p < 0.05)."]))
        self.remap()
        self.node["edges"]["conditions"] = [self.key + "#a3"]
        self.node["name"] = "GUESS-8"
        self.s.question = "Compare GUESS-8 and GUESS-80 published in 2002 for the 8 mg dose."
        self.row["text"] = result
        report, = self.proposal()["reports"]
        self.assertEqual(report, dict(pmid=self.key, indexed_report_year=2013, title=self.doc["title"],
                                      evidence={self.key + "#a1": result}))
        self.doc["year"] = None
        self.assertIsNone(self.proposal()["reports"][0]["indexed_report_year"])

    def test_fulltext_address(self):
        key = "PMC90000000002"
        sid = key + ":7.s0"
        doc = self.s.docs[key] = Harness._stub(key, key)
        doc["passages"][key + ":7"] = dict(section="Observations", text="One result at week 8.")
        self.s.spans[sid], = Harness.spans_of(None, doc)
        self.row.update(spans=[sid], text="One result at week 8.")
        self.assertEqual(self.proposal()["reports"], [dict(pmcid=key, evidence={sid: self.row["text"]})])
        doc["pmcid"] = "PMC90000000001"
        self.assertEqual(self.proposal()["reports"], [])

    def test_bounds_do_not_slice_or_substitute(self):
        self.doc["abstract"] = "Methods: We enrolled 4 adults.\n" + "long " * 650 + "result."
        self.remap()
        self.row["spans"].append(self.key + "#a0")
        item = self.proposal()
        self.assertTrue(item["incomplete"])
        self.assertEqual(item["reports"][0]["evidence"], {})
        self.assertNotIn("report_context", item["reports"][0])

    def test_reconstruction_boundary(self):
        s, pool, nodes = prefix()
        expected = pair(s, pool, nodes)
        copy = pair(s, pool, nodes)
        copy["control"]["schema"].clear()
        self.assertEqual(copy["treatment"], expected["treatment"])
        self.assertEqual(pair(s, pool, nodes), expected)
        wrong = deepcopy(pool)
        wrong["C2"]["text"] = "Altered."
        with self.assertRaises(ValueError):
            pair(s, wrong, nodes)
        with self.assertRaises(ValueError):
            scope.reconstruct_appeals(s, pool, nodes, max_sentences=2, facets=[])
        logged = s.events.pop(0)
        self.assertEqual(scope.reconstruct_appeals(s, pool, nodes, max_sentences=2, facets=logged["facets"]),
                         expected)
        with self.assertRaises(ValueError):
            pair(s, pool, nodes)
        s.events.append(dict(stage="scope_appeal", response=objections("C2")))
        with self.assertRaises(ValueError):
            pair(s, pool, nodes)


def check_funding(*, punctuation=False):
    """Compare real finish calls with the pinned pre-change appeal implementation."""
    source = sys.stdin.buffer.read()
    expected = ("9dff36c0b2dd484e71ef602b8ac34f252bd6738b8403cbdcfeb7e83283c51ca1" if punctuation else
                "30bce83af2349dd4ae5456d8c78dfc053278d15748b2fca6fc0b70d5c2e23cfa")
    if hashlib.sha256(source).hexdigest() != expected:
        raise ValueError("Expected scope_appeal.py at " + ("1257878a" if punctuation else "82bc8f09"))
    prior = ModuleType("medharness.prior_appeal")
    prior.__package__ = "medharness"
    exec(compile(source, "prior/scope_appeal.py", "exec"), vars(prior))
    for case, line in (PUNCTUATION if punctuation else {"original": FUNDED}).items():
        compare_funding(prior, case, line, "HARBOR" if punctuation else "QVEX-7")


def compare_funding(prior, case, line, name):
    check = Funding()
    new, merge, state, _ = funded_finish(line=line, name=name)
    with patch.object(sys.modules["medharness"], "scope_appeal", prior):
        old, earlier, before, _ = funded_finish(line=line, name=name)
    check.assertEqual(old[:2], new[:2])
    check.assertEqual(old[2][1:], new[2][1:])
    check.assertEqual(old[2][0][0], new[2][0][0])
    check.assertEqual((earlier["selected"], before.answer, before.evidence),
                      (merge["selected"], state.answer, state.evidence))
    check.assertEqual([REG_ID in r["evidence"] for r in funded_reports(old)], [True, False, False, False])
    old_data, new_data = [json.loads(c[2][0][1]["content"]) for c in (old, new)]
    for cid in ("C2", "C3", "C4"):
        report, = new_data["proposals"][cid]["reports"]
        check.assertEqual(report.pop("report_context"), {REG_ID: line})
    check.assertEqual(old_data, new_data)
    print(f"Synthetic finish ({case}): registration visible on 1/4 -> 4/4. Only C2-C4 report_context changed.")


def check_base():
    """Compare directly with the pinned original scope_synthesis.py supplied by local Git."""
    source = sys.stdin.buffer.read()
    if hashlib.sha256(source).hexdigest() != "9ed1dd1c8cf150f925920c1ca24caede888190970437d3456e4b43653da10d3a":
        raise ValueError("Expected the original scope_synthesis.py at 105d398f")
    original = ModuleType("medharness.original")
    original.__package__ = "medharness"
    exec(compile(source, "base/scope_synthesis.py", "exec"), vars(original))
    check = Finish()
    error = RuntimeError("scripted failure")
    cases = product([["C1", "C2"], ["C2"], []],
                    [objections("C2"), objections("C1", "C2"), objections(), error],
                    [objections(), objections("C2"), objections("C1", "C2"), error],
                    [True, False], [2, 1])
    _, (pool, _, facets) = fixture()
    total = 0
    for picks, first, second, guard, limit in cases:
        args = dict(picks=picks, revision=first, guard=guard, limit=limit)
        ids = original.preserve(picks, facets, pool, limit)
        if first is not error and any(v["id"] in ids for v in first["violations"]):
            args["appeal"] = second
        baseline, _, expected, _ = check.exercise(module=original, **args)
        for flag in ({}, {"facet_appeal": False}, {"facet_appeal": 1}, {"facet_appeal": True}):
            actual, _, state, _ = check.exercise(**args, **flag)
            for event in expected.events + state.events:
                event.pop("seconds", None)
            check.assertEqual(expected, state)
            if flag.get("facet_appeal") is True and len(baseline) == 3:
                check.assertEqual(baseline[:2], actual[:2])
                check.assertEqual(baseline[2][1:], actual[2][1:])
            else:
                check.assertEqual(baseline, actual)
            total += 1
    print(f"{total} paired scripted comparisons passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--requests"]:
        print(json.dumps(pair(*prefix()), ensure_ascii=False, indent=2))
    elif sys.argv[1:] in (["--check-funding"], ["--check-punctuation"]):
        check_funding(punctuation=sys.argv[1] == "--check-punctuation")
    elif sys.argv[1:] == ["--check-base"]:
        check_base()
    else:
        unittest.main()
