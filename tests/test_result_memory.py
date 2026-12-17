"""Source-local anchors and writer hints, with no network or model."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from medharness import reader, result_memory
from medharness.pipeline import State


def span(text, key="1", view="abstract"):
    return dict(id=f"{key}#t" if view == "title" else f"{key}#a0", key=key, text=text, view=view)


def result(quote, **fields):
    return dict(line=1, quote=quote, **fields)


class AnchorTests(unittest.TestCase):
    def test_quote_and_field_offsets_choose_eligible_occurrence(self):
        quote = "2 patients died."
        text = "12 patients died. " + quote
        row, = result_memory.validate([result(quote, effect="2")], [span(text)])
        self.assertEqual(row["start"], text.rindex(quote))
        self.assertEqual(text[row["start"]:row["end"]], quote)
        text = "In 12 patients, 2 died."
        row, = result_memory.validate([result(text, effect="2")], [span(text)])
        self.assertEqual(row["fields"]["effect"]["start"], text.rindex("2"))
        text = "At ≥5 mg or 5 mg the risk fell by 12.5%."
        row, = result_memory.validate([result(text, intervention="5 mg", outcome="risk", effect="12.5")], [span(text)])
        self.assertEqual(row["fields"]["intervention"]["start"], text.rindex("5 mg"))
        self.assertEqual(row["rejected"], ["effect"])

    def test_ambiguous_clauses_and_fields_get_no_offsets(self):
        quote = "Stroke risk rose."
        self.assertFalse(result_memory.validate([result(quote, outcome="Stroke")], [span(quote + " " + quote)]))
        self.assertIsNone(reader._exact_offset("A B A", "A B A B A"))
        self.assertTrue(reader._exact("A B A", "A B A B A"))
        text = "Stroke risk rose and cancer risk fell."
        row, = result_memory.validate([result(text, outcome="risk", effect="rose")], [span(text)])
        self.assertEqual(row["rejected"], ["outcome"])
        self.assertEqual(result_memory.compact(row), dict(effect="rose"))

    def test_distinct_endpoints_do_not_share_fields(self):
        first = "In adults, bleeding fell at 1 year"
        second = "in children, mortality rose at 2 years"
        text = first + " but " + second + "."
        a = result(first, population="children", timing="2 years", outcome="bleeding", study="XYZ")
        b = result(second, population="children", timing="2 years", outcome="mortality", intervention="drug")
        rows = result_memory.validate([a, a, b, b], [span(text), span("XYZ evaluated the drug.", "2")])
        self.assertEqual([r["quote"] for r in rows], [first, second])
        self.assertEqual(result_memory.compact(rows[0]), {"outcome": "bleeding"})
        self.assertEqual(set(rows[0]["rejected"]), {"population", "timing", "study"})
        self.assertEqual(rows[1]["rejected"], ["intervention"])
        for row in rows:
            for field in row["fields"].values():
                self.assertTrue(row["start"] <= field["start"] < field["end"] <= row["end"])
                self.assertEqual(text[field["start"]:field["end"]], field["text"])

    def test_ignore_title_malformed_and_unanchored_rows(self):
        quote = "Stroke risk rose."
        item = result(quote, outcome="risk")
        self.assertFalse(result_memory.validate([item], [span(quote, view="title")]))
        invalid = [None, dict(item, line=True), dict(item, line=2), dict(item, quote="Risk of stroke rose."),
                   dict(item, outcome="unknown"), dict(item, quote=2), dict(item, outcome="mortality")]
        self.assertFalse(result_memory.validate(invalid, [span(quote)]))


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.h = SimpleNamespace(cfg={"claim_verification": dict(workers=1, writer_memory=True)}, llm=Mock())
        self.s = State("q", "What effect was reported?", answer=[dict(text="Private draft", spans=[])])
        self.quote = "Risk may have decreased at 1 year."
        self.item = result(self.quote, outcome="Risk", effect="decreased")
        self.usage = dict(finish="stop", seconds=1, prompt=42, completion=14)
        for sp in (span("Trial title", view="title"), span(self.quote)):
            self.s.spans[sp["id"]] = sp
            self.s.evidence.append(sp["id"])
        self.h.llm.chat.return_value = ({"results": [self.item]}, self.usage)

    def test_writer_preserves_qualifiers_and_reuses_cached_rows(self):
        hint = result_memory.hints(self.h, self.s)
        self.assertEqual(json.loads(hint.splitlines()[-1]),
                         [dict(line="E2", quote=self.quote, outcome="Risk", effect="decreased")])
        self.assertEqual(self.s.events[0]["sources"], ["1#a0"])
        self.assertEqual(self.s.events[0]["usage"], self.usage)
        memory = result_memory.prepare(self.h, self.s, ["1#a0", "1#a0"])
        self.assertEqual(len(memory["1#a0"]), 1)
        self.s.evidence = ["1#t"]
        self.assertEqual(result_memory.hints(self.h, self.s), "")
        self.h.llm.chat.assert_called_once()
        prompt = self.h.llm.chat.call_args.args[0][-1]["content"]
        self.assertNotIn("Private draft", prompt)
        self.assertNotIn("Trial title", prompt)

    def test_new_papers_use_separate_calls_and_empty_results_are_cached(self):
        other = span("Separate finding.", "2")
        self.s.spans[other["id"]] = other
        self.s.evidence.append(other["id"])
        self.h.llm.chat.return_value = ({"results": []}, self.usage)
        for _ in range(2):
            self.assertEqual(result_memory.hints(self.h, self.s), "")
        self.assertEqual(self.h.llm.chat.call_count, 2)
        calls = [json.loads(c.args[0][-1]["content"])["lines"] for c in self.h.llm.chat.call_args_list]
        self.assertEqual(calls, [{"1": self.quote}, {"1": other["text"]}])

    def test_missing_failed_and_truncated_readers_do_not_poison_cache(self):
        llm = self.h.llm
        del self.h.llm
        self.assertEqual(result_memory.hints(self.h, self.s), "")
        self.assertEqual(self.s.events[-1]["error"], "missing_reader")
        self.h.llm = llm
        llm.chat.side_effect = [RuntimeError("offline"), ({"results": [self.item]}, dict(self.usage, finish="length")),
                                ({}, self.usage), (None, None), ({"results": [self.item]}, self.usage)]
        for _ in range(4):
            self.assertEqual(result_memory.hints(self.h, self.s), "")
            self.assertTrue(self.s.events[-1]["error"])
            self.assertFalse(self.s.events[-1]["results"])
        self.assertIn(self.quote, result_memory.hints(self.h, self.s))
        self.assertEqual(self.s.events[2]["usage"]["finish"], "length")

    def test_truncation_retries_once_with_bounded_results(self):
        other = dict(self.s.spans["1#a0"], id="1#a1", text="No further follow-up.")
        self.s.spans[other["id"]] = other
        self.s.evidence.append(other["id"])
        self.h.llm.chat.side_effect = [(None, dict(self.usage, finish="length", raw="fragment")),
                                      (dict(results=[self.item]), self.usage)]
        self.assertIn(self.quote, result_memory.hints(self.h, self.s))
        usage = self.s.events[-1]["usage"]
        self.assertEqual(usage["completion"], 28)
        self.assertTrue(usage["retried"])
        self.assertNotIn("raw", usage)
        self.assertFalse(self.s.events[-1]["error"])

    def test_bounded_hints_keep_complete_clauses(self):
        for n in range(2, 24):
            quote = "Risk decreased " + "very " * (110 if n == 2 else 70) + "slightly at follow-up."
            sp = span(quote, str(n))
            self.s.spans[sp["id"]] = sp
            self.s.evidence.append(sp["id"])
            rows = result_memory.validate([result(quote, outcome="Risk")], [sp])
            self.s.events.append(dict(stage="result_memory", sources=[sp["id"]], results=rows))
        payload = result_memory.hints(self.h, self.s).splitlines()[-1]
        self.assertLessEqual(len(payload), 6000)
        hints = json.loads(payload)
        self.assertGreater(len(hints), 1)
        self.assertNotIn("E3", [item["line"] for item in hints])
        for item in hints:
            sid = self.s.evidence[int(item["line"][1:]) - 1]
            self.assertEqual(item["quote"], self.s.spans[sid]["text"])
