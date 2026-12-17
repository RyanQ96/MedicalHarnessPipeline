"""Synthetic fixtures only. Tests do not record any reviewer judgments."""
from copy import deepcopy
from html.parser import HTMLParser
import json
from unittest import TestCase

from scripts import w8_calibration as c


class ReviewTests(TestCase):
    def setUp(self):
        self.gold = dict(qid="PMT2_1", question="A & B?", nuggets=[dict(id="n1", text="A < B")])
        self.packet = dict(question="A & B?", targets=["A < B"], answers={"X": [3, 5]},
                           sentences={"3": "A. PMC22:7.s1 11#a0", "5": "B. 11#a1"},
                           sources={"PMC22:7.s1": "Record A", "11#a0": "Record B", "11#a1": "Record C"})
        self.row = dict(metadata=dict(info_need_id="PMT2_1", info_need="A & B?"),
                        sentences=[dict(sentence1=dict(text="A.", supported_citations=["1"])),
                                   dict(sentence2=dict(text="B.", supported_citations=["1"]))],
                        references=[dict(reference_id="1", record_id="PMID: 11, PMCID: PMC22",
                                         ref_excerpt="Record A ... Record B ... Record C")],
                        response_str="A. B.\nReferences\n[1] Title. PMID: 11, PMCID: PMC22.")
        self.cases = {"R01": self.item((1, 2))}
        self.manifest = dict(packet="a"*64, key=dict(R01={"private": "hidden_arm"}))
        self.sample = dict(schema=c.SCHEMA, packet="a"*64, response="b"*32,
                           items={"R01": dict(coverage="Yes", support_1="No", overreach_1="Yes",
                                              support_2="Uncertain", overreach_2="No", note="private_note")})

    def item(self, positions):
        return c.item(self.gold, self.packet, {"X": ["hidden_arm"]}, [self.row], "hidden_arm", 1, 1, positions)

    def test_sources_follow_each_statement(self):
        statements = self.cases["R01"]["statements"]
        self.assertEqual([s["text"] for s in statements[0]["sources"][0]["spans"]], ["Record A", "Record B"])
        self.assertEqual([s["text"] for s in statements[1]["sources"][0]["spans"]], ["Record C"])

    def test_reject_wrong_target_text_and_wrong_excerpts(self):
        broken = deepcopy(self.packet)
        for field, value in (("targets", ["other"]), ("sentences", {"3": "Wrong. 11#a0"}),
                             ("sentences", {"3": "A. 12#a0"}), ("sources", {"PMC22:7.s1": "edited"})):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.packet = dict(broken, **{field: value})
                self.item((1,))

    def test_public_packet_omits_labels_and_hidden_fields(self):
        self.cases["R01"]["statements"][0]["text"] = "</script><script>remote()</script>"
        html = c.render(self.cases, self.manifest)
        HTMLParser().feed(html)
        for token in ("hidden_arm", "<script>remote", " checked", "localStorage", "fetch(", "https://"):
            self.assertNotIn(token, html)
        self.assertIn("A &lt; B", html)
        self.assertIn("A &amp; B?", html)
        self.assertEqual(html.count("<fieldset "), 5)
        self.assertEqual(html.count('required type="radio"'), 15)

    def test_counts_kept_separate(self):
        result = c.summarize(self.cases, self.manifest, [self.sample, dict(self.sample, response="c"*32)])
        self.assertEqual(result["submissions"], 2)
        self.assertEqual(result["counts"]["R01"]["support_2"], {"Uncertain": 2})
        self.assertEqual(result["counts"]["R01"]["coverage"], {"Yes": 2})
        self.assertEqual(result["counts"]["R01"]["overreach_1"], {"Yes": 2})
        self.assertNotIn("private_note", json.dumps(result))

    def test_refuse_stale_incomplete_and_duplicate_responses(self):
        row = self.sample["items"]["R01"]
        for data in ([], [self.sample, self.sample], [dict(self.sample, response="bad")],
                     [dict(self.sample, packet="stale")], [dict(self.sample, items={})],
                     [dict(self.sample, items={"R01": dict(row, coverage="")})],
                     [dict(self.sample, items={"R01": dict(row, note=123)})],
                     [dict(self.sample, items={"R01": dict(row, extra="No")})]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                c.summarize(self.cases, self.manifest, data)
        with self.assertRaises(ValueError):
            json.loads('{"k":0,"k":1}', object_pairs_hook=c.unique_dict)
