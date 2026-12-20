"""Paired B0/B1 delivery on one fully completed upstream run. No dispatch by default."""
import argparse
from collections import Counter
from dataclasses import fields
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
from time import monotonic, time
from types import SimpleNamespace
from unittest.mock import patch

from jsonschema import Draft202012Validator
import psutil
from tokenizers import Tokenizer

from medharness import export, full_writer as writer
from medharness.cli import load_config
from medharness.pipeline import State
from scripts import p6_service as supervisor
from scripts.p5_blind import line, load, require, seal, signature, unique, write
from scripts.p5m_serve import CACHE, GPT, QWEN, REVISIONS
from scripts.p5m_settings import parse

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT/'docs/results/writer_delivery'
OUT = ROOT/'data/writer_delivery'
PORTS = {QWEN: 32721, GPT: 32722}
ORDERS = {'B0': 'original', 'B1': 'claim_boundary'}
P = writer.protocol


def digest(f):
    require(f.is_file() and not f.is_symlink(), 'Missing regular file')
    with f.open('rb') as src:
        return __import__('hashlib').file_digest(src, 'sha256').hexdigest()


def config(label):
    return dict(enabled=True, order='uses_first', revision=ORDERS[label])


def schedule(i):
    return ('B0', 'B1') if i % 2 else ('B1', 'B0')


def fixed_inputs(source, lock):
    """Strictly verify archive, scope, final state, final export and active base configuration."""
    require(digest(source/'original.lock') == lock, 'Original lock mismatch')
    frozen = load(source/'original.lock')
    original = source/'original'
    for name, value in frozen.items():
        path = original/name
        require(path.resolve().is_relative_to(original.resolve()) and digest(path) == value, 'Input drift')
    require({'closed.json', 'cli_done.json', 'run/answers.jsonl', 'run/manifest.json',
             'run/errors.jsonl'} <= frozen.keys() and 'failure.json' not in frozen, 'Unfinished run')
    run = original/'run'
    manifest = load(run/'manifest.json')
    cfg = load_config(ROOT/'configs/w15_recheck.toml')
    require(signature(cfg) == '5de175be42e770007b9799cee10be552e49ca172f4893763a6d41a53d7979d79', 'Baseline')
    cfg['llm']['base_url'] = 'http://127.0.0.1:32571'
    cfg['verifier']['base_url'] = 'http://127.0.0.1:32572'
    require(manifest['git']['commit'] == 'ced3a33dd861ec924f530067981a51ee8e7f9906'
            and manifest['plans_from'] is None and manifest['n'] == 6 and manifest['config'] == cfg,
            'Changed effective control')
    panel = load(ROOT/'docs/results/p7/panel.json')['panel']
    ids = load(PAPER/'original.json')['cases']
    failures = [x['qid'] for x in map(json.loads, (run/'errors.jsonl').read_bytes().splitlines())]
    require(len(failures) == len(set(failures)) == manifest['errors'] and
            set(failures) <= {x['qid'] for x in ids}, 'Bad errors')
    items = []
    for q, row, baseline in zip(panel, ids, map(json.loads,(run/'answers.jsonl').read_bytes().splitlines()), strict=True):
        key = row['qid']
        text = baseline['metadata']['info_need']
        require(baseline['metadata']['info_need_id'] == key and sha256(text.encode()).hexdigest() == q['question_sha256'],
                'Question changed')
        if key in failures:
            require(baseline == export.empty_row(key, text, cfg['team_id'], cfg['submission_id']), 'Nonempty failure')
            state = None
        else:
            filename = f'run/traces/{key}.json'
            require(filename in frozen, 'Unfrozen state')
            data = load(original/filename)
            state = State(**{f.name: data[f.name] for f in fields(State)})
            require(state.qid == key and state.question == text and state.events[0]['stage'] == 'plan'
                    and not state.events[0].get('replay'), 'Wrong upstream state')
            require(render(state, cfg) == baseline and not export.verbatim_issues(state), 'Original export mismatch')
        items.append((state, baseline))
    require(len(items) == 6, 'Fixed denominator')
    return items, cfg


