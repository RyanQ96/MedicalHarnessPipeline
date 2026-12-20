from copy import deepcopy
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from medharness import bounded_contrast as c
from scripts.p3_run import one, POLICIES


class TestPairIsolation(TestCase):
    def setUp(self):
        x = dict(text="In adults recovery increased.", spans=["1#a1"])
        y = dict(text="In children recovery did not increase.", spans=["2#a1"])
        z = dict(text="Third finding that the writer must not see.", spans=["1#a2"])
        other = dict(text="Confidential other report.", spans=["3#a1"])
        final = dict(text="Original comparison hidden from both reviewers.", spans=x["spans"] + y["spans"])
        self.p = dict(qid="test", question="Compare the findings.", answer=[x, y, z, other, final],
                      candidates={"C1": x, "C2": y, "C3": z, "C4": other},
                      selected=["C1", "C2", "C3", "C4"], pair=["C1", "C2"],
                      export_metadata=dict(team_id="x", submission_id="y"),
                      docs={k: dict(key=k, title="Report", year=2001, pmid=k) for k in "123"},
                      spans={i: dict(key=i[0], view="abstract", text=t, id=i)
                             for i, t in (("1#a1", x["text"]), ("2#a1", y["text"]),
                                          ("1#a2", "Supplementary sentence."), ("3#a1", other["text"]))})
        self.models = {k: SimpleNamespace(model=k) for k in ("llm", "verifier")}
        self.write = dict(kind="scope", text="Recovery increased in adults but no increase was seen in children.")
        self.review = dict.fromkeys(c.CHECKS, True)
        self.calls = []
        self.truncated = False

    def ask(self, model, prompt, data, schema, limit):
        self.calls.append((prompt, json.dumps(data)))
        out = self.write if prompt == c.WRITE else self.review
        usage = dict(prompt=35, completion=10, seconds=0.2, finish="length" if self.truncated else "stop")
        if self.truncated:
            return {}, usage, "incomplete"
        return out, usage, None

    def pair(self):
        before = deepcopy(self.p)
        with patch("scripts.p2_run.ask", self.ask):
            row = one(self.models, self.p, POLICIES)
        self.assertEqual(before, self.p)
        self.assertEqual(row["actual"]["calls"], len(self.calls))
        return row

    def test_no_summary_or_cross_arm_leakage(self):
        r = self.pair()
        self.assertEqual(len(self.calls), 4)
        for i, (prompt, message) in enumerate(self.calls):
            self.assertNotIn("Original comparison", message)
            self.assertNotIn("Third finding", message)
            self.assertNotIn("Confidential", message)
            self.assertEqual("Supplementary sentence" in message, i >= 2)
            self.assertEqual("Compare the findings" in message, prompt == c.WRITE)
        a, b = (r["policies"][k] for k in POLICIES)
        self.assertEqual(a["export_sha"], b["export_sha"])
        self.assertNotEqual(a["export_sha"], r["stop_sha"])
        self.assertNotEqual(a["answer"][-1]["spans"], b["answer"][-1]["spans"])

    def test_same_unexpanded_evidence_is_reused(self):
        self.p["candidates"]["C3"]["spans"] = ["1#a1"]
        r = self.pair()
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(r["policies"]["N"], r["policies"]["E"])

    def test_no_terminal_relation(self):
        self.p.update(pair=None, answer=self.p["answer"][:-1])
        r = self.pair()
        self.assertEqual(len(self.calls), 0)
        self.assertEqual(r["stop_sha"], r["policies"]["E"]["export_sha"])

    def test_both_sides_and_relation_must_pass(self):
        for k in c.CHECKS:
            self.calls.clear()
            self.review[k] = False
            for v in self.pair()["policies"].values():
                self.assertEqual(v["answer"], self.p["answer"])
                self.assertEqual(v["decision"]["stage"], "rejected")
            self.review[k] = True

    def test_incomplete_does_not_replace(self):
        self.truncated = True
        for v in self.pair()["policies"].values():
            self.assertEqual(v["decision"]["stage"], "incomplete_write")

    def test_deny_reference_only_edits_and_swaps(self):
        a = deepcopy(self.p["answer"])
        a[-1]["spans"].append("1#a2")
        with self.assertRaises(ValueError):
            c.export_check(self.p, a)
        a[-1] = dict(text=self.write["text"], spans=["2#a1", "1#a1"])
        with self.assertRaises(ValueError):
            c.export_check(self.p, a)
        with self.assertRaises(ValueError):
            c.sources(self.p, [["1#a1", "2#a1"], ["2#a1"]])

    def test_no_overwrite_of_atoms(self):
        a = deepcopy(self.p["answer"])
        a[0]["text"] = "Other text."
        with self.assertRaises(ValueError):
            c.export_check(self.p, a)

    def test_unchanged_text_keeps_old_evidence(self):
        self.write["text"] = self.p["answer"][-1]["text"]
        for v in self.pair()["policies"].values():
            self.assertEqual(v["answer"], self.p["answer"])
            self.assertEqual(v["decision"]["stage"], "unchanged_or_duplicate")
