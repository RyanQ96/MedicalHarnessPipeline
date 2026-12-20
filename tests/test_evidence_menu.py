"""CPU-only fixtures. No recorded questions, model clients or search backends."""

from hashlib import sha256
import json
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from medharness import _writer_contract, evidence_menu, export, full_writer, scope_synthesis
from medharness.pipeline import Harness
from tests.test_report_contract import sample


def fixture(groups=(("C1", "C2"),), size=2):
    s = sample()
    s.events.pop()
    candidates = {f"C{i}": deepcopy(r) for i, r in enumerate(s.answer, 1)}
    s.answer = s.answer[:1]
    s.evidence = list(s.answer[0]["spans"])
    for i in range(3, size + 1):
        key = str(300 + i)
        text = f"Group {i} had lower mortality."
        s.docs[key] = dict(key=key, pmid=key, title="Additional report", year=2018, abstract=text)
        sid = key + "#a0"
        s.spans[sid] = Harness.spans_of(None, s.docs[key])[1]
        row = dict(text=text, spans=[sid])
        candidates["C" + str(i)] = row
        s.events.append(dict(stage="report_read", key=key, sources=[sid], error=None))
        s.events.append(
            dict(
                stage="report_check",
                candidate=deepcopy(row),
                key=key,
                result_ids=[sid],
                context_ids=[],
                response=dict(supported=True),
                flags=[],
                accepted=True,
                error=None,
            )
        )
    raw = dict(facets=[dict(part=f"private nomination {j}", ids=list(g)) for j, g in enumerate(groups)])
    facets = scope_synthesis.clean_facets(raw, candidates)
    nominees = {cid for f in facets for cid in f["ids"]}
    s.events.append(dict(stage="scope_review", response=raw, error=None))
    s.events.append(
        dict(
            stage="scope_pool",
            candidates=candidates,
            eligible=[k for k in candidates if k in nominees],
            facets=facets,
        )
    )
    return s


def vote(stage, cid="C2", reason="private decision", error=None):
    return dict(stage=stage, error=error, response=dict(violations=[dict(id=cid, reason=reason)]))


def added(s):
    return [x["candidate_id"] for x in evidence_menu.project(s)[3]["added"]]


def config(menu=True):
    option = dict(enabled=True, order="uses_first", revision="complete_comparisons")
    if menu:
        option["evidence_menu"] = True
    return dict(full_writer=option)


def exercise(state, menu=True, choose="U1", failure=None):
    """Drive Harness.run after a synthetic terminal checkpoint through actual delivery."""
    h = object.__new__(Harness)
    h.cfg = config(menu)
    h.initial = lambda *args: (state, False)
    calls = []
    text = (
        "North mortality HR 0.76." if choose == "U1" else "South mortality acceleration factor was 0.76."
    )

    def offline(cfg, tag, raw):
        calls.append(raw)
        replies = [
            dict(sentences=[dict(uses=[choose], text=text)]),
            dict(sentence1=text),
            dict(sentences=[dict(index=1, supported=failure != "local", defect="")]),
            dict(residual_safe=failure != "whole", reject=[], defect=""),
        ]
        return dict(
            finish="length" if failure == "complete" and len(calls) == 2 else "stop",
            value=replies[len(calls) - 1],
            prompt=4,
            completion=3,
        )

    with patch.object(full_writer, "_local", side_effect=offline):
        h.run(state.qid, state.question)
    return calls, export.render(state, "synthetic", "dry")


