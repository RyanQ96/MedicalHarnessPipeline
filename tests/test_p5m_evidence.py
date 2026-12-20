"""Synthetic P5.M preparation checks. No archive, model or reference files."""
import copy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from scripts import p5m_evidence as ev


class EvidenceInput(unittest.TestCase):
    def setUp(self):
        self.q = "Which populations were studied and what changed?"
        self.abstracts = {
            "101": ["Adults were enrolled.", "The change was 8%.", "The interval excluded zero."],
            "2": [f"Group {n} completed follow-up." for n in range(11)],
        }
        self.docs = {p: dict(key=p, pmid=p, abstract=" ".join(lines), title="Report " + p,
                             year=2024, answer="PRIVATE", scores=[1000])
                     for p, lines in self.abstracts.items()}
        sources = [dict(source_pmid=p, abstract_sha256=sha256(d["abstract"].encode()).hexdigest(),
                        source_title=d["title"], source_year=d["year"], source_scope="PRIVATE")
                   for p, d in self.docs.items()]

        def record(p, *positions):
            return dict(source_pmid=p, source_span_ids=[f"{p}#a{n}" for n in positions],
                        source_span=" ".join(self.abstracts[p][n] for n in positions),
                        id="PRIVATE", text="PRIVATE", key_elements=["PRIVATE"])

        self.ref = dict(question=self.q, qid="W16_EXT_01", sources=sources,
                        nuggets=[record("101", 1, 2), record("2", 10), record("101", 1), record("2", 2)],
                        answer="PRIVATE", events=["PRIVATE"], conflicts=["PRIVATE"])

    def build(self, **kwargs):
        return ev.build_input(self.q, self.ref, self.docs, **kwargs)

    def test_exact_projection_and_privacy(self):
        writer, links = self.build(context_ids=["101#a0", "2#a2"])
        self.assertEqual(links, {"E1": "2#a2", "E2": "2#a10", "E3": "101#a0",
                                 "E4": "101#a1", "E5": "101#a2"})
        self.assertEqual(writer, dict(question=self.q, lines=[
            dict(id="E1", report="R1", text="Group 2 completed follow-up."),
            dict(id="E2", report="R1", text="Group 10 completed follow-up."),
            dict(id="E3", report="R2", text="Adults were enrolled."),
            dict(id="E4", report="R2", text="The change was 8%."),
            dict(id="E5", report="R2", text="The interval excluded zero."),
        ]))
        for secret in ("#a", "PRIVATE", "W16", "101", "2024"):
            self.assertNotIn(secret, json.dumps(writer))
        self.assertNotIn("Adults were enrolled.", json.dumps(self.build()[0]))

    def test_no_order_or_multiplicity_channel(self):
        baseline = self.build()
        self.docs = dict(reversed(list(self.docs.items())))
        self.ref["sources"].reverse()
        self.ref["nuggets"].reverse()
        self.ref["nuggets"].append(copy.deepcopy(self.ref["nuggets"][0]))
        self.ref["nuggets"][0]["text"] = "CHANGED LABEL"
        self.assertEqual(self.build(context_ids=["101#a1", "101#a1"]), baseline)

    def test_roles_are_not_encoded(self):
        baseline = self.build()
        self.ref["nuggets"] = self.ref["nuggets"][:2]
        self.assertEqual(self.build(context_ids=["2#a2"]), baseline)

    def test_metadata_is_separate(self):
        bare, links = self.build()
        with_meta, aliases = self.build(include_metadata=True)
        self.assertEqual(with_meta.pop("reports"), {
            "R1": {"pmid": "2", "title": "Report 2", "year": 2024},
            "R2": {"pmid": "101", "title": "Report 101", "year": 2024},
        })
        self.assertEqual((with_meta, aliases), (bare, links))
        self.docs["2"]["year"] = 2022
        with self.assertRaises(ValueError):
            self.build(include_metadata=True)

    def test_no_title_unknown_article_or_malformed_context(self):
        for ids in (["2#t"], ["3#a0"], ["2#a11"], ["2#a01"], ["2#a-1"], ["101#a0 ", "2#a1"],
                    ["101.2024"], ["2:0.s0"], ["2#a1", {}], "2#a0"):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.build(context_ids=ids, include_metadata=True)

    def test_wrong_paper_coordinate_and_quote(self):
        n = self.ref["nuggets"][0]
        for ids in (["2#a1", "2#a2"], ["101#a2", "101#a1"], ["101#a0", "101#a2"],
                    ["101#a0", "101#a1"], ["101#a1", "101#a3"], ["101#t"], []):
            n["source_span_ids"] = ids
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.build()
        n["source_span_ids"] = ["101#a1", "101#a2"]
        n["source_span"] = "PRIVATE"
        with self.assertRaises(ValueError):
            self.build()

    def test_wrong_document_or_digest(self):
        original = self.docs["2"]
        for field, replacement in (("key", "101"), ("pmid", "101"), ("abstract", original["abstract"] + " Extra.")):
            self.docs["2"] = {**original, field: replacement}
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.build()
        del self.docs["2"]
        with self.assertRaises(ValueError):
            self.build()

    def test_archived_span_check(self):
        shown = dict(id="2#a2", key="2", view="abstract", text="Group 2 completed follow-up.")
        self.assertEqual(self.build(archived_spans={"2#a2": shown}), self.build())
        for key in ("id", "key", "view", "text"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.build(archived_spans={"2#a2": {**shown, key: "PRIVATE"}})

    def test_question_and_panel(self):
        with self.assertRaises(ValueError):
            ev.build_input("Another question", self.ref, self.docs)
        for qid in ("W16_EXT_00", "W16_EXT_13", "W14_EXT_19", "Other"):
            self.ref["qid"] = qid
            with self.subTest(qid=qid), self.assertRaises(ValueError):
                self.build()

    def test_locked_bytes(self):
        raw = json.dumps(self.ref).encode()
        with self.assertRaises(ValueError):
            ev.load_reference(self.ref["qid"], raw)
        with patch.dict(ev._PANELS, {"W16": (1, sha256(raw).hexdigest())}):
            self.assertEqual(ev.load_reference(self.ref["qid"], raw), self.ref)
            with self.assertRaises(ValueError):
                ev.load_reference(self.ref["qid"], raw + b" ")
