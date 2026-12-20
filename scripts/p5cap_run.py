"""S-cap isolated executor. Only upstream data, writer records and exported decisions from S."""
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.p5cap_prepare import CAP, ROOT, OUT, encode, digest, load, save
from scripts.p5s_panel import inputs
from scripts.p5s_writer import (PROSE, WRITE, COVER, REVIEW, PATCH, SENTENCE, project, grouped,
                                patch, validate, request)
from scripts.p5s_verify import ARMS, admit, render, versions, delta

LIMITS = {'write': 16, 'check': 24}
RUN = CAP / 'run'
SOURCE = {'write': 'write-2', 'check': 'check-3'}
SUPPLEMENT = ('B+', 'C', 'D')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integrity():
    f = OUT / 'frozen.json'
    require(digest(f.read_bytes()) == '370f35f1682bbdfab2c6769e8b68fc0cf60ebf4a6e50c581936c3caaed5beda3', 'S freeze')
    old = load(f)
    # Byte-integrity only; no parsing of judgments, evaluations, or masks.
    require(len(old) == 325 and all(digest((ROOT / p).read_bytes()) == d for p, d in old.items()), 'S drift')
    for line in (ROOT / 'docs/results/p5cap/inputs.sha256').read_text().splitlines():
        h, path = line.split()
        require(digest((ROOT / path).read_bytes()) == h, 'supplement drift')


def command(mode):
    return load(OUT / 'runtime' / SOURCE[mode] / 'start.json')['cmd']


def old_decisions():
    # Metadata contains sentence links only, not reasons or evaluations.
    metadata = [json.loads(x) for x in (OUT / 'sealed/metadata.jsonl').read_bytes().splitlines()]
    index = {(m['question_sha256'], m['arm'], m['stage']): m for m in metadata}
    require(len(index) == len(metadata) == 108, 'metadata cardinality')
    result = []
    for i, row in enumerate(inputs()):
        flat, aliases = project(row)
        require(flat == load(OUT / 'boundary' / f'{i}.json'), 'upstream drift')
        rev = {v: k for k, v in aliases.items()}
        q = digest(row['question'].encode())
        raw = versions(i, row, aliases)
        by_key = {}
        for arm in ARMS:
            key = digest(encode(raw[arm]))
            m = index[q, arm, 'post']
            require(key == m['admission_key'] == index[q, arm, 'raw']['admission_key'], 'version drift')
            post = [dict(text=a['text'], source_ids=[rev[s] for s in a['spans']]) for a in m['sentence_support']]
            require(render(row, post, aliases)['sentence_support'] == m['sentence_support'], 'binding drift')
            require(key not in by_key or by_key[key] == post, 'inconsistent reuse')
            by_key[key] = post
        result.append((row, flat, aliases, raw, by_key))
    return result


def plan():
    integrity()
    schedule = load(CAP / 'schedule.json')
    table = []
    for i, (row, flat, aliases, raw, by_key) in enumerate(old_decisions()):
        rec = schedule[i]
        new = rec['policy'] == 'supplement'
        require(rec['index'] == i and rec['policy'] in ('reuse', 'supplement'), 'schedule')
        prior = OUT / 'write' / str(i) / 'versions.json'
        require(rec['writer_version'] == digest(prior.read_bytes()), 'writer input')
        checklist = load(prior)['checklist']
        require(rec['checklist_digest'] == digest(encode(checklist)), 'plan changed')
        require(new == (len(checklist['requirements']) > 12), 'cap eligibility')
        if new:
            require(not any(raw[k] for k in SUPPLEMENT) and rec['new'] == ['B+', 'C'], 'not a gap')
            plus = flat | checklist
            for label, data in [('B+', plus), ('C', grouped(plus))]:
                require(load(CAP / 'inputs' / str(i) / f'{label}.json') ==
                        dict(system=WRITE, payload=data, schema=PROSE), 'request drift')
        table.append(dict(index=i, question_sha256=digest(row['question'].encode()),
                          fresh=list(SUPPLEMENT) if new else [],
                          reuse=[a for a in ARMS if not new or a not in SUPPLEMENT],
                          old_raw_keys={a: digest(encode(raw[a])) for a in ARMS},
                          old_post_keys={k: digest(encode(v)) for k, v in by_key.items()}))
    require(len(table) == 9 and sum(bool(r['fresh']) for r in table) == 4, 'denominator')
    return dict(rows=table, commands={m: command(m) for m in LIMITS}, limits=LIMITS,
                reserved=dict(write=2048, check=3072), context=32768, gpu=2, concurrency=4,
                seed=0, temperature=0, retries=0)


