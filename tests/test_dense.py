"""No network or model weights. Tiny inner product tests use CPU if torch is present."""
import gzip
import importlib.util
import json
import struct
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import Mock, patch

from medharness import dense, index


class DenseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.cfg = dict(path=self.path, device="cpu", batch_size=2)

    def test_fixed_input_shards_and_eligibility(self):
        for i in range(1, 10):
            (self.path / f"pubmed{i}.jsonl.gz").touch()
        newer, older = dense._sample(self.path, 4)
        self.assertEqual([newer.name, older.name], ["pubmed6.jsonl.gz", "pubmed2.jsonl.gz"])
        docs = [dict(pmid="1", deleted=True), dict(pmid="2", abstract=" ", title="No abstract"),
                dict(pmid="3", abstract="Text", pub_types=["Retracted Publication"]),
                dict(pmid="4", title="Title", abstract="Body")]
        for shard, rows in [(newer, docs), (older, [dict(pmid="1", abstract="Stale")])]:
            with gzip.open(shard, "wt") as f:
                f.writelines(json.dumps(d) + "\n" for d in rows)
        seen, counts = set(), Counter()
        self.assertEqual(list(dense._records(newer, seen, counts)), [("4", ["Title", "Body"])])
        self.assertEqual(list(dense._records(older, seen, counts)), [])
        self.assertEqual(counts, dict(rows=5, deleted=1, duplicate=1, retracted=1, no_abstract=1))

    def test_pmc_whitelist_deduplication_and_pubmed_join(self):
        allowed, manifest = self.path / "allowed", self.path / "manifest.jsonl"
        rows = [dict(pmcid=f"PMC{i}", pmid=i, status="ok", is_retracted=False) for i in range(1, 11)]
        allowed.write_text("\n".join(r["pmcid"] for r in rows[:-1]))
        rows[5]["pmid"] = 1
        rows[6]["pmid"] = None
        rows[7]["is_retracted"] = True
        rows[8]["status"] = "missing_in_inventory"
        manifest.write_text("".join(json.dumps(r) + "\n" for r in rows))
        pubmed = Mock(schema=index.pubmed_schema())
        pubmed._hits.return_value = [
            dict(pmid="1", pmcid="PMC6", title="One", abstract="Eligible"),
            dict(pmid="2", pmcid="PMC42", abstract="Mismatched"),
            dict(pmid="3", pub_types=["Retracted Publication"], abstract="Retracted in PubMed"),
            dict(pmid="4", pmcid="PMC4", title="Title only"),
        ]
        counts = Counter()
        with patch.object(dense, "WHITELIST", allowed), patch.object(dense, "MANIFEST", manifest), \
                patch.object(index, "pubmed", return_value=pubmed):
            groups = list(dense._pmc_groups(counts))
        self.assertEqual(groups, [("PMC group 1", [("1", ["One", "Eligible"])])])
        self.assertEqual(counts, dict(rows=10, duplicate=1, no_pmid=1, pmc_retracted_or_unknown=1,
                                     unavailable=1, not_whitelisted=1, pmcid_mismatch=1, retracted=1,
                                     no_abstract=1, no_pubmed=1))

    def pilot(self):
        (self.path / "pmids.txt").write_text("30\n20\n10\n")
        (self.path / "vectors.f16").write_bytes(struct.pack("<6e", 1, 0, 2, 9, 2, 0))
        hashes = {k: dense._sha256(self.path / k) for k in ("pmids.txt", "vectors.f16")}
        meta = dict(dtype="<f2", dimension=2, counts=dict(indexed=3), metric="inner_product",
                    sha256=hashes, models={"query": {"sha256": {}}})
        (self.path / "build.json").write_text(json.dumps(meta))
        return dense.DenseIndex(self.cfg)

    def test_misaligned_labels_rejected(self):
        index = self.pilot()
        (self.path / "pmids.txt").write_text("20\n30\n10\n")
        with self.assertRaisesRegex(ValueError, "pmids.txt"):
            _ = index.pmids

    def test_empty_requests_do_not_require_an_index_or_models(self):
        index = dense.DenseIndex(self.cfg)
        self.assertEqual(index.score("q", []), [])
        self.assertEqual(index.search("q", 0), [])
        with self.assertRaises(ValueError):
            dense.DenseIndex(dict(batch_size=0))

    @unittest.skipUnless(importlib.util.find_spec("torch"), "optional dense runtime")
    def test_exact_inner_product_and_input_order(self):
        import torch

        index = self.pilot()
        with patch.object(index, "_query_vector", return_value=torch.tensor([1., 0.])):
            # Cosine would prefer 30. Equal inner products retain source order.
            self.assertEqual(index.search("q", 2), ["20", "10"])
            self.assertEqual(index.search("q", 5), ["20", "10", "30"])
            docs = [dict(title=str(i), abstract="Abstract") for i in (5, 0, 3)]

            def fake(encoder, pairs, length):
                self.assertEqual(length, 512)
                self.assertLessEqual(len(pairs), 2)
                return torch.tensor([[float(title), 2.] for title, abstract in pairs])

            with patch.object(dense, "_encoder"), patch.object(dense, "_vectors", side_effect=fake):
                self.assertEqual(index.score("q", docs), [5., 0., 3.])
