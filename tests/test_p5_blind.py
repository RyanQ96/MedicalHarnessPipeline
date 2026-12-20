import json
import tempfile
import unittest
from pathlib import Path

from scripts import p5_blind as b


def fixture(side):
    doc = dict(item_id=side + "item", question="How long?", answers=[
        dict(answer_id=side + "a", sentences=[dict(text="Two weeks.", source_ids=["x"])],
             sources={"x": dict(record_id="PMID: 1", title="Example", year=2022, text="Two weeks.")}),
        dict(answer_id=side + "b", sentences=[], sources={})])
    first = dict(item_id=doc["item_id"], answers=[
        dict(answer_id=side + "a", rank=1, direct=2, coverage=1, order=2, reference=2, concise=2,
             relation="na", why="clear", sentences=[dict(support="full", misbound=False,
                                                        overreach=False, why="supported")]),
        dict(answer_id=side + "b", rank=2, direct=0, coverage=0, order=None, reference=None,
             concise=None, relation="na", why="empty", sentences=[])])
    key = dict(question_sha256=b.qhash(doc["question"]), arms={"A": side + "a", "B": side + "b", "C": side + "b"})
    return doc, first, key


class TestReader(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.files = [[self.root / (s + str(i)) for s in b.READERS] for i in range(4)]
        for j, s in enumerate(b.READERS):
            for i, x in enumerate(fixture(s)):
                b.seal(self.files[i][j], x)
        self.p, self.f, self.k, self.v = self.files
        self.batch = b.packets(self.p)
        b.stage1(self.root, self.batch, commitments=b.file_hashes(self.k), arms={"A", "B", "C"})

    def ref(self):
        return {b.qhash("How long?"): ["needle" + str(n) for n in range(4)]}

    def setup_two(self):
        _, orders = b.stage2(self.root, self.batch, self.f, source=self.ref)
        for j, side in enumerate(b.READERS):
            packet = b.read_rows(self.root / "phase2" / side / "items.jsonl")[side + "item"]
            ts = list(reversed(orders[j][side + "item"]))
            self.assertCountEqual(ts, [r["target_id"] for r in packet["targets"]])
            answers = [dict(answer_id=a["answer_id"], targets=[dict(target_id=t,
                groups=[[1]] if i == 0 and t == ts[-1] else [], why="local") for t in ts])
                for i, a in enumerate(packet["answers"])]
            b.seal(self.v[j], dict(item_id=side + "item", answers=answers))

    def score(self):
        return b.decode(self.root, self.batch, self.f, self.v, self.k, {"A", "B", "C"}, source=self.ref)

    def test_roundtrip(self):
        self.assertNotIn("needle", (self.root / "phase1/r1/item-01.txt").read_text())
        self.setup_two()
        items = self.score()
        r = items[0]["arms"]
        self.assertEqual(r["A"]["second"][1][0]["groups"], [[1]])
        self.assertEqual(r["B"]["visible"], r["C"]["visible"])

    def test_ballot_change(self):
        self.setup_two()
        self.f[0].write_text(self.f[0].read_text() + " ")
        with self.assertRaises(ValueError):
            self.score()

    def test_crossed_mapping(self):
        self.setup_two()
        key = b.load(self.k[1])
        key["arms"]["B"], key["arms"]["A"] = key["arms"]["A"], key["arms"]["B"]
        self.k[1].write_text(json.dumps(key))
        with self.assertRaises(ValueError):
            self.score()

    def test_wrong_reader(self):
        with self.assertRaises(ValueError):
            b.stage2(self.root, self.batch, self.f[::-1], source=self.ref)
        self.assertFalse((self.root / "first.lock").exists())

    def test_changed_excerpts(self):
        x = b.load(self.p[0])
        x["answers"][0]["sources"]["x"]["text"] = "X"
        self.p[0].write_text(json.dumps(x))
        with self.assertRaises(ValueError):
            b.packets(self.p)

    def test_minimality(self):
        for groups in ([[1], [1, 2]], [[1], [1]], [[0]], [[True]], [[2, 1]], [[3]], [[]]):
            with self.assertRaises(ValueError):
                b.second_answer(dict(answer_id="x", targets=[dict(target_id="t", groups=groups, why="OK")]), 2, ["t"])

    def test_reject_foreign_id_and_boolean_rank(self):
        doc, first, _ = fixture("x")
        first["answers"][0]["rank"] = True
        with self.assertRaises(ValueError):
            b.first_answer(first["answers"][0], 1)
        doc["answers"][0]["sentences"][0]["source_ids"] = ["y"]
        with self.assertRaises(ValueError):
            b.visible(doc["answers"][0])

    def test_duplicate_json(self):
        with self.assertRaises(ValueError):
            json.loads('{"x": 1, "x": 2}', object_pairs_hook=b.unique)


    def test_pinned_panel(self):
        self.assertEqual(len(b.panel("S")), 9)
        self.assertEqual(len(b.panel("M")), 3)
        self.assertTrue(set(b.panel("M")) < set(b.panel("S")))
        with self.assertRaises(ValueError):
            b.packets(self.p, b.panel("S"))

    def test_agreeing_key_change_rejected_and_original_can_resume(self):
        self.setup_two()
        original = [k.read_bytes() for k in self.k]
        for k in self.k:
            code = b.load(k)
            code["arms"]["A"], code["arms"]["B"] = code["arms"]["B"], code["arms"]["A"]
            k.write_text(b.line(code))
        with self.assertRaisesRegex(ValueError, "commitment"):
            self.score()
        for k, data in zip(self.k, original):
            k.write_bytes(data)
        from scripts.p5_metrics import evaluate
        metrics = evaluate(self.score())
        self.assertEqual(metrics["arms"]["A"]["grounded"], 1)
        self.assertEqual(metrics["arms"]["C"]["empty"], 1)
        self.assertEqual(metrics["pairs"][2]["preference"]["ties"], 1)
        self.assertEqual(evaluate(self.score()), metrics)

    def test_stale_second_lock(self):
        self.setup_two()
        self.score()
        self.v[1].write_bytes(self.v[1].read_bytes().replace(b"local", b"changed"))
        with self.assertRaisesRegex(ValueError, "second.lock"):
            self.score()

    def test_untrusted_newlines_stay_inside_sentence(self):
        doc, _, _ = fixture("sample")
        doc["answers"][0]["sentences"][0]["text"] = "Alpha  [x]\nS2  Beta"
        self.assertNotIn(b"\nS2 ", b.neutral(doc))
        self.assertIn(b"\\nS2 ", b.neutral(doc))
