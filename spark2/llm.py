"""Async client for the single SGLang-served model (OpenAI-compatible chat API).

Every call is recorded in a ledger (stage tag, question id, tokens, latency, attempts) so that
per-question cost and stage timings can be reported exactly.
"""
import asyncio
import json
import os
import re
import time

import httpx

DEFAULT_URL = os.environ.get("SPARK2_LLM_URL", "http://127.0.0.1:31000/v1")
DEFAULT_MODEL = os.environ.get("SPARK2_LLM_MODEL", "qwen")


class LLMError(RuntimeError):
    pass


def _loads(text):
    """Parse JSON from a model reply (tolerates code fences / leading prose)."""
    text = (text or "").strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        return json.loads(m.group())
    raise ValueError("no JSON object in reply")


class LLM:
    def __init__(self, url=DEFAULT_URL, model=DEFAULT_MODEL, max_inflight=384, timeout=900):
        self.url = url.rstrip("/") + "/chat/completions"
        self.model = model
        self.sem = asyncio.Semaphore(max_inflight)
        self.client = httpx.AsyncClient(timeout=timeout, limits=httpx.Limits(max_connections=max_inflight + 16,
                                                                              max_keepalive_connections=max_inflight))
        self.ledger = []

    async def close(self):
        await self.client.aclose()

    async def chat(self, messages, *, schema=None, max_tokens=2048, temperature=0.0, think=False, tag="", qid="",
                   retries=3, top_p=None):
        """Return parsed JSON (when schema is given) or text. Raises LLMError after retries."""
        body = {"model": self.model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
                "chat_template_kwargs": {"enable_thinking": bool(think)}}
        if top_p is not None:
            body["top_p"] = top_p
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": tag or "out", "schema": schema}}
        err, t0 = None, time.time()
        for attempt in range(1, retries + 1):
            rec = dict(tag=tag, qid=qid, attempt=attempt, start=time.time())
            try:
                async with self.sem:
                    rec["sent"] = time.time()
                    r = await self.client.post(self.url, json=body)
                rec["end"] = time.time()
                if r.status_code != 200:
                    raise LLMError(f"HTTP {r.status_code}: {r.text[:300]}")
                data = r.json()
                choice = data["choices"][0]
                msg = choice["message"]
                usage = data.get("usage") or {}
                rec.update(prompt_tokens=usage.get("prompt_tokens", 0), completion_tokens=usage.get("completion_tokens", 0),
                           finish=choice.get("finish_reason"), ok=True)
                content = msg.get("content") or ""
                if schema is not None:
                    if choice.get("finish_reason") == "length":
                        raise LLMError("truncated JSON (finish_reason=length)")
                    out = _loads(content)
                else:
                    out = content
                self.ledger.append(rec)
                return out
            except (httpx.HTTPError, LLMError, ValueError, KeyError) as e:
                rec.update(ok=False, error=str(e)[:300], end=rec.get("end", time.time()))
                self.ledger.append(rec)
                err = e
                if schema is not None and "truncated" in str(e):
                    body["max_tokens"] = int(body["max_tokens"] * 1.6)
                await asyncio.sleep(min(8, 1.5 ** attempt))
        raise LLMError(f"{tag} failed after {retries} attempts ({time.time() - t0:.0f}s): {err}")


def usage_summary(ledger, qid=None):
    rows = [r for r in ledger if qid is None or r.get("qid") == qid]
    out = dict(calls=sum(1 for r in rows if r.get("ok")), failed_attempts=sum(1 for r in rows if not r.get("ok")),
               prompt_tokens=sum(r.get("prompt_tokens", 0) for r in rows),
               completion_tokens=sum(r.get("completion_tokens", 0) for r in rows))
    by = {}
    for r in rows:
        b = by.setdefault(r.get("tag", ""), dict(calls=0, prompt_tokens=0, completion_tokens=0, seconds=0.0))
        b["calls"] += 1 if r.get("ok") else 0
        b["prompt_tokens"] += r.get("prompt_tokens", 0)
        b["completion_tokens"] += r.get("completion_tokens", 0)
        b["seconds"] += (r.get("end", 0) - r.get("start", 0))
    out["by_stage"] = {k: {**v, "seconds": round(v["seconds"], 2)} for k, v in by.items()}
    return out
