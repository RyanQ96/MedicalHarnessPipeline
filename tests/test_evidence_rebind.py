"""Offline evidence-path tests with invented reports and scripted ballots."""

import json
import unittest
from copy import deepcopy
from hashlib import sha256
from unittest.mock import patch

from medharness import evidence_rebind, export, full_writer, scope_synthesis
from medharness.pipeline import Harness
from tests.test_evidence_menu import config, vote
from tests.test_report_contract import sample

RESULT = "101#a0"
CONTEXT = "101#a1"
BASE = "North mortality HR 0.76."
EXTRA = "In North, mortality HR was 0.76 among 70 adults."
PLAIN = "In North, mortality HR was 0.76 among adults."
TAGS = ["write", "complete", "local", "whole", "rebind_local", "rebind_whole"]


def nominate(s, *groups):
    review, pool = s.events[-2:]
    review["response"] = dict(
        facets=[dict(part=f"private facet {i}", ids=list(ids)) for i, ids in enumerate(groups)]
    )
    pool["facets"] = scope_synthesis.clean_facets(review["response"], pool["candidates"])


def fixture():
    s = sample()
    s.docs["101"]["abstract"] = BASE + " Both groups enrolled 70 adults."
    s.spans.update({x["id"]: x for x in Harness.spans_of(None, s.docs["101"])})
    s.events.pop()
    new, south = s.answer
    s.events[0].update(stage="study_map", edges={}, findings=[])
    s.events[1]["stage"] = "study_check"
    s.answer = [
        south,
        dict(text=BASE, spans=[RESULT]),
        dict(text="North reported a mortality HR of 0.76.", spans=[RESULT]),
    ]
    s.evidence = south["spans"] + [RESULT]
    for i, row in enumerate(s.answer[1:], 1):
        sid = "A" + str(i)
        s.events.extend(
            [
                dict(
                    stage="check_sentence",
                    sentence_id=sid,
                    action="direct",
                    candidate=deepcopy(row),
                    verdict=dict(status="supported", flags=["direction_warning"] if i == 1 else []),
                ),
                dict(stage="claim_decision", sentence_id=sid, action="accept", result=deepcopy(row)),
            ]
        )
    pool = {f"C{i}": deepcopy(r) for i, r in enumerate([*s.answer, new], 1)}
    s.events.extend(
        [
            dict(stage="scope_review", error=None),
            dict(stage="scope_pool", candidates=pool, eligible=list(pool)),
        ]
    )
    nominate(s, ("C2", "C3", "C4"), ("C1",))
    for event in s.events:
        event["seconds"] = 0
    return s


def decode(raw):
    return json.loads(json.loads(raw)["messages"][1]["content"])


def ballot(i, ok=True):
    return dict(index=i, supported=ok, defect="" if ok else "missing evidence")


def execute(
    s,
    *,
    enable=True,
    uses=("U2", "U3"),
    text=EXTRA,
    local_false=(),
    whole=(),
    overrides=None,
    via_run=False,
    extra=False,
    menu=False,
):
    h = object.__new__(Harness)
    h.cfg = config(menu)
    if enable:
        h.cfg["full_writer"]["evidence_rebind"] = True
    h.initial = lambda *args: (s, False)
    calls = []
    draft = [
        dict(uses=["U1"], text=s.answer[0]["text"]),
        dict(uses=list(uses), text=BASE),
        dict(uses=["U1"], text="South enrolled adults."),
    ]
    if extra:
        draft.append(deepcopy(draft[1]))

    def backend(tag, raw):
        calls.append((tag, raw))
        body = decode(raw)
        if tag == "write":
            value = dict(sentences=draft)
        elif tag == "complete":
            value = {
                f"sentence{i}": text if i in (2, 4) else row["text"] for i, row in enumerate(draft, 1)
            }
        elif tag in ("local", "rebind_local"):
            value = dict(
                sentences=[
                    ballot(c["index"], tag != "local" or c["index"] not in local_false)
                    for c in body["cases"]
                ]
            )
        else:
            value = dict(reject=list(whole) if tag == "whole" else [], residual_safe=True, defect="")
        change = (overrides or {}).get(tag, {})
        if isinstance(change, Exception):
            raise change
        return dict(dict(value=value, prompt=101, completion=18, finish="stop"), **change)

    if via_run:
        with patch.object(
            full_writer, "_local", side_effect=lambda cfg, role, raw: backend(TAGS[len(calls)], raw)
        ):
            h.run(s.qid, s.question)
    else:
        full_writer.deliver(h, s, backend=backend)
    return calls, s.events[-1], export.render(s, "test", "dry")


