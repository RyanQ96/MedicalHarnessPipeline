"""Selection replay must stop before a recorded cross-report response."""
import unittest

from scripts.scope_fill_replay import replay


class ReplayTests(unittest.TestCase):
    def setUp(self):
        pool = {k: dict(text="Finding " + k, spans=[k]) for k in ("alpha", "beta", "gamma")}
        self.events = [
            dict(stage="study_merge", answer=[pool["alpha"]]),
            dict(stage="scope_pool", candidates=pool, eligible=list(pool),
                 facets=[dict(part=k, ids=[k]) for k in pool]),
            dict(stage="scope_pick", response=dict(ids=["beta", "beta"])),
            dict(stage="scope_revision", response=dict(violations=[dict(id="alpha", reason="other")])),
            dict(stage="scope_appeal", response=dict(violations=[])),
            dict(stage="contrast", response=object()),
            dict(stage="scope_merge", selected=["beta", "alpha", "gamma"], fallback=False,
                 view="G", relation=object(), answer=[pool["beta"], pool["alpha"], pool["gamma"], object()]),
            dict(stage="reconsider_action", action=object()),
        ]
        self.trace = dict(qid="synthetic", question="Compare the studies.", events=self.events,
                          docs={k: dict(title=k) for k in pool},
                          spans={k: dict(key=k, text=k) for k in pool})

    def test_replay_uses_only_the_shared_prefix(self):
        result = replay(self.trace, 4)
        self.assertEqual(result["picked"], ["beta"])
        self.assertEqual(result["preserved"], ["beta", "alpha", "gamma"])
        self.assertEqual(result["on"], ["beta", "gamma"])
        self.assertEqual(result["withheld"], ["alpha"])
        self.assertEqual(list(result["common_requests"]), ["scope_pick", "scope_revision", "scope_appeal"])

    def test_rejects_missing_appeal(self):
        del self.events[4]
        with self.assertRaisesRegex(ValueError, "No matching receipt"):
            replay(self.trace, 4)

    def test_rejects_stale_control_selection(self):
        self.events[6]["selected"].reverse()
        with self.assertRaisesRegex(ValueError, "recorded selection"):
            replay(self.trace, 4)

    def test_rejects_stale_control_spans(self):
        self.events[6]["answer"][1] = dict(text="Finding alpha", spans=["beta"])
        with self.assertRaisesRegex(ValueError, "atomic rows"):
            replay(self.trace, 4)
