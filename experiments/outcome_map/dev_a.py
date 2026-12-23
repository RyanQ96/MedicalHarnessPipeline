"""Fixed Dev A P1 comparison. CLI is read-only and stops before transport.

A separate supervisor owns service identity, locks and new permission. After reviewing
preflight(), it may call execute(name, expected_plan=sha, authorize=guard). guard(info)
must return exactly True before EACH localhost POST. Never resume a started directory.
"""
from copy import deepcopy
import json
import os
from os import uname
from pathlib import Path
import re
from time import monotonic, time
from types import SimpleNamespace

from medharness import _writer_contract as protocol, export, full_writer
from medharness._writer_contract import require
from . import dev_a_inputs as inputs
from .dev_a_inputs import digest, parse


ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / 'runs'
STEPS = ('rewrite', 'complete', 'local', 'whole')
LIMITS = (2048, 2048, 3072, 3072)
PORTS = {'qwen': 32331, 'gpt': 32332}
MAX_POSTS, MAX_TOKENS = 48, 122880
OPTIONS = dict(enabled=True, order='uses_first', revision='preserve_explicit')
CODE = ('medharness/_writer_contract.py', 'medharness/full_writer.py', 'medharness/export.py',
        'medharness/grounding.py', 'medharness/comparison_completion.py', 'medharness/pipeline.py',
        *(f'experiments/outcome_map/{f}.py' for f in ('outcome_bridge', 'p1_rewrite', 'dev_a_inputs', 'dev_a')))


def encode(value):
    # Do not sort ordered schema, map or sentence fields.
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n').encode()


def seal(path, value):
    raw = encode(value)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    directory = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    return digest(raw)


def deliver(item, arm, backend):
    state = deepcopy(item.state)
    config = dict(full_writer=dict(OPTIONS, outcome_map=arm))
    full_writer.deliver(SimpleNamespace(cfg=config), state, backend=backend, shared_write=item.shared)
    return state


class _Boundary(Exception):
    pass


def projection(item, arm):
    def stop(tag, raw):
        if tag != 'rewrite':
            raise AssertionError('unexpected first operation')
        raise _Boundary(raw)

    try:
        deliver(item, arm, stop)
    except _Boundary as stop_before_transport:
        return stop_before_transport.args[0]
    raise RuntimeError('shared write failed before projection')


def _prepare():
    items, source = inputs.load()
    require([item.index for item in items] == list(range(1, 7)), 'six ordered inputs required')
    jobs = []
    for item in items:
        order = ('direct', 'map') if item.index % 2 else ('map', 'direct')
        users = []
        for arm in order:
            raw = projection(item, arm)
            user = parse(raw)['messages'][1]['content']
            users.append(user)
            case, = parse(user)['cases']
            original = parse(item.shared[1])['value']['sentences']
            active = {key for s in original for key in s['uses']}
            require(encode(case['draft']) == encode(original) and case['question'] == item.state.question
                    and {c['id'] for c in case['cards']} == active, 'projection drift')
            jobs.append(dict(index=item.index, arm=arm, active=len(active), source=item.source,
                             user=digest(user.encode()), rewrite=digest(raw)))
        require(users[0] == users[1], 'arm input drift')
    code = {name: digest((ROOT / name).read_bytes()) for name in CODE}
    plan = dict(version='devA-outcome-2', code=code, source=source, options=OPTIONS, jobs=jobs,
                ports=PORTS, steps=STEPS, limits=LIMITS, max_posts=MAX_POSTS, max_tokens=MAX_TOKENS)
    return plan, items


def preflight():
    plan, _ = _prepare()
    return digest(encode(plan)), plan


def public_value(tag, value):
    # Called only after the actual Writer decoder/schema has accepted the reply.
    if tag == 'rewrite':
        return parse(value)
    if tag == 'complete':
        return value
    if tag == 'local':
        return dict(sentences=[{k: v for k, v in vote.items() if k in ('index', 'supported')}
                               for vote in value['sentences']])
    return {k: v for k, v in value.items() if k in ('reject', 'residual_safe')}


