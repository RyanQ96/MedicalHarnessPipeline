"""Synthetic checks for the pre-reader paper budget."""
import unittest

from medharness.allocation import select
from medharness.pipeline import State


class AllocationTests(unittest.TestCase):
    def setUp(self):
        self.s = State("test", "Which outcomes follow therapy?",
                       plan={"facets": ["therapy survival", "toxicity", "relapse", "fatigue"],
                             "queries": ["therapy renal damage"]})
        self.s.docs = {k: dict(title="Therapy survival", abstract="Longer survival after therapy.")
                       for k in "abcd"}
        for key, endpoint in zip("efgh", ("toxicity", "relapse", "fatigue", "renal damage")):
            self.s.docs[key] = dict(title=endpoint, abstract=f"Therapy and {endpoint}.")

    def test_complementary_pool_papers_displace_repeats_and_expand_budget(self):
        keys = select(self.s, "abcd", self.s.docs, {})
        self.assertEqual(keys[:2], ["a", "b"])
        self.assertEqual(set(keys[2:]), set("efgh"))
        event = self.s.events[-1]
        self.assertEqual(event["stage"], "allocation")
        self.assertEqual(event["stop"], "low_gain")
        self.assertEqual([p["key"] for p in event["steps"]], keys)
        self.assertIn("queries[0]", next(p for p in event["steps"] if p["key"] == "h")["needs"])
        self.assertEqual(self.s.cost()["llm_calls"], 0)

    def test_single_incidental_hit_cannot_expand_window(self):
        self.s.docs["x"] = dict(title="Fatigue", abstract="An unrelated report.")
        self.assertEqual(select(self.s, "abcd", "abcdx", {}), list("abcd"))

    def test_shortlist_wins_a_tie_and_identical_previews_stop_at_floor(self):
        self.s.docs["x"] = self.s.docs["e"].copy()
        self.assertEqual(select(self.s, "abcdx", "abcdex", {}), list("abxc"))
        self.assertEqual(self.s.events[-1]["steps"][-1]["gain"], 0)

    def test_empty_plan_preserves_rank_and_uses_only_available_pool(self):
        self.s.plan = {}
        self.assertEqual(select(self.s, "zaccbd", "cddeb", {}), list("cbde"))
        self.assertEqual(select(self.s, "ab", "bbz", {}), ["b"])
        self.assertEqual(select(self.s, "ab", [], {}), [])

    def test_cap_overrides_floor_and_protected_core(self):
        self.assertEqual(select(self.s, "abcd", self.s.docs, {"max_papers": 1}), ["a"])
        keys = select(self.s, "abcd", self.s.docs, {"min_papers": 1, "max_papers": 3})
        self.assertEqual(len(keys), 3)
        self.assertEqual(self.s.events[-1]["stop"], "max_papers")

    def test_selection_is_blind_to_reference_draft_and_downstream_fields(self):
        # A strict view fails immediately on any attempt to read extra state.
        class Preview:
            plan = self.s.plan
            docs = self.s.docs
            question = self.s.question
            log = self.s.log

        expected = select(self.s, "abcd", self.s.docs, {})
        self.assertEqual(select(Preview(), "abcd", self.s.docs, {}), expected)
