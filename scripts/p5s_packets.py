"""Blind packets with independent orders, independent IDs, and sealed paired results."""
from collections import Counter
import os
import secrets

from scripts.p5s_verify import ARMS, OUT, encode, digest, load, save, inputs, project, delta, render, versions


def visible(answer, sources):
    from scripts.p5s_writer import validate
    if not validate(answer, sources):
        return dict(sentences=[], sources={})
    remap = {}
    sentences, attached = [], {}
    for a in answer:
        refs = []
        for key in a['source_ids']:
            alias = remap.setdefault(key, f'E{len(remap)+1}')
            refs.append(alias)
            attached[alias] = {k: sources[key][k] for k in ('record_id', 'title', 'year', 'text')}
        sentences.append(dict(text=a['text'], source_ids=refs))
    return dict(sentences=sentences, sources=attached)


def item(question, pairs, sources, rng):
    answers, arms, lookup = [], {}, {}
    for name, raw in pairs.items():
        view = visible(raw, sources)
        key = encode(view)
        if key not in lookup:
            lookup[key] = secrets.token_hex(8)
            answers.append(dict(answer_id=lookup[key], **view))
        arms[name] = lookup[key]
    rng.shuffle(answers)
    packet = dict(item_id=secrets.token_hex(8), question=question, answers=answers)
    mapping = dict(question_sha256=digest(question.encode()), arms=arms)
    return packet, mapping


def audit(packet, private, questions):
    if len(packet) != len(questions) or {q['question'] for q in packet} != set(questions):
        raise ValueError('incomplete questions')
    mappings = {m['question_sha256']: m['arms'] for m in private}
    ids = set()
    for q in packet:
        if set(q) != {'item_id', 'question', 'answers'}:
            raise ValueError('packet schema')
        pairs, src = questions[q['question']]
        arms = mappings[digest(q['question'].encode())]
        by_id = {a['answer_id']: {k: v for k, v in a.items() if k != 'answer_id'} for a in q['answers']}
        if set(arms) != set(pairs) or set(by_id) != set(arms.values()):
            raise ValueError('incomplete mapping')
        if len(set(map(encode, by_id.values()))) != len(q['answers']):
            raise ValueError('duplicate visible answer')
        if {q['item_id'], *by_id} & ids:
            raise ValueError('id collision')
        ids.update([q['item_id'], *by_id])
        for name, answer in pairs.items():
            if visible(answer, src) != by_id[arms[name]]:
                raise ValueError('visible round trip')
    return ids


def lines(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:
        for x in items:
            f.write(encode(x) + b'\n')


def prepare_results():
    questions = {}
    rows, output, metadata = [], [], []
    for i, row in enumerate(inputs()):
        flat, aliases = project(row)
        root = OUT / 'check' / str(i)
        keys = load(root / 'map.json')
        draft = load(OUT / 'write' / str(i) / 'versions.json')
        raw = versions(i, row, aliases)
        qsha = digest(row['question'].encode())
        pairs, metrics = {}, {}
        for arm in ARMS:
            data = load(root / keys[arm] / 'admission.json')
            if data['raw'] != raw[arm] or digest(encode(raw[arm])) != keys[arm]:
                raise ValueError('version drift')
            for stage in ('raw', 'post'):
                label = arm if stage == 'raw' else arm + '_post'
                pairs[label] = data[stage]
                exported = data[stage + '_export']
                if exported != render(row, pairs[label], aliases):
                    raise ValueError('render drift')
                ident = dict(question_sha256=qsha, arm=arm, stage=stage)
                delivered = exported if exported is not None else render(row, [], aliases)
                output.append(dict(**ident, output=delivered['rendered']))
                metadata.append(dict(**ident, admission_key=keys[arm],
                                     sentence_support=delivered['sentence_support'],
                                     valid_binding=exported is not None, empty=not delivered['sentence_support'],
                                     n_sentences=len(delivered['sentence_support']),
                                     original_length=len(pairs[label]), source_map=aliases))
            metrics[arm] = dict(change=data['change'], empty_raw=data['empty'], empty_post=not data['post'],
                                structural=Counter(f for flags in data['flags'] for f in flags),
                                over_limit=data['over_limit'], status=data['status'],
                                renderable_raw=data['raw_export'] is not None,
                                draft_sentences=len(raw[arm]), local_survivors=len(data['kept']),
                                post_sentences=len(data['post']))
        questions[row['question']] = (pairs, flat['sources'])
        rows.append(dict(question_sha256=qsha, by_arm=metrics, edit_status=draft['meta']['status'],
                         checklist_size=len((draft['checklist'] or {}).get('requirements', [])),
                         revision_change=delta(raw['C'], raw['D']),
                         paired_post_change=delta(pairs['C_post'], pairs['D_post'])))
    return questions, rows, output, metadata


def blind(questions):
    rng = secrets.SystemRandom()
    all_ids = set()
    for side in ['r1', 'r2']:
        packets, mappings = [], []
        for question, (pairs, sources) in questions.items():
            packet, mapping = item(question, pairs, sources, rng)
            packets.append(packet)
            mappings.append(mapping)
        rng.shuffle(packets)
        rng.shuffle(mappings)
        ids = audit(packets, mappings, questions)
        if ids & all_ids:
            raise ValueError('shared identifiers')
        all_ids.update(ids)
        lines(OUT / 'readers' / f'{side}.jsonl', packets)
        lines(OUT / 'sealed' / f'{side}.mapping.jsonl', mappings)
        save(OUT / 'sealed' / f'{side}.key.json',
             {p['item_id']: digest(p['question'].encode()) for p in packets})


def run():
    os.umask(0o077)
    questions, rows, output, metadata = prepare_results()
    if len(rows) != 9 or len(metadata) != len(output) or len(output) != 108:
        raise ValueError('denominator drift')
    lines(OUT / 'sealed' / 'paired.jsonl', rows)
    lines(OUT / 'sealed' / 'evaluables.jsonl', output)
    lines(OUT / 'sealed' / 'metadata.jsonl', metadata)
    blind(questions)


if __name__ == '__main__':
    run()
