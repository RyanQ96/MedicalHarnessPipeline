"""Offline isolation and provenance tests with synthetic abstracts and old gold."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import w9_seal as seal


def fake_gold(i, docs):
    qid = f"W9_EXT_{i:02d}"
    stratum = "clinical_named" if i <= 3 else "clinical_open" if i <= 6 else "basic_open"
    g = dict(qid=qid, stratum=stratum, question=f"Private question {i}?", topic_family=f"family_{i}",
             sources=[], nuggets=[], pmids=[])
    for j in (0, 1):
        pmid = str(80000000 + 2*i + j)
        scope = f"METHODS: Study {pmid}."
        results = [f"First result {pmid}.", f"Second result {pmid}."]
        abstract = scope + "\n" + " ".join(results) + "\nRegistration details."
        title = f"Private title {pmid}"
        docs[pmid] = dict(pmid=pmid, title=title, year=2025, authors=["Author A"], abstract=abstract,
                          pub_types=["Journal Article"])
        src = dict(source_pmid=pmid, source_title=title, first_author="Author A", source_year=2025,
                   abstract_sha256=sha256(abstract.encode()).hexdigest(), source_scope=scope,
                   scope_ids=[f"{pmid}#a0"])
        if j == 0:
            src.update(study_identifier_span="Registration details.", study_identifier_ids=[f"{pmid}#a3"])
        g["sources"].append(src)
        g["pmids"].append(pmid)
        for k in (1, 2):
            g["nuggets"].append(dict(id=f"n{j*2+k}", text=f"Target {pmid} {k}", key_elements=["private"],
                                     source_pmid=pmid, source_span=" ".join(results[:k]),
                                     source_span_ids=[f"{pmid}#a{p}" for p in range(1, k+1)]))
    return g


class TestSeal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "sealed"
        self.out = self.root / "locked"
        self.prior = self.root / "eval"
        self.source.mkdir()
        self.prior.mkdir()
        self.docs, self.batches = {}, {}
        for group, start in (("clinical", 1), ("basic", 7)):
            batch = [fake_gold(i, self.docs) for i in range(start, start+6)]
            self.batches[f"{group}_gold.jsonl"] = batch
            self.batches[f"{group}_questions.jsonl"] = [
                dict(info_need_id=g["qid"], info_need=g["question"]) for g in reversed(batch)]
        self.first = self.batches["clinical_gold.jsonl"][0]
        self.question = self.batches["clinical_questions.jsonl"][-1]
        self.old = self.prior / "old_gold_atomic.jsonl"
        self.old.write_text(json.dumps(dict(qid="OLD", nuggets=[])))
        self.enterContext(patch.object(seal, "ROOT", self.root))
        self.pubmed = self.enterContext(patch.object(seal.index, "pubmed")).return_value
        self.pubmed.get.side_effect = lambda field, pmid: self.docs.get(pmid)
        self.write_inputs()

    def write_inputs(self):
        for name, batch in self.batches.items():
            (self.source / name).write_text("".join(json.dumps(r) + "\n" for r in batch))

    def invoke(self):
        seal.main(["--source", str(self.source), "--out", str(self.out)])

    def reject(self, field):
        log = StringIO()
        with redirect_stderr(log), redirect_stdout(log), self.assertRaises(SystemExit):
            self.invoke()
        self.assertIn(field, log.getvalue())
        for secret in ("Private", "Target", "80000002", "SECRET"):
            self.assertNotIn(secret, log.getvalue())
        self.assertFalse(self.out.exists())

    def test_locked_hashes_order_boundary_and_reproducibility(self):
        with redirect_stdout(StringIO()) as output:
            self.invoke()
        manifest = json.loads(output.getvalue())
        self.assertEqual(manifest, json.loads((self.out / "manifest.json").read_bytes()))
        self.assertNotIn("Private", output.getvalue())
        self.assertEqual((manifest["n"], manifest["pmids"], manifest["nuggets"]), (12, 24, 48))
        self.assertEqual(manifest["strata"], {"clinical_open": 3, "clinical_named": 3, "basic_open": 6})
        for folder, key in ((self.source, "source_sha256"), (self.out, "sha256")):
            self.assertEqual(manifest[key], {p.name: sha256(p.read_bytes()).hexdigest()
                                             for p in folder.glob("*.jsonl")})
        questions = [json.loads(r) for r in (self.out / "questions.jsonl").read_bytes().splitlines()]
        gold = [json.loads(r) for r in (self.out / "gold.jsonl").read_bytes().splitlines()]
        self.assertEqual([g["qid"] for g in gold], sorted(seal.QIDS))
        self.assertEqual(questions, [dict(info_need_id=g["qid"], info_need=g["question"]) for g in gold])
        again = self.root / "again"
        seal.seal(self.source, again, self.pubmed, self.prior)
        for path in self.out.iterdir():
            self.assertEqual(path.read_bytes(), (again / path.name).read_bytes())
            self.assertEqual(path.stat().st_mode & 0o777, 0o400)
        with self.assertRaisesRegex(seal.InvalidBatch, "already exists"):
            seal.seal(self.source, self.out, self.pubmed, self.prior)

    def test_extra_field_and_unsafe_row_id(self):
        self.question["SECRET"] = self.first["nuggets"]
        self.write_inputs()
        self.reject("question fields")
        self.question["info_need_id"] = "SECRET"
        self.write_inputs()
        self.reject("info_need_id")

    def test_broken_json_and_duplicate_keys(self):
        for raw in (b'{"SECRET":', b'{"SECRET":1,"SECRET":2}', b'{"SECRET":NaN}', b'{"SECRET":"\xff"}'):
            (self.source / "clinical_questions.jsonl").write_bytes(raw)
            self.reject("JSON")

    def test_misaligned_question_and_miscounted_strata(self):
        self.question["info_need"] = "SECRET"
        self.write_inputs()
        self.reject("info_need")
        self.first.update(question="SECRET", stratum="clinical_open")
        self.write_inputs()
        self.reject("stratum")
        self.first["stratum"] = "clinical_named"
        self.batches["basic_gold.jsonl"].pop()
        self.write_inputs()
        self.reject("rows")

    def test_prior_gold_including_atomic_and_nested_pmids(self):
        pmid, text = self.first["pmids"][0], self.first["nuggets"][0]["text"]
        for field, old in [
            ("question", dict(question=self.first["question"].upper())),
            ("topic_family", dict(topic_id=self.first["topic_family"])),
            ("pmids", dict(pmids=[pmid])),
            ("pmids", dict(out_of_corpus_pmids=[pmid])),
            ("pmids", dict(sources=[dict(source_pmid=pmid)])),
            ("pmids", dict(nuggets=[dict(source_pmid=pmid)])),
            ("nuggets.text", dict(nuggets=[dict(text=text)])),
            ("nuggets.text", dict(nuggets=[dict(units=[text])]))]:
            self.old.write_text(json.dumps(dict({"qid": "OLD", "nuggets": []}, **old)))
            self.reject("duplicate " + field)

    def test_duplicate_paper_across_batches(self):
        basic = self.batches["basic_gold.jsonl"][0]
        for key in ("pmids", "nuggets", "sources"):
            basic[key] = self.first[key]
        basic["nuggets"] = [dict(n, text=n["text"] + " other") for n in basic["nuggets"]]
        self.write_inputs()
        self.reject("duplicate pmids")

    def test_matching_question_and_gold_cannot_expose_a_target(self):
        target = self.first["nuggets"][0]["text"]
        self.question["info_need"] = self.first["question"] = "Explain " + target + "?"
        self.write_inputs()
        self.reject("info_need")

    def test_balanced_nuggets_per_source(self):
        n = self.first["nuggets"][0]
        for key in ("source_pmid", "source_span", "source_span_ids"):
            n[key] = self.first["nuggets"][2][key]
        self.write_inputs()
        self.reject("nuggets.source_pmid")

    def test_failed_publication_leaves_no_partial_output(self):
        with patch.object(Path, "rename", side_effect=OSError("SECRET")):
            self.reject("output")
        self.assertEqual(set(self.root.iterdir()), {self.prior, self.source})

    def test_bad_provenance_is_never_written(self):
        src, n = self.first["sources"][0], self.first["nuggets"][1]
        doc = self.docs[src["source_pmid"]]
        for row, key, value, expected in [
                (src, "abstract_sha256", "SECRET", "abstract_sha256"),
                (src, "study_identifier_ids", [], "study_identifier_ids"),
                (src, "scope_ids", ["80000002#a1"], "source_scope"),
                (src, "first_author", "SECRET", "first_author"),
                (n, "source_span", "SECRET", "source_span"),
                (n, "source_span_ids", ["80000002#a1", "80000002#a3"], "source_span_ids"),
                (n, "source_span_ids", ["80000003#a1"], "source_span_ids"),
                (n, "source_pmid", "SECRET", "source_pmid"),
                (n, "key_elements", [], "key_elements"),
                (doc, "pub_types", ["Retracted Publication"], "pub_types"),
                (doc, "pmid", "SECRET", "source_pmid")]:
            with self.subTest(field=key), patch.dict(row, {key: value}):
                self.write_inputs()
                self.reject(expected)

    def test_index_error_cannot_print_sensitive_data(self):
        self.pubmed.get.side_effect = RuntimeError("SECRET")
        self.reject("local index")


if __name__ == "__main__":
    unittest.main()
