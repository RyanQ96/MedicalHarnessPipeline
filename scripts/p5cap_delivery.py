"""Independent supplemental handoff. No votes, prior blind IDs, scores or judge explanations."""
import json
import os
import secrets
from collections import Counter

from scripts.p5cap_run import (RUN, CAP, ARMS, SUPPLEMENT, render, require, delta, digest, encode,
                               save, load, locked, old_decisions, integrity)
from scripts.p5s_packets import item, audit, lines, visible
from scripts.p5s_verify import issues
from scripts.p5s_freeze import summarize


def cost(mode):
    root = RUN / mode
    requests = list(root.glob('*/requests/*.json' if mode == 'write' else '*/*/requests/*.json'))
    require(len(requests) == load(root/'done.json')['calls'] <= (16 if mode == 'write' else 24), 'request counts')
    records = []
    for path in requests:
        # Parse accounting only. Never load the supplemental verifier's verdict into a reader bundle.
        response = load(path.parent.parent/'responses'/path.name)
        require(response['request_sha'] == digest(encode(load(path))), 'request binding')
        records.append({k: response[k] for k in ('usage','finish','start','elapsed','error')})
    return summarize(records) if records else dict(requests=0)


def check_packet(packet):
    seen = set()
    for a in packet['answers']:
        src = a['sources']
        linked = set()
        resolved = []
        for s in a['sentences']:
            ids = s['source_ids']
            require(ids and len(ids) == len(set(ids)) and set(ids) <= src.keys(), 'blind link')
            linked.update(ids)
            resolved.append((s['text'], [src[k] for k in ids]))
        require(linked == set(src) and encode(resolved) not in seen, 'visible duplicate or orphan')
        seen.add(encode(resolved))
    return seen


def build(cfg):
    questions, exports, metadata, records = {}, [], [], []
    for i, (row, flat, aliases, original, old) in enumerate(old_decisions()):
        policy = cfg['rows'][i]
        raw = dict(original)
        if policy['fresh']:
            raw.update(load(RUN/'write'/str(i)/'versions.json')['answers'])
        pairs, by_arm = {}, {}
        for arm in ARMS:
            key = digest(encode(raw[arm]))
            generated = arm in policy['fresh']
            if key in old:
                post = old[key]
            else:
                require(generated, 'nonincremental')
                delivery = load(RUN/'check'/str(i)/key/'delivery.json')
                require(delivery['raw_key'] == key, 'changed input')
                post = delivery['post']
            flags = Counter(f for a in raw[arm] for f in issues(a, flat['sources']))
            by_arm[arm] = dict(incremental=generated, reused_admission=key in old, flags=flags,
                               raw_empty=not raw[arm], post_empty=not post, change=delta(raw[arm], post))
            for stage, version in [('raw', raw[arm]), ('post', post)]:
                label = arm if stage == 'raw' else arm + '_post'
                out = render(row, version, aliases)
                require(stage == 'raw' or out is not None, 'invalid post')
                delivered = out if out is not None else render(row, [], aliases)
                pairs[label] = version if out is not None else []
                require(visible(version, flat['sources']) == visible(pairs[label], flat['sources']), 'display drift')
                for a, bound in zip(pairs[label], delivered['sentence_support'], strict=True):
                    for ref, sid in zip(a['source_ids'], bound['spans'], strict=True):
                        require(row['spans'][sid]['text'] == flat['sources'][ref]['text'], 'excerpt mismatch')
                ident = dict(arm=arm, stage=stage, question_sha256=policy['question_sha256'])
                exports.append(dict(**ident, output=delivered['rendered']))
                metadata.append(dict(**ident, valid_binding=out is not None, attempted_length=len(version),
                                     delivered_length=len(pairs[label]), source_map=aliases,
                                     sentence_support=delivered['sentence_support'], reused_writer=not generated,
                                     reused_admission=key in old))
        require(len(pairs) == 12, 'arms')
        questions[row['question']] = pairs, flat['sources']
        records.append(dict(question_sha256=policy['question_sha256'], by_arm=by_arm,
                            interrupted=bool(policy['fresh']), revision=delta(raw['C'],raw['D'])))
    require(len(questions) == 9 and len(exports) == len(metadata) == 108, 'incomplete delivery')
    return questions, exports, metadata, records


def handoff(questions):
    rng = secrets.SystemRandom()
    all_ids, inventory = set(), {}
    for side in ('r1','r2'):
        packets, mappings = [], []
        for question, (pairs, src) in questions.items():
            packet, mapping = item(question, pairs, src, rng)
            packets.append(packet)
            mappings.append(mapping)
            content = check_packet(packet)
            require(inventory.setdefault(question, content) == content, 'side drift')
        rng.shuffle(packets)
        rng.shuffle(mappings)
        ids = audit(packets, mappings, questions)
        require(not ids & all_ids, 'identifier collision')
        all_ids.update(ids)
        lines(CAP/'sealed'/f'{side}.mapping.jsonl', mappings)
        lines(CAP/'readers'/f'{side}.jsonl', packets)
        save(CAP/'sealed'/f'{side}.key.json', {p['item_id']:digest(p['question'].encode()) for p in packets})


def main():
    os.umask(0o077)
    cfg = locked()
    questions, exports, metadata, records = build(cfg)
    for name, rows in [('evaluables', exports), ('metadata', metadata), ('paired', records)]:
        lines(CAP/'sealed'/f'{name}.jsonl', rows)
    accounting = {m: cost(m) for m in ('write','check')}
    save(CAP/'sealed'/'cost.json', accounting)
    handoff(questions)
    integrity()
    files = sorted(set(p for pattern in ('*.json','inputs/*/*.json','run/**/*.json','runtime/*/*.json',
                                         'sealed/*.json*','readers/*.jsonl') for p in CAP.glob(pattern)))
    frozen = CAP/'frozen.json'
    save(frozen, {str(p.relative_to(CAP)): digest(p.read_bytes()) for p in files})
    for path in [*files, frozen]:
        path.chmod(0o400)
    require(all(digest((CAP/k).read_bytes()) == h for k,h in load(frozen).items()), 'post-freeze drift')
    print('manifest', digest(frozen.read_bytes()), len(files))
    print('cost', accounting)
    for p in ('sealed/r1.mapping.jsonl','sealed/r2.mapping.jsonl','readers/r1.jsonl','readers/r2.jsonl'):
        print(p, digest((CAP/p).read_bytes()))


if __name__ == '__main__':
    main()
