"""Bounded synchronous calls into a shared pair of continuous-batching endpoints."""
from collections import Counter, deque
from dataclasses import asdict, dataclass
from hashlib import sha256
from http.client import HTTPConnection
import json
import math
import re
from threading import Condition
import time
from urllib.parse import urlsplit
from uuid import uuid4

from jsonschema import Draft202012Validator
from medharness._writer_contract import QWEN, GPT
from medharness.full_writer import _unique


class Fault(RuntimeError):
    pass


def check(ok, code):
    if not ok:
        raise Fault(code)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


@dataclass(frozen=True)
class Ticket:
    batch: str
    index: int
    qid: str
    ordinal: int
    model: str
    tag: str
    request_sha256: str

    @property
    def key(self):
        return f'{self.batch}-{self.index}'


@dataclass(frozen=True)
class Receipt:
    ticket: Ticket
    status: int
    payload: bytes


class LocalPair:
    """One local connection and exactly one POST per ticket. No listener, proxy or redirect."""
    def __init__(self, cfg, guard):
        self.guard = guard
        self.endpoints = {}
        for model, role in [(QWEN, 'llm'), (GPT, 'verifier')]:
            options = cfg[role]
            url = options['base_url'].removesuffix('/')
            port = urlsplit(url).port
            timeout = options.get('timeout', 900)
            check(options['model'] == model and port == (32571 if role == 'llm' else 32572)
                  and url == f'http://127.0.0.1:{port}'
                  and math.isfinite(timeout) and 0 < timeout <= 3600, 'invalid_endpoint')
            self.endpoints[model] = port, timeout
        check(len({p for p, _ in self.endpoints.values()}) == 2, 'shared_port')

    def __call__(self, ticket, raw):
        port, timeout = self.endpoints[ticket.model]
        self.guard()
        conn = HTTPConnection('127.0.0.1', port, timeout=timeout)
        try:
            conn.request('POST', '/v1/chat/completions', raw,
                         {'Content-Type': 'application/json', 'X-Request-ID': ticket.key})
            response = conn.getresponse()
            # Some SGLang versions do not echo client IDs. In that case the dedicated
            # synchronous connection is the binding, not completion order or a token pair.
            check(response.getheader('X-Request-ID') in (None, ticket.key), 'wrong_echo')
            data = response.read(8_388_609)
            check(len(data) <= 8_388_608, 'response_too_large')
            return Receipt(ticket, response.status, data)
        finally:
            conn.close()


def decode(ticket, body, receipt, record):
    check(receipt.ticket == ticket, 'wrong_ticket')
    record['status'] = receipt.status
    check(receipt.status == 200, 'http_failure')
    reply = json.loads(receipt.payload, object_pairs_hook=_unique)
    check(reply['model'] == ticket.model, 'wrong_model')
    if reply.get('id'):
        record['response_sha256'] = sha256(reply['id'].encode()).hexdigest()
    p, c = (reply['usage'][k] for k in ('prompt_tokens', 'completion_tokens'))
    check(type(p) is int and type(c) is int and p > 0 and c >= 0, 'invalid_usage')
    record.update(prompt=p, completion=c)
    choice, = reply['choices']
    finish = choice.get('finish_reason')
    record['finish'] = finish if finish in ('stop', 'length', 'content_filter', 'tool_calls') else 'other'
    check(finish == 'stop' and 0 < c <= body['max_tokens'], 'unfinished')
    msg = choice['message']
    text = msg['content']
    check(msg.get('role') == 'assistant' and not msg.get('tool_calls') and not msg.get('refusal')
          and isinstance(text, str) and text.strip(), 'invalid_message')
    if ticket.model == QWEN:
        check(not (msg.get('reasoning_content') or msg.get('reasoning')), 'unexpected_reasoning')
    schema = body.get('response_format', {}).get('json_schema', {}).get('schema')
    value = json.loads(text, object_pairs_hook=_unique) if schema else text
    check(not re.search(r'</?think|</?analysis|<\||<¦|reasoning_content|"reasoning"\s*:',
                        json.dumps(value, ensure_ascii=False), re.I), 'non_public_content')
    if schema:
        check(Draft202012Validator(schema).is_valid(value), 'invalid_schema')
    return value, dict(model=ticket.model, prompt=p, completion=c, finish=finish, ticket=ticket.key)


