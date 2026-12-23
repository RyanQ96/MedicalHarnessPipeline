"""Rebuild a geometry-and-cost index, not an entailment gate. Standard library only."""
import argparse
import json
import re
from source import EARLY, FREEZE, HERE, POOL, QIDS, read, sha


def load(name):
    return json.loads((HERE / name).read_bytes())


def cost(texts):
    return dict(chars=sum(map(len, texts)), utf8=sum(len(t.encode()) for t in texts),
                lexical=sum(len(re.findall(r'\w+', t)) for t in texts))


def fingerprint(t):
    return sha(t.encode())


def case(s, notes, view, rule):
    v = s['visible']
    j = {i:set(a['refs']) for i,a in s['sentences'].items()}
    c = set.union(*j.values())
    assert c <= v.keys()
    topics = {}
    for lo, hi, label in notes['segments']:
        for i in range(lo, hi+1):
            assert i not in topics
            topics[i] = label
    assert topics.keys() == v.keys()

    def whole(ids):
        ids = sorted(set(ids))
        return dict(E=ids, n=len(ids), **cost([v[i]['text'] for i in ids]))

    # Excerpt slices are zero-based, end-exclusive in the raw text. Use no normalized text.
    pieces, records = {}, {}
    for i, sp in v.items():
        t = sp['text']
        d = s['docs'][sp['key']]
        records[i] = dict(id=sp['id'], report=sp['key'], pmid=d['pmid'], pmcid=d['pmcid'],
                          year=d['year'], title_sha256=fingerprint(d['title'] or ''),
                          pool=s['pool'].index(sp['key'])+1, J=[z for z in j if i in j[z]],
                          topic=topics[i], text_sha256=fingerprint(t), **cost([t]))
        split = view.get('fragments', {}).get(str(i))
        if split:
            assert all(t.count(anchor)==1 for _,anchor in split)
            bounds = [t.index(a) for _,a in split] + [len(t)]
            assert bounds[0]==0 and bounds == sorted(set(bounds))
            slices = [(key, a, b) for (key,_),a,b in zip(split,bounds,bounds[1:])]
        else:
            slices = [(str(i),0,len(t))]
        for key,a,b in slices:
            assert key not in pieces and 0 <= a < b <= len(t)
            text = t[a:b]
            pieces[key] = dict(E=i, id=sp['id'], begin=a, end=b, sha256=fingerprint(text), **cost([text]))
        assert ''.join(t[a:b] for _,a,b in slices)==t

    def profile(parts, targets):
        ranges = [pieces[k] for k in dict.fromkeys(parts)]
        ids = {r['E'] for r in ranges}
        selected = [v[r['E']]['text'][r['begin']:r['end']] for r in ranges]
        return dict(record_payload=whole(ids), pinpoint=cost(selected), missing_from_C=whole(ids-c),
                    missing_from_J={z:whole(ids-j[z]) for z in targets})

    ledger = {}
    for label, targets, provenance, relation, keys, limits in notes['rows']:
        assert label not in ledger and set(targets) <= j.keys()
        assert provenance in {'MAIN','OTHER','RETRO','UNCLEAR'} and relation in rule['rules']
        assert len(keys)==len(set(keys)) and keys
        parts = list(map(str,keys))
        papers = {v[pieces[x]['E']]['key'] for x in parts}
        assert len(papers)==1, (label, papers)
        if relation == 'NAMED_LINKED':
            assert len(parts)>1
        if relation == 'NAMED_SINGLE':
            assert len(parts)==1
        ledger[label] = dict(report=papers.pop(), applies_to_J=targets, provenance=provenance,
                              relation=relation, parts=parts, boundary=limits, **profile(parts,targets))
    assert {n for r in ledger.values() for n in r['applies_to_J']}==j.keys()
    comparisons=[]
    for label, target, labels, caveat in view['contrasts']:
        parts = [k for name in labels for k in ledger[name]['parts']]
        targets = [] if target is None else [target]
        assert target is None or all(target in ledger[name]['applies_to_J'] for name in labels)
        comparisons.append(dict(label=label, groups=labels, boundary=caveat, **profile(parts,targets)))
    draft={z:dict(text_sha256=fingerprint(s['sentences'][z]['text']),
                  original_span_ids=[v[i]['id'] for i in s['sentences'][z]['refs']],
                  original_citations=whole(j[z]), related_rows=[k for k,r in ledger.items() if z in r['applies_to_J']]) for z in j}
    return dict(scope=notes['scope'], question_sha256=fingerprint(s['question']), V=whole(v), C=whole(c),
                draft=draft, records=records, slices=pieces, readings=ledger, cost_views=comparisons)


def rebuild():
    data=read()
    rule=load('contrasts.json')
    assert set(rule['order']) == set(rule['rules']) == {x[1] for x in rule['examples']}
    named, desc, views=map(load,('named.json','descriptive.json','views.json'))
    assert not named.keys() & desc.keys()
    notes={**named, **desc}
    assert sorted(notes)==sorted(views)==QIDS
    cases={q:case(data[q],notes[q],views[q],rule) for q in QIDS}
    assert sum(len(x['draft']) for x in cases.values())==22
    result=dict(scope='Source coordinates and set differences only; no release, execution or scoring decision.',
                inputs=dict(early=EARLY,pool=POOL,protocol_lock=FREEZE), cases=cases)
    return data,result


def replay(data, cases, q, label):
    r=cases[q]['readings'][label]
    print(q,label,r['report'],r['provenance'],r['relation'],r['boundary'])
    for k in r['parts']:
        sl=cases[q]['slices'][k]
        rec=data[q]['visible'][sl['E']]
        text=rec['text'][sl['begin']:sl['end']]
        assert rec['id']==sl['id'] and fingerprint(text)==sl['sha256'] and rec['key']==r['report']
        print(k,sl['id'],(sl['begin'],sl['end']),sl['sha256'])
        # Non-clinical historical cases remain coordinate-only in this handoff.
        if q not in ('W12_EXT_15','W17_EXT_11'):
            print(text)


def main():
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('--create',action='store_true',help='Exclusive first write, never overwrite.')
    args.add_argument('--show',nargs=2,metavar=('QID','READING'))
    a=args.parse_args()
    data, result=rebuild()
    raw=(json.dumps(result,indent=2,sort_keys=True,ensure_ascii=False)+'\n').encode()
    path=HERE/'index.json'
    if a.create:
        with path.open('xb') as f:
            f.write(raw)
    assert path.read_bytes()==raw
    print('index.json',sha(raw))
    for q,x in result['cases'].items():
        print(q,'V',x['V']['n'],'J',len(x['draft']),'C',x['C']['n'],'C_chars',x['C']['chars'],'readings',len(x['readings']))
    if a.show:
        replay(data,result['cases'],*a.show)


if __name__=='__main__':
    main()
