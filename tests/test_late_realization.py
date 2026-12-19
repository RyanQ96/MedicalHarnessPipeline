from copy import deepcopy
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from medharness.late_realization import realize
from medharness.pipeline import State


def span(key, n, text):
    return dict(id=f"{key}#a{n}", key=key, view="abstract", text=text)


class LateRealizationTest(TestCase):
    def setUp(self):
        self.h = SimpleNamespace(llm=Mock(), cfg={"verifier": {}})
        lines = [span("1", 0, "Adults received placebo."),
                 span("1", 1, "At week 12, 43% responded."),
                 span("2", 0, "Children received another drug."),
                 span("2", 1, "At week 12, 62% responded.")]
        self.s = State("test", "Which trial enrolled children?",
                       spans={x["id"]: x for x in lines},
                       docs={k: dict(key=k, pmid=k, year=2021) for k in ("1", "2")})
        self.verified = {f"V{k}": dict(status="verified", key=k, context=[f"{k}#a0"],
                                       result=f"{k}#a1", requirements=["week 12"])
                         for k in ("1", "2")}
        self.raw = [dict(text=lines[n]["text"], spans=[lines[n]["id"], lines[n-1]["id"]])
                    for n in (1, 3)]
        self.edit = "At week 12, 43% of adults receiving placebo responded."

    def test_verbatim_control_is_free(self):
        original = deepcopy(self.verified)
        with patch("medharness.late_realization.LLM") as verifier:
            self.assertEqual(realize(self.h, self.s, self.verified, rewrite=False), self.raw)
            self.assertEqual(realize(self.h, self.s, {}), [])
            verifier.assert_not_called()
        self.assertEqual(self.verified, original)
        self.assertEqual(self.s.answer, [])
        self.assertEqual([e["action"] for e in self.s.events], ["extract", "extract"])
        self.h.llm.chat.assert_not_called()

    @patch("medharness.late_realization.LLM")
    def test_blind_recheck_keeps_own_context_and_order(self, verifier):
        self.h.llm.chat.return_value = (dict(V2=self.raw[1]["text"], V1=self.edit), dict(finish="stop"))
        verifier.return_value.chat.return_value = (dict(status="supported", issue="", repair=""), {})
        result = realize(self.h, self.s, self.verified)
        self.h.llm.chat.assert_called_once()
        self.assertEqual(result, [dict(self.raw[0], text=self.edit), self.raw[1]])
        messages = verifier.return_value.chat.call_args.args[0]
        self.assertEqual(json.loads(messages[1]["content"]), dict(sentence=self.edit,
            excerpts=[self.raw[0]["text"], "Adults received placebo."]))
        verifier.return_value.chat.assert_called_once()
        self.assertEqual([e["action"] for e in self.s.events[1:]], ["rewrite", "unchanged"])
        self.assertEqual(self.s.events[1]["finding_id"], "V1")

    @patch("medharness.late_realization.LLM")
    def test_unsupported_and_missing_rewrites_preserve_findings(self, verifier):
        self.h.llm.chat.return_value = (dict(V1=self.edit.replace("adults", "children")), {})
        verifier.return_value.chat.return_value = (dict(status="partial", issue="Population",
                                                        repair="another answer"), {})
        self.assertEqual(realize(self.h, self.s, self.verified), self.raw)
        verifier.return_value.chat.assert_called_once()
        self.assertEqual([e["action"] for e in self.s.events[1:]], ["fallback", "fallback"])
        self.assertEqual(self.s.events[1]["reason"], "partial")

    def test_bad_edits_do_not_reach_verifier(self):
        with patch("medharness.late_realization.LLM") as verifier:
            for value in ("", None, ["foo"], self.edit.replace("43%", "62%"), "Adults responded.",
                          self.edit + " They improved.", self.edit + " [1]"):
                with self.subTest(value=value):
                    self.h.llm.chat.return_value = (dict(V1=value), {})
                    self.assertEqual(realize(self.h, self.s, self.verified), self.raw)
            verifier.assert_not_called()

    def test_json_fragments_revert_only_the_malformed_edit(self):
        with patch("medharness.late_realization.LLM") as verifier:
            for tail in (" {", "}"):
                self.s.events.clear()
                self.h.llm.chat.return_value = (dict(V1=self.edit + tail, V2=self.raw[1]["text"]), {})
                result = realize(self.h, self.s, self.verified)
                self.assertEqual(result, self.raw)
                self.assertEqual(self.s.events[1]["flags"], ["invalid_sentence"])
                self.assertEqual(self.s.events[2]["action"], "unchanged")
            verifier.assert_not_called()

    def test_truncated_writer_returns_control(self):
        self.h.llm.chat.return_value = (dict(V1=self.edit), dict(finish="length"))
        self.assertEqual(realize(self.h, self.s, self.verified), self.raw)
        self.assertEqual(self.s.events[0]["error"], "incomplete")

    def test_invalid_source_or_unverified_record_aborts_before_writing(self):
        self.s.spans["1#t"] = dict(id="1#t", key="1", text="Paper title", view="title")
        for extra in (dict(key="2"), dict(result="1#t"), dict(context=["1#t"]), dict(result="2#a0"),
                      dict(context=["2#a0"]), dict(context=["1#a1"]), dict(context="1#a0"),
                      dict(result="1#a99"), dict(status="pending"), dict(requirements=[None])):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                bad = dict(self.verified, V1=dict(self.verified["V1"], **extra))
                realize(self.h, self.s, bad)
        self.h.llm.chat.assert_not_called()
