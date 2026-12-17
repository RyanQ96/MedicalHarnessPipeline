import csv
import unittest
from pathlib import Path
from unittest.mock import Mock

from medharness import evaluate, index
from medharness.pipeline import Harness
from scripts.demo_funnel import resolve
from scripts.oracle_inputs import W4_MANIFEST, _manifest, _question, load_docs, load_inputs


ROOT = Path(__file__).parents[1]
GOLD = ROOT / "eval/demo_gold_v2.jsonl"
PROBES = ROOT / "docs/results/2026-12-16-w4-source-probes.csv"


class OracleInputTests(unittest.TestCase):
    def setUp(self):
        self.pubmed, self.pmc = Mock(), Mock()
        abstracts = {"2": "Repeated text. Partial only.", "11": "Repeated text."}
        self.pubmed.get.side_effect = lambda field, key: {"abstract": abstracts[key]} if key in abstracts else None
        paragraphs = {"PMC3:10": "Later paragraph.", "PMC3:2": "Earlier paragraph. Repeated text."}
        self.pmc.get.side_effect = lambda field, key: (
            dict(pmid="2", section="Results", text=paragraphs[key]) if key in paragraphs else None)
        self.g = dict(qid="q", pmids=["2", "4"], out_of_corpus_pmids=["4"], nuggets=[])
        self.rows = {}
        for nid, scope, ids in (
            ("n1", "direct", ["PMC3:10.s0", "11#a0", "PMC3:2.s1"]),
            ("n2", "partial", ["2#a1"]),
            ("n3", "direct", ["PMC3:2.s0", "2#a0", "PMC3:10.s0"]),
            ("n4", "unlocated", []),
        ):
            fact = dict(id=nid, text="Secret target")
            self.g["nuggets"].append(fact)
            sources = {sid: resolve(sid, self.pubmed, self.pmc) for sid in ids}
            self.rows["q", nid] = dict(scope=scope, spans=" ".join(ids), note="Private note",
                                       hash=evaluate.digest(["q", fact, sources])[:16])

    def test_source_order_deduplication_and_separation(self):
        source, audit = _question(self.g, self.rows, self.pubmed, self.pmc)
        self.assertEqual(source.keys(), {"pmids", "spans"})
        self.assertEqual(source["pmids"], ["2"])
        self.assertEqual([s["id"] for s in source["spans"]], ["2#a0", "PMC3:2.s0", "PMC3:10.s0", "11#a0"])
        for span in source["spans"]:
            self.assertEqual(span.keys(), {"id", "key", "text", "view", "section"})
        for value in ("Secret target", "Private note", "Partial only"):
            self.assertNotIn(value, str(source))
        self.assertEqual(audit, {"n1": ["PMC3:10.s0", "11#a0", "2#a0"],
                                 "n3": ["PMC3:2.s0", "2#a0", "PMC3:10.s0"]})
        self.g["nuggets"].reverse()
        self.assertEqual(_question(self.g, self.rows, self.pubmed, self.pmc)[0], source)

    def test_rejects_changed_probe_and_snapshot(self):
        self.rows["q", "n1"]["hash"] = "stale"
        with self.assertRaisesRegex(ValueError, "Stale source"):
            _question(self.g, self.rows, self.pubmed, self.pmc)
        self.g["out_of_corpus_pmids"] = []
        with self.assertRaisesRegex(ValueError, "Snapshot changed"):
            _question(self.g, self.rows, self.pubmed, self.pmc)

    def test_frozen_membership_includes_scope(self):
        with PROBES.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        gold = evaluate.read_jsonl(GOLD)
        self.assertEqual(_manifest(gold, rows), W4_MANIFEST)
        rows[0]["scope"] = "partial"
        self.assertNotEqual(_manifest(gold, rows), W4_MANIFEST)

    @unittest.skipUnless(all((ROOT / "data/index" / name / "meta.json").exists() for name in ("pubmed", "pmc")),
                         "local SPARK corpus required")
    def test_every_direct_sentence_matches_the_local_paper(self):
        h = Harness.__new__(Harness)
        h.pubmed, h.pmc = index.pubmed(ROOT / "data/index/pubmed"), index.pmc(ROOT / "data/index/pmc")
        inputs, audit = load_inputs(h.pubmed, h.pmc, GOLD, PROBES)
        self.assertEqual(sum(len(b) for b in audit.values()), 21)
        self.assertEqual(sum(len(s["pmids"]) for s in inputs.values()), 11)
        self.assertEqual(sum(len(s["spans"]) for s in inputs.values()), 40)
        for qid, source in inputs.items():
            docs = load_docs(h, source)
            self.assertEqual(set(docs), set(source["pmids"]) | {s["key"] for s in source["spans"]})
            self.assertEqual({sid for bundle in audit[qid].values() for sid in bundle},
                             {s["id"] for s in source["spans"]})
        source["spans"][0]["text"] += " Changed."
        with self.assertRaisesRegex(ValueError, "differs"):
            load_docs(h, source)
