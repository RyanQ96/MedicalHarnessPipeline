"""Acceptance checks for the optional two-run contrast."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from spark2.e1 import encode, prepare, inventory, read, unpack
from scripts.e1_pair import paired, seal


def run(path, rule, *, word="Atom", prompt="Field", fact="Target", title=True):
    answer = dict(
        metadata=dict(info_need_id="q", info_need=prompt),
        response_str=f"{word} [1].\nReferences\n[1] Article. PMID: 1.",
        sentences=[dict(sentence1=dict(text=word + ".", supported_citations=["1"]))],
        references=[
            dict(reference_id=1, record_id="PMID: 1", ref_excerpt="Article ... Sample")
        ],
    )
    gold = dict(qid="q", nuggets=[dict(id="f", text=fact)])
    u = inventory([answer])
    u["q"]["units"] = [[1, word]]
    token = prepare([answer], [gold], u, title, rule, path)
    for r in ("r1", "r2"):
        _, [item] = unpack(read(path / f"{r}.txt"))
        row = dict(
            id=item["id"],
            P=[["f"]],
            R={"f": [[1]]},
            E=[{"1": "Sample"}] if word == "Atom" or r == "r1" else [{}],
            C=[],
            X=[],
            note="fixture " + rule,
        )
        (path / f"{r}.jsonl").write_text(encode(row))
        seal(path / f"{r}.txt", path / f"{r}.jsonl", path / f"{r}.seal")
    return path, token


class PairTest(unittest.TestCase):
    def test_pairing(self):
        with TemporaryDirectory(dir=".") as d:
            root = Path(d)
            a = run(root / "a", "e1")
            b = run(root / "b", "e1", word="Ion")
            c = run(root / "c", "ir1")
            self.assertEqual(
                paired(*a, *b, "generation")["mean_right_minus_left"]["GNF1"], -0.5
            )
            self.assertEqual(
                paired(*a, *c, "evaluation")["mean_right_minus_left"]["GNF1"], 0.0
            )
            for left, right, axis in [
                (b, c, "evaluation"),
                (a, b, "evaluation"),
                (a, c, "generation"),
                (a, run(root / "d", "e1", prompt="Different"), "generation"),
                (a, run(root / "e", "e1", fact="Other"), "generation"),
                (a, run(root / "f", "e1", title=False), "generation"),
            ]:
                with self.subTest(right=right[0]), self.assertRaises(ValueError):
                    paired(*left, *right, axis)

    def test_seal_rejects_swapped_votes_and_packet_receipts(self):
        with TemporaryDirectory(dir=".") as d:
            root = Path(d)
            a = run(root / "a", "e1")
            b = run(root / "b", "ir1")
            with self.assertRaises(FileExistsError):
                seal(a[0] / "r1.txt", a[0] / "r1.jsonl", a[0] / "r1.seal")
            # The two valid responses can share schema, order and IDs.
            for suffix in ("jsonl", "seal"):
                (a[0] / ("r1." + suffix)).write_bytes(
                    (b[0] / ("r1." + suffix)).read_bytes()
                )
                with self.assertRaisesRegex(ValueError, "receipt mismatch"):
                    paired(*a, *b, "evaluation")