def render(state, cfg):
    return export.render(state, cfg['team_id'], cfg['submission_id'], cfg['export']['citation_field'])


def writers(state):
    if state is None:
        return {}
    payload, _, _ = writer.project(state)
    if not payload['cards']:
        return {}
    requests = {key: P.wire('write', writer.instruction(config(key)), payload, P.schema(payload, 'B'))
                for key in ORDERS}
    old = json.loads(requests['B0'])
    old['messages'][0]['content'] += writer.CLAIM_BOUNDARY
    require(requests['B0'] != requests['B1'] and json.dumps(old, ensure_ascii=False,
            separators=(',', ':')).encode() == requests['B1'], 'Only Writer instruction can vary')
    return requests


def stamp(lock, items):
    inputs = {}
    for i, (state, base) in enumerate(items, 1):
        bodies = writers(state)
        for arm in schedule(i):
            if arm in bodies:
                inputs[f'{i}.{arm}.write'] = sha256(bodies[arm]).hexdigest()
    return dict(original=lock, answers=[signature(base) for _, base in items], requests=inputs,
                versions=ORDERS, ceiling=36, completion=98304, code=digest(PAPER/'execution.sha256'))


def plan(source, lock, create=False):
    for entry in (PAPER/'execution.sha256').read_text().splitlines():
        expected, key = entry.split()
        require(digest(ROOT/key) == expected, 'Source drift: '+key)
    items, cfg = fixed_inputs(source, lock)
    seal(OUT/'plan.json', stamp(lock, items), not create)
    return items, cfg


def call_body(tag, raw):
    body = json.loads(raw, object_pairs_hook=unique)
    model = QWEN if tag == 'write' else GPT
    require(body['model'] == model and body['max_tokens'] == P.CAP[tag], 'Wrong role')
    if tag != 'write':
        prompt, schema = {'local': (P.ATOM, P.LOCAL), 'whole': (P.WHOLE, P.GLOBAL)}[tag]
        data = json.loads(body['messages'][1]['content'], object_pairs_hook=unique)
        require(P.wire(tag, prompt, data, schema) == raw, 'Admission changed')
    return body


def send(owner, tokenizer, label, raw, body):
    # The new completion operation shares Qwen's existing no-thinking transport.
    # Its request bytes are separately pinned in the supplemental plan.
    model, tag = body['model'], label.split('.')[-1]
    if tag == 'complete':
        tag = 'write'
    pid, port = owner
    require(port == PORTS[model] and any(c.status == 'LISTEN' and c.laddr == ('127.0.0.1', port)
            for c in psutil.Process(pid).net_connections(kind='tcp')), 'Not our model service')
    length = sum(len(tokenizer.encode(m['content'], add_special_tokens=False).ids) for m in body['messages'])
    start = monotonic()
    value = None
    status = None
    if length + 2048 + body['max_tokens'] > 32768:
        meta = dict(ok=False, error='context_limit')
    else:
        conn = HTTPConnection('127.0.0.1', port, timeout=300)
        try:
            conn.request('POST', '/v1/chat/completions', raw, {'Content-Type': 'application/json'})
            response = conn.getresponse()
            status = response.status
            if status != 200:
                meta = dict(ok=False, error='http_status')
            else:
                reply = json.loads(response.read(), object_pairs_hook=unique)
                value, meta = parse(reply, 'qwen_off' if tag == 'write' else 'gpt_low',
                                    max_tokens=body['max_tokens'], admission=tag != 'write')
                if value is not None and not Draft202012Validator(body['response_format']['json_schema']['schema']).is_valid(value):
                    value = None
                    meta.update(ok=False, error='schema')
        except InterruptedError:
            raise
        except (OSError, HTTPException, TypeError, ValueError, KeyError, AttributeError) as exc:
            value, meta = None, dict(ok=False, error=type(exc).__name__)
        finally:
            conn.close()
    meta.update(model=model, elapsed=monotonic()-start, http_status=status, message_tokens=length)
    return dict(meta=meta, value=value)