class Rebind(unittest.TestCase):
    def unchanged(self, s, **kwargs):
        original = deepcopy(s)
        control, out0, rendered = execute(original, enable=False, **kwargs)
        calls, out, actual = execute(s, **kwargs)
        self.assertEqual(calls, control)
        self.assertEqual((actual, s.answer, s.evidence), (rendered, original.answer, original.evidence))
        self.assertEqual(out["attempts"], out0["attempts"])
        return out

    def test_duplicate_claim_paths_only_and_four_original_requests(self):
        before = fixture()
        s = deepcopy(before)
        control, prior, old = execute(deepcopy(s), enable=False)
        calls, out, actual = execute(s)
        self.assertEqual([k for k, _ in calls], TAGS)
        self.assertEqual(calls[:4], control)
        self.assertEqual(s.cost()["llm_calls"], 6)
        self.assertEqual(out["attempts"], 6)
        self.assertEqual(out["rebind"]["attempts"], 2)
        self.assertEqual(
            [e["request_sha256"] for e in s.events[-7:-1]], [sha256(r).hexdigest() for _, r in calls]
        )
        audit = out["rebind"]
        self.assertEqual(audit["status"], "delivered")
        self.assertEqual(
            audit["baseline"],
            {k: v for k, v in prior.items() if k not in ("stage", "seconds", "usage", "elapsed")},
        )
        self.assertEqual(audit["plan"], evidence_rebind.plan(before, prior, audit["local_vote"]))
        (choice,) = audit["plan"]["options"]
        self.assertEqual(choice["trigger"], "unlocated_number")
        self.assertEqual(choice["new"]["check_events"], [2])
        self.assertEqual([e["kind"] for e in choice["old"]], ["claim_path", "claim_path"])
        self.assertEqual([e["check_event"] for e in choice["old"]], [5, 7])
        self.assertEqual([e["decision_event"] for e in choice["old"]], [6, 8])
        self.assertEqual(choice["old"][0]["flags"], ["direction_warning"])
        self.assertEqual(choice["old"][1]["flags"], [])
        self.assertNotIn(b"private facet", b"".join(r for _, r in calls))
        self.assertNotIn(b"70 adults", b"".join(r for _, r in calls[:4]))
        (case,) = decode(calls[4][1])["cases"]
        self.assertEqual((case["index"], case["text"]), (2, EXTRA))
        self.assertEqual(
            [x["text"] for x in case["excerpts"].values()], [BASE, "Both groups enrolled 70 adults."]
        )
        self.assertNotIn("70 adults", prior["first_draft"][1]["text"])
        self.assertEqual(out["uses"][1], ["U4"])
        self.assertEqual(out["rebind"]["baseline"]["uses"][1], ["U2", "U3"])
        original = decode(calls[3][1])["answer"]
        self.assertEqual(decode(calls[5][1])["answer"], [original[0], case, original[1]])
        self.assertEqual(
            s.answer,
            [prior["admitted"][0], dict(text=EXTRA, spans=[RESULT, CONTEXT]), prior["admitted"][1]],
        )
        self.assertEqual(out["admitted"], s.answer)
        self.assertEqual(s.evidence, before.evidence + [CONTEXT])
        self.assertFalse(export.verbatim_issues(s))
        self.assertNotEqual(old, actual)
        self.assertIn(EXTRA[:-1], actual["response_str"])
        self.assertEqual(len(actual["references"]), 2)
        self.assertIn("70 adults", actual["references"][1]["ref_excerpt"])
        json.dumps(s.to_json())

    def test_explicit_false_with_harness(self):
        s = fixture()
        calls, out, _ = execute(s, via_run=True, text=PLAIN, local_false=[2])
        self.assertEqual(out["rebind"]["plan"]["options"][0]["trigger"], "local_false")
        self.assertEqual(out["rebind"]["baseline"]["kept"], [1, 3])
        self.assertEqual(out["final_indices"], [1, 2, 3])
        self.assertEqual(s.answer[1]["text"], PLAIN)
        self.assertEqual(len(calls), 6)

    def test_atomic_old(self):
        s = fixture()
        s.events[4:6] = [dict(s.events[1], candidate=s.answer[1], context_ids=[])]
        calls, out, _ = execute(s, uses=["U2"])
        self.assertEqual(len(calls), 6)
        self.assertEqual(out["rebind"]["plan"]["options"][0]["old"][0]["kind"], "atomic")

    def test_no_trigger_and_whole_only_veto(self):
        for whole in ([], [2]):
            out = self.unchanged(fixture(), text=PLAIN, whole=whole)
            self.assertEqual(out["rebind"]["status"], "no_trigger")

    def test_whole_only_exclusion_is_not_brought_back(self):
        calls, out, _ = execute(fixture(), whole=[1])
        self.assertEqual(out["final_indices"], [2, 3])
        self.assertEqual([c["index"] for c in decode(calls[-1][1])["answer"]], [2, 3])

    def test_unresolved_first_pass_never_triggers(self):
        for change in [
            dict(value=dict(sentences=[])),
            dict(value=dict(sentences=[ballot(1), ballot(1)])),
            dict(finish="length"),
            TimeoutError(),
            dict(value=None),
        ]:
            with self.subTest(change=change):
                out = self.unchanged(fixture(), overrides={"local": change})
                self.assertNotIn("rebind", out)
        for tag in ("write", "complete", "whole"):
            out = self.unchanged(fixture(), overrides={tag: dict(finish="length")})
            self.assertNotIn("rebind", out)
        self.unchanged(fixture(), local_false=[1, 3])
        self.unchanged(fixture(), whole=[1, 3])

    def test_malformed_or_different_offline_join_fails_closed(self):
        s = fixture()
        _, base, _ = execute(deepcopy(s), enable=False)
        ballot0 = dict(sentences=[ballot(1), ballot(3)])
        for value in [
            None,
            dict(sentences=[ballot(1)]),
            dict(sentences=[ballot(True), ballot(3)]),
            dict(sentences=[ballot(1), ballot(3, False)]),
            dict(sentences=[ballot(1), ballot(2), ballot(3)]),
        ]:
            self.assertEqual(evidence_rebind.plan(s, base, value)["status"], "invalid_history")
        for field in ("flags", "uses", "first_draft", "admitted", "final_indices", "aliases"):
            self.assertEqual(
                evidence_rebind.plan(s, dict(base, **{field: []}), ballot0)["status"], "invalid_history"
            )
        s.answer.reverse()
        self.assertEqual(evidence_rebind.plan(s, base, ballot0)["status"], "invalid_history")

    def test_bad_or_unknown_flag(self):
        self.unchanged(fixture(), text="North mortality HR was 1.73.")
        self.unchanged(fixture(), text="North mortality. It affected 70 adults.")

    def test_two_positions_ambiguous(self):
        out = self.unchanged(fixture(), extra=True)
        self.assertEqual(out["rebind"]["status"], "ambiguous")

    def test_claim_requires_a_matching_retained_decision_before_pool_for_every_alias(self):
        for reason in [
            "partial",
            "wrong_result",
            "missing_claim",
            "missing_check",
            "wrong_id",
            "post_pool",
            "post_decision",
            "contradiction",
            "omit",
            "failed",
            "late_change",
            "later_check",
            "conflicting_role",
            "no_shared_facet",
            "ineligible",
            "duplicate_candidate",
            "wrong_excerpt",
            "stale_source",
            "late_proof",
        ]:
            with self.subTest(reason=reason):
                s = fixture()
                pool = s.events[-1]
                check = s.events[4]
                decision = s.events[5]
                if reason == "partial":
                    s.events[1]["result_ids"] = [RESULT, CONTEXT]
                    s.events[1]["context_ids"] = []
                elif reason == "wrong_result":
                    check["candidate"]["text"] += " Extra"
                elif reason == "missing_claim":
                    s.events.pop(7)
                elif reason == "missing_check":
                    s.events.pop(4)
                elif reason == "wrong_id":
                    check["sentence_id"] = "B"
                elif reason == "post_pool":
                    s.events.append(s.events.pop(5))
                elif reason == "post_decision":
                    s.events[4], s.events[5] = decision, check
                elif reason == "contradiction":
                    check["verdict"]["status"] = "contradicted"
                elif reason == "omit":
                    decision["action"] = "omit"
                elif reason == "failed":
                    decision["error"] = "timeout"
                elif reason == "late_change":
                    s.events.insert(-2, dict(decision, action="omit", result=None))
                elif reason == "later_check":
                    s.events.insert(-2, dict(check, verdict=dict(status="contradicted")))
                elif reason == "conflicting_role":
                    s.events.insert(
                        -2,
                        dict(
                            s.events[1],
                            result_ids=[CONTEXT],
                            context_ids=[RESULT],
                            candidate=dict(text="A different endpoint.", spans=[CONTEXT, RESULT]),
                        ),
                    )
                elif reason == "no_shared_facet":
                    nominate(s, ("C2", "C4"), ("C3", "C4"))
                elif reason == "ineligible":
                    pool["eligible"].remove("C2")
                elif reason == "duplicate_candidate":
                    pool["candidates"]["C7"] = deepcopy(s.answer[1])
                elif reason == "wrong_excerpt":
                    decision["result"]["spans"] = ["202#a0"]
                elif reason == "stale_source":
                    s.spans[RESULT]["text"] = "North also reported this."
                elif reason == "late_proof":
                    s.events.append(s.events.pop(1))
                self.unchanged(s)

    def test_supported_on_different_article_does_not_overwrite_matching_readback(self):
        s = fixture()
        s.events.insert(5, dict(s.events[4], candidate=s.answer[0]))
        out = execute(s)[1]
        self.assertEqual(out["rebind"]["status"], "delivered")

    def test_report_veto_and_one_suggestion(self):
        for cid in ["C2", "C3", "C4"]:
            s = fixture()
            s.events.extend([vote("scope_revision", cid), vote("scope_appeal", cid)])
            self.unchanged(s)
            s = fixture()
            s.events.append(vote("scope_revision", cid))
            self.assertEqual(execute(s)[1]["rebind"]["status"], "delivered")

    def test_multiple_nominations_trace_the_actual_shared_raw_position(self):
        s = fixture()
        nominate(s, ("unknown",), ("C4",), ("C2", "C3", "C4"))
        _, out, _ = execute(s)
        (choice,) = out["rebind"]["plan"]["options"]
        self.assertEqual(choice["new"]["raw_facet"], 2)
        self.assertEqual(choice["shared_facets"], [2])
        self.assertEqual(choice["shared_raw_facets"], [3])

    def test_same_digits_different_source_do_not_transfer(self):
        s = fixture()
        self.unchanged(s, uses=["U1"])
        self.unchanged(fixture(), uses=["U2", "U1"])

    def test_claim_history_cannot_substitute_for_new_atomic_proof(self):
        for defect in (
            "flagged",
            "unsupported",
            "denied",
            "title_only",
            "new_is_claim",
            "no_prior_window",
            "late_nomination",
        ):
            with self.subTest(defect=defect):
                s = fixture()
                check = s.events[1]
                new = s.events[-1]["candidates"]["C4"]
                if defect == "flagged":
                    check["flags"] = ["number"]
                elif defect == "unsupported":
                    check["response"]["supported"] = False
                elif defect == "denied":
                    check["accepted"] = False
                elif defect == "title_only":
                    check["context_ids"] = ["101#t"]
                    new["spans"] = [RESULT, "101#t"]
                    check["candidate"] = deepcopy(new)
                elif defect == "new_is_claim":
                    s.events[1:2] = [
                        dict(s.events[4], candidate=new, sentence_id="A4"),
                        dict(s.events[5], result=new, sentence_id="A4"),
                    ]
                elif defect == "no_prior_window":
                    s.events[0]["sources"].remove(CONTEXT)
                elif defect == "late_nomination":
                    s.events[-2]["response"]["facets"][0]["ids"].remove("C4")
                self.unchanged(s, text=PLAIN, local_false=[2])

    def test_multiple_intact_cards_in_menu_abstain(self):
        s = fixture()
        s.docs["101"]["abstract"] += " Both arms included 70 adults."
        lines = Harness.spans_of(None, s.docs["101"])
        s.spans.update({v["id"]: v for v in lines})
        s.events[0]["sources"].append("101#a2")
        row = dict(text="The North estimate concerned adults.", spans=[RESULT, "101#a2"])
        s.events.insert(-2, dict(s.events[1], candidate=row, context_ids=["101#a2"]))
        s.events[-1]["candidates"]["C5"] = row
        s.events[-1]["eligible"].append("C5")
        nominate(s, ("C2", "C3", "C4"), ("C2", "C3", "C5"))
        out = self.unchanged(s)
        self.assertEqual(out["rebind"]["status"], "ambiguous")

    def test_empty_extra_and_menu_disabled(self):
        s = fixture()
        s.events[-1]["eligible"].remove("C4")
        out = self.unchanged(s)
        self.assertEqual(out["rebind"]["status"], "no_new_card")
        calls, out, _ = execute(fixture(), menu=True)
        self.assertEqual(calls, [])
        self.assertTrue(out["fallback"])

    def test_no_partial_delivery_on_failed_new_vote(self):
        orig = fixture()
        control, base, rendered = execute(orig, enable=False)
        failures = [
            ("rebind_local", dict(value=dict(sentences=[ballot(2, False)]))),
            ("rebind_local", dict(value=dict(sentences=[ballot(1)]))),
            ("rebind_local", dict(value=dict(sentences=[ballot(2), ballot(2)]))),
            ("rebind_local", dict(value=dict(sentences=[ballot(2.0)]))),
            ("rebind_local", dict(value={})),
            ("rebind_local", dict(finish="length")),
            ("rebind_local", TimeoutError()),
            ("rebind_whole", dict(completion=3073)),
            ("rebind_whole", dict(prompt=32000)),
            ("rebind_whole", ValueError()),
            ("rebind_whole", dict(value=dict(reject=[], residual_safe=False, defect="unsafe"))),
        ]
        failures.extend(
            ("rebind_whole", dict(value=dict(reject=[i], residual_safe=True, defect="bad")))
            for i in [1, 2, 3, 99]
        )
        for tag, change in failures:
            with self.subTest(tag=tag, change=change):
                s = fixture()
                calls, out, actual = execute(s, overrides={tag: change})
                self.assertEqual(calls[:4], control)
                self.assertEqual((s.answer, s.evidence), (orig.answer, orig.evidence))
                self.assertEqual(json.dumps(actual), json.dumps(rendered))
                self.assertFalse(out["fallback"])
                self.assertEqual(out["reason"], "delivered")
                self.assertEqual(out["attempts"], 5 if tag == "rebind_local" else 6)
                self.assertEqual(out["rebind"]["attempts"], len(calls) - 4)
                self.assertNotEqual(out["rebind"]["status"], "delivered")
                for key in ("candidate", "admitted", "uses", "flags", "kept", "final_indices", "aliases"):
                    self.assertEqual(out[key], base[key])

    def test_parent_wire_and_export_digests(self):
        # Frozen from commit 6b88cd3, synthetic backend. Exclude clocks and audit JSON.
        controls = [
            ({}, "e10ebdbe4c7d71f1b312794b80316692fe35113c00a2cfc42b159f85be141064"),
            (
                dict(text=PLAIN, local_false=[2]),
                "8e89d48b510d9db039763aa83373b439e53006b061f9dbd082a64f7bc836ef12",
            ),
            (
                dict(text=PLAIN, whole=[2]),
                "143822c4e2acea51a608c2a4d0be8bfe717f0602d93b20e0f2c8974d62841dad",
            ),
            (dict(text=PLAIN), "7057a6234da5a310caa1a7db6cde148f7e1197b3fc66990d3e976508f1beccda"),
            (
                dict(overrides={"complete": dict(finish="length")}),
                "747df244a7f2fa6c116c6c5fe3c166a3e4c279c8a6f09ed1270a62750f31f06d",
            ),
            (dict(local_false=[1, 3]), "cf15b9c1d0e16d1c549b483b2295bccf4b40ce23c72b0147e90ff1924eb492e6"),
            (dict(menu=True), "84b3765443812a71252e997beeecbd1ba3598afb61314f57fcc7222a6757a793"),
        ]
        for opts, digest in controls:
            with self.subTest(opts=opts):
                control, _, rendered = execute(fixture(), enable=False, **opts)
                raw = b"".join(w for _, w in control) + json.dumps(rendered, ensure_ascii=False).encode()
                self.assertEqual(sha256(raw).hexdigest(), digest)
                if not opts.get("menu"):
                    calls, _, _ = execute(fixture(), **opts)
                    self.assertEqual(calls[: len(control)], control)

    def test_new_proof_requires_explicit_clean_check(self):
        s = fixture()
        del s.events[1]["flags"]
        self.unchanged(s)

    def test_same_path_on_wrong_role_or_report(self):
        s = fixture()
        # Only context lies on the original path. The independent finding's result differs.
        row = s.events[1]["candidate"]
        row["spans"] = [CONTEXT, RESULT]
        s.events[1].update(result_ids=[CONTEXT], context_ids=[RESULT])
        s.events[-1]["candidates"]["C4"] = deepcopy(row)
        self.unchanged(s)
        s = fixture()
        # The old abstract and a different report both contain the same number.
        s.docs["202"]["abstract"] = s.docs["202"]["abstract"].replace(
            "Both groups enrolled adults.", "Both groups enrolled 70 adults."
        )
        s.spans.update({v["id"]: v for v in Harness.spans_of(None, s.docs["202"])})
        self.unchanged(s, uses=["U1"], text=PLAIN, local_false=[2])
