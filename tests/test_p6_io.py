"""Synthetic P6 boundaries and pinned admission through the actual Task 2 export."""

from copy import deepcopy
import json
import unittest
from unittest.mock import Mock

from jsonschema import Draft202012Validator

from scripts.p6_io import admit, normalize, prose, sentence


def fixture():
    spans, docs, sources, aliases = {}, {}, {}, {}
    for i, pmid in enumerate(("101", "101", "202"), 1):
        sid, coord = f"S{i}", f"{pmid}#a{i}"
        aliases[sid] = coord
        docs[pmid] = dict(key=pmid, title="Study " + pmid, year=2021, pmid=pmid)
        text = f"Excerpt {i}."
        spans[coord] = dict(id=coord, key=pmid, view="abstract", section="Abstract", text=text)
        sources[sid] = dict(title=docs[pmid]["title"], year=2021, view="abstract", section="Abstract",
                            record_id="PMID: " + pmid, text=text)
    row = dict(qid="example", question="Compare reports.", docs=docs, spans=spans)
    return dict(question=row["question"], sources=sources), dict(row=row, aliases=aliases)


def approved(tag, prompt, data, schema, cap):
    if tag == "local":
        return dict(sentences=[dict(index=c["index"], supported=True, defect="") for c in data["cases"]])
    if tag == "whole":
        return dict(reject=[], residual_safe=True, defect="")
    raise AssertionError("Unexpected admission call")


class P6IO(unittest.TestCase):
    def setUp(self):
        self.payload, self.private = fixture()
        self.src = self.payload["sources"]
        self.rows = [dict(text="First finding.", source_ids=["S2", "S1", "S2", "S2"]),
                     dict(text="Second finding.", source_ids=["S1", "S3", "S1"])]

    def test_schema(self):
        schema = prose(self.payload)
        Draft202012Validator.check_schema(schema)
        self.assertEqual(schema["properties"]["sentences"]["items"], sentence(self.payload))
        v = Draft202012Validator(schema)
        self.assertTrue(v.is_valid(dict(sentences=self.rows)))
        self.assertTrue(v.is_valid(dict(sentences=self.rows * 5)))
        for bad in ([], self.rows * 6, [dict(self.rows[0], extra=0)],
                    [dict(text="Test.", source_ids=[])], [dict(text="Test.", source_ids=["S4"])]):
            self.assertFalse(v.is_valid(dict(sentences=bad)))
        self.assertFalse(v.is_valid(dict(sentences=self.rows, extra=0)))
        for src in ({}, {"S0": {}}, {"S01": {}}, {"S-1": {}}, {"S1": {}, "": {}}):
            with self.assertRaises(ValueError):
                prose(dict(sources=src))

    def test_stable_local_dedup_only(self):
        original = deepcopy(self.rows)
        rows, count = normalize(self.rows, self.src)
        self.assertEqual(count, 3)
        self.assertEqual(self.rows, original)
        self.assertEqual([x["source_ids"] for x in rows], [["S2", "S1"], ["S1", "S3"]])
        self.assertEqual(normalize(rows, self.src), (rows, 0))

    def test_reject_instead_of_repair(self):
        for bad in (None, [], self.rows * 6, [{}], [dict(self.rows[0], extra=True)],
                    *([dict(text=t, source_ids=["S1"])] for t in (" ", None, 3)),
                    *([dict(text="Result.", source_ids=s)] for s in ([], None, "S1", ["S1", []],
                                                                    ["S1", "S1", "S9"], [" S1"]))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize(bad, self.src)
        ask = Mock(side_effect=AssertionError("Must not reach admission"))
        with self.assertRaises(ValueError):
            admit(self.payload, self.private, [dict(text="Unknown.", source_ids=["S9"])], ask)
        ask.assert_not_called()

    def test_export_round_trip_and_change_of_local_links(self):
        rows, _ = normalize(self.rows, self.src)
        ask = Mock(side_effect=approved)
        result = admit(self.payload, self.private, rows, ask)
        self.assertEqual([(c.args[0], c.args[-1]) for c in ask.call_args_list], [("local", 3072), ("whole", 3072)])
        self.assertEqual(result["final_indices"], [1, 2])
        self.assertEqual(result["raw_export"], result["post_export"])
        raw = json.loads(json.dumps(result["raw_export"]))
        self.assertEqual(raw["sentence_support"][1]["spans"], ["101#a1", "202#a3"])
        official = raw["rendered"]
        self.assertEqual(official["sentences"][1]["sentence2"]["supported_citations"], ["1", "2"])
        self.assertEqual(official["references"][0]["ref_excerpt"], "Excerpt 2. ... Excerpt 1.")
        # Move the second sentence's support within PMID 101. The article-level
        # union remains identical, but a sentence verifier sees a different line.
        changed = [rows[0], dict(rows[1], source_ids=["S2", "S3"])]
        other = admit(self.payload, self.private, changed, approved)["raw_export"]
        self.assertNotEqual(raw["sentence_support"], other["sentence_support"])
        self.assertEqual(official, other["rendered"])

    def test_empty_and_unresolved_preserve_pinned_failure(self):
        ask = Mock(return_value=None)
        self.assertEqual(admit(self.payload, self.private, [], ask)["status"], "no_valid_input")
        ask.assert_not_called()
        result = admit(self.payload, self.private, normalize(self.rows, self.src)[0], ask)
        self.assertEqual(result["status"], "local_unresolved")
        self.assertEqual(result["post"], [])
        self.assertEqual(ask.call_count, 1)
