"""Synthetic independent readouts for the post-decode P6 helper."""

from copy import deepcopy
import json
import unittest

from scripts.p5_blind import qhash
from scripts.p6_readers import ARMS
from scripts.p6_stats import stats


def fixture():
    records, items = [], []
    for i in range(6):
        row = dict(text="Effect.", source_ids=["S1"])
        sources = {k: dict(section=section, text="x") for k, section in (
            ("S1", "Results"), ("S2", "Methods"), ("S3", "Methods and results"), ("S4", "Title"))}
        payload = dict(question=f"Test {i}", selected=["F1"], sources=sources,
                       findings=[dict(id="F1", **row)])
        export = dict(rendered=dict(text="Effect.", refs=["publication"]))
        full = dict(raw=[row], post=[row], final_indices=[1], raw_export=export,
                    post_export=export, repeated_ids=0)
        correction = dict(raw=[row], delivered=[row], export=export, state="keep", fallback=False,
                          changed=False, triggered=False, review=dict(action="keep", target=None))
        arms = {k: deepcopy(full) for k in "RAB"}
        result = dict(arms=arms, correction=correction,
                      events=[dict(name="A.write", prompt=2, completion=4, finish="stop")])
        records.append(dict(input=payload, result=result, replay_order=["1-1"]))
        items.append(dict(question_sha256=qhash(payload["question"]),
                          arms={k: dict(grounded=["t1"]) for k in ARMS}))
    return records, dict(items=items[::-1])


class TestStats(unittest.TestCase):
    def setUp(self):
        self.records, self.metrics = fixture()

    def report(self):
        return stats(self.records, self.metrics)

    def test_retention_is_scoped_to_question(self):
        self.metrics["items"][0]["arms"]["B_post"]["grounded"] = ["t2", "t3"]
        self.metrics["items"][1]["arms"]["B_post"]["grounded"] = []
        copy = deepcopy((self.records, self.metrics))
        out = self.report()
        self.assertEqual(out["retention"]["B_post"],
                         dict(at_risk=6, retained=4, lost=2, new=2, grounded=6))
        self.assertEqual(out["items"][5]["retention"]["B_post"]["new"], 2)
        self.assertEqual(out["items"][4]["retention"]["B_post"]["lost"], 1)
        self.assertEqual(copy, (self.records, self.metrics))
        self.assertEqual(json.loads(json.dumps(out)), out)

    def test_visible_changes_and_export_equality(self):
        a = self.records[0]["result"]["arms"]["A"]
        a["raw"] = a["post"] = [dict(text="Effect.", source_ids=["S2", "S1"])]
        a["repeated_ids"] = 3
        out = self.report()
        self.assertEqual(out["duplicates"]["total"], 3)
        changes = out["pairs"]["B_post_vs_A_post"]
        self.assertEqual(changes, dict(questions=6, visible_changed=1, text_changed=0, links_only=1,
                                       rendered_equal=6, rendered_changed=0, visible_only=1, export_only=0))
        a["post_export"] = dict(rendered=dict(text="Effect.", refs=["publication", "another"]))
        changes = self.report()["pairs"]["B_post_vs_A_post"]
        self.assertEqual((changes["visible_only"], changes["rendered_changed"]), (0, 1))

    def test_attempts_missing_usage_and_truncation(self):
        r = self.records[0]
        r["replay_order"] += ["2-1", "3-1"]
        r["result"]["events"].extend([
            dict(name="R.local", prompt=4, completion=8, finish="truncated", error="incomplete"),
            dict(name="C.review", prompt=None, completion=None, finish="context_limit", error="incomplete")])
        cost = self.report()["cost"]
        self.assertEqual(cost["total"], dict(attempts=8, prompt=16, completion=32, missing=1,
            missing_prompt=1, missing_completion=1, truncated=1, errors=2,
            finishes=dict(stop=6, truncated=1, context_limit=1), error_types=dict(incomplete=2)))
        self.assertEqual(cost["operations"]["C.review"]["missing"], 1)
        self.assertEqual(cost["phases"]["2"]["truncated"], 1)
        self.assertEqual(cost["phases"]["5"]["attempts"], 0)
        self.assertEqual(cost["arms"]["A"]["prompt"], 12)
        r["replay_order"][-1] = "2-1"
        with self.assertRaises(ValueError):
            self.report()

    def test_patch_reversion_and_delivery(self):
        for i in (0, 1):
            result = self.records[i]["result"]
            changed = dict(text="Limited effect.", source_ids=["S1", "S3"])
            proposal = [changed] + result["arms"]["B"]["post"]
            export = dict(rendered=dict(text=changed["text"]))
            result["arms"]["C"] = dict(raw=proposal, post=[changed], final_indices=[1],
                                       raw_export=dict(rendered=dict(text="Both")), post_export=export)
            c = result["correction"]
            c.update(triggered=True, changed=True, raw=proposal, edit=dict(changed, source_ids=["S1", "S3", "S1"]),
                     other_deleted=[2], repeated_ids=1, review=dict(action="insert", target="F1", evidence=["S1"]))
            if i:
                c.update(state="delivered", delivered=[changed], export=export)
            else:
                c.update(state="recheck_failed", fallback=True)
        self.records[2]["result"]["correction"].update(state="invalid_nomination",
            review=dict(action="insert", target="F1", evidence=["S2", "S4"]))
        out = self.report()
        c = out["correction"]
        self.assertEqual((c["triggered"], c["proposed"], c["fallback"], c["delivered"]), (2, 2, 1, 1))
        self.assertEqual((c["other_deleted"], c["delivered_other_deleted"]), (2, 1))
        self.assertEqual(c["audit"]["nomination"]["design_or_title_only"], 1)
        self.assertEqual(c["audit"]["patch"]["mixed"], 2)
        self.assertEqual(c["audit"]["delivery"]["total"], 1)
        self.assertEqual(out["duplicates"]["C"], 2)
        self.assertEqual(out["pairs"]["C_raw_vs_B_post"]["rendered_changed"], 2)
        self.assertEqual(out["pairs"]["C_delivered_vs_B_post"]["rendered_changed"], 1)

    def test_misaligned_question(self):
        self.metrics["items"][0]["question_sha256"] = "unknown"
        with self.assertRaises(ValueError):
            self.report()
