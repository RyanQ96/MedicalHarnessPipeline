"""Offline checks on a minimal pair of previously approved observations."""
from copy import deepcopy
from unittest import TestCase

from medharness import scope_synthesis as ss
from scripts.hybrid_checkpoint import before_review, digest, reconstruct


def fixture():
    a = dict(text="Participants took oral therapy for six months.", spans=["31#a0"])
    b = dict(text="Recurrence occurred in three participants.", spans=["31#a1"])
    dup = dict(text=a["text"], spans=["31#a0", "31#a1"])
    reports = {"31": dict(key="31", pmid="31", title="Trial outcomes", year=2018,
                          abstract=a["text"] + " " + b["text"])}
    lines = {r["spans"][0]: dict(id=r["spans"][0], view="abstract", text=r["text"], key="31") for r in (a, b)}
    facets = [dict(part="Recurrence", ids=["C2"]), dict(part="Duration", ids=[])]
    events = []

    def add(stage, **kw):
        events.append(dict(stage=stage, seconds=0, usage=None, **kw))

    def call(stage, **reply):
        add(stage, error=None, response=reply)

    add("report_check", candidate=dup, accepted=True)
    add("study_check", candidate=b, accepted=True)
    add("study_map", key="31", name="DEMO", registrations={"NCT01234567": ["31#a0"]})
    add("report_merge", answer=[b])
    add("study_merge", answer=[a])
    add("scope_selection", papers=["31"])
    call("scope_review", facets=facets)
    add("scope_pool", candidates={"C1": a, "C2": b}, eligible=["C2"], facets=facets[:1],
        years=dict(allowed=[], start=0, end=9999), new_reports=["31"])
    call("scope_pick", ids=["C2"])
    call("scope_revision", violations=[])
    add("scope_merge", view="G", selected=["C2"], relation=None, fallback=False, answer=[b])
    add("reconsider_action", action="STOP", available=["STOP"])
    return dict(qid="probe", question="How long was treatment and what happened?",
                docs=reports, events=events, spans=lines, answer=deepcopy([b]))


class FrozenSelectionTest(TestCase):
    def test_replay_uses_the_prior_merge_and_exact_check_keys(self):
        t = fixture()
        expected = deepcopy(t)
        result = reconstruct(t)
        self.assertEqual(t, expected)
        self.assertEqual(result["answer"], t["answer"])
        self.assertEqual(result["eligible"], ["C2"])
        self.assertEqual(result["checked"], ["C2"])
        self.assertEqual(result["selected"], ["C2"])
        self.assertEqual(result["facets"][1]["ids"], [])
        self.assertEqual(result["metadata"]["31"]["registrations"], ["NCT01234567"])
        self.assertNotIn("abstract", result["docs"]["31"])
        self.assertEqual(result["max_sentences"], 10)
        self.assertEqual([x["stage"] for x in result["requests"]],
                         ["scope_review", "scope_pick", "scope_revision"])

    def test_future_events_and_answer_do_not_reach_review_or_presentation(self):
        t = fixture()
        original = reconstruct(t)
        t["answer"] = [dict(text="future", spans=["bad"])]
        t["cost"] = {"bogus": True}
        self.assertEqual(original, reconstruct(t))
        t["events"] = t["events"][:6] + [dict(stage="scope_review", response={"facets": []}),
                                         dict(stage="study_merge", answer=t["answer"])]
        s, nodes, candidates, review = before_review(t)
        self.assertEqual(digest([ss._SCOPE, review, ss._SCOPE_SCHEMA, 1050]), original["requests"][0]["sha256"])
        self.assertEqual(list(candidates), ["C1", "C2"])
        shared = ({"C2": candidates["C2"]}, nodes, original["facets"][:1])
        presented = ss.presentation(s, shared, "G")
        self.assertFalse(presented["candidates"]["C2"]["earlier"])
        self.assertEqual(s.answer, [candidates["C1"]])

    def test_candidate_order_is_verified_even_for_equal_mappings(self):
        t = fixture()
        e = t["events"][7]
        e["candidates"] = dict(reversed(list(e["candidates"].items())))
        with self.assertRaisesRegex(ValueError, "scope_pool"):
            reconstruct(t)

    def test_changed_archived_selection_is_not_copied_into_answer(self):
        t = fixture()
        t["events"][10]["answer"] = []
        with self.assertRaisesRegex(ValueError, "scope_merge"):
            reconstruct(t)

    def test_wrong_sequence_or_bad_binding_fails_closed(self):
        t = fixture()
        t["events"][8]["stage"] = "other"
        with self.assertRaisesRegex(ValueError, "model call"):
            reconstruct(t)
        t = fixture()
        t["docs"]["31"]["pmid"] = "32"
        with self.assertRaisesRegex(ValueError, "article identity"):
            reconstruct(t)

    def test_no_upstream_merge_is_an_error(self):
        t = fixture()
        t["events"] = [e for e in t["events"] if e["stage"] not in ("study_merge", "report_merge")]
        with self.assertRaisesRegex(ValueError, "pre-review merge"):
            before_review(t)
