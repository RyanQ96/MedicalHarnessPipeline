"""Bound the upstream CLI in one exclusive process. No inference or endpoints at import."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from functools import wraps
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from threading import RLock
import time
from unittest.mock import patch
from urllib import request
from urllib.error import HTTPError

from medharness.llm import LLM
from medharness.pipeline import Harness

_PORTS = {"Qwen/Qwen3.5-35B-A3B": 32571, "openai/gpt-oss-20b": 32572}
_PER_QUESTION = 200
_MAX_QUESTIONS = 116
_TOTAL = _PER_QUESTION * _MAX_QUESTIONS
_OOM = re.compile(r"\boom\b|out[\s_-]*of[\s_-]*memory|CUBLAS_STATUS_ALLOC_FAILED", re.I)


class MeterError(RuntimeError):
    """A prohibited dispatch or a stopped batch."""


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _open(req, timeout):
    # No environment proxies, automatic redirect, credentials or global opener.
    return request.build_opener(request.ProxyHandler({}), _NoRedirect()).open(req, timeout=timeout)


def _write(path, record):
    with path.open("x", encoding="utf-8") as out:
        out.write(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")


_PRIVATE = re.compile(r'</?think|</?analysis|<\||<¦|reasoning_content|"reasoning"\s*:', re.I)


def _public_content(record, response):
    """Keep only completed, public structured assistant output. Never serialize the envelope."""
    choices = response.get("choices")
    if (record["finish"] != "stop" or response.get("model") != record["model"]
            or not isinstance(choices, list) or len(choices) != 1):
        return None
    msg = choices[0].get("message")
    if (not isinstance(msg, dict) or msg.get("role") != "assistant"
            or msg.get("tool_calls") or msg.get("refusal")):
        return None
    text = msg.get("content")
    if not isinstance(text, str):
        return None
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(value, (dict, list)):
        return None
    if _PRIVATE.search(text) or _PRIVATE.search(json.dumps(value, ensure_ascii=False)):
        return None
    return text


def _usage(record, response):
    usage = response.get("usage") or {}
    for name, field in (("prompt", "prompt_tokens"), ("completion", "completion_tokens")):
        n = usage.get(field)
        if type(n) is int and n >= 0:
            record[name] = n
    choices = response.get("choices")
    if choices:
        finish = choices[0].get("finish_reason")
        record["finish"] = finish if finish in ("stop", "length", "content_filter", "tool_calls") else "other"


@contextmanager
def meter(folder, qids, check):
    """Install only around a single CLI batch, with all workers joined on exit.

    Each reserved attempt gets starts/NNNNN.json and a matching NNNNN.json at
    completion. A dangling start counts against budget. fatal.json stops new
    calls, including after the CLI has caught a question-specific exception.
    """
    ids = tuple(qids)
    if (not 1 <= len(ids) <= _MAX_QUESTIONS or not all(type(i) is str and i.strip() for i in ids)
            or len(set(ids)) != len(ids) or not callable(check)):
        raise ValueError("Expected 1 to 116 distinct IDs and a dispatch check")
    base = Path(folder)
    base.mkdir(mode=0o700, parents=True, exist_ok=False)
    for subdir in ("starts", "requests", "receipts"):
        (base / subdir).mkdir(mode=0o700)
    ceiling = min(_TOTAL, _PER_QUESTION * len(ids))
    fatal = base / "fatal.json"
    lock, counts = RLock(), {}
    bound = ContextVar("upstream_question", default=None)
    active = ContextVar("upstream_chat", default=None)

    def stop(reason):
        with lock:
            if not fatal.exists():
                _write(fatal, dict(reason=reason, qid=bound.get(), time=time.time()))

    def guard(ok, reason):
        if not ok:
            stop(reason)
            raise MeterError(reason)

    def detect(error):
        if isinstance(error, MemoryError) or _OOM.search(type(error).__name__) or _OOM.search(str(error)):
            stop("oom")

    def persist(path, row):
        try:
            if isinstance(row, bytes):
                with path.open("xb") as out:
                    out.write(row)
            else:
                _write(path, row)
        except Exception:
            stop("ledger_failure")
            raise

    original_run, original_chat, submit = Harness.run, LLM.chat, ThreadPoolExecutor.submit

    @wraps(submit)
    def threaded(self, fn, /, *args, **kwargs):
        return submit(self, copy_context().run, fn, *args, **kwargs)

    @wraps(original_run)
    def run(self, qid, question, plan=None):
        with lock:
            guard(type(qid) is str and qid in ids and qid not in counts and bound.get() is None,
                  "invalid_or_replayed_question")
            counts[qid] = 0
        token = bound.set(qid)
        try:
            guard(plan is None, "replayed_plan")
            guard(not fatal.exists(), "stopped")
            return original_run(self, qid, question, plan=plan)
        except BaseException as exc:
            detect(exc)
            raise
        finally:
            bound.reset(token)

    @wraps(original_chat)
    def chat(self, messages, schema=None, max_tokens=None, temperature=None, retries=4):
        guard(active.get() is None and bound.get() in counts, "unbound_chat")
        ticket = {"model": self.model}
        token = active.set(ticket)
        try:
            answer = original_chat(self, messages, schema=schema, max_tokens=max_tokens,
                                   temperature=temperature, retries=1)
            guard("record" in ticket, "missing_dispatch")
            # A parser failure may otherwise leak partial, unstructured content into CLI traces.
            sample = answer[1].get("raw")
            if isinstance(sample, str) and _PRIVATE.search(sample):
                ticket["record"]["raw_sha256"] = sha256(sample.encode("utf-8", "surrogatepass")).hexdigest()
                del answer[1]["raw"]
            return answer
        except BaseException as exc:
            detect(exc)
            if "record" in ticket and ticket["record"]["error"] is None:
                ticket["record"]["error"] = type(exc).__name__
            raise
        finally:
            active.reset(token)
            if "record" in ticket:
                record = ticket["record"]
                record["elapsed"] = time.monotonic() - ticket["clock"]
                name = f"{record['index']:05d}.json"
                receipt = {k:record[k] for k in ("index", "request", "model", "finish", "prompt",
                                                 "completion", "status", "error")}
                receipt["content"] = ticket.get("content") if not record["error"] else None
                persist(base / "receipts" / name, receipt)
                persist(base / name, record)

    @contextmanager
    def dispatch(req, data=None, timeout=None, **kwargs):
        ticket, q = active.get(), bound.get()
        guard(ticket is not None and q in counts, "unbound_request")
        model = ticket["model"]
        port = _PORTS.get(model)
        guard(port and data is None and not kwargs and isinstance(req, request.Request)
              and req.full_url == f"http://127.0.0.1:{port}/v1/chat/completions"
              and not req.has_proxy() and req.host == f"127.0.0.1:{port}"
              and not req.has_header("Host") and req.get_method() == "POST"
              and isinstance(req.data, bytes) and json.loads(req.data).get("model") == model,
              "invalid_endpoint")
        with lock:
            guard(not fatal.exists(), "stopped")
            guard("record" not in ticket, "duplicate_dispatch")
            index = 1 + sum(counts.values())
            guard(counts[q] < _PER_QUESTION and index <= ceiling, "budget")
            try:
                check()
            except BaseException as exc:
                detect(exc)
                stop("check_failed")
                raise
            counts[q] += 1
            record = dict(index=index, qid=q, ordinal=counts[q], model=model, port=port,
                          request=sha256(req.data).hexdigest(), start=time.time())
            persist(base / "starts" / f"{index:05d}.json", record)
            persist(base / "requests" / f"{index:05d}.request", req.data)
            ticket.update(clock=time.monotonic(), record=record)
            record.update(status=None, prompt=None, completion=None, finish=None, error=None)
        try:
            with _open(req, timeout) as response:
                record["status"] = response.status
                raw = response.read()
            result = json.loads(raw)
            if isinstance(result, dict):
                if _OOM.search(str(result.get("error", ""))):
                    stop("oom")
                _usage(record, result)
                ticket["content"] = _public_content(record, result)
            # The CLI parses these same response bytes, without reshaping the content.
            with io.BytesIO(raw) as stream:
                yield stream
        except BaseException as exc:
            record["error"] = type(exc).__name__
            if isinstance(exc, HTTPError):
                record["status"] = exc.code
                with exc:
                    if _OOM.search(exc.read(65536).decode("utf-8", "replace")):
                        stop("oom")
                if 300 <= exc.code < 400:
                    stop("redirect")
            detect(exc)
            raise

    with (patch.object(ThreadPoolExecutor, "submit", threaded), patch.object(Harness, "run", run),
          patch.object(LLM, "chat", chat), patch.object(request, "urlopen", dispatch)):
        try:
            yield
        except BaseException as exc:
            detect(exc)
            raise
    if fatal.exists():
        raise MeterError("Batch stopped")