def lock():
    os.umask(0o077)
    save(CAP / 'reuse.json', plan())
    paths = [CAP / 'reuse.json', CAP / 'schedule.json', *sorted((ROOT / 'scripts').glob('p5cap_*.py')),
             *sorted((ROOT / 'docs/results/p5cap').glob('*')), *sorted((ROOT / 'tests').glob('test_p5cap*.py'))]
    save(CAP / 'prelock.json', {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in paths})
    for path in (CAP / 'reuse.json', CAP / 'prelock.json'):
        path.chmod(0o400)
    print('prelock', digest((CAP / 'prelock.json').read_bytes()))


def locked():
    for k, v in load(CAP / 'prelock.json').items():
        require(digest((ROOT / k).read_bytes()) == v, 'prelock drift')
    cfg = load(CAP / 'reuse.json')
    require(cfg == plan(), 'reuse drift')
    return cfg


class Budget:
    def __init__(self, mode, tokenizer):
        self.mode, self.tokenizer = mode, tokenizer
        self.count = 0
        self.mutex = threading.Lock()

    def __call__(self, mode, folder, tag, system, data, schema):
        require(mode == self.mode and folder.is_relative_to(RUN / mode), 'request scope')
        options = dict(enable_thinking=False) if mode == 'write' else dict(reasoning_effort='low')
        messages = [dict(role='system', content=system), dict(role='user', content=encode(data).decode())]
        reserve = 2048 if mode == 'write' else 3072
        with self.mutex:
            n = len(self.tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                                       return_dict=False, **options))
            permitted = n + reserve <= 32768
            save(folder / 'sizes' / (tag + '.json'), dict(prompt=n, reserve=reserve, permitted=permitted))
            if not permitted:
                return None
            require(self.count < LIMITS[mode], 'budget')
            self.count += 1
        return request(mode, folder, tag, system, data, schema)


def write(i, ask):
    folder = RUN / 'write' / str(i)
    answers = {}
    for arm in ('B+', 'C'):
        spec = load(CAP / 'inputs' / str(i) / f'{arm}.json')
        reply = ask('write', folder, arm, spec['system'], spec['payload'], spec['schema'])
        answers[arm] = (reply or {}).get('sentences') or []
    cards = spec['payload']
    src = load(OUT / 'boundary' / f'{i}.json')['sources']
    draft = answers['C']
    answers['D'] = []
    review = change = None
    status = 'invalid_draft'
    if validate(draft, src):
        review = ask('write', folder, 'coverage', COVER, cards | dict(draft=draft), REVIEW)
        if review and review['action'] in ('insert', 'replace'):
            change = ask('write', folder, 'patch', WRITE + '\n' + PATCH,
                         cards | dict(draft=draft, edit=review), SENTENCE)
        answers['D'], status = patch(draft, review, change, src)
    save(folder / 'versions.json', dict(answers=answers, review=review, proposal=change,
                                         status=status, change=delta(draft, answers['D'])))


def check(i, baseline, ask):
    row, flat, aliases, _, old = baseline
    answers = load(RUN / 'write' / str(i) / 'versions.json')['answers']
    unique = {digest(encode(a)): a for a in answers.values()}
    folder = RUN / 'check' / str(i)
    for key in sorted(unique):
        if key in old:
            continue
        dest = folder / key
        result = admit(row, aliases, flat['sources'], unique[key], dest, ask)
        save(dest / 'result.json', result)
        save(dest / 'delivery.json', dict(raw_key=key, post=result['post']))
    save(folder / 'index.json', {a: dict(key=digest(encode(v)), reused=digest(encode(v)) in old)
                                 for a, v in answers.items()})


def execute(mode, cfg, tokenizer):
    ask = Budget(mode, tokenizer)
    active = [r['index'] for r in cfg['rows'] if r['fresh']]
    if mode == 'check':
        old = old_decisions()
    with ThreadPoolExecutor(max_workers=cfg['concurrency']) as pool:
        jobs = [pool.submit(write, i, ask) if mode == 'write' else pool.submit(check, i, old[i], ask) for i in active]
        for job in jobs:
            job.result()
    save(RUN / mode / 'done.json', dict(calls=ask.count, limit=LIMITS[mode]))