class Broker:
    """Per-model FIFO admission. No executor or unbounded request queue behind it."""
    def __init__(self, backend, ledger, limits, origin):
        self.backend, self.ledger, self.limits, self.origin = backend, ledger, limits, origin
        self.batch = uuid4().hex
        self.cv = Condition()
        self.inflight = Counter()
        self.waiters = {QWEN: deque(), GPT: deque()}
        self.peak = Counter()
        self.queue_peak = Counter()
        self.counts, self.failed, self.closed = {}, {}, set()
        self.receipts = {}
        self.index = 0
        self.seen = set()
        self.fatal = None

    def now(self):
        return time.monotonic() - self.origin

    def log(self, ticket, event, **fields):
        try:
            self.ledger.write(encode(dict(asdict(ticket), event=event, at=self.now(), **fields)) + '\n')
            self.ledger.flush()
        except Exception:
            self.fatal = 'ledger_failure'
            self.cv.notify_all()
            raise

    def bind(self, qid):
        with self.cv:
            check(qid not in self.counts, 'duplicate_question')
            self.counts[qid] = 0
        # A capability bound once per question, passed into every nested pool by
        # object reference. Never read a global current qid or thread-local value.
        def dispatch(tag, raw):
            return self.call(qid, tag, raw)
        return dispatch

    def verify(self, qid, events):
        with self.cv:
            check(qid not in self.failed and self.counts[qid] > 0, 'request_failure')
            used = set()
            for event in events:
                usage = event.get('usage') or {}
                if not usage:
                    continue
                # The legacy verify stage aggregates; grounding.verify deliberately
                # whitelists usage fields. Never infer their IDs by matching tokens.
                if 'ticket' not in usage and not event['stage'].startswith('full_writer_'):
                    continue
                key = usage.get('ticket')
                check(key in self.receipts and key not in used, 'missing_or_reused_ticket')
                used.add(key)
                ticket, prompt, completion = self.receipts[key]
                check((qid, usage['model'], usage['prompt'], usage['completion']) ==
                      (ticket.qid, ticket.model, prompt, completion), 'wrong_event_binding')
                if ticket.tag != 'chat':
                    check(event['stage'] == 'full_writer_' + ticket.tag
                          and event['request_sha256'] == ticket.request_sha256, 'wrong_writer_binding')

    def close(self, qid):
        with self.cv:
            self.closed.add(qid)
            return self.failed.get(qid)

    def call(self, qid, tag, raw):
        body = json.loads(raw, object_pairs_hook=_unique)
        model = body['model']
        check(model in self.waiters, 'unknown_model')
        if tag != 'chat':
            check(tag in ('write', 'complete', 'local', 'whole', 'rebind_local', 'rebind_whole')
                  and model == (QWEN if tag in ('write', 'complete') else GPT), 'wrong_writer_role')
        with self.cv:
            check(qid in self.counts and qid not in self.closed, 'unbound_question')
            check(not self.fatal and qid not in self.failed, 'question_stopped')
            if self.counts[qid] >= self.limits['budget']:
                self.failed[qid] = 'budget'
                self.cv.notify_all()
                raise Fault('budget')
            self.index += 1
            self.counts[qid] += 1
            ticket = Ticket(self.batch, self.index, qid, self.counts[qid], model, tag, sha256(raw).hexdigest())
            self.log(ticket, 'submit')
        record = {}
        admitted = False
        error = None
        try:
            with self.cv:
                line = self.waiters[model]
                cap = self.limits[model]
                if line or self.inflight[model] >= cap:
                    check(len(line) < self.limits['queue'], 'queue_full')
                    line.append(ticket)
                    self.queue_peak[model] = max(self.queue_peak[model], len(line))
                    try:
                        ready = self.cv.wait_for(lambda: self.fatal or qid in self.failed or
                                                 (line[0] == ticket and self.inflight[model] < cap),
                                                 timeout=self.limits['wait_s'])
                        check(ready, 'queue_timeout')
                    finally:
                        line.remove(ticket)
                        self.cv.notify_all()
                check(not self.fatal and qid not in self.failed, 'question_stopped')
                self.inflight[model] += 1
                admitted = True
                self.peak[model] = max(self.peak[model], self.inflight[model])
                self.log(ticket, 'dispatch')
            receipt = self.backend(ticket, raw)
            result = decode(ticket, body, receipt, record)
            with self.cv:
                if 'response_sha256' in record:
                    key = model, record['response_sha256']
                    check(key not in self.seen, 'duplicate_response')
                    self.seen.add(key)
                self.receipts[ticket.key] = (ticket, record['prompt'], record['completion'])
            return result
        except Exception as exc:
            error = str(exc) if isinstance(exc, Fault) else type(exc).__name__
            with self.cv:
                self.failed.setdefault(qid, error)
                # Outstanding server work is unknowable after a transport loss. Stop
                # rather than recycling its slot and possibly exceeding capacity.
                if isinstance(exc, (OSError, MemoryError)) or error in ('wrong_echo', 'response_too_large'):
                    self.fatal = error
            raise Fault(error) from exc
        finally:
            with self.cv:
                if admitted:
                    self.inflight[model] -= 1
                self.log(ticket, 'finish', error=error, **record)
                self.cv.notify_all()
