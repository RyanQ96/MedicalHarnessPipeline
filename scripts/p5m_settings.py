"""P5.M request and response adapters, deliberately without model or transport access.

The operator checks the snapshot, serving parser and context ceiling separately.
A successful probe confirms the API boundary for this schema, not the quality of
any answer. Real outputs still require the frozen Writer validator and admission.
Do not persist raw responses. Only final JSON objects and bounded metadata leave
parse(). Like any parser this cannot detect private prose disguised as an answer.
"""

from copy import deepcopy
import json
import math


QWEN = "Qwen/Qwen3.5-35B-A3B"
GPT = "openai/gpt-oss-20b"
SETTINGS = ("qwen_off", "qwen_on", "gpt_low")
REVISIONS = {
    QWEN: "2508b2437e382c605eb0fc52b83f5545960f6b4a",
    GPT: "6cee5e81ee83917806bbde320786a8fb61efebee",
}
CAP = 2048
CONTEXT = 32768


def _model(setting):
    if setting not in SETTINGS:
        raise ValueError("Unknown P5.M setting")
    return GPT if setting == "gpt_low" else QWEN


def _budget(limit):
    if type(limit) is not int or not 1 <= limit <= CAP:
        raise ValueError("Expected a P5.M completion cap in [1, 2048]")


def adapt(control, setting):
    """Copy an exact Qwen-off OpenAI payload. Change only model-specific controls."""
    model = _model(setting)
    if not isinstance(control, dict) or control.get("model") != QWEN:
        raise ValueError("Expected the Qwen control model")
    _budget(control.get("max_tokens"))
    template = control.get("chat_template_kwargs")
    if not isinstance(template, dict) or template.get("enable_thinking") is not False:
        raise ValueError("Require explicit Qwen thinking off")
    conflicts = {"reasoning_effort", "thinking", "thinking_budget", "reasoning_budget",
                 "reasoning", "include_reasoning", "separate_reasoning", "max_completion_tokens",
                 "extra_body", "chat_template", "min_tokens"}
    if conflicts.intersection(control) or conflicts.intersection(template) or "enable_thinking" in control:
        raise ValueError("Conflicting generation controls")
    if (type(control.get("seed")) is not int or control["seed"] != 0
            or type(control.get("temperature")) not in (int, float) or control["temperature"] != 0
            or control.get("stream", False) is not False or type(control.get("n", 1)) is not int
            or control.get("n", 1) != 1):
        raise ValueError("Require seed and temperature zero and a single non-streamed answer")
    messages = control.get("messages")
    if (not isinstance(messages, list) or not messages or any(
            not isinstance(m, dict) or m.get("role") not in ("system", "user", "assistant")
            or not isinstance(m.get("content"), str) for m in messages)):
        raise ValueError("Invalid chat messages")
    fmt = control.get("response_format")
    wrapper = fmt.get("json_schema") if isinstance(fmt, dict) else None
    schema = wrapper.get("schema") if isinstance(wrapper, dict) else None
    if (not isinstance(schema, dict) or schema.get("type") != "object"
            or fmt.get("type") != "json_schema" or not isinstance(wrapper.get("name"), str)
            or not wrapper["name"].strip()):
        raise ValueError("Expected an object JSON schema")
    json.dumps(control, allow_nan=False)
    result = deepcopy(control)
    if setting == "qwen_on":
        result["chat_template_kwargs"]["enable_thinking"] = True
        result["skip_special_tokens"] = False  # Keep the thinking delimiter for the parser.
    elif setting == "gpt_low":
        result["model"] = model
        del result["chat_template_kwargs"]["enable_thinking"]
        if not result["chat_template_kwargs"]:
            del result["chat_template_kwargs"]
        result["reasoning_effort"] = "low"
    return result


def probe(setting):
    """One synthetic shape and separation check per setting. Never grade arithmetic."""
    return adapt({
        "model": QWEN, "temperature": 0, "seed": 0, "max_tokens": CAP,
        "messages": [{"role": "user", "content": "What is (29 times 17) minus 102? Return one JSON integer field named value."}],
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "output", "schema": {"type": "object", "properties": {"value": {"type": "integer"}},
                                         "required": ["value"], "additionalProperties": False}}},
    }, setting)


