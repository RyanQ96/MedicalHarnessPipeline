"""Read only pinned Dev A generation inputs. No old model services, votes or runners."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from medharness import _writer_contract as protocol, export
from medharness._writer_contract import require
from medharness.pipeline import State
from .outcome_bridge import _unique


HOME = Path.home()
REPORTS = HOME / 'MedicalHarnessReports'
P1 = REPORTS / 'wt-preserve-p1-127b17f6/data/p1_writer/devA'
UP = REPORTS / 'wt-preserve-writer-127b17f6/data/preserve/devA'
MODELS = HOME / 'MedHarnessCompute/a100-models'
RESULTS = 'aa2667d01f02c8848e28a7e2a7f1587dbc4b7f1d9ca1e3066364351dafeb3cb3'
ORIGINAL = 'dd663d10108e0baa5ce05bab61cd22fcd222a7afd299a271453c593d37662c4e'
QUESTIONS = 'bb9c1a88473a29b1b9670a3489befcf8dd5331b160ef69c8fa7931416de5801b'
MANIFESTS = {
    'qwen': (protocol.QWEN, '7e430ba6ebfbec48d2a32df698acc25bba1db17dd29ee872565e7c2fa5accc44'),
    'gpt': (protocol.GPT, 'c07df622e60a00dbb1045d43a842c6ef696bb80d6af75788a546704f8cabda7d'),
}


def digest(raw):
    return sha256(raw).hexdigest()


def checked(path, expected):
    require(path.resolve(strict=True) == path and path.is_file(), 'indirect input')
    raw = path.read_bytes()
    require(digest(raw) == expected, 'source digest mismatch')
    return raw


def parse(raw):
    return json.loads(raw, object_pairs_hook=_unique)


def manifests():
    models = {}
    for role, (model, pin) in MANIFESTS.items():
        m = parse(checked(MODELS / f'{role}.manifest.json', pin))
        require(m['model'] == model and m['revision'] is None, 'wrong model source')
        models[role] = dict(model=model, source=m['source'], revision=None, manifest_sha256=pin)
    return models


def shared_write(i, results):
    folder = P1 / 'items' / str(i)
    record = results['records'][str(i)]
    # results.lock embeds the item record, not the item file hash. Reconstruct its exact seal.
    item = dict(plan=results['plan'], record=record)
    pin = digest((protocol.line(item) + '\n').encode())
    checked(folder / 'item.lock', pin)
    generation = parse(checked(folder / 'generation.lock', record['generation']))
    label = f'{i}.shared.write'
    entry = record['calls'][label]
    require(record['version'] == 'P1' and generation[label] == entry and entry['error'] is None,
            'inconsistent shared generation')
    request = checked(folder / 'calls' / (label + '.request'), entry['request'])
    response = checked(folder / 'calls' / (label + '.json'), entry['response'])
    meta = parse(response)['meta']
    require(all(meta[k] == entry[k] for k in ('prompt', 'completion')), 'shared usage drift')
    return (request, response), dict(item=pin, generation=record['generation'],
                                     request=entry['request'], receipt=entry['response'])


@dataclass(frozen=True)
class Item:
    index: int
    state: State
    shared: tuple
    source: dict
    rendering: tuple


def load():
    results = parse(checked(P1 / 'results.lock', RESULTS))
    require(results['version'] == 'P1' and set(results['records']) == set('123456'), 'not Dev A')
    files = parse(checked(UP / 'original.lock', ORIGINAL))
    questions = checked(UP / 'questions.jsonl', QUESTIONS).splitlines()

    def original(name):
        return parse(checked(UP / 'original' / name, files[name]))

    manifest = original('run/manifest.json')
    cfg = manifest['config']
    require(len(questions) == manifest['n'] == 6 and manifest['errors'] == 0
            and not cfg.get('full_writer', {}).get('enabled'), 'not original upstream')
    rendering = (cfg['team_id'], cfg['submission_id'], cfg.get('export', {}).get('citation_field', 'record_id'))
    items, rows, seen = [], [], set()
    for i, line in enumerate(questions, 1):
        q = parse(line)
        qid = q['info_need_id']
        require(qid and Path(qid).name == qid and qid not in seen, 'invalid ordinal')
        seen.add(qid)
        name = f'run/traces/{qid}.json'
        trace = original(name)
        # No upstream events, old verification decisions, plans or reference answers in the runner.
        state = State(**{k: trace[k] for k in ('qid', 'question', 'answer', 'evidence', 'docs', 'spans')})
        require(state.qid == qid and state.question == q['info_need'] and not export.verbatim_issues(state),
                'upstream mismatch')
        row = export.render(state, *rendering)
        rows.append((json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n').encode())
        shared, source = shared_write(i, results)
        source.update(trace=files[name], original_export=digest(rows[-1]))
        items.append(Item(i, state, shared, source, rendering))
    require(digest(b''.join(rows)) == files['run/answers.jsonl'], 'upstream export drift')
    return items, dict(results=RESULTS, plan=results['plan'], original=ORIGINAL, questions=QUESTIONS,
                       models=manifests())
