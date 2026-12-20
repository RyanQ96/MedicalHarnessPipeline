"""Synthetic controls for the final independent review. No archived answers or votes."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import comparison_readers as review
from scripts import paired_delivery_readers as first
from scripts.p5_blind import load, qhash
from tests.test_paired_delivery_readers import sample, CFG, write_votes


def example(n=1):
    trace, _, before = sample(n)
    before["candidates"]["B0"] = deepcopy(before["candidates"]["B1"])
    b0 = before["candidates"]["B0"]
    b0["events"] = [dict(stage="full_writer_"+k, request_sha256=k) for k in ("write","local","whole")]
    after = deepcopy(before)
    b2 = after["candidates"]["B2"] = after["candidates"].pop("B1")
    b2["outcome"]["first_draft"] = deepcopy(b0["outcome"]["candidate"])
    b2["outcome"]["attempts"] = 4
    ops = ("complete", "local", "whole")
    b2["events"] = [dict(b0["events"][0], replayed=True)] + [
        dict(stage="full_writer_"+tag, request_sha256=tag) for tag in ops]
    calls = {f"{n}.B2.{k}":dict(request=k) for k in ops}
    return trace, before, after, CFG, calls, n


class Adapter(unittest.TestCase):
    def test_one_replay(self):
        items, audit = review.extract(*example())
        self.assertEqual(set(items["arms"]), set(review.ARMS))
        self.assertEqual(audit["B2"]["attempts"], 4)
        self.assertEqual(audit["B2"]["physical_attempts"], 3)
        self.assertEqual(first.ARMS, ("original","B0","B1"))
        self.assertTrue(audit["B2"]["unchanged_draft"])

    def test_bad_control(self):
        x = example()
        x[2]["candidates"]["B0"]["events"][0]["valid"] = False
        with self.assertRaisesRegex(ValueError, "Control changed"):
            review.extract(*x)

    def test_changed_early_text(self):
        x = example()
        x[2]["candidates"]["B2"]["outcome"]["first_draft"][0]["text"] = "Changed."
        with self.assertRaisesRegex(ValueError, "Different first draft"):
            review.extract(*x)

    def test_changed_order(self):
        x = example()
        x[2]["candidates"]["B2"]["outcome"]["candidate"][0]["spans"].reverse()
        with self.assertRaisesRegex(ValueError, "position"):
            review.extract(*x)

    def test_no_physical_first_call(self):
        x = example()
        x[4]["1.B2.write"] = dict(request="write")
        with self.assertRaisesRegex(ValueError, "Physical"):
            review.extract(*x)

    def test_complete_failed(self):
        x = example()
        a = x[2]["candidates"]["B2"]
        a["events"] = a["events"][:2]
        a["bindings"], a["delivered"] = x[1]["bindings"], x[1]["original"]
        a["outcome"].update(fallback=True, attempts=2, reason="complete_failure",
                            final_indices=[], candidate=[], admitted=[])
        x[4].pop("1.B2.local")
        x[4].pop("1.B2.whole")
        items, audit = review.extract(*x)
        self.assertTrue(audit["B2"]["fallback"])
        self.assertEqual(items["arms"]["B2"], items["arms"]["original"])
        self.assertNotEqual(items["arms"]["B2"], items["arms"]["B0"])

    def test_two_stage_review(self):
        items, audit = [], {}
        for i in range(1,7):
            data, detail = review.extract(*example(i))
            items.append(data)
            audit[qhash(data["question"])] = detail
        with TemporaryDirectory() as folder:
            root = Path(folder)/"review"
            def run(stage, check=False):
                review.stage(stage, items, audit, {}, root, check,
                             source=lambda:dict.fromkeys(audit,["a","b","c","d"]))
            run("phase1")
            write_votes(root, 1)
            run("phase2")
            write_votes(root, 2)
            run("score")
            run("score",True)
            r = load(root/"administration/decision.json")
            self.assertEqual(r["pairs"]["B2_vs_B0"]["preference"]["ties"], 6)
            self.assertFalse(r["repair"]["replication_signal"])
            self.assertEqual(r["repair"]["witness"]["question_sha256"], qhash(items[0]["question"]))
            self.assertEqual(set(r["arms"]),set(review.ARMS))