class Calls:
    """One file triplet per physical attempt. A replay never touches the network."""
    def __init__(self, root, locked):
        self.root, self.locked = root, locked
        self.seen = {}
        self.cap = 0

    def apply(self, label, raw, submit=None):
        tag = label.split('.')[-1]
        body = call_body('write' if tag == 'complete' else tag, raw)
        digest_raw = sha256(raw).hexdigest()
        if tag in ('write', 'complete'):
            require(self.locked['requests'][label] == digest_raw, 'Changed Writer request')
        require(label not in self.seen and len(self.seen) < 36, 'Duplicate or surplus attempt')
        self.cap += body['max_tokens']
        require(self.cap <= 98304, 'Budget')
        request, start, result = [self.root/(label+ext) for ext in ('.request','.start','.json')]
        if submit is not None:
            require(not any(p.exists() for p in (request,start,result)), 'Prior attempt')
            write(request, raw)
            seal(start, dict(label=label, digest=digest_raw, start=time()))
            record = submit(label, raw, body)
            write(result, json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode())
        require(request.read_bytes() == raw and load(start)['digest'] == digest_raw and
                load(start)['label'] == label, 'Attempt mismatch')
        record = load(result)
        m = record['meta']
        require(m['model'] == body['model'] and m['ok'] == (record['value'] is not None), 'Broken response')
        self.seen[label] = dict(request=digest_raw, response=digest(result), start=digest(start),
                                prompt=m.get('prompt'), completion=m.get('completion'), error=m.get('error'))
        return dict(finish=m['finish'] if m['ok'] else m['error'], value=record['value'],
                    prompt=m.get('prompt'), completion=m.get('completion'))


def deliver(i, arm, original, base, cfg, ledger, submit=None):
    """Continue the original state, never regenerate it. Original and both arms keep the same source text."""
    if original is None:
        return dict(delivered=base, bindings=[], outcome=dict(reason='upstream_failed', fallback=True,
                    attempts=0, candidate=[], admitted=[]), events=[])
    state = State(qid=original.qid, question=original.question, docs=original.docs, spans=original.spans,
                  evidence=list(original.evidence), answer=list(original.answer))
    # Keep the original trace immutable. These are only the additional Writer events.
    failure = []
    def backend(tag, raw):
        try:
            return ledger.apply(f'{i}.{arm}.{tag}', raw, None if tag == 'write' else submit)
        except Exception as e:
            failure.append(e)
            raise
    harness = SimpleNamespace(cfg=dict(cfg, full_writer=config(arm)))
    writer.deliver(harness, state, backend=backend)
    if failure:
        raise failure[0]
    last = state.events[-1]
    require(last['stage']=='full_writer' and last['original']==original.answer
            and last['prior_evidence']==original.evidence, 'Changed comparator')
    rendered = render(state, cfg)
    if last['fallback']:
        require(rendered == base and state.evidence==original.evidence, 'Non-atomic fallback')
    else:
        require(last['admitted'] == state.answer and not export.verbatim_issues(state), 'Unbound output')
    events = [{k:v for k,v in e.items() if k not in ('seconds','usage')} for e in state.events[:-1]]
    require(last['attempts']==len(events)<=3, 'Unaccounted attempt')
    return dict(delivered=rendered, bindings=state.answer, outcome={k:v for k,v in last.items()
                if k not in ('seconds','elapsed','usage')}, events=events)


def writer_pass(items, ledger, submit=None):
    for i,(state,_) in enumerate(items,1):
        bodies = writers(state)
        for arm in schedule(i):
            if arm in bodies:
                ledger.apply(f'{i}.{arm}.write', bodies[arm], submit)
    require(list(ledger.seen) == [f'{i}.{a}.write' for i,(s,_) in enumerate(items,1)
                                 for a in schedule(i) if f'{i}.{a}.write' in ledger.locked['requests']], 'Writer order')


