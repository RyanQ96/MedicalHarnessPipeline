"""Single-attempt transport adapter for the existing Harness wire format."""
import json
import time

from medharness.llm import LLM as Client


class LLM(Client):
    def __init__(self, *, dispatch=None, **kwargs):
        super().__init__(**kwargs)
        self.dispatch = dispatch

    def chat(self, messages, schema=None, max_tokens=None, temperature=None, retries=1):
        if self.dispatch is None or retries != 1:
            raise RuntimeError('unbound client or retry')
        body = dict(model=self.model, messages=messages, seed=self.seed,
                    temperature=self.temperature if temperature is None else temperature,
                    max_tokens=max_tokens or self.max_tokens,
                    chat_template_kwargs={'enable_thinking': self.thinking})
        if self.reasoning_effort:
            del body['chat_template_kwargs']
            body['reasoning_effort'] = self.reasoning_effort
        if schema:
            body['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'output', 'schema': schema}}
        start = time.monotonic()
        value, usage = self.dispatch('chat', json.dumps(body, allow_nan=False).encode())
        return value, dict(usage, seconds=round(time.monotonic() - start, 3))
