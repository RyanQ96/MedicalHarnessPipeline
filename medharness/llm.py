"""OpenAI-compatible chat client (stdlib only) for SGLang, with JSON-schema constrained decoding."""
import json
import time
import urllib.error
import urllib.request


class LLM:
    def __init__(self, base_url, model, temperature=0.0, max_tokens=1024, timeout=900, seed=0, thinking=False,
                 reasoning_effort=None, *, transport=None):
        self.url = base_url.rstrip("/") + "/v1/chat/completions"
        self.model, self.temperature, self.max_tokens = model, temperature, max_tokens
        self.timeout, self.seed, self.thinking = timeout, seed, thinking
        self.reasoning_effort = reasoning_effort
        self.transport = transport

    def _post(self, data, retries):
        for attempt in range(retries):
            try:
                req = urllib.request.Request(self.url, data, {"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.loads(r.read())
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == retries - 1:
                    raise RuntimeError(f"LLM request to {self.url} failed: {e}") from e
                time.sleep(2 ** attempt)

    def chat(self, messages, schema=None, max_tokens=None, temperature=None, retries=4):
        """Returns (content, usage). With a schema, content is the parsed object or None if invalid."""
        body = dict(model=self.model, messages=messages, seed=self.seed,
                    temperature=self.temperature if temperature is None else temperature,
                    max_tokens=max_tokens or self.max_tokens,
                    chat_template_kwargs={"enable_thinking": self.thinking})
        if self.reasoning_effort:
            body.pop("chat_template_kwargs")
            body["reasoning_effort"] = self.reasoning_effort
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "output", "schema": schema}}
        data, t0 = json.dumps(body).encode(), time.time()
        if self.transport is None:
            out = self._post(data, retries)
        else:
            # A metered transport owns admission and attempts. Never retry outside it.
            req = urllib.request.Request(self.url, data, {"Content-Type": "application/json"})
            out, ticket = self.transport(req, self.timeout)
        if self.reasoning_effort and out.get("model") != self.model:
            raise ValueError("Unexpected reasoning model")
        choice = out["choices"][0]
        text = choice["message"].get("content") or ""
        usage = dict(model=self.model, prompt=out["usage"]["prompt_tokens"],
                     completion=out["usage"]["completion_tokens"], seconds=round(time.time() - t0, 3),
                     finish=choice.get("finish_reason"))
        if self.transport is not None:
            usage["ticket"] = ticket
        if not schema:
            return text, usage
        try:
            return json.loads(text), usage
        except ValueError:
            return None, dict(usage, error="invalid_json", raw=text[:2000])
