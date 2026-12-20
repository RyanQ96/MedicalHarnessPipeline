"""Produce cost-only summaries and immutable local file digests, never disclose the key."""
from collections import defaultdict, Counter
import os
from pathlib import Path
from scripts.p5s_panel import OUT, ROOT, digest, encode, load, save


def summarize(records):
    elapsed = [r['elapsed'] for r in records]
    return dict(requests=len(records), elapsed_sum_s=round(sum(elapsed), 3),
                window_s=round(max(r['start'] + r['elapsed'] for r in records) - min(r['start'] for r in records), 3),
                prompt_tokens=sum((r['usage'] or {}).get('prompt_tokens', 0) for r in records),
                completion_tokens=sum((r['usage'] or {}).get('completion_tokens', 0) for r in records),
                missing_usage=sum(not r['usage'] for r in records), errors=sum(bool(r['error']) for r in records),
                truncated=sum(r['finish'] == 'length' for r in records),
                finish=Counter(str(r['finish']) for r in records))


def costs():
    groups = defaultdict(list)
    for f in sorted([*(OUT / 'runtime').glob('*-*/responses/*.json'), *(OUT / 'write').glob('*/responses/*.json'),
                     *(OUT / 'check').glob('*/*/responses/*.json')]):
        response = load(f)
        request = load(f.parent.parent / 'requests' / f.name)
        if digest(encode(request)) != response['request_sha'] or set(response) - {
                'start', 'request_sha', 'usage', 'finish', 'error', 'status', 'response_sha256',
                'model', 'content', 'elapsed'}:
            raise ValueError('ledger integrity')
        category = f.relative_to(OUT).parts[0]
        groups[category].append(response)
        groups[category + '/' + f.stem].append(response)
    return {k: summarize(v) for k, v in groups.items()}


def artifacts():
    paths = []
    for pattern in ('boundary/*.json', 'write/*/versions.json', 'write/*/*/*.json',
                    'check/*/map.json', 'check/*/*/admission.json', 'check/*/*/*/*.json',
                    'readers/*.jsonl', 'sealed/*.jsonl', 'sealed/*.json', 'runtime/*-*/requests/*.json',
                    'runtime/*-*/responses/*.json', 'runtime/*-*/start.json', 'runtime/*-*/stop.json',
                    'runtime/*-*/ready.json', 'runtime/*-*/complete.json', 'runtime/*-*/extra.json',
                    'coord-scope.jsonl', 'coord-v.json'):
        paths.extend(OUT.glob(pattern))
    for pattern in ('scripts/p5s_*.py', 'tests/test_p5s*.py', 'docs/results/p5s/*.md',
                    'docs/results/p5s/panel.json', 'medharness/export.py', 'medharness/grounding.py'):
        paths.extend(ROOT.glob(pattern))
    return sorted(set(paths))


def freeze():
    os.umask(0o077)
    ledger = costs()
    save(OUT / 'sealed' / 'cost.json', ledger)
    files = artifacts()
    hashes = {str(f.relative_to(ROOT)): digest(f.read_bytes()) for f in files}
    manifest = OUT / 'frozen.json'
    save(manifest, hashes)
    for path, h in load(manifest).items():
        if digest((ROOT / path).read_bytes()) != h:
            raise ValueError('file changed during freeze')
    for f in [*files, manifest]:
        if f.is_relative_to(OUT):
            f.chmod(0o400)
    print('freeze', digest(manifest.read_bytes()), len(hashes))
    print('readers', [digest((OUT / 'readers' / f'{name}.jsonl').read_bytes()) for name in ('r1', 'r2')])
    print({k: v for k, v in ledger.items() if k in ('write', 'write/plan', 'check', 'runtime')})


if __name__ == '__main__':
    freeze()
