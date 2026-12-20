"""ES4: one line in a previously exposed batch, then masked packing. No judgments."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from secrets import token_hex

HERE = Path(__file__).resolve().parent
STOP = set('the and for did what was with they how from give using trial study reported '
           'these against both that each have were their this which had are one'.split())


def words(text):
    return [t for t in re.findall(r'[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*', text)
            if len(t) >= 3 and t.lower() not in STOP]


def choose(question, batch, anchor, context):
    """Only pre-exposed, ordered, non-title lines from this one reader event."""
    order = list(batch)
    position = order.index(anchor)
    used = {anchor, *context}
    eligible = [k for k in batch if k not in used]
    seen = {t.lower() for key in used for t in words(batch[key])}
    query = words(question)
    novel = {t.lower() for t in query} - seen
    ids = {t.lower() for t in query if re.search(r'[A-Z0-9]', t)} & novel

    def near(k):
        j = order.index(k)
        return abs(j-position), j

    def rank(k):
        terms = {t.lower() for t in words(batch[k])}
        return -len(ids & terms), -len(novel & terms), *near(k)

    return {'B': None, 'N': min(eligible, key=near, default=None), 'Q': min(eligible, key=rank, default=None)}


def read_inputs(data):
    hashes = {p: h for h, p in (line.split() for line in (HERE.parent / 'evidence_state/inputs.sha256').read_text().splitlines())}
    hashes['archive/ef4b/run/batches.jsonl'] = 'acbc9a55eb51f2bdecd3003c9e574ac3e83358dd0005984804a95d43546d5b82'

    def load(path):
        scope, name = path.split('/', 1)
        raw = ((data if scope == 'archive' else HERE.parents[1]) / name).read_bytes()
        if sha256(raw).hexdigest() != hashes[path]:
            raise ValueError('Trace drift: ' + name)
        return list(map(json.loads, raw.splitlines())) if name.endswith('.jsonl') else json.loads(raw)
    return load


def nominate(load):
    batches = load('archive/ef4b/run/batches.jsonl')
    assert len(batches) == 102
    traces = {q: load('archive/ef3b/run/L/traces/' + q + '.json') for q in {b['qid'] for b in batches}}
    candidates = {}
    for b in batches:
        q = b['qid']
        t = traces[q]
        spans, sids = t['spans'], b['sources']
        assert t['events'][b['event']-1]['sources'] == sids
        assert len(sids) == len(set(sids)) and {spans[k]['key'] for k in sids} == {b['key']}
        assert all(spans[k]['view'] != 'title' for k in sids)
        for row in b['rows']:
            anchor, ctx = row['result'], row['context']
            assert {anchor, *ctx} <= set(sids) and len({anchor, *ctx}) == len(ctx) + 1
            candidates.setdefault((q, anchor), []).append((b, ctx))
    selected = {}
    for (q, anchor), rows in candidates.items():
        first = min(b['event'] for b, _ in rows)
        b, ctx = min(((b, c) for b, c in rows if b['event'] == first),
                     key=lambda pair: (len(pair[1]), pair[0]['method'], pair[1]))
        t = traces[q]
        batch = {i: t['spans'][i]['text'] for i in b['sources']}
        decisions = choose(t['question'], batch, anchor, ctx)
        selected[q, anchor] = dict(event=first, reader=b['method'], phase=b['phase'], anchor=anchor,
                                  context=ctx, batch=batch, question=t['question'],
                                  year=t['docs'][b['key']]['year'], decisions=decisions)
    return selected


def pack(data, salt):
    load = read_inputs(data)
    selected = nominate(load)
    # Grading alignment and archived bind status are not available to choose().
    audit = load('repo/docs/results/ef4b/audit.json')
    matches = {(r['qid'], tuple(r['ids'])): (n, r) for n, r in enumerate(load('archive/ef4b/run/matches.jsonl'), 1)}
    req = json.loads((HERE / 'requests.json').read_text())
    packed, mapping = {}, {}
    for q, group in audit.items():
        for t in group['targets']:
            tid = t['id']
            if not t['results']:
                mapping[tid] = {'excluded': 'unexposed'}
                continue
            anchor, = t['results']
            if (q, anchor) not in selected:
                mapping[tid] = {'excluded': 'not nominated', 'anchor': anchor}
                continue
            r = selected[q, anchor]
            n, match = matches[q, (anchor, *r['context'])]
            for label in ([tid, 'swap'] if tid == '3.1' else [tid]):
                prompt = req['3.2' if label == 'swap' else tid]
                batch = r['batch']
                entry = {k: r[k] for k in ('event', 'reader', 'phase', 'anchor', 'context')}
                mapping[label] = dict(entry, qid=q, bind=match['bound'], match_line=n,
                                      available=len(batch)-len(r['context'])-1, cards={})
                for arm, add in r['decisions'].items():
                    ctx = [i for i in batch if i in r['context'] or i == add]
                    card = dict(question=r['question'], request=prompt, year=r['year'],
                                A=batch[anchor], context=[batch[i] for i in ctx])
                    k = sha256((salt + json.dumps(card, sort_keys=True)).encode()).hexdigest()[:10]
                    assert packed.setdefault(k, card) == card
                    mapping[label]['cards'][arm] = dict(id=k, lines=ctx, add=add, chars=len(batch[add]) if add else 0)
    assert len(mapping) == 17 and sum('cards' in m for m in mapping.values()) == 12
    assert sum(m.get('available', 0) for key, m in mapping.items() if key != 'swap') == 84
    assert len(packed) <= 36
    return {'packets.json': dict(sorted(packed.items())), 'mapping.json': dict(salt=salt, targets=mapping)}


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
            if text != path.read_text():
                raise ValueError('Drift in ' + name)
        else:
            with path.open('x') as f:
                f.write(text)
        print(name, len(payload), sha256(text.encode()).hexdigest())
