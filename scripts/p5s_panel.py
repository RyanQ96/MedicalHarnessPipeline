"""P5.S: fixed retired development panel; no upstream calls or terminal labels."""
import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / 'docs/results/p5s'
OUT = ROOT / 'data/p5s'
ARCHIVE = ROOT.parent / 'wt-hybrid-selection-97478af1'


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode()


def digest(data):
    return sha256(data).hexdigest()


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:
        f.write(encode(obj) + b'\n')


def load(path):
    return json.loads(path.read_bytes())


def panel():
    manifest = dict(inputs={}, selected=[], excluded=[])
    rows = []
    for name in ('p1', 'p2', 'p3'):
        path = f'data/{name}/checkpoint/paths.jsonl'
        frozen = {k: h for h, k in (line.split() for line in
                  (PAPER.parent / name / 'freeze.sha256').read_text().splitlines())}
        raw = (ARCHIVE / path).read_bytes()
        if digest(raw) != frozen[path]:
            raise ValueError('archive drift')
        manifest['inputs'][name] = digest(raw)
        count = 0
        for r in sorted(map(json.loads, raw.splitlines()),
                        key=lambda r: digest(('P5.S.v1|' + r['question']).encode())):
            entry = dict(panel=name, question_sha256=digest(r['question'].encode()), row_sha256=digest(encode(r)))
            if not r['eligible']:
                manifest['excluded'].append(dict(**entry, reason='empty upstream pool'))
                continue
            manifest['selected'].append(entry)
            rows.append(r)
            count += 1
            if count == 3:
                break
    if len({r['question'] for r in rows}) != 9 or len({r['qid'] for r in rows}) != 9:
        raise ValueError('duplicate or missing question')
    return manifest, rows


def inputs():
    m, rows = panel()
    if m != load(PAPER / 'panel.json'):
        raise ValueError('panel drift')
    return rows


if __name__ == '__main__':
    save(PAPER / 'panel.json', panel()[0])
