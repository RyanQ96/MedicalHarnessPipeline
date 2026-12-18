"""Replay both blind reviews using only the retired W12 release."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import unittest

from medharness.evaluate import read_jsonl
from scripts.w7_blind import packet, read_votes
from scripts.w8_blind import score
from scripts.w8_metrics import fact_id
from scripts.w9_report import compare
from scripts.w9_seal import identities
from scripts.w12_report import load, read_relations, relation_counts
from scripts.w12_seal import validate


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "docs/results/w12"
GOLD = ROOT / "eval/w12_extension_gold.jsonl"
ARMS = "ARFTG"  # Preserve the original run order before shuffling.


def rebuild_packets(gold, cards):
    rng = random.Random(781342)
    packets = {}
    for i, (g, card) in enumerate(zip(gold, cards, strict=True), 1):
        traces = {}
        for name in ARMS:
            arm = card["arms"][name]
            traces[name] = dict(qid=card["id"], question=card["question"],
                                answer=[dict(text=r["text"], spans=r["refs"]) for r in arm["answer"]],
                                spans={k: dict(text=v["excerpt"]) for k, v in arm["refs"].items()})
        packets[str(i)] = packet(g, traces, rng)
    return packets


def fingerprint(doc):
    return sha256(json.dumps(doc, ensure_ascii=False).encode()).hexdigest()


class W12Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gold = read_jsonl(GOLD)
        cls.page = load(RESULTS / "w12.json")
        cls.cards = cls.page["questions"]
        cls.summary = load(RESULTS / "summary.json")
        cls.packets = rebuild_packets(cls.gold, cls.cards)

    def test_cohort(self):
        manifest = load(RESULTS / "cohort.json")
        questions = GOLD.with_name("w12_extension_questions.jsonl")
        self.assertEqual(manifest["sha256"], {"gold.jsonl": sha256(GOLD.read_bytes()).hexdigest(),
                                              "questions.jsonl": sha256(questions.read_bytes()).hexdigest()})
        self.assertEqual(read_jsonl(questions), [dict(info_need_id=g["qid"], info_need=g["question"])
                                                 for g in self.gold])
        self.assertEqual(len(self.gold), 18)
        self.assertEqual(manifest["n"], len(self.gold))
        self.assertEqual(manifest["nuggets"], sum(len(g["nuggets"]) for g in self.gold))
        self.assertEqual(manifest["pmids"], len({p for g in self.gold for p in g["pmids"]}))
        self.assertEqual(manifest["strata"], Counter(g["stratum"] for g in self.gold))
        validate(self.gold)
        seen = {key for path in GOLD.parent.glob("*gold*.jsonl") if path != GOLD
                for g in read_jsonl(path) for key in identities(g)}
        for g in self.gold:
            keys = set(identities(g))
            self.assertFalse(keys & seen)
            seen.update(keys)

    def test_packet_hashes_and_key(self):
        self.assertEqual(load(RESULTS / "key.json"), {i: key for i, (_, key) in self.packets.items()})
        facts, relations = {}, {}
        for i, (g, card) in enumerate(zip(self.gold, self.cards, strict=True), 1):
            doc, _ = self.packets[str(i)]
            self.assertEqual(set(card["arms"]), set(ARMS))
            self.assertEqual(card["targets"], doc["targets"])
            self.assertEqual(card["conflicts"], g["conflicts"])
            self.assertEqual(card["contrast_reason"], g["contrast_reason"])
            name = f"q{i}.json"
            facts[name] = fingerprint(doc)
            relations[name] = fingerprint(dict(doc, reference=g["conflicts"], rationale=g["contrast_reason"]))
        for name, hashes in (("packets", facts), ("relation_packets", relations)):
            lines = (RESULTS / f"{name}.sha256").read_text().splitlines()
            self.assertCountEqual(lines, [f"{digest}  {path}" for path, digest in hashes.items()])

    def test_blind_scores(self):
        reviews = [read_votes([RESULTS / "facts" / f"{reader}{batch}.json" for batch in range(1, 4)])
                   for reader in "ab"]
        facts = score(self.gold, self.packets, *reviews)
        relations = read_relations(RESULTS, self.gold)
        rows = self.summary["rows"]
        for name in ARMS:
            self.assertEqual(len(facts[name]), 72)
            readers = {reader: Counter() for reader in "ab"}
            for g, card, row in zip(self.gold, self.cards, rows, strict=True):
                with self.subTest(qid=g["qid"], arm=name):
                    positive = bool(g["conflicts"])
                    self.assertEqual((row["qid"], row["positive"]), (g["qid"], positive))
                    panel, stats = card["arms"][name], row[name]
                    ids = [fact_id(g["qid"], n["id"]) for n in g["nuggets"]]
                    votes = [facts[name][key] for key in ids]
                    counts = [v["first"] + v["second"] for v in votes]
                    self.assertEqual(panel["votes"], counts)
                    self.assertEqual(stats["split"], counts.count(1))
                    self.assertEqual(stats["hits"], counts.count(2))
                    self.assertEqual(stats["credited"], [key for key in ids if facts[name][key]["both"]])

                    judgments = relations[g["qid"]][name]
                    self.assertEqual(panel["readers"], judgments)
                    for reader, field in (("a", "first"), ("b", "second")):
                        readers[reader]["hits"] += sum(v[field] for v in votes)
                        readers[reader].update(relation_counts(positive, judgments[reader]["label"]))
                    result = relation_counts(positive, *(j["label"] for j in judgments.values()))
                    self.assertEqual({k: stats[k] for k in result}, result)
                    label = "hit" if result["tp"] else "wrong" if result["fp"] else "none"
                    self.assertEqual((panel["relation"], stats["relation"]), (label, label))
            for reader in "ab":
                self.assertEqual(self.summary["readers"][reader][name], readers[reader])
            for metric in ("hits", "split", "tp", "fp", "fn"):
                self.assertEqual(self.summary["totals"][name][metric], sum(r[name][metric] for r in rows))
        self.assertEqual(self.page["primary"], compare(rows, "A", "G"))
        for pair, result in self.summary["pairs"].items():
            candidate, baseline = pair.split("-")
            self.assertEqual(result, compare(rows, baseline, candidate))
