"""End-to-end synthetic P1 review. No stored reviews, W16 labels or model calls."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import p1_blind as pb
from tests.test_hybrid_blind import trace, vote


class P1Blind(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=pb.ROOT if pb.ROOT.exists() else ".")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root, self.out = base / "data", base / "out"
        self.out.mkdir()
        gold = base / "gold.jsonl"
        rows = [dict(qid=q, question="Which endpoint?",
                     nuggets=[dict(id=f"n{i}", text=str(i)) for i in range(1, 5)]) for q in pb.QIDS]
        gold.write_text("".join(json.dumps(r)+"\n" for r in rows))
        self.enterContext(patch.multiple(pb, ROOT=self.root, OUT=self.out, GOLD=gold,
                                         GOLD_SHA=sha256(gold.read_bytes()).hexdigest()))
        self.llm = self.enterContext(patch.object(pb, "LLM"))
        paths = []
        for arm in pb.ARMS:
            folder = self.root / "run" / arm / "traces"
            folder.mkdir(parents=True)
            for q in pb.QIDS:
                paths.append(folder / f"{q}.json")
                pb.hb.save(paths[-1], trace(q, variant=arm == "P1", blank=arm == "STOP"))
        for name in ("first", "repeat"):
            paths.append(self.root / "run" / f"{name}.jsonl")
            paths[-1].write_text("{}\n")
        self.manifest = self.out / "outputs.sha256"
        self.manifest.write_text("".join(f"{sha256(p.read_bytes()).hexdigest()}  {p}\n" for p in paths))

    def test_frozen_outputs_and_gold(self):
        original = self.manifest.read_text()
        for text in (original.split("\n", 1)[1], original + original, original.replace("P1/", "P0/")):
            self.manifest.write_text(text)
            with self.assertRaisesRegex(ValueError, "frozen outputs"):
                pb.sealed(prepare=True)
        self.manifest.write_text(original)
        pb.GOLD.write_text("[]")
        with self.assertRaisesRegex(ValueError, "reference"):
            pb.sealed(prepare=True)
        self.assertFalse((self.root / "blind").exists())

    def test_fresh_masking_and_log_change(self):
        _, batches, _ = pb.sealed(prepare=True)
        self.assertEqual(pb.hb.ARMS, ("A0", "A1", "C0", "C1"))
        self.assertFalse(batches["first"].keys() & batches["second"].keys())
        for batch in batches.values():
            self.assertEqual(len(batch), 13)
            self.assertEqual(sum(meta["repeat"] for doc, meta in batch.values()), 1)
            for doc, meta in batch.values():
                self.assertNotIn(meta["qid"], str(doc))
                self.assertNotIn("concealed", str(doc))
        with self.assertRaises(ValueError):
            pb.sealed(prepare=True)
        (self.root / "run/repeat.jsonl").write_text("modified")
        with self.assertRaisesRegex(ValueError, "frozen outputs"):
            pb.sealed()

    def test_validate_groups_and_packets(self):
        _, batches, _ = pb.sealed(prepare=True)
        batch = batches["first"]
        pid, (doc, _) = next(iter(batch.items()))
        short, pair = sorted((ids for ids in doc["answers"].values() if ids), key=len)
        for i, groups in enumerate(([pair, pair], [short + pair], [pair, pair[:1]], [[True]])):
            item = vote(doc)
            item["targets"][0]["groups"] = groups
            path = self.root / str(i)
            pb.hb.save(path, {pid: item})
            with self.assertRaises(ValueError):
                pb.votes(batch, [path], partial=True)
        path = self.root / "one"
        pb.hb.save(path, {pid: vote(doc)})
        self.assertEqual(len(pb.votes(batch, [path], partial=True)), 1)
        for inputs in ([path], [path, path]):
            with self.assertRaises(ValueError):
                pb.votes(batch, inputs)
        with self.assertRaises(ValueError):
            pb.votes(batches["second"], [path], partial=True)

    def test_cli_replay_and_audit(self):
        def chat(messages, schema):
            payload = json.loads(messages[-1]["content"])
            self.assertEqual(set(payload), {"sentence", "excerpts"})
            flags = {r+"_contributes": True for r in payload["excerpts"]}
            multi = len(flags) > 1
            return (dict(support="partial" if multi else "full", reason="Read", overreach=multi, **flags),
                    dict(finish="stop", prompt=40, completion=10))

        self.llm.return_value.chat.side_effect = chat
        with redirect_stdout(StringIO()):
            pb.main(["prepare"])
            pb.main(["prepare", "--check"])
            _, batches, _ = pb.sealed()
            files = []
            for reader, batch in batches.items():
                path = self.root / reader
                decisions = {pid: vote(doc) for pid, (doc, _) in batch.items()}
                pb.hb.save(path, decisions)
                files.extend(["--"+reader, str(path)])
            pb.main(["validate", *files])
            pb.main(["support", "--workers", "1"])
            self.assertEqual(self.llm.return_value.chat.call_count, 2)
            self.llm.reset_mock()
            pb.main(["support", "--check"])
            pb.main(["score", *files])
            pb.main(["score", "--check", *files])
            self.llm.assert_not_called()
        result = pb.hb.read(self.out / "summary.json")
        arms, pairs = result["all"]["arms"], result["all"]["pairs"]
        self.assertEqual(arms["STOP"]["empty"], 12)
        self.assertEqual(arms["P1"]["facts"], 48)
        for field in ("misbound_both", "multi_sentences", "overreach", "grounded", "unsupported"):
            self.assertEqual(arms["P1"][field], 12)
        self.assertEqual(arms["P1"]["multi_supported"], 0)
        self.assertEqual(pairs["P1-P0"]["grounded"]["delta"], 0)
        self.assertEqual(pairs["P1-P0"]["credited"]["gained"], 12)
        self.assertEqual(pairs["P1-STOP"]["grounded"]["wins"], 12)
        self.assertEqual(result["stability"]["first"]["facts"], 12)
        self.assertEqual(result["audit"]["screen_tokens"], 100)
        (self.out / "readings.json").write_text("[]")
        with self.assertRaisesRegex(ValueError, "Changed artifact"):
            pb.main(["score", "--check", *files])
        path = self.root / "support.json"
        screen = pb.hb.read(path)
        screen["seal"] = "stale"
        path.write_text(json.dumps(screen))
        with self.assertRaisesRegex(ValueError, "Stale"):
            pb.main(["score", "--check", *files])
