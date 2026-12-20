"""Synthetic-only coverage for the P5.M boundary."""
import json
import unittest
from copy import deepcopy

from scripts.p5m_settings import CAP, CONTEXT, GPT, QWEN, SETTINGS, adapt, parse, probe


def response(model=QWEN, content='{"value": 2}', finish="stop", **fields):
    return dict(model=model, choices=[dict(finish_reason=finish,
                                           message=dict(role="assistant", content=content, **fields))],
                usage=dict(prompt_tokens=23, completion_tokens=19))


class SettingsTest(unittest.TestCase):
    def test_only_generation_controls_change(self):
        base = probe("qwen_off")
        base.update(max_tokens=1131, top_p=.94, stream=False)
        base["chat_template_kwargs"]["other"] = True
        original = deepcopy(base)
        off, on, low = (adapt(base, name) for name in SETTINGS)
        self.assertEqual(off, original)
        self.assertEqual(on, dict(original, chat_template_kwargs=dict(enable_thinking=True, other=True),
                                  skip_special_tokens=False))
        self.assertEqual(low, dict(original, model=GPT, reasoning_effort="low", chat_template_kwargs=dict(other=True)))
        self.assertNotIn("chat_template_kwargs", probe("gpt_low"))
        on["messages"][0]["content"] = "different"
        low["response_format"].clear()
        self.assertEqual(base, original)
        self.assertEqual(off, original)

    def test_control_rejected(self):
        base = probe("qwen_off")
        for changed in (dict(model=GPT), dict(max_tokens=CAP+1), dict(seed=False),
                        dict(temperature=.1), dict(max_tokens=True), dict(n=2), dict(stream=True),
                        dict(reasoning_effort="low"), dict(enable_thinking=False), dict(messages=[]),
                        dict(response_format={"type": "json_object"}), dict(chat_template_kwargs={}),
                        dict(chat_template_kwargs=dict(enable_thinking=True)),
                        dict(chat_template_kwargs=dict(enable_thinking=False, reasoning_effort="high"))):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                adapt(dict(base, **changed), "gpt_low")
        with self.assertRaises(ValueError):
            adapt(base, "other")

    def test_preflight_is_shape_only(self):
        for name in SETTINGS:
            model = probe(name)["model"]
            scratch = {"reasoning_content": "internal"} if name != "qwen_off" else {}
            out, meta = parse(response(model, **scratch), name, preflight=True)
            self.assertEqual(out, {"value": 2})
            self.assertTrue(meta["ok"])
            self.assertEqual(meta["completion"], 19)
            self.assertNotIn("internal", json.dumps([out, meta]))
            self.assertEqual(meta["reasoning_chars"], 8 if scratch else 0)
        for content in ('{"value":false}', '{"answer":1}', '{"value":1,"other":true}'):
            self.assertEqual(parse(response(content=content), "qwen_off", preflight=True)[1]["error"], "invalid_probe")

    def test_must_demonstrate_parser(self):
        for name in ("qwen_on", "gpt_low"):
            model = probe(name)["model"]
            for extra in ({}, dict(reasoning_content=""), dict(reasoning=" ")):
                r = response(model, **extra)
                self.assertEqual(parse(r, name, preflight=True)[1]["error"], "missing_reasoning")
            r = response(model, reasoning="private")
            r["usage"]["completion_tokens_details"] = {"reasoning_tokens": 5}
            self.assertEqual(parse(r, name, preflight=True)[1]["reasoning_tokens"], 5)
            self.assertNotIn("private", json.dumps(parse(r, name)))
            r["choices"][0]["message"].pop("reasoning")
            self.assertEqual(parse(r, name, preflight=True)[1]["error"], "missing_reasoning")
            self.assertTrue(parse(r, name)[1]["ok"])
        r = response(reasoning="private")
        self.assertEqual(parse(r, "qwen_off")[1]["error"], "unexpected_reasoning")
        self.assertEqual(parse(response(GPT), "qwen_off")[1]["error"], "model_mismatch")

    def test_no_raw_text_on_error(self):
        for content in ("private", "<think>private</think>{}", '["private"]',
                        '{"x":{"reasoning":"private"}}', '{"x":1,"x":"private"}',
                        '{"x":NaN}', '{"x":1e900}'):
            obj, meta = parse(response(content=content), "qwen_off")
            self.assertIsNone(obj)
            self.assertFalse(meta["ok"])
            self.assertNotIn("private", json.dumps(meta))
        obj, meta = parse(response(finish="private"), "qwen_off")
        self.assertIsNone(obj)
        self.assertNotIn("private", json.dumps(meta))

    def test_truncated_separate_from_missing_reasoning(self):
        for content in (None, "", '{"value": 2}', 'unclosed'):
            obj, meta = parse(response(content=content, finish="length"), "qwen_on", preflight=True)
            self.assertIsNone(obj)
            self.assertTrue(meta["truncated"])
            self.assertEqual(meta["error"], "truncated")
            self.assertEqual(meta["completion"], 19)
        self.assertEqual(parse(response(content=None, reasoning="private"), "qwen_on")[1]["error"],
                         "missing_content")

    def test_usage_and_limits(self):
        r = response()
        self.assertEqual(parse(r, "qwen_off", max_tokens=18)[1]["error"], "budget_exceeded")
        r["usage"]["prompt_tokens"] = CONTEXT - CAP + 1
        self.assertEqual(parse(r, "qwen_off")[1]["error"], "budget_exceeded")
        r["usage"]["completion_tokens"] = False
        self.assertEqual(parse(r, "qwen_off")[1]["error"], "invalid_usage")
        del r["usage"]
        self.assertEqual(parse(r, "qwen_off")[1]["error"], "missing_usage")
