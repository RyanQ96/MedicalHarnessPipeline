"""Offline verification of per-report extraction budgets and evidence visibility."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from medharness import study_binding
from scripts import ef4b_extract as ef


class ExtractionTest(TestCase):
    def setUp(self):
        self.ids = ["23#a3", "23#a1", "23#a2"]
        self.text = ["At week 2, 32% of adults responded.", "Adults received treatment.",
                     "The control group received placebo."]
        self.trace = dict(
            qid="DEV", question="QUESTION", plan=dict(facets=["FACET ONE", "FACET TWO"]),
            docs={"23": dict(key="23", pmid="23", title="TITLE", abstract="UNSEEN")},
            spans={i: dict(id=i, text=t, key="23", view="abstract")
                   for i, t in zip(self.ids, self.text)},
            events=[dict(stage="pool_abstention", sources=["UNSEEN"]),
                    dict(stage="evidence_ids", sources=self.ids, requested=[1, 2], response="OLD ANSWER"),
                    dict(stage="resolve_gap"), dict(stage="evidence_ids", sources=self.ids, requested=[2])])
        self.groups = list(ef.batches(self.trace))
        self.llm = Mock()
        self.usage = dict(finish="stop", prompt=55, completion=28)

    def test_single_request_and_same_numbered_lines(self):
        row = dict(result=1, context=[3, 2, 1, 2])
        finding = dict(result=[1], context=[3, 2], text=self.text[0])
        replies = dict(D=dict(rows=[dict(row, requirements=[2])]),
                       S=dict(findings=[finding]), I=dict(rows=[row]))
        for method in ef.METHODS:
            with self.subTest(method=method):
                self.llm.chat.reset_mock()
                self.llm.chat.return_value = replies[method], self.usage
                r = ef.extract(self.llm, self.groups[1], method)
                self.assertEqual(r["rows"], [dict(result=self.ids[0], context=[self.ids[2], self.ids[1]])])
                self.assertEqual(r["event"], 4)
                self.assertEqual(r["phase"], "followup")
                self.assertEqual(r["sources"], self.ids)
                self.assertEqual(r["response"], replies[method])
                self.assertEqual(r["usage"], self.usage)
                self.assertIsNone(r["error"])
                self.llm.chat.assert_called_once()
                call = self.llm.chat.call_args
                self.assertEqual(call.kwargs, dict(retries=1, max_tokens=1400))
                messages, schema = call.args
                body = messages[1]["content"]
                payload = json.loads(body)
                for hidden in ("UNSEEN", "TITLE", "OLD ANSWER", "FACET ONE"):
                    self.assertNotIn(hidden, body)
                self.assertEqual(list(payload["lines"]), ["1", "2", "3"])
                if method == "D":
                    self.assertEqual(payload["question"], self.trace["question"])
                    self.assertEqual(payload["requirements"], {"2": "FACET TWO"})
                    self.assertEqual([x["text"] for x in payload["lines"].values()], self.text)
                else:
                    self.assertEqual(payload, dict(lines={str(i): t for i, t in enumerate(self.text, 1)}))
                name = "findings" if method == "S" else "rows"
                self.assertEqual(schema["properties"][name]["maxItems"], 4)
        self.assertEqual(study_binding._SCHEMA["properties"]["findings"]["maxItems"], 7)

    def test_wrong_paper_duplicates_and_title_fail_before_calls(self):
        for ids in ([self.ids[0]] * 2, [self.ids[0], "23#t"], [self.ids[0], "9#a1"]):
            self.trace["docs"]["9"] = dict(key="9", pmid="9")
            self.trace["spans"]["9#a1"] = dict(id="9#a1", key="9", view="abstract", text="Other report.")
            self.trace["spans"]["23#t"] = dict(id="23#t", key="23", view="title", text="TITLE")
            self.trace["events"][1]["sources"] = ids
            with self.assertRaises(ValueError):
                list(ef.batches(self.trace))

    def test_no_valid_anchor_cannot_gain_a_result_from_context(self):
        bad = dict(result=9, context=[1], requirements=[1])
        for m in ef.METHODS:
            raw = dict(findings=[dict(result=[9], context=[1], text=self.text[0])]) if m == "S" else dict(rows=[bad])
            self.llm.chat.return_value = raw, self.usage
            self.assertEqual(ef.extract(self.llm, self.groups[0], m)["rows"], [])

    def test_truncated_and_failed_replies_are_logged_without_retry(self):
        reply = dict(rows=[dict(result=1, context=[], requirements=[1])])
        for m in ef.METHODS:
            self.llm.chat.side_effect = [(reply, dict(self.usage, finish="length")), RuntimeError("offline")]
            r = ef.extract(self.llm, self.groups[0], m)
            self.assertEqual((r["rows"], r["error"], r["response"]), ([], "incomplete", reply))
            r = ef.extract(self.llm, self.groups[0], m)
            self.assertEqual((r["rows"], r["error"], r["usage"]), ([], "offline", None))
        self.assertEqual(self.llm.chat.call_count, 6)

    def test_frozen_manifest_rejects_modified_inputs(self):
        with patch.object(Path, "read_text", return_value="0  data/ef3b/run/X/traces/W17_EXT_01.json"), \
             patch.object(Path, "read_bytes", return_value=b"changed"):
            with self.assertRaisesRegex(ValueError, "Changed trace"):
                ef.frozen_inputs()

    def test_repeated_exposures_are_preserved_and_files_never_overwritten(self):
        self.llm.chat.return_value = dict(rows=[], findings=[]), self.usage
        with TemporaryDirectory() as folder:
            out = Path(folder)
            ef.run(self.llm, self.groups, out, 3)
            rows = [json.loads(line) for line in (out / "batches.jsonl").read_text().splitlines()]
            self.assertEqual([r["method"] for r in rows], list("DSISID"))
            self.assertEqual([r["event"] for r in rows], [2, 2, 2, 4, 4, 4])
            with self.assertRaisesRegex(ValueError, "empty"):
                ef.run(self.llm, self.groups, out, 3)
            self.assertEqual(self.llm.chat.call_count, 6)