def _object(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj) or any(key.casefold() in {
            "reasoning_content", "reasoning", "thinking", "analysis", "chain_of_thought",
    } for key in obj):
        raise ValueError("Invalid final object")
    return obj


def _finite(s):
    value = float(s)
    if not math.isfinite(value):
        raise ValueError("Non-finite number")
    return value


def parse(reply, setting, *, preflight=False, max_tokens=CAP, admission=False):
    """Return (final object or None, safe metadata). Pass the actual completion cap.

    Failures have fixed codes and no raw text. Reasoning modes must demonstrate
    nonempty, separated reasoning during preflight. On real requests an empty
    reasoning field is recorded and a valid final answer is still assessable.
    """
    model = _model(setting)
    if admission:
        if setting != "gpt_low" or preflight or max_tokens != 3072:
            raise ValueError("Invalid admission budget")
    else:
        _budget(max_tokens)
    meta = dict(model=model, setting=setting, ok=False, error=None, finish=None,
                truncated=False, prompt=None, completion=None, reasoning_tokens=None,
                reasoning_chars=0, content_chars=0)

    def fail(reason):
        meta["error"] = reason
        return None, meta

    if not isinstance(reply, dict) or reply.get("model") != model:
        return fail("model_mismatch")
    choices = reply.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return fail("invalid_choices")
    choice = choices[0]
    finish = choice.get("finish_reason")
    meta["finish"] = finish if finish in ("stop", "length", "content_filter", "tool_calls") else "other"
    meta["truncated"] = finish == "length"
    usage = reply.get("usage")
    if not isinstance(usage, dict):
        return fail("missing_usage")
    prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if type(prompt) is not int or prompt <= 0 or type(completion) is not int or completion < 0:
        return fail("invalid_usage")
    meta.update(prompt=prompt, completion=completion)
    details = usage.get("completion_tokens_details") or {}
    if not isinstance(details, dict):
        return fail("invalid_usage")
    count = details.get("reasoning_tokens", usage.get("reasoning_tokens"))
    if count is not None and (type(count) is not int or not 0 <= count <= completion):
        return fail("invalid_usage")
    meta["reasoning_tokens"] = count
    if completion > max_tokens or prompt + max_tokens > CONTEXT:
        return fail("budget_exceeded")
    msg = choice.get("message")
    if not isinstance(msg, dict):
        return fail("truncated" if meta["truncated"] else "invalid_message")
    reasoning = [msg.get(k) for k in ("reasoning_content", "reasoning") if msg.get(k) is not None]
    if any(not isinstance(s, str) for s in reasoning):
        return fail("invalid_reasoning_field")
    meta["reasoning_chars"] = max((len(s) for s in reasoning if s.strip()), default=0)
    content = msg.get("content")
    meta["content_chars"] = len(content) if isinstance(content, str) else 0
    if finish != "stop":
        return fail("truncated" if meta["truncated"] else "incomplete")
    if msg.get("refusal") or msg.get("tool_calls") or msg.get("role", "assistant") != "assistant":
        return fail("invalid_message")
    if not isinstance(content, str) or not content.strip():
        return fail("missing_content")
    if any(t in content.lower() for t in ("<think>", "</think>", "<|channel|>")):
        return fail("unseparated_content")
    if setting == "qwen_off" and (meta["reasoning_chars"] or count):
        return fail("unexpected_reasoning")
    if preflight and setting != "qwen_off" and not meta["reasoning_chars"]:
        return fail("missing_reasoning")
    try:
        obj = json.loads(content, object_pairs_hook=_object, parse_float=_finite, parse_constant=_finite)
    except (ValueError, RecursionError):
        return fail("invalid_json")
    if not isinstance(obj, dict):
        return fail("invalid_json")
    if preflight and (set(obj) != {"value"} or type(obj["value"]) is not int):
        return fail("invalid_probe")
    meta["ok"] = True
    return obj, meta