def admissions(items, cfg, ledger, submit=None):
    outputs = []
    for i,(s,baseline) in enumerate(items,1):
        require(signature(baseline)==ledger.locked['answers'][i-1], 'Original drift')
        arms = {arm:deliver(i, arm, s, baseline, cfg, ledger, submit) for arm in reversed(schedule(i))}
        outputs.append(dict(original=baseline, bindings=s.answer if s else [], candidates=arms))
    return outputs


def serve(model, number, job):
    tokenizer = Tokenizer.from_file(str(CACHE/('models--'+model.replace('/','--'))/'snapshots'/REVISIONS[model]/'tokenizer.json'))
    with patch.object(supervisor, 'BASE', OUT/'service'), patch.object(supervisor,'PORTS',PORTS), \
            patch.object(supervisor, 'STAGES', (QWEN, GPT)), supervisor.serving(model, number) as owner:
        def request(label, raw, body):
            require(body['model']==model, 'Wrong lifetime')
            return send(owner,tokenizer,label,raw,body)
        return job(request)


def execute(items, cfg, live=False):
    locked = load(OUT/'plan.json')
    if live:
        require(not any((OUT/f).exists() for f in ('calls','service','start.lock','results.lock','outputs','writers.lock')),
                'Not a fresh run')
        seal(OUT/'start.lock',dict(start=time(),plan=digest(OUT/'plan.json')))
        ledger = Calls(OUT/'calls',locked)
        serve(QWEN,1,lambda submit:writer_pass(items,ledger,submit))
        seal(OUT/'writers.lock',ledger.seen)
    require(load(OUT/'start.lock')['plan']==digest(OUT/'plan.json'), 'Plan changed')
    earlier = Calls(OUT/'calls',locked)
    writer_pass(items,earlier)
    seal(OUT/'writers.lock',earlier.seen,True)
    if live:
        actual = serve(GPT,2,lambda submit:admissions(items,cfg,Calls(OUT/'calls',locked),submit))
        seal(OUT/'closed.json',dict(end=time()))
    replay = Calls(OUT/'calls',locked)
    outputs = admissions(items,cfg,replay)
    if live:
        require(actual==outputs, 'Delivery replay mismatch')
    for i,out in enumerate(outputs,1):
        seal(OUT/f'outputs/{i}.json',out,not live)
    sequence = list(earlier.seen)+[label for label in replay.seen if not label.endswith('.write')]
    require(len(sequence)==len(replay.seen) and set(sequence)==set(replay.seen), 'Unmatched replay')
    require({p.name for p in (OUT/'calls').iterdir()} == {x+'.'+ext for x in sequence
            for ext in ('request','start','json')}, 'Unexpected attempts')
    require([load(OUT/'calls'/(x+'.start'))['start'] for x in sequence] ==
            sorted(load(OUT/'calls'/(x+'.start'))['start'] for x in sequence), 'Wrong order')
    files = ['start.lock','closed.json','plan.json','writers.lock']+[f'outputs/{i}.json' for i in range(1,7)]
    seal(OUT/'results.lock', dict(files={f:digest(OUT/f) for f in files}, calls=replay.seen,
            order=sequence,reserved=replay.cap), not live)
    print('Sealed outputs: 6. Physical attempts:', len(sequence), 'Lock:', digest(OUT/'results.lock'))


def main():
    os.umask(0o077)
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('mode',choices=('prepare','check','dispatch','replay'))
    cli.add_argument('--source',required=True,type=Path)
    cli.add_argument('--lock',required=True)
    cli.add_argument('--plan-sha')
    args=cli.parse_args()
    items,cfg=plan(args.source,args.lock,create=args.mode=='prepare')
    print('Input verified:',digest(OUT/'plan.json'))
    if args.mode in ('dispatch','replay'):
        require(args.plan_sha==digest(OUT/'plan.json'), 'Explicit plan digest required')
        execute(items,cfg,args.mode=='dispatch')


if __name__=='__main__':
    main()
