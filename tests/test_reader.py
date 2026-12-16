"""No model or index required. Use the real E-ID mapping and synthetic outputs."""
import json
import unittest
from unittest.mock import Mock

from medharness.pipeline import Harness, State
from medharness.reader import read


FIRST = "In a small trial, 15 mg of X reduced risk by 12.5% in adults, despite limited follow-up."
SECOND = "In children, X did not significantly reduce risk."


def finding(evidence, claim, **fields):
    return dict(evidence=evidence, claim=claim, **fields)


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.state = State("q", "What were the effects of X?")
        for sid, key, view, text in [
            ("a#t", "a", "title", "A trial of X"),
            ("a#a0", "a", "abstract", FIRST),
            ("a.p1.s0", "a", "fulltext", FIRST),
            ("b#a0", "b", "abstract", SECOND),
        ]:
            self.state.docs.setdefault(key, dict(title="A trial of X"))
            self.state.spans[sid] = dict(id=sid, key=key, view=view, section="Results", text=text)
            self.state.evidence.append(sid)
        self.llm = Mock()
        self.usage = dict(finish="stop", prompt=200, completion=50, seconds=1)

    def extract(self, entries, **cfg):
        s = self.state
        block, emap = Harness.evidence_block(None, s)
        self.llm.chat.return_value = (dict(findings=entries), self.usage)
        return read(self.llm, s.question, block, emap, s.spans, cfg)

    def test_conflicting_results_preserve_scope_and_quote(self):
        a = finding("E2", "15 mg of X reduced risk by 12.5% in adults", population="adults",
                    outcome="risk", design="small trial", limitations="limited follow-up")
        b = finding("E4", SECOND, population="children", outcome="risk")
        findings, usage = self.extract([a, b], max_tokens=800, max_findings=3)
        self.assertEqual(findings, [dict(a, quote=FIRST), dict(b, quote=SECOND, design="unknown", limitations="unknown")])
        self.assertEqual(json.loads(json.dumps(findings)), findings)
        self.assertEqual(usage, self.usage)
        self.llm.chat.assert_called_once()
        call = self.llm.chat.call_args
        self.assertEqual(call.kwargs["max_tokens"], 800)
        schema = call.args[1]["properties"]["findings"]
        self.assertEqual(schema["maxItems"], 3)
        self.assertEqual(schema["items"]["properties"]["evidence"]["enum"], ["E2", "E3", "E4"])

    def test_invalid_claims_and_title_citations_rejected(self):
        bad = [finding("E1", "A trial of X"), finding("E2", SECOND), finding("E9", FIRST),
               finding("E2", "X reduced risk by 120%"), finding("E2", ""), finding("E2", "12.5%"), finding(["E2"], FIRST),
               finding("E2", "X reduced risk by 12"), finding("E2", "5 mg of X reduced risk by 12.5%"), None]
        self.assertEqual(self.extract(bad), ([], self.usage))

    def test_no_invented_fields_and_no_duplicate_article_claims(self):
        a = finding("E2", FIRST, design="cohort", population="children", outcome="12.5", limitations="risk by 12")
        findings, _ = self.extract([a, finding("E3", FIRST), finding("E4", SECOND)])
        self.assertEqual([f["evidence"] for f in findings], ["E2", "E4"])
        for field in ("design", "population", "outcome", "limitations"):
            self.assertEqual(findings[0][field], "unknown")
        self.assertEqual(len(self.extract([a, finding("E4", SECOND)], max_findings=1)[0]), 1)

    def test_skip_unusable_inputs_and_keep_cost_on_truncation(self):
        self.state.evidence = ["a#t"]
        self.assertEqual(self.extract([]), ([], None))
        self.llm.chat.assert_not_called()
        self.state.evidence = ["a#a0"]
        self.usage["finish"] = "length"
        self.assertEqual(self.extract([finding("E1", FIRST)]), ([], self.usage))
