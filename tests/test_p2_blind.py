"""Synthetic W14 fixtures and a local stub for the sentence judge."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from scripts import p1_blind, p2_blind
from tests.test_hybrid_blind import trace, vote


class P2Blind(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=p2_blind.ROOT if p2_blind.ROOT.exists() else ".")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        engine = self.engine = p2_blind.evaluator()
        engine.ROOT, engine.OUT = base / "data", base / "out"
        engine.OUT.mkdir()
        engine.LLM = Mock()
        engine.GOLD = base / "gold.jsonl"
        rows = [dict(qid=q, question="Which endpoint?",
                     nuggets=[dict(id=f"n{i}", text=str(i)) for i in range(1, 5)]) for q in engine.QIDS]
        engine.GOLD.write_text("".join(json.dumps(r)+"\n" for r in rows))
        engine.GOLD_SHA = sha256(engine.GOLD.read_bytes()).hexdigest()
        files = []
        run = engine.ROOT / "run"
        for arm in engine.ARMS:
            folder = run / arm / "traces"
            folder.mkdir(parents=True)
            for q in engine.QIDS:
                files.append(folder / f"{q}.json")
                engine.hb.save(files[-1], trace(q, variant=arm == "SOURCE", blank=arm == "STOP"))
        for log in ("first.jsonl", "repeat.jsonl"):
            files.append(run / log)
            files[-1].write_text("{}\n")
        self.manifest = engine.OUT / "outputs.sha256"
        self.manifest.write_text("".join(f"{sha256(p.read_bytes()).hexdigest()}  {p}\n" for p in files))

    def test_isolated_config(self):
        fresh = p2_blind.evaluator()
        self.assertIsNot(fresh, self.engine)
        self.assertIsNot(fresh, p1_blind)
        self.assertEqual(fresh.ROOT, Path("data/p2"))
        self.assertEqual(fresh.OUT, Path("docs/results/p2"))
        self.assertEqual(fresh.QIDS, tuple(f"W14_EXT_{n:02}" for n in range(1, 19)))
        self.assertEqual(fresh.PROMPT, p1_blind.PROMPT)
        self.assertIs(fresh.LLM, p1_blind.LLM)
        self.assertEqual(p1_blind.ROOT, Path("data/p1"))
        self.assertEqual(p1_blind.ARMS, ("STOP", "P0", "P1"))
        self.assertEqual(p1_blind.QIDS[-1], "W16_EXT_12")

    def test_frozen_files_and_panel(self):
        e = self.engine
        original = self.manifest.read_text()
        self.assertEqual(len(original.splitlines()), 56)
        for text in (original.split("\n", 1)[1], original + original, original.replace("CAND/", "STOP/")):
            self.manifest.write_text(text)
            with self.assertRaisesRegex(ValueError, "frozen outputs"):
                e.sealed(prepare=True)
        self.manifest.write_text(original)
        e.GOLD.write_text(e.GOLD.read_text().replace("W14_EXT_18", "W16_EXT_18"))
        with self.assertRaisesRegex(ValueError, "W14 reference"):
            e.sealed(prepare=True)
        e.GOLD_SHA = sha256(e.GOLD.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "W14 panel"):
            e.sealed(prepare=True)
        self.assertFalse((e.ROOT / "blind").exists())

    def test_review_and_replay(self):
        def chat(messages, schema):
            payload = json.loads(messages[-1]["content"])
            self.assertEqual(set(payload), {"sentence", "excerpts"})
            flags = {r+"_contributes": True for r in payload["excerpts"]}
            return (dict(support="full", reason="Read", overreach=False, **flags),
                    dict(finish="stop", prompt=30, completion=10))

        e = self.engine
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
        with self.assertRaises(ValueError):
            e.main(["validate", "--first", files[-1]])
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
        self.assertEqual({r["cohort"] for r in rows}, {"W14"})
        arms, pairs = result["all"]["arms"], result["all"]["pairs"]
        self.assertEqual(arms["STOP"]["empty"], 18)
        self.assertEqual(arms["SOURCE"]["facts"], 72)
        self.assertEqual(arms["SOURCE"]["multi_supported"], 18)
        self.assertEqual(arms["SOURCE"]["misbound_both"], 18)
        self.assertEqual(pairs["SOURCE-STOP"]["grounded"]["delta"], 36)
        self.assertEqual(pairs["SOURCE-CAND"]["grounded"]["gained"], 18)
        self.assertEqual(pairs["CAND-STOP"]["grounded"]["wins"], 18)
        self.assertEqual(result["stability"]["second"]["facts"], 12)
        (e.ROOT / "run/repeat.jsonl").write_text("changed")
        with self.assertRaisesRegex(ValueError, "frozen outputs"):
            e.main(["score", "--check", *files])
