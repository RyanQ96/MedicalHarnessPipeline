"""Parsing, sentence splitting and submission rendering on tiny fixtures (no index or LLM needed)."""
import gzip
import tempfile
import unittest
from pathlib import Path

from medharness import export
from medharness.corpus import iter_pubmed, parse_pmc, sentences
from medharness.pipeline import State

PUBMED = b"""<?xml version="1.0"?><PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article>
<Journal><JournalIssue><PubDate><Year>2021</Year></PubDate></JournalIssue><Title>J Test</Title></Journal>
<ArticleTitle>A <i>BTK</i> study.</ArticleTitle><Abstract><AbstractText Label="BACKGROUND">Ibrutinib inhibits BTK.</AbstractText>
<AbstractText Label="RESULTS">Mutations in BTK et al. were found. PLCG2 too.</AbstractText></Abstract>
<AuthorList><Author><LastName>Ahn</LastName><Initials>IE</Initials></Author></AuthorList>
<PublicationTypeList><PublicationType>Review</PublicationType></PublicationTypeList></Article></MedlineCitation>
<PubmedData><ArticleIdList><ArticleId IdType="pubmed">123</ArticleId><ArticleId IdType="pmc">PMC9</ArticleId></ArticleIdList></PubmedData>
</PubmedArticle></PubmedArticleSet>"""

JATS = """<article><front><article-meta><article-id pub-id-type="pmcid">PMC9</article-id><article-id pub-id-type="pmid">123</article-id>
<title-group><article-title>T</article-title></title-group><abstract><p>Abs text.</p></abstract></article-meta></front>
<body><sec><title>Results</title><p>Para one <xref>[1]</xref>.<table-wrap><label>Table 1</label><caption><p>Cap</p></caption>
<table><tr><td>a</td><td>b</td></tr></table></table-wrap></p><fig><label>Fig 1</label><caption><p>Fig cap.</p></caption></fig></sec></body></article>"""


class CorpusTests(unittest.TestCase):
    def test_pubmed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.xml.gz"
            p.write_bytes(gzip.compress(PUBMED))
            (r,) = list(iter_pubmed(p))
        self.assertEqual((r["pmid"], r["pmcid"], r["year"], r["title"]), ("123", "PMC9", 2021, "A BTK study."))
        self.assertEqual(r["abstract"], "BACKGROUND: Ibrutinib inhibits BTK.\nRESULTS: Mutations in BTK et al. were found. PLCG2 too.")
        self.assertEqual(r["authors"], ["Ahn IE"])

    def test_sentences_are_verbatim(self):
        text = "BACKGROUND: Ibrutinib inhibits BTK.\nRESULTS: Mutations in BTK et al. were found. PLCG2 (p = 0.05) too. Fig. 2 shows it."
        out = sentences(text)
        self.assertEqual(out, ["BACKGROUND: Ibrutinib inhibits BTK.", "RESULTS: Mutations in BTK et al. were found.",
                               "PLCG2 (p = 0.05) too.", "Fig. 2 shows it."])
        self.assertTrue(all(s in text for s in out))

    def test_jats(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.xml"
            p.write_text(JATS)
            a = parse_pmc(p)
        kinds = [(x["kind"], x["section"], x["text"]) for x in a["passages"]]
        self.assertEqual(a["pmcid"], "PMC9")
        self.assertIn(("p", "Results", "Para one [1]."), kinds)  # nested table text excluded from the paragraph
        self.assertIn(("table", "Results", "Table 1 Cap a; b"), kinds)
        self.assertIn(("fig", "Results", "Fig 1 Fig cap."), kinds)


class ExportTests(unittest.TestCase):
    def state(self):
        s = State("Q1", "What?")
        s.docs = {"123": dict(key="123", pmid="123", pmcid="PMC9", title="A study.", abstract="X is Y. Z is W.",
                              journal="J", year=2021, authors=["A B", "C D", "E F", "G H"], passages={}),
                  "456": dict(key="456", pmid="456", pmcid=None, title="B", abstract="Q holds.", journal="K",
                              year=2020, authors=[], passages={})}
        s.spans = {"123#a0": dict(id="123#a0", key="123", text="X is Y."), "123#a1": dict(id="123#a1", key="123", text="Z is W."),
                   "456#a0": dict(id="456#a0", key="456", text="Q holds.")}
        s.answer = [dict(text="X is Y and Q holds.", spans=["123#a0", "456#a0"]), dict(text="Z is W.", spans=["123#a1"])]
        return s

    def test_render(self):
        row = export.render(self.state(), "team", "sub")
        self.assertEqual(row["sentences"][0], {"sentence1": {"text": "X is Y and Q holds.", "supported_citations": ["1", "2"]}})
        self.assertEqual(row["references"][0], dict(reference_id="1", ref_excerpt="X is Y. ... Z is W.", record_id="PMID: 123, PMCID: PMC9"))
        self.assertEqual(row["references"][1]["record_id"], "PMID: 456")
        self.assertTrue(row["response_str"].startswith("X is Y and Q holds [1, 2]. Z is W [1].\nReferences\n[1] A B, C D, E F, et al. A study. J. 2021."))
        self.assertEqual(export.audit([row])["warnings"], [])
        self.assertEqual(export.verbatim_issues(self.state()), [])


if __name__ == "__main__":
    unittest.main()
