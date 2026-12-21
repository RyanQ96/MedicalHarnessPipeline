"""B1 opt-in development export. No reference material or answer history in model inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FROZEN = '033f32d8ffe4da17fae1f0d7184f4f5063b07ee00f74ebb70d1ef89c590709d1'
CLOSED = frozenset('W16_EXT_07 W16_EXT_09 W14_EXT_03 W14_EXT_16 W12_EXT_04 W12_EXT_05 W16_EXT_05 W16_EXT_01 W14_EXT_18 W14_EXT_12 W12_EXT_10 W12_EXT_14'.split())
WAVES = ('w12', 'w14', 'w16', 'w17')
STRATA = ('clinical_named', 'clinical_open', 'basic_open')
FIRST = (('w12', 'clinical_named'), ('w16', 'clinical_named'), ('w14', 'clinical_open'),
         ('w17', 'clinical_open'), ('w12', 'basic_open'), ('w17', 'basic_open'))
SECOND = tuple((w, s) for s in STRATA for w in WAVES if (w, s) not in FIRST)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def draw():
    if sha((ROOT / 'docs/benchmark/B1-scope.md').read_bytes()) != FROZEN:
        raise ValueError('B1 scope lock changed')
    by_cell = {(w, s): [] for w in WAVES for s in STRATA}
    seen, texts = set(), set()
    for wave in WAVES:
        # Stratum is cohort metadata only. No nugget, evidence, prior score or output field is used.
        def load(kind):
            for line in (ROOT / f'eval/{wave}_extension_{kind}.jsonl').read_text().splitlines():
                yield json.loads(line)
        rows = {row['qid']: row['stratum'] for row in load('gold')}
        for raw in load('questions'):
            qid, text = raw['info_need_id'], raw['info_need']
            key = ' '.join(text.casefold().split())
            if not key or key in texts or qid in seen or not qid.startswith(wave.upper() + '_EXT_'):
                raise ValueError('duplicate or invalid question')
            seen.add(qid)
            texts.add(key)
            cell = wave, rows.pop(qid)
            if qid not in CLOSED:
                by_cell[cell].append((sha(('MH-B1-screen-v1|' + text).encode()), qid, text))
        if rows:
            raise ValueError('unpaired metadata')
    if len(seen) != 60 or not CLOSED <= seen or not all(by_cell.values()):
        raise ValueError('cohort changed')
    chosen = {cell: min(items) for cell, items in by_cell.items()}
    return {k: [dict(info_need_id=chosen[c][1], info_need=chosen[c][2]) for c in cells]
            for k, cells in [('devA', FIRST), ('devB', SECOND)]}


def encode(rows):
    return ''.join(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n' for row in rows).encode()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('batch', choices=['devA', 'devB'])
    p.add_argument('--check', action='store_true')
    args = p.parse_args()
    data = encode(draw()[args.batch])
    file = ROOT / 'data' / 'b1-public' / args.batch / 'questions.jsonl'
    if not args.check:
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open('xb') as handle:
            handle.write(data)
    if file.read_bytes() != data:
        raise ValueError('public questions differ')
    print(args.batch, len(data.splitlines()), sha(data), file)


if __name__ == '__main__':
    main()
