"""P5.M packet handoff and isolation on an entirely synthetic panel."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import p5_blind as blind
from scripts.p5m_packets import make


def sample():
    pool = {k: dict(record_id="PMID:" + str(i), title=None, year=2020 + i,
                    text=f"  Example {i}.\nExcerpt with ≥ 2.  ",
                    view="hidden-view", section="hidden-section")
            for i, k in enumerate(["secret-first", "secret-second", "unused"])}
    pool["unused"]["text"] = "never cited"
    answer = dict(sentences=[dict(text="Both.\nNext line.", source_ids=["secret-second", "secret-first"]),
                             dict(text="First.", source_ids=["secret-first"])], sources=pool)
    alias = deepcopy(answer)
    alias["sources"]["other"] = alias["sources"].pop("secret-second")
    alias["sources"]["other"]["view"] = "other-hidden-view"
    alias["sentences"][0]["source_ids"][0] = "other"
    reverse = deepcopy(answer)
    reverse["sentences"][0]["source_ids"].reverse()
    empty = dict(sentences=[], sources=pool)
    return [dict(question=q, arms=deepcopy(dict(hidden_control=answer, hidden_alias=alias,
                                                hidden_reverse=reverse, hidden_empty=empty)))
            for q in ("Which population?", "When?")]


class TestPackets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.items = sample()
        self.readers = [self.root / "readers" / f"{r}.jsonl" for r in blind.READERS]
        self.sealed = [self.root / "sealed" / f"{r}.jsonl" for r in blind.READERS]

    def test_projection_aliases_and_commitments(self):
        snapshot = deepcopy(self.items)
        manifest = make(self.items, self.root)
        self.assertEqual(self.items, snapshot)
        self.assertEqual(manifest, {group: [sha256(path.read_bytes()).hexdigest() for path in paths]
                                   for group, paths in (("readers", self.readers), ("sealed", self.sealed))})
        hashes = [blind.qhash(item["question"]) for item in self.items]
        batches = blind.packets(self.readers, hashes)
        blind.stage1(self.root, batches, commitments=manifest["sealed"], arms=list(self.items[0]["arms"]))
        self.assertEqual(blind.load(self.root / "packets.lock")["keys"], manifest["sealed"])
        for reader, key, batch in zip(self.readers, self.sealed, batches, strict=True):
            for path in (reader, key):
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            keys = blind.read_rows(key, "question_sha256", hashes)
            for private in ["hidden", "secret-", "never cited", "unused", "question_sha256", *hashes]:
                self.assertNotIn(private, reader.read_text())
            for doc in batch.values():
                mapping = keys[blind.qhash(doc["question"])]["arms"]
                answers = blind.index(doc["answers"], "answer_id", mapping.values())
                self.assertEqual(len(answers), 3)
                self.assertEqual(mapping["hidden_control"], mapping["hidden_alias"])
                self.assertNotEqual(mapping["hidden_control"], mapping["hidden_reverse"])
                entry = answers[mapping["hidden_control"]]
                self.assertEqual(entry["sentences"], [
                    dict(text="Both.\nNext line.", source_ids=["R1", "R2"]),
                    dict(text="First.", source_ids=["R2"])])
                self.assertEqual(entry["sources"]["R1"], dict(
                    record_id="PMID:1", title=None, year=2021, text="  Example 1.\nExcerpt with ≥ 2.  "))
                self.assertEqual(entry["sources"]["R2"]["record_id"], "PMID:0")
                empty = answers[mapping["hidden_empty"]]
                self.assertEqual((empty["sentences"], empty["sources"]), ([], {}))

    def test_independent_permutations_without_demanding_different_random_draws(self):
        with patch("scripts.p5m_packets.secrets.SystemRandom") as factory:
            make(self.items, self.root)
        self.assertEqual(factory.call_count, 2)
        calls = factory.return_value.shuffle.call_args_list
        self.assertEqual([len(call.args[0]) for call in calls], [3, 3, 2, 3, 3, 2])
        blind.packets(self.readers)  # Enforces cross-reader and within-reader namespace separation.

    def test_invalid_local_refs_fail_before_any_output(self):
        for refs in (["missing"], ["secret-first", "secret-first"], [], ["  "], [1], "secret-first"):
            with self.subTest(refs=refs):
                items = sample()
                items[1]["arms"]["hidden_reverse"]["sentences"][0]["source_ids"] = refs
                with self.assertRaises(ValueError):
                    make(items, self.root)
        items = sample()
        del items[1]["arms"]["hidden_control"]["sources"]["secret-first"]
        with self.assertRaises(ValueError):
            make(items, self.root)  # A different arm has that source, the current arm does not.
        items = sample()
        del items[0]["arms"]["hidden_alias"]["sources"]["other"]["text"]
        with self.assertRaises(ValueError):
            make(items, self.root)
        self.assertFalse(any(self.root.iterdir()))

    def test_incomplete_panel_and_stale_outputs(self):
        items = sample()
        del items[1]["arms"]["hidden_empty"]
        for malformed in ([], items, [items[0], items[0]]):
            with self.assertRaises(ValueError):
                make(malformed, self.root)
        self.assertFalse(any(self.root.iterdir()))
        self.sealed[0].parent.mkdir()
        self.sealed[0].write_text("stale")
        with self.assertRaises(FileExistsError):
            make(self.items, self.root)
        self.assertFalse(self.readers[0].exists())
        self.assertEqual(self.sealed[0].read_text(), "stale")

    def test_all_empty_aliases_remain_and_no_overwrite(self):
        items = [dict(question="test?", arms={label: dict(sentences=[], sources={}) for label in ["a", "b"]})]
        manifest = make(items, self.root)
        with self.assertRaises(FileExistsError):
            make(items, self.root)
        self.assertEqual(blind.file_hashes(self.sealed), manifest["sealed"])
        for batch in blind.packets(self.readers):
            answers = next(iter(batch.values()))["answers"]
            self.assertEqual(len(answers), 1)
            self.assertEqual(answers[0]["sentences"], [])


if __name__ == "__main__":
    unittest.main()