class Ledger:
    def __init__(self, folder, plan_sha, authorize):
        self.folder, self.plan_sha, self.authorize = folder, plan_sha, authorize
        self.start = monotonic()
        self.posts = self.reserved = self.prompt = self.completion = self.unknown = 0
        self.records = {}

    def totals(self):
        return dict(posts=self.posts, reserved=self.reserved, prompt=self.prompt, completion=self.completion,
                    unknown_usage=self.unknown, seconds=round(monotonic() - self.start, 6))

    def run(self, item, job):
        arm = job['arm']
        key = f'{item.index}.{arm}'
        calls, values = [], []
        start = monotonic()

        def send(tag, raw):
            n = len(calls)
            require(n < len(STEPS) and tag == STEPS[n] and (n != 0 or digest(raw) == job['rewrite']),
                    'unexpected operation')
            role, model, service = (('write', protocol.QWEN, 'qwen') if n < 2 else (tag, protocol.GPT, 'gpt'))
            body = parse(raw)
            cap = LIMITS[n]
            require(body['model'] == model and body['max_tokens'] == cap
                    and self.posts < MAX_POSTS and self.reserved + cap <= MAX_TOKENS, 'model or budget')
            port = PORTS[service]
            info = dict(plan=self.plan_sha, run=self.folder.name, ordinal=self.posts + 1, job=key, tag=tag,
                        model=model, port=port, request=digest(raw), reserved=cap)
            require(self.authorize(dict(info)) is True, 'dispatch not authorized')
            # A lost response consumes the reservation. No retry, replacement or resume.
            attempt = seal(self.folder / f'{key}.{tag}.start', dict(info, at=time()))
            self.posts += 1
            self.reserved += cap
            self.unknown += 1
            call = dict(info, start=attempt)
            calls.append(call)
            cfg = {'llm' if n < 2 else 'verifier': dict(model=model, base_url=f'http://127.0.0.1:{port}')}
            meta = {}
            t0 = monotonic()
            try:
                reply = full_writer._local(cfg, role, raw, raw_content=tag == 'rewrite', transport_meta=meta)
                p, c = reply['prompt'], reply['completion']
                if type(p) is int and type(c) is int and p > 0 and c >= 0:
                    self.prompt += p
                    self.completion += c
                    self.unknown -= 1
                    call.update(prompt=p, completion=c)
                call['stopped'] = reply['finish'] == 'stop'
                values.append(reply['value'])
                return reply
            except Exception as exc:
                if isinstance(exc, TimeoutError):
                    call['category'] = 'timeout'
                elif isinstance(exc, (OSError, full_writer.HTTPException)):
                    call['category'] = 'transport'
                else:
                    call['category'] = 'invalid_response'
                raise
            finally:
                status = meta.get('http_status')
                if type(status) is int and 100 <= status <= 599:
                    call['http_status'] = status
                    if status != 200:
                        call['category'] = 'http_error'
                call['seconds'] = round(monotonic() - t0, 6)
                # Commit metering before any next request; never journal unvalidated model content.
                call['meter'] = seal(self.folder / f'{key}.{tag}.meter', call)

        state = deliver(item, arm, send)
        event = state.events[-1]
        for n, call in enumerate(calls):
            logged = state.events[n]
            require(logged['request_sha256'] == call['request'], 'event mismatch')
            call['valid'] = logged['valid']
            if logged['valid']:
                call['public'] = public_value(call['tag'], values[n])
            else:
                call.setdefault('category', 'unfinished' if call.get('stopped') is False else 'validation')
        candidate = event['candidate']
        indices = event.get('final_indices', [])
        filtered = [candidate[i - 1] for i in indices]
        fallback = event['fallback']
        rendered = export.render(state, *item.rendering)
        status = event.get('status')
        failure = (len(calls) != event['attempts'] or not all(c['valid'] for c in calls)
                   or event['reason'] not in ('delivered', 'rewrite_not_admitted')
                   or status not in ('global_checked', 'local_checked', 'no_valid_input', 'residual_unresolved'))
        if status == 'residual_unresolved':
            # An explicit veto is data; a malformed set of rejected indices is a failed run.
            reject = calls[-1]['public']['reject']
            failure |= len(set(reject)) != len(reject) or not set(reject) <= set(event['kept'])
        if fallback:
            require(not event['admitted'] and state.answer == item.state.answer
                    and state.evidence == item.state.evidence
                    and rendered == export.render(item.state, *item.rendering), 'fallback drift')
        else:
            require(not failure and len(calls) == 4 and status == 'global_checked'
                    and candidate == filtered == event['admitted'] == state.answer
                    and state.answer and not export.verbatim_issues(state), 'unsafe export')
        # A normal negative vote is a measured fallback, not a successful candidate or a transport failure.
        outcome = 'failed' if failure else 'fallback' if fallback else 'admitted'
        detail = {k: event[k] for k in ('reason', 'status', 'flags', 'kept', 'final_indices', 'first_draft',
                                        'uses', 'aliases', 'pre_complete_diagnostics') if k in event}
        record = dict(job=job, calls=calls, outcome=outcome, detail=detail, candidate=candidate,
                      filtered=filtered, admitted=event['admitted'], fallback=fallback, export=rendered,
                      seconds=round(monotonic() - start, 6))
        self.records[key] = seal(self.folder / f'{key}.json', record)
        require(not failure, 'execution failure')


def execute(name, *, expected_plan, authorize=None):
    """Supervisor only. A fresh name below runs/, reviewed plan and per-call guard are mandatory."""
    require(uname().nodename == 'devvm24554.rva0.facebook.com', 'wrong execution host')
    require(callable(authorize) and re.fullmatch(r'outcome-devA-[a-zA-Z0-9_-]{1,64}', name), 'closed')
    plan, items = _prepare()
    require(digest(encode(plan)) == expected_plan and RUNS.resolve(strict=True) == RUNS, 'plan or path drift')
    folder = RUNS / name
    folder.mkdir(mode=0o700, exist_ok=False)
    require(seal(folder / 'plan.json', plan) == expected_plan, 'plan drift')
    book = Ledger(folder, expected_plan, authorize)
    seal(folder / 'start.lock', dict(plan=expected_plan, at=time()))
    try:
        for job in plan['jobs']:
            book.run(items[job['index'] - 1], job)
        require(len(book.records) == 12, 'incomplete')
        return seal(folder / 'results.lock', dict(plan=expected_plan, records=book.records, totals=book.totals()))
    except BaseException:
        seal(folder / 'failure.lock', dict(plan=expected_plan, records=book.records, totals=book.totals()))
        raise RuntimeError('run stopped; inspect private ledger, do not retry') from None


if __name__ == '__main__':
    import argparse
    argparse.ArgumentParser(description='Offline Dev A preflight only; no arguments or live mode.').parse_args()
    sha, checked_plan = preflight()
    print('offline; POST=0; plan_sha256=' + sha)
    for entry in checked_plan['jobs']:
        print(entry['index'], entry['arm'], entry['active'], entry['rewrite'])
