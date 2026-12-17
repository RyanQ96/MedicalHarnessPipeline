"""Exercise the real index schema, sentence IDs and verbatim export without a model."""
import unittest
from copy import deepcopy
from unittest.mock import Mock

from medharness import export, index, readback
from medharness.pipeline import Harness, State


class ReadbackTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness.__new__(Harness)
        self.h.pmc = None
        self.s = State("q", "Is treatment beneficial?")
        self.add_article("1", "PMC10", "Stroke risk rose. Only adults were enrolled.")
        self.claim = dict(text="Treatment X raised stroke risk in adults over 65.", spans=["1#a0"])

    def add_article(self, key, pmcid, abstract):
        doc = self.h._doc(dict(pmid=key, pmcid=pmcid, title="Treatment X raised stroke risk.", abstract=abstract))
        self.s.docs[key] = doc
        first = self.h.spans_of(doc)[1]
        self.s.spans[first["id"]] = first
        self.s.evidence.append(first["id"])
        return doc

    def build_index(self, *rows):
        idx = index.tantivy.Index(index.pmc_schema())
        writer = idx.writer(16_000_000, 1)
        for pmid, pmcid, pos, kind, text in rows:
            writer.add_document(index._doc(pmid=pmid, pmcid=pmcid, pid=f"{pmcid}:{pos}",
                                            section="Results", kind=kind, text=text))
        writer.commit()
        writer.wait_merging_threads()
        idx.reload()
        self.h.pmc = index.Index.__new__(index.Index)
        self.h.pmc.schema, self.h.pmc.searcher = idx.schema, idx.searcher()

    def article(self, **cfg):
        row, = readback.search(self.h, self.s, self.claim, cfg)["articles"]
        return row

    def test_table_and_footnote_preserve_original_ids_and_export(self):
        table = "Stroke risk | Treatment X | Age >65 | 3. Footnote applies only to the high-dose arm."
        self.build_index(("1", "PMC10", 0, "abstract", "Stroke risk rose."),
                         ("1", "PMC10", 1, "p", "Methods are detailed elsewhere."),
                         ("1", "PMC10", 2, "table", table),
                         ("2", "PMC20", 2, "table", table))
        before = deepcopy(self.s)
        row = self.article(max_spans=2)
        self.assertEqual((row["scope"], row["body_passages"]), ("body_searched", 2))
        self.assertEqual([sp["id"] for sp in row["spans"]], ["PMC10:2.s0", "PMC10:2.s1"])
        self.assertEqual((self.s.spans, self.s.evidence), (before.spans, before.evidence))
        doc = self.s.docs["1"]
        self.assertEqual(list(doc["passages"]), ["PMC10:2"])
        self.assertEqual(doc["passages"]["PMC10:2"]["text"], table)
        self.assertEqual(self.article(max_spans=2), row)
        for sp in row["spans"]:
            self.assertIn(sp, self.h.spans_of(doc))
            self.s.spans[sp["id"]] = sp
        self.s.answer = [dict(text=self.claim["text"], spans=[sp["id"] for sp in row["spans"]])]
        self.assertFalse(export.verbatim_issues(self.s))
        ref, = export.render(self.s, "team", "run")["references"]
        self.assertEqual(ref["ref_excerpt"], " ... ".join(sp["text"] for sp in row["spans"]))

    def test_separate_budgets_and_missing_terms_for_each_cited_paper(self):
        self.add_article("2", None, "Stroke risk rose. Stroke risk rose in both arms. Treatment X only.")
        self.add_article("3", None, "Stroke risk rose. Treatment X in adults over 65.")
        self.claim["spans"] = ["2#a0", "1#a0", "2#a0"]
        articles = readback.search(self.h, self.s, self.claim, dict(max_spans=1))["articles"]
        self.assertEqual([a["key"] for a in articles], ["2", "1"])
        self.assertEqual([a["spans"][0]["id"] for a in articles], ["2#a2", "1#a1"])
        self.assertTrue(articles[0]["snippet_truncated"])
        self.assertTrue(all(a["scope"] == "abstract_only" for a in articles))

    def test_absent_index_never_uses_stored_body_or_title(self):
        self.s.docs["1"]["passages"]["PMC10:5"] = dict(section="", text="Treatment X in adults over 65.")
        row = self.article()
        self.assertEqual((row["scope"], row["reason"]), ("abstract_only", "index_unavailable"))
        self.assertEqual([sp["id"] for sp in row["spans"]], ["1#a1"])
        self.s.docs["1"]["abstract"] = ""
        self.assertEqual(self.article()["scope"], "unavailable")

    def test_missing_or_conflicting_identifiers_fail_closed(self):
        self.build_index(("1", "PMC11", 1, "p", "Stroke risk for treatment X."),
                         ("1", "PMC12", 2, "p", "Stroke risk in adults."),
                         ("2", "PMC10", 1, "p", "Treatment X in adults over 65."))
        doc = self.s.docs["1"]
        self.assertEqual(self.article()["reason"], "identifier_mismatch")
        doc["pmcid"] = None
        self.assertEqual(self.article()["reason"], "ambiguous_identifier")
        doc["pmcid"] = "PMC99"
        self.assertEqual(self.article()["reason"], "not_indexed")
        self.assertFalse(doc["passages"])

    def test_pmid_fallback_requires_unique_pmc_and_valid_passage_id(self):
        self.s.docs["1"]["pmcid"] = None
        self.h.pmc = Mock()
        self.h.pmc._hits.return_value = [
            dict(pmid="1", pmcid="PMC10", pid="PMC10:42", kind="p", text="Treatment X in adults over 65."),
            dict(pmid="1", pmcid="PMC10", pid="PMC99:2", kind="p", text="Treatment X in another paper."),
            dict(pmid="1", pmcid="PMC10", pid="PMC10:1", kind="title", text="Treatment X trial.")]
        self.assertEqual(self.article(max_spans=1)["spans"][0]["id"], "PMC10:42.s0")
        self.h.pmc.term.assert_called_once_with("pmid", "1")
        self.assertEqual(list(self.s.docs["1"]["passages"]), ["PMC10:42"])

    def test_cannot_reassign_cached_or_cited_fulltext_to_another_paper(self):
        self.build_index(("1", "PMC10", 1, "p", "Treatment X raised stroke risk."))
        doc = self.s.docs["1"]
        doc["passages"]["PMC10:1"] = dict(section="", text="A conflicting passage.")
        self.assertEqual(self.article()["reason"], "passage_conflict")
        self.assertEqual(doc["passages"]["PMC10:1"]["text"], "A conflicting passage.")
        sp = dict(id="PMC99:2.s0", key="1", view="fulltext", text="Stroke risk rose.")
        self.s.spans[sp["id"]] = sp
        self.claim["spans"] = [sp["id"]]
        row = self.article()
        self.assertEqual((row["scope"], row["reason"], row["spans"]), ("unavailable", "identifier_mismatch", []))

    def test_explicit_search_limits_and_no_partial_quotes(self):
        self.build_index(("1", "PMC10", 1, "p", "Stroke risk in adults."),
                         ("1", "PMC10", 2, "p", "Stroke risk with treatment X."))
        row = self.article(max_passages=1, max_chars=5)
        self.assertEqual((row["scope"], row["reason"], row["passages"]), ("body_truncated", "passage_limit", 1))
        self.assertTrue(row["snippet_truncated"])
        self.assertFalse(row["spans"])
        self.assertFalse(self.s.docs["1"]["passages"])
        self.assertEqual(self.article(max_spans=0)["scope"], "body_searched")
        self.assertEqual(self.article(max_passages=0)["scope"], "abstract_only")

    def test_table_at_corpus_limit_is_not_reported_as_complete(self):
        self.build_index(("1", "PMC10", 1, "table", "Stroke | ".ljust(4000, "x")))
        row = self.article()
        self.assertEqual((row["scope"], row["reason"]), ("body_truncated", "table_at_char_limit"))

    def test_pmc_abstract_is_not_body_coverage(self):
        self.build_index(("1", "PMC10", 0, "abstract", "Stroke risk rose. Treatment X in adults."))
        row = self.article()
        self.assertEqual((row["scope"], row["body_passages"]), ("abstract_only", 0))
        self.assertEqual([sp["text"] for sp in row["spans"]].count("Stroke risk rose."), 0)
        self.assertIn("PMC10:0.s1", [sp["id"] for sp in row["spans"]])

    def test_numeric_stub_requires_matching_indexed_pmid(self):
        self.s.docs["1"] = self.h._stub("1", "PMC10")
        self.build_index(("2", "PMC10", 1, "p", "Treatment X raised stroke risk."))
        row = self.article()
        self.assertEqual((row["scope"], row["reason"]), ("unavailable", "identifier_mismatch"))
        self.assertFalse(row["spans"])

    def test_fulltext_stub_can_recover_adjacent_uncited_qualifier(self):
        self.s.docs = {"PMC10": self.h._stub("PMC10", "PMC10")}
        self.build_index((None, "PMC10", 1, "p", "Stroke risk rose. This was restricted to men."))
        sid = "PMC10:1.s0"
        self.s.spans = {sid: dict(id=sid, key="PMC10", view="fulltext", text="Stroke risk rose.")}
        self.claim["spans"] = [sid]
        self.assertFalse(self.article(neighbors=0)["spans"])
        row = self.article()
        self.assertEqual(row["scope"], "body_searched")
        self.assertEqual([sp["id"] for sp in row["spans"]], ["PMC10:1.s1"])

    def test_index_error_and_missing_document_reported(self):
        self.h.pmc = Mock()
        self.h.pmc._hits.side_effect = RuntimeError("Unavailable")
        row = self.article()
        self.assertEqual((row["scope"], row["reason"]), ("abstract_only", "index_error"))
        self.s.docs = {}
        row = self.article()
        self.assertEqual((row["scope"], row["reason"]), ("unavailable", "missing_document"))

    def test_reject_abstract_citation_key_conflict(self):
        sp = dict(id="2#a0", key="1", view="abstract", text="Stroke risk rose.")
        self.s.spans[sp["id"]] = sp
        self.claim["spans"] = [sp["id"]]
        row = self.article()
        self.assertEqual((row["scope"], row["reason"], row["spans"]), ("unavailable", "identifier_mismatch", []))

    def test_numeric_source_order_and_existing_span_identity(self):
        self.build_index(("1", "PMC10", 10, "p", "Treatment X in women."),
                         ("1", "PMC10", 2, "p", "Treatment X in children."),
                         ("1", "PMC10", 3, "p", "Treatment X in adults."))
        self.s.spans["PMC10:3.s0"] = dict(key="2", text="Conflicting cached evidence.")
        ids = [sp["id"] for sp in self.article()["spans"] if sp["view"] == "fulltext"]
        self.assertEqual(ids, ["PMC10:2.s0", "PMC10:10.s0"])
