"""S-cap: construct a CPU-only, no-inference supplement. Never mutates the S panel."""
import os
import re
import unicodedata
from pathlib import Path
from scripts.p5s_panel import OUT, ROOT, digest, encode, load, save
from scripts.p5s_writer import WRITE, PROSE, grouped

CAP = ROOT / 'data/p5cap'
MODEL = Path('/home/qiurui96/.cache/huggingface/hub/models--Qwen--Qwen3.5-35B-A3B/snapshots/2508b2437e382c605eb0fc52b83f5545960f6b4a')


def metrics(items):
    valid = [t for t in items if isinstance(t, str) and t.strip()]
    norm = [' '.join(re.findall(r'\w+', unicodedata.normalize('NFKC', t).casefold())) for t in valid]
    return dict(n=len(items), excess=max(0, len(items)-12), invalid=sum(not isinstance(t, str) for t in items),
                blank=sum(isinstance(t, str) and not t.strip() for t in items),
                punctuation=norm.count(''), duplicates=len(norm)-len(set(norm)),
                substantive_excess=max(0, len(set(norm)-{''})-12))


def fits(tokenizer, system, data, reserve=2048):
    messages = [dict(role='system', content=system), dict(role='user', content=encode(data).decode())]
    ids = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                        enable_thinking=False, return_dict=False)
    return dict(prompt_tokens=len(ids), reserved=reserve, fits=len(ids)+reserve <= 32768)


def build(tokenizer):
    result = []
    for i in range(9):
        base = OUT / 'write' / str(i)
        version = load(base / 'versions.json')
        original = load(base / 'responses/plan.json')
        plan = version['checklist']
        if original['finish'] != 'stop' or original['error'] or encode(plan).decode() != original['content']:
            import json
            if original['finish'] != 'stop' or original['error'] or json.loads(original['content']) != plan:
                raise ValueError('plan provenance')
        items = plan['requirements']
        record = dict(index=i, checklist_digest=digest(encode(plan)), stats=metrics(items),
                      writer_version=digest((base / 'versions.json').read_bytes()),
                      policy='reuse', fixed=['historical', 'A', 'B', 'plan'], new=[])
        if len(items) > 12 and version['meta']['status'] == 'checklist_error':
            if any((base / 'requests' / (k + '.json')).exists() for k in ('B+', 'C', 'coverage', 'patch')):
                raise ValueError('attempted previously')
            full = [s for s in items if isinstance(s, str) and s.strip()]
            if not full or record['stats']['invalid']:
                record['policy'] = 'fail_invalid'
            else:
                flat = load(OUT / 'boundary' / f'{i}.json') | dict(requirements=full)
                record['policy'] = 'supplement'
                record['sizes'] = {}
                for name, data in [('B+', flat), ('C', grouped(flat))]:
                    size = fits(tokenizer, WRITE, data)
                    record['sizes'][name] = size
                    if size['fits']:
                        record['new'].append(name)
                        save(CAP / 'inputs' / str(i) / f'{name}.json',
                             dict(system=WRITE, payload=data, schema=PROSE))
                record['conditional_d'] = 'C' in record['new']
        result.append(record)
    save(CAP / 'schedule.json', result)
    return result


if __name__ == '__main__':
    os.umask(0o077)
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                      CUDA_VISIBLE_DEVICES='', XDG_CACHE_HOME=str(CAP / 'cache'), HF_HOME=str(CAP / 'hf'))
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(str(MODEL), local_files_only=True, trust_remote_code=False)
    records = build(tok)
    print('reuse', sum(r['policy'] == 'reuse' for r in records), 'planned', sum(len(r['new']) for r in records))
    print('max prompt', max(s['prompt_tokens'] for r in records for s in r.get('sizes', {}).values()))