class Menu(unittest.TestCase):
    def test_absent_facets_first_then_increment_within_id_order(self):
        s = fixture((("C1", "C2"), ("C4", "C3"), ("C4", "C5")), 5)
        audit = evidence_menu.project(s)[3]
        self.assertEqual([a["candidate_id"] for a in audit["added"]], ["C4", "C5", "C2"])
        self.assertEqual([a["facet"] for a in audit["added"]], [2, 3, 1])
        self.assertEqual([a["originally_present"] for a in audit["added"]], [False, False, True])
        self.assertEqual(audit["skipped"][0]["reason"], "duplicate_finding")

    def test_four_card_cap_and_one_per_facet(self):
        s = fixture((("C1", "C2"), ("C4", "C3"), ("C5",), ("C6",), ("C7",), ("C8",)), 8)
        self.assertEqual(added(s), ["C4", "C5", "C6", "C7"])

    def test_event_lineage_after_raw_facet_cleanup(self):
        s = fixture(((), ("illegal", "C2", "C2")))
        before = deepcopy(s)
        payload, aliases, excluded, a = evidence_menu.project(s)
        self.assertEqual(s, before)
        self.assertEqual(excluded, [])
        self.assertEqual((a["review_event"], a["pool_event"]), (5, 6))
        (item,) = a["added"]
        self.assertEqual((item["raw_facet"], item["facet"]), (2, 1))
        self.assertEqual((item["read_events"], item["check_events"]), ([3], [4]))
        self.assertEqual((item["result"], item["context"]), (["202#a0"], ["202#a1"]))
        self.assertEqual(
            [aliases[sid] for sid in payload["cards"][-1]["source_ids"]], item["result"] + item["context"]
        )
        self.assertEqual(item["new_spans"], item["result"] + item["context"])

    def test_duplicate_check_same_role_and_ambiguous_role(self):
        s = fixture()
        s.events.insert(4, deepcopy(s.events[3]))
        self.assertEqual(evidence_menu.project(s)[3]["added"][0]["check_events"], [4, 5])
        s.events[4]["result_ids"] = ["202#a0", "202#a1"]
        self.assertEqual(added(s), [])
        self.assertIn("role_conflict", [d["reason"] for d in evidence_menu.project(s)[3]["skipped"]])

    def test_cross_report_or_claim_only_cannot_qualify(self):
        s = fixture((("C2", "C3"),), 3)
        s.events[3]["accepted"] = False
        s.events.insert(4, dict(stage="claim_decision", sentence_id="X", result=s.events[3]["candidate"]))
        s.events[-1]["candidates"]["C3"]["spans"].append("202#a0")
        audit = evidence_menu.project(s)[3]
        self.assertEqual([x["reason"] for x in audit["skipped"]], ["no_atomic_check", "cross_report"])
        self.assertEqual(audit["added"], [])

    def test_no_prior_verified_row_from_late_history(self):
        s = fixture()
        check = s.events.pop(3)
        s.events.append(check)
        s.events.append(dict(stage="reconsider_verdict", accept=True, row=check["candidate"]))
        self.assertEqual(added(s), [])

    def test_eligible_not_sufficient_and_membership_required(self):
        s = fixture((("C1",),))
        s.events[-1]["eligible"].append("C2")
        self.assertEqual(added(s), [])
        s = fixture()
        s.events[-1]["eligible"].remove("C2")
        self.assertEqual(added(s), [])
        s = fixture()
        s.events[-2]["response"]["facets"][0]["ids"] = ["C1"]
        self.assertEqual(evidence_menu.project(s)[3]["status"], "invalid_history")
        self.assertEqual(added(s), [])

    def test_proof_must_match_text_and_order(self):
        for defect in ("text", "spans", "flag", "window", "stale", "duplicate", "foreign"):
            with self.subTest(defect=defect):
                s = fixture()
                c = s.events[-1]["candidates"]["C2"]
                if defect == "text":
                    c["text"] += " Altered."
                if defect == "spans":
                    c["spans"].reverse()
                if defect == "flag":
                    s.events[3]["flags"] = ["unsafe"]
                if defect == "window":
                    s.events[2]["sources"] = ["202#a0"]
                if defect == "stale":
                    s.spans["202#a1"]["text"] = "Stale evidence."
                if defect == "duplicate":
                    c["spans"].append("202#a1")
                if defect == "foreign":
                    s.spans["202#a1"]["key"] = "101"
                self.assertEqual(evidence_menu.project(s)[:3], full_writer.project(s))

    def test_same_source_set_and_no_incremental_source(self):
        for spans, expected in [
            (["101#a1", "101#a0"], "duplicate_citations"),
            (["101#a0"], "no_new_source"),
        ]:
            s = fixture()
            s.events[-1]["candidates"]["C2"] = dict(spans=spans, text="An alternative formulation.")
            self.assertEqual(evidence_menu.project(s)[3]["skipped"][-1]["reason"], expected)
            self.assertEqual(added(s), [])

    def test_shared_sources_reuse_original_aliases_without_path_changes(self):
        s = fixture()
        s.answer.append(dict(text="The adults.", spans=["202#a1"]))
        s.answer.insert(0, dict(text="Comparison.", spans=["101#a0", "202#a0"]))
        base, ids, excluded = full_writer.project(s)
        p, aliases, ignored, a = evidence_menu.project(s)
        self.assertEqual(excluded, ignored)
        self.assertEqual(ignored, [1])
        self.assertEqual(p["cards"][:2], base["cards"])
        self.assertEqual({k: aliases[k] for k in ids}, ids)
        self.assertEqual(len(aliases), len(ids) + 1)
        self.assertEqual(a["added"][0]["new_spans"], ["202#a0"])
        self.assertEqual(p["cards"][-1]["source_ids"], ["S4", p["cards"][1]["source_ids"][0]])

    def test_only_effective_two_stage_veto_excludes(self):
        revision = vote("scope_revision")
        second = vote("scope_appeal")
        for events in [
            [revision],
            [second],
            [revision, vote("scope_appeal", reason="  ")],
            [revision, vote("scope_appeal", "C1")],
            [revision, vote("scope_appeal", error="truncated")],
        ]:
            s = fixture()
            s.events.extend(events)
            self.assertEqual(added(s), ["C2"])
        s = fixture((("C2", "C3"),), 3)
        s.events.extend([revision, second])
        audit = evidence_menu.project(s)[3]
        self.assertEqual(audit["vetoed"], ["C2"])
        self.assertEqual(audit["scope_decisions"]["scope_appeal"]["event"], 10)
        self.assertEqual(audit["skipped"][0]["reason"], "scope_veto")
        self.assertEqual(added(s), ["C3"])

    def test_only_first_scope_pass_and_original_presence(self):
        s = fixture()
        s.events.append(dict(stage="scope_merge", selected=["C2"]))
        s.events.extend([*deepcopy(s.events[4:6]), vote("scope_revision"), vote("scope_appeal")])
        self.assertEqual(added(s), ["C2"])

    def test_late_final_card_changes_which_facet_gets_priority(self):
        s = fixture((("C1", "C2"), ("C3", "C4")), 4)
        c = s.events[-1]["candidates"]
        s.events.extend(
            [
                dict(stage="scope_merge", selected=["C1"]),
                dict(stage="reconsider_verdict", row=c["C3"], accept=True),
            ]
        )
        s.answer = [deepcopy(c["C3"])]
        self.assertEqual(added(s), ["C1", "C4"])

    def test_table_build_ignores_unrelated_fields_and_post_selection_annotations(self):
        s = fixture()
        before = evidence_menu.project(s)
        s.events.append(dict(stage="other", answer="PRIVATE-EXAMPLE", score=1))
        s.plan = {"annotation": "PRIVATE-EXAMPLE"}
        s.qid = "PRIVATE-EXAMPLE"
        self.assertEqual(before, evidence_menu.project(s))

    def test_empty_or_cross_only_keeps_no_single_report(self):
        for answer in ([], [dict(text="A contrast.", spans=["101#a0", "202#a0"])]):
            s = fixture()
            s.answer = answer
            self.assertEqual(exercise(s)[0], [])
            self.assertEqual(s.events[-1]["reason"], "no_single_report")


