"""Synthetic W12 review and paper-contribution fixtures. The judge is a stub."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from scripts import p1_blind, p2_blind, p3_blind
from tests.test_hybrid_blind import trace, vote


class P3Blind(TestCase):
    def test_reference_order_and_complete_support(self):
        t = trace(variant=True)
        t["answer"][1]["spans"] = ["62#a0", "31#a1", "31#a0"]
        verdicts = [dict(support="full", r1_contributes=True),
                    dict(support="partial", r1_contributes=True, r2_contributes=True)]
        details, counts = p3_blind.reference_support(t, verdicts)
        self.assertEqual(details[1]["refs"]["r1"]["key"], "62")
        self.assertEqual(details[1]["refs"]["r2"]["key"], "31")
        self.assertEqual(counts, dict(reference_links=3, contributing_links=3, all_contributing_full=1,
                                      multi_reference_links=2, multi_contributing_links=2,
                                      multi_all_contributing_full=0))
        verdicts[1]["support"] = "full"
        details, counts = p3_blind.reference_support(t, verdicts)
        self.assertTrue(details[1]["all_contributing_full"])
        self.assertEqual(counts["multi_all_contributing_full"], 1)
        with self.assertRaises(ValueError):
            p3_blind.reference_support(t, verdicts[:1])

    def fixture(self):
        tmp = TemporaryDirectory(dir=p3_blind.ROOT if p3_blind.ROOT.exists() else ".")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        e = p3_blind.evaluator()
        e.ROOT, e.OUT = base / "data", base / "out"
        e.OUT.mkdir()
        e.LLM = Mock()
        e.GOLD = base / "gold.jsonl"
        rows = [dict(qid=q, question="Which endpoint?",
                     nuggets=[dict(id=f"n{i}", text=str(i)) for i in range(1, 5)]) for q in e.QIDS]
        e.GOLD.write_text("".join(json.dumps(r)+"\n" for r in rows))
        e.GOLD_SHA = sha256(e.GOLD.read_bytes()).hexdigest()
        paths = []
        run = e.ROOT / "run"
        for arm in e.ARMS:
            folder = run / arm / "traces"
            folder.mkdir(parents=True)
            for q in e.QIDS:
                paths.append(folder / f"{q}.json")
                e.hb.save(paths[-1], trace(q, variant=arm == "E", blank=arm == "STOP"))
        for log in ("first.jsonl", "repeat.jsonl"):
            paths.append(run / log)
            paths[-1].write_text("{}\n")
        (e.OUT / "outputs.sha256").write_text("".join(f"{sha256(p.read_bytes()).hexdigest()}  {p}\n" for p in paths))
        return e

    def test_isolated_and_sealed_w12(self):
        e = self.fixture()
        p2 = p2_blind.evaluator()
        self.assertEqual(p2.ROOT, Path("data/p2"))
        self.assertEqual(p2.ARMS, ("STOP", "CAND", "SOURCE"))
        self.assertEqual(p2.QIDS[-1], "W14_EXT_18")
        self.assertEqual(p1_blind.ROOT, Path("data/p1"))
        self.assertEqual(e.PROMPT, p1_blind.PROMPT)
        self.assertEqual(e.QIDS, tuple(f"W12_EXT_{i:02}" for i in range(1, 19)))
        manifest = e.OUT / "outputs.sha256"
        original = manifest.read_text()
        self.assertEqual(len(original.splitlines()), 56)
        manifest.write_text(original.split("\n", 1)[1])
        with self.assertRaisesRegex(ValueError, "frozen outputs"):
            e.sealed(prepare=True)
        manifest.write_text(original)
        e.GOLD.write_text(e.GOLD.read_text().replace("W12_EXT_18", "W14_EXT_18"))
        with self.assertRaisesRegex(ValueError, "W12 reference"):
            e.sealed(prepare=True)
        e.GOLD_SHA = sha256(e.GOLD.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "W12 panel"):
            e.sealed(prepare=True)
        self.assertFalse((e.ROOT / "blind").exists())

    def test_primary_counts_unchanged_and_offline_check(self):
        def chat(messages, schema):
            payload = json.loads(messages[-1]["content"])
            self.assertEqual(set(payload), {"sentence", "excerpts"})
            flags = {r+"_contributes": r == "r1" for r in payload["excerpts"]}
            return (dict(support="full", reason="First paper suffices", overreach=False, **flags),
                    dict(finish="stop", prompt=30, completion=10))

        e = self.fixture()
        e.LLM.return_value.chat.side_effect = chat
        self.enterContext(redirect_stdout(StringIO()))
        e.main(["prepare"])
        e.main(["prepare", "--check"])
        _, batches, _ = e.sealed()
        self.assertFalse(batches["first"].keys() & batches["second"].keys())
        files = []
        for reader, batch in batches.items():
            self.assertEqual(len(batch), 19)
            self.assertEqual(sum(m["repeat"] for _, m in batch.values()), 1)
            path = e.ROOT / f"{reader}.json"
            e.hb.save(path, {pid: vote(doc) for pid, (doc, _) in batch.items()})
            files.extend(["--"+reader, str(path)])
        e.main(["validate", *files])
        e.main(["support", "--workers", "1"])
        self.assertEqual(e.LLM.return_value.chat.call_count, 2)
        e.LLM.reset_mock()
        e.main(["support", "--check"])
        e.main(["score", *files])
        e.main(["score", "--check", *files])
        e.LLM.assert_not_called()
        result = e.hb.read(e.OUT / "summary.json")
        rows = e.hb.read(e.OUT / "readings.json")
        self.assertEqual([r["qid"] for r in rows], list(e.QIDS))
        self.assertEqual({r["cohort"] for r in rows}, {"W12"})
        arms, pairs = result["all"]["arms"], result["all"]["pairs"]
        self.assertEqual(arms["STOP"]["reference_links"], 0)
        self.assertEqual(arms["N"]["all_contributing_full"], 18)
        self.assertEqual(arms["E"]["facts"], 72)
        self.assertEqual(arms["E"]["multi_supported"], 18)
        self.assertEqual(arms["E"]["misbound_both"], 18)
        self.assertEqual(arms["E"]["multi_reference_links"], 36)
        self.assertEqual(arms["E"]["multi_contributing_links"], 18)
        self.assertEqual(arms["E"]["multi_all_contributing_full"], 0)
        self.assertEqual(pairs["E-STOP"]["grounded"]["delta"], 36)
        self.assertEqual(pairs["E-N"]["grounded"]["gained"], 18)
        self.assertEqual(pairs["N-STOP"]["grounded"]["wins"], 18)
        second = rows[0]["arms"]["E"]["reference_support"][1]
        self.assertEqual(second["refs"]["r2"], dict(key="62", contributes=False))
        self.assertFalse(second["all_contributing_full"])
        second["refs"]["r2"]["contributes"] = True
        (e.OUT / "readings.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2)+"\n")
        with self.assertRaisesRegex(ValueError, "Changed artifact"):
            e.main(["score", "--check", *files])
