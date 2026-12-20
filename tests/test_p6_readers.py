"""Synthetic six-question P6 handoff. No live packets or reference files."""

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import p6_readers as r
from scripts import p5_blind as b


def fixture(i):
    text = dict(text="Two weeks.", source_ids=["S1"])
    p = dict(question=f"How long {i}?", sources={"S1": dict(record_id="X", title="Example",
             year=2020, text="two weeks")}, selected=["F1"], findings=[dict(id="F1", **text)])
    full = dict(raw=[text], post=[text], final_indices=[1])
    empty = dict(raw=[], post=[], final_indices=[])
    return dict(input=p, result=dict(arms=dict(R=full, A=empty, B=full),
                correction=dict(state="keep", raw=[text], delivered=[text])), extra="private")


class TestReaders(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / "blind"
        self.outputs = self.root / "outputs"
        self.chambers = self.base / "chambers"
        payloads, panel, targets = [], [], {}
        for i in range(1, 7):
            item = fixture(i)
            b.seal(self.outputs / f"{i}.json", item)
            p = item["input"]
            payloads.append(p)
            q = b.qhash(p["question"])
            panel.append(dict(input_sha256=b.signature(p), question_sha256=q))
            targets[q] = [f"test-{i}-{n}" for n in range(4)]
        path = self.root / "panel.json"
        b.seal(path, dict(panel=panel, inputs_sha256=b.signature(payloads)))
        for m in (patch.object(r, "PANEL", path),
                  patch.object(r, "PIN", sha256(path.read_bytes()).hexdigest()),
                  patch.object(b, "targets", return_value=targets)):
            m.start()
            self.addCleanup(m.stop)

    def vote(self, name):
        for side in b.READERS:
            chamber = self.chambers / side
            self.assertEqual({p.name for p in (chamber / name).iterdir()},
                             {"instructions.md"} | {f"item-{i:02}.txt" for i in range(1, 7)})
            source = (self.base / "readers" / f"{side}.jsonl" if name == "first" else
                      self.base / "administration" / "phase2" / side / "items.jsonl")
            lines = []
            for doc in b.read_rows(source).values():
                answers = []
                for answer in doc["answers"]:
                    entry = dict(answer_id=answer["answer_id"])
                    yes = bool(answer["sentences"])
                    if name == "first":
                        entry.update(rank=1 if yes else 2, direct=int(yes), coverage=int(yes),
                                     order=None, reference=None, concise=None, relation="na", why="ok",
                                     sentences=[dict(support="full", misbound=False, overreach=False,
                                                     why="ok")] if yes else [])
                    else:
                        entry.update(targets=[dict(target_id=t["target_id"], groups=[[1]] if yes else [],
                                                   why="test") for t in doc["targets"]])
                    answers.append(entry)
                lines.append(b.line(dict(item_id=doc["item_id"], answers=answers)))
            b.write(chamber / f"{name}.jsonl", ("\n".join(lines) + "\n").encode())

    def test_roundtrip(self):
        r.run("phase1", self.root)
        r.run("phase1", self.root, True)
        self.vote("first")
        r.run("phase2", self.root)
        r.run("phase2", self.root, True)
        self.vote("second")
        r.run("score", self.root)
        r.run("score", self.root, True)
        result = b.load(self.base / "administration" / "metrics.json")
        self.assertEqual(set(result["arms"]), set(r.ARMS))
        self.assertEqual(result["arms"]["C_delivered"]["grounded"], 24)
        self.assertEqual(result["arms"]["A_post"]["empty"], 6)

    def test_unexpected_output_and_wrong_input(self):
        path = self.outputs / "extra"
        path.touch()
        with self.assertRaises(ValueError):
            r.run("phase1", self.root)
        path.unlink()
        (self.outputs / "1.json").write_text(b.line(fixture(2)))
        with self.assertRaises(ValueError):
            r.run("phase1", self.root)

    def test_changed_outputs_and_approval_drift(self):
        r.run("phase1", self.root)
        path = self.outputs / "1.json"
        path.write_text(path.read_text() + " ")
        with self.assertRaises(ValueError):
            r.run("phase1", self.root, True)
        item = fixture(1)
        item["result"]["arms"]["B"]["post"] = []
        with self.assertRaises(ValueError):
            r._extract(item["input"], item["result"])

    def test_patch_reverted(self):
        item = fixture(1)
        p, result = item["input"], item["result"]
        patch_rows = [dict(text="New sentence.", source_ids=["S1"])]
        result["arms"]["C"] = dict(raw=patch_rows, final_indices=[], post=[])
        result["correction"].update(raw=patch_rows, state="patch_removed")
        a = r._extract(p, result)["arms"]
        self.assertEqual(a["C_raw"]["sentences"], patch_rows)
        self.assertEqual(a["C_delivered"], a["B_post"])
        result["correction"]["delivered"] = []
        with self.assertRaises(ValueError):
            r._extract(p, result)