class Delivery(unittest.TestCase):
    def test_no_addition_is_byte_identical_even_with_double_veto(self):
        for mode in ("absent", "selected", "veto", "malformed"):
            s = fixture()
            if mode == "absent":
                s.events = s.events[:4]
            if mode == "selected":
                s.answer.append(s.events[3]["candidate"])
            if mode == "veto":
                s.events.extend([vote("scope_revision"), vote("scope_appeal")])
            if mode == "malformed":
                s.events[-1]["facets"][0]["ids"].reverse()
            baseline = exercise(deepcopy(s), menu=False)
            control = exercise(s)
            self.assertEqual(baseline, control)
            self.assertEqual(len(control[0]), 4)
            self.assertFalse(s.events[-1]["evidence_menu"]["added"])

    def test_frozen_b2_request_and_export_digests(self):
        # From 09e7784 full_writer.deliver with the same synthetic callbacks.
        expected = {
            None: "e4d31d59723301e29bca085d8e7b75a95d37fb245dc5c28ef361c90b9bc28687",
            "complete": "d3047317550b6ffb7a5eae45e139faa2e07ea715f80436d80a2154803fc3e533",
            "local": "ede786db11839ed863d0ee67c12a09e17746f4969f38217fd2d4aae70378518a",
            "whole": "e4d31d59723301e29bca085d8e7b75a95d37fb245dc5c28ef361c90b9bc28687",
        }
        for menu in (False, True):
            for failure, digest in expected.items():
                s = fixture()
                s.events.extend([vote("scope_revision"), vote("scope_appeal")])
                calls, rendered = exercise(s, menu=menu, failure=failure)
                self.assertEqual(
                    sha256(
                        b"".join(calls) + json.dumps(rendered, ensure_ascii=False).encode()
                    ).hexdigest(),
                    digest,
                )

    def test_only_first_call_changes_when_new_card_is_not_chosen(self):
        s = fixture()
        control = deepcopy(s)
        baseline, original = exercise(control, menu=False)
        with patch("medharness.report_scope.stages", side_effect=AssertionError("regex")):
            experimental, rendered = exercise(s)
        self.assertEqual(original, rendered)
        self.assertEqual(s.evidence, control.evidence)
        self.assertNotEqual(baseline[0], experimental[0])
        self.assertEqual(baseline[1:], experimental[1:])
        wire = json.loads(experimental[0])
        p = json.loads(wire["messages"][1]["content"])
        self.assertEqual(set(p), {"question", "sources", "cards"})
        self.assertTrue(all(set(c) == {"id", "text", "source_ids"} for c in p["cards"]))
        self.assertEqual(wire["messages"][0]["content"], _writer_contract.WRITE)
        self.assertNotIn(b"private nomination", experimental[0])
        self.assertNotIn(b"evidence_menu", experimental[0])
        self.assertNotIn(b"provenance", experimental[0])
        self.assertEqual(wire["response_format"]["json_schema"]["schema"], _writer_contract.schema(p, "B"))
        self.assertNotIn("evidence_menu", control.events[-1])

    def test_new_card_is_offered_never_injected(self):
        s = fixture()
        calls, rendered = exercise(s, choose="U2")
        self.assertEqual(len(calls), 4)
        self.assertEqual(s.answer, [s.events[3]["candidate"]])
        self.assertEqual(s.evidence, ["101#a0", "101#a1", "202#a0", "202#a1"])
        self.assertEqual(len(rendered["references"]), 1)
        self.assertEqual(rendered["references"][0]["record_id"], "PMID: 202")
        self.assertEqual(export.verbatim_issues(s), [])
        self.assertEqual(s.events[-1]["uses"], [["U2"]])
        for wire in calls[1:]:
            self.assertNotIn(b"North mortality", wire)
            self.assertIn(b"South mortality", wire)

    def test_unadmitted_new_card_restores_original(self):
        for choose, failure in [("U2", "local"), ("U2", "whole"), ("U2", "complete"), ("U9", None)]:
            s = fixture()
            original = export.render(s, "synthetic", "dry")
            previous = deepcopy(s.evidence)
            calls, rendered = exercise(s, choose=choose, failure=failure)
            self.assertEqual(rendered, original)
            self.assertEqual(s.evidence, previous)
            self.assertTrue(s.events[-1]["fallback"])
            self.assertEqual(len(calls), {"local": 3, "whole": 4, "complete": 2, None: 1}[failure])

    def test_only_allowed_on_b2(self):
        s = fixture()
        cfg = config()
        cfg["full_writer"]["revision"] = "original"
        full_writer.deliver(SimpleNamespace(cfg=cfg), s, backend=lambda *_: self.fail("unexpected call"))
        self.assertEqual(s.events[-1]["reason"], "projection_failure")
