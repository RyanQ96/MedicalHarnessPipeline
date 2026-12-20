"""Exercise both locks with invented prompts, case files and ballots only."""
from copy import deepcopy
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from scripts import p5_blind as b, p7_decision, p7_inputs, p7_readers as r, p7_writer as w
from test_p7_writer import Stub, project


class Handoff(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.admin = self.root / "blind" / "administration"
        self.panel, self.fake = [], {}
        payload = project()
        for i in range(1, 7):
            p, v = deepcopy(payload)
            text = f"Synthetic item {i}."
            p["question"] = v["row"]["question"] = text
            self.fake[b.qhash(text)] = ["Invented target " + str(i) for i in range(4)]
            self.panel.append((p, v))
            callback = Stub()
            callback.edits["B.write"] = dict(finish="length")
            result = w.execute(i, p, v, callback)
            b.seal(self.root / "outputs" / f"{i}.json", dict(input=p, result=result))
        self.enterContext(patch.object(p7_inputs, "panel", return_value=self.panel))
        self.targets = self.enterContext(patch.object(b, "targets", return_value=self.fake))

    def fill(self, phase):
        for who in b.READERS:
            chamber = self.root / "blind" / "chambers" / who
            data = b.read_rows(self.root / "blind" / "readers" / (who + ".jsonl"))
            if phase == "second":
                order = b.load(self.admin / "order.private.json")["orders"][b.READERS.index(who)]
            votes = []
            for pid, doc in data.items():
                answers = []
                for a in doc["answers"]:
                    rows, aid = a["sentences"], a["answer_id"]
                    if phase == "first":
                        vote = dict(rank=1 if rows else 2, direct=int(bool(rows)), coverage=int(bool(rows)),
                                    order=1 if rows else None, reference=1 if rows else None,
                                    concise=1 if rows else None, relation="na", why="Fixture.",
                                    sentences=[dict(support="full", misbound=False, overreach=False,
                                                    why="Fixture.") for _ in rows])
                    elif phase == "citations":
                        details = []
                        for row in rows:
                            heads = {}
                            for sid in row["source_ids"]:
                                heads.setdefault(a["sources"][sid]["record_id"], sid)
                            details.append(dict(links=dict.fromkeys(row["source_ids"], "relevant"),
                                                reports=dict.fromkeys(heads.values(), "full"),
                                                cross="supported" if len(heads) > 1 else "na", why="Fixture."))
                        vote = dict(sentences=details)
                    else:
                        vote = dict(targets=[dict(target_id=t, groups=[[1]] if rows else [], why="Fixture.")
                                             for t in order[pid]])
                    answers.append(dict(answer_id=aid, **vote))
                votes.append(b.line(dict(item_id=pid, answers=answers)))
            b.write(chamber / (phase + ".jsonl"), ("\n".join(votes)+"\n").encode())

    def test_round_trip(self):
        r.handoff("phase1", self.root)
        self.fill("first")
        self.fill("citations")
        self.targets.assert_not_called()
        r.handoff("phase2", self.root)
        for lock in ("citations", "first"):
            self.assertTrue((self.admin / (lock + ".lock")).exists())
        self.assertFalse((self.admin / "keys.lock").exists())
        self.fill("second")
        r.handoff("score", self.root)
        r.handoff("score", self.root, check=True)
        scores = b.load(self.admin / "contrasts.json")
        self.assertEqual(scores["targets"], 24)
        self.assertEqual(scores["pairs"]["B_post_vs_A_post"]["lost"], 24)
        self.assertEqual(scores["pairs"]["A_post_vs_R_post"]["retained"], 24)
        counts = b.load(self.admin / "link_audit.json")["totals"]
        self.assertEqual(counts["R_post"]["copied_with_links"], 18)
        self.assertEqual(counts["A_post"]["cross_dual_full"], 6)
        self.assertEqual(counts["B"]["sentences"], 0)

        decision = b.load(self.admin / "decision.json")
        self.assertEqual(decision["order_verified"], [])
        self.assertFalse(any(v["replication_signal"] for v in decision["arms"].values()))

    def test_sole_new_text_in_both_readers_groups(self):
        details = dict(sentences=[dict(copied_text=True), dict(copied_text=False)])
        first, second = dict(groups=[[[1, 2]]]), dict(groups=[[[2]]])
        arm = dict(supported=[1, 2], readers=[first, second])
        self.assertTrue(p7_decision.needs_prose(arm, details, "t1"))
        second["groups"][0].append([1])
        self.assertFalse(p7_decision.needs_prose(arm, details, "t1"))
        arm["supported"] = [2]
        self.assertFalse(p7_decision.needs_prose(arm, details, "t1"))

    def test_audit_required_before_releasing_targets(self):
        r.handoff("phase1", self.root)
        self.fill("first")
        with self.assertRaises(FileNotFoundError):
            r.handoff("phase2", self.root)
        self.targets.assert_not_called()
        self.fill("citations")
        r.handoff("phase2", self.root)
        self.fill("second")
        audit = self.root / "blind" / "chambers" / "r2" / "citations.jsonl"
        audit.write_bytes(audit.read_bytes().replace(b"Fixture.", b"Changed."))
        with self.assertRaisesRegex(ValueError, "citations.lock"):
            r.handoff("score", self.root)
        self.assertFalse((self.admin / "keys.lock").exists())

    def test_no_sealed_fields_in_either_public_chamber(self):
        r.handoff("phase1", self.root)
        for who in b.READERS:
            ch = self.root / "blind" / "chambers" / who
            item = (ch / "first" / "item-01.txt").read_text()
            self.assertTrue((ch / "citations.md").is_file())
            self.assertIn("Empty answer", item)
            for field in ("B_post", "question_sha256", "U3", "Invented target", "cross_positions"):
                self.assertNotIn(field, item)
        self.targets.assert_not_called()
