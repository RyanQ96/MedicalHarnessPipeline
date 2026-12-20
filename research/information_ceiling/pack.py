"""ES5. Mask complete archival evidence sets; no policy or judgment inputs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from secrets import token_hex
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from medharness.corpus import sentences
from research.local_read.pack import read_inputs


def pinned(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f'Input drift: {path}')
    return raw


def reconstruct(key, text, exposed):
    """Recover offsets in the exact archived abstract, not in XML or a new download."""
    offsets = {}
    cursor = 0
    for j, line in enumerate(sentences(text)):
        start = text.find(line, cursor)
        if start < 0 or text.count(line) != 1 or text[cursor:start].strip():
            return None
        cursor = start + len(line)
        offsets[f'{key}#a{j}'] = [start, cursor]
    if text[cursor:].strip() or not offsets.keys() >= exposed.keys():
        return None
    for sid, literal in exposed.items():
        a, b = offsets[sid]
        if text[a:b] != literal:
            return None
    if [s for s in offsets if s in exposed] != list(exposed):
        return None
    return offsets


def pack(data, salt):
    pinned(ROOT / 'medharness/corpus.py', 'f16da77b290d88b79dac3e67f594a36f9a376d6a5ee7489d79b4d68e862c5da4')
    pinned(ROOT / 'docs/results/ef3b/outputs.sha256', 'da1a0ac764be87b5cc7483e267648c5bb846ec6909c94e7d204e9c22992c26af')
    prior = HERE.parent / 'local_read'
    mapping = json.loads(pinned(prior / 'mapping.json', 'd1a8773559cab7aaf9a5295a4cf3554aad1937d56affb933f0b8ef06e58a15cb'))
    old = json.loads(pinned(prior / 'packets.json', 'bccb69c0999fe416520732ae69bf24b5d9aa67e8db196e2ca48258af0dd51a13'))
    pinned(prior / 'rubric.md', 'c84f82a354cf21fc3f0230e4b51404a28d4dfab0014b636410b5060aa5ecb780')
    load = read_inputs(data)
    batches = {(b['qid'], b['event'], b['method']): b for b in load('archive/ef4b/run/batches.jsonl')}
    packets, targets, source, traces = {}, {}, {}, {}
    for tid, record in mapping['targets'].items():
        if 'excluded' in record:
            continue
        q, anchor = record['qid'], record['anchor']
        if q not in traces:
            traces[q] = load(f'archive/ef3b/run/L/traces/{q}.json')
        t = traces[q]
        batch = batches[q, record['event'], record['reader']]
        k, ids = batch['key'], batch['sources']
        assert ids == t['events'][record['event'] - 1]['sources']
        assert any([r['result'], *r['context']] == [anchor, *record['context']] for r in batch['rows'])
        assert all(t['spans'][i]['key'] == k and t['spans'][i]['view'] == 'abstract' for i in ids)
        observed = {i: t['spans'][i]['text'] for i in ids}
        abstract = t['docs'][k]['abstract']
        offsets = reconstruct(k, abstract, observed)
        evidence = dict(qid=q, batch=ids, abstract_sha256=sha256(abstract.encode()).hexdigest(), offsets=offsets)
        assert source.setdefault(k, evidence) == evidence
        base = old[record['cards']['B']['id']]
        assert base['A'] == observed[anchor] and base['year'] == t['docs'][k]['year'] and base['question'] == t['question']
        cards = {}
        for arm in ('E', 'F'):
            if arm == 'F' and not offsets:
                cards[arm] = None
                continue
            lines = observed if arm == 'E' else {i: abstract[a:b] for i, (a, b) in offsets.items()}
            ctx = [i for i in lines if i != anchor]
            packet = dict(base, context=[lines[i] for i in ctx])
            pid = sha256((salt + json.dumps(packet, sort_keys=True)).encode()).hexdigest()[:10]
            assert packets.setdefault(pid, packet) == packet
            cards[arm] = dict(id=pid, lines=ctx)
        targets[tid] = dict(source=k, anchor=anchor, cards=cards)
    assert len(targets) == 12 and len(packets) <= 24
    return {'packets.json': dict(sorted(packets.items())),
            'mapping.json': dict(salt=salt, sources=source, targets=targets)}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('data', type=Path)
    p.add_argument('--check', action='store_true')
    args = p.parse_args()
    salt = json.loads((HERE / 'mapping.json').read_text())['salt'] if args.check else token_hex(16)
    for name, payload in pack(args.data, salt).items():
        text = json.dumps(payload, ensure_ascii=False, indent=2) + '\n'
        path = HERE / name
        if args.check:
            if path.read_text() != text:
                raise ValueError('Drift: ' + name)
        else:
            with path.open('x') as f:
                f.write(text)
        print(name, len(payload), sha256(text.encode()).hexdigest())
