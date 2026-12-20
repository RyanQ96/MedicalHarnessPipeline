"""Privileged post-lock audit: six W11 target abstracts vs the sealed ES7a inputs. No answers."""
import argparse
import re
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from research.marginal_terminal.prepare import HERE as SEALED, checked, corpus, digest, first_rounds, lex, near, norm, header

# Manual localization from the question, locked bibliography and raw source ID lists, not generated answers.
# Last entry indexes reference result sentences, not a list of all required conditions.
REFERENCE = {'02': ('23121377',[5]), '08': ('32668114',[7]), '09': ('38477986',[6]),
             '17': ('10882080',[3,4]), '19': ('12522249',[1,2]), '20': ('17074850',[2])}


def audit(root, show=False, probe=False):
    cases = json.loads(checked((SEALED/'panel.json').read_bytes(),
         '52b93f343c71fcedc57ce06020b2d9d32ddbe2b20e19caec1de07f0221c847f1'))['cases']
    rows = checked((SEALED/'requests.jsonl').read_bytes(),
         'e03eddbc34921f473141d3f6a34fce0020eb83414a72502eca5fadf9cf8f447f')
    requests = {r['id']:r['body'] for r in map(json.loads,rows.splitlines())}
    gold = checked((root/'locked/gold.jsonl').read_bytes(),
         'ea4e64f89a532167a1164771d8a924d4f8744add65fe9c84184499e2fbeb2fe4')
    refs = {g['qid']:g for g in map(json.loads,gold.splitlines()) if g['qid'] in cases}
    assert set(refs) == set(cases) == {'W11_EXT_'+n for n in REFERENCE}
    result = {}
    for q, s in first_rounds(root):
        if q not in cases:
            continue
        c, r = cases[q], refs[q]
        p, core = REFERENCE[q[-2:]]
        assert r['question'] == s['question'] and c['trace_sha256'] == s['trace']
        ref, = [a for a in r['sources'] if a['source_pmid'] == p]
        abstract = s['docs'][p]['abstract']
        assert digest(abstract.encode()) == ref['abstract_sha256']
        parts = corpus.sentences(abstract)
        def verify(ids, text):
            if not ids:
                assert not text
                return []
            ii = [int(i.split('#a')[1]) for i in ids]
            assert ids == [f'{p}#a{i}' for i in range(ii[0],ii[0]+len(ids))]
            assert text in abstract and corpus.sentences(text) == [parts[i] for i in ii]
            return ii
        scope = verify(ref['scope_ids'], ref['source_scope'])
        study = verify(ref.get('study_identifier_ids'), ref.get('study_identifier_span'))
        raw = [verify(n['source_span_ids'],n['source_span']) for n in r['nuggets'] if n['source_pmid']==p]
        assert any(set(core) <= set(x) for x in raw)
        labels = {sid:e for e,sid in c['base_emap'].items()}
        labels.update({x['sid']:a for a,x in c['actions'].items() if a!='STOP'})
        seen = set(c['base_emap'].values())
        prior = [v['text'] for v in s['spans'].values()]+[header(d) for d in s['docs'].values()]
        prompt = norm(' '.join(m['content'] for m in requests[c['actions']['STOP']['id']]['messages']))
        def location(idx):
            return {str(i):labels.get(f'{p}#a{i}','unseen') for i in idx}
        entry = result[q] = dict(chosen=c['pmid'], reference=p, same_report=c['pmid']==p,
            core=location(core), scope=location(scope), identifier=location(study), sources={})
        if show:
            print(q, entry)
        for k in dict.fromkeys([p,c['pmid']]):
            doc = s['docs'][k]
            audit_row = entry['sources'][k] = dict(sha256=digest(doc['abstract'].encode()), lines={})
            for i,text in enumerate(corpus.sentences(doc['abstract'])):
                sid = f'{k}#a{i}'
                status = labels.get(sid,'unseen')
                line = dict(location=status, chars=len(text), lexical=lex(text))
                if sid not in seen:
                    # Only the single-line textual gates. No alternate arm construction or re-ranking.
                    line.update(within_text_cap=40<=len(text)<=400 and 8<=lex(text)<=100,
                        repeated=doc['abstract'].count(text)!=1 or norm(text) in prompt or any(near(text,v) for v in prior))
                audit_row['lines'][sid] = line
                if show:
                    print(sid, status, text)
            if show:
                for sid,v in s['spans'].items():
                    if v['key']==k and v['view']!='abstract':
                        print(sid,labels[sid],v['text'])
        if probe and q[-2:] in ('02','08','09'):
            # Post hoc diagnostic only: any literal recurrence of either core rate in any prior span?
            rates = {'02':('2.8','5.5'), '08':('43.9','43.7'), '09':('93.9',)}[q[-2:]]
            assert all(v+'%' in parts[core[0]] for v in rates)
            hits = [sid for sid,sp in s['spans'].items()
                    if any(re.search(r'(?<!\d)'+re.escape(v)+r'(?!\d)', sp['text']) for v in rates)]
            print(q, 'exact decimal prior mentions', hits)
            if q.endswith('09'):
                from research.marginal_terminal.prepare import tokenizer
                other = c['actions']['B']
                line = parts[6]
                assert 4*max(len(line),other['chars']) <= 5*min(len(line),other['chars'])
                assert 4*max(lex(line),other['units']) <= 5*min(lex(line),other['units'])
                assert not near(line,other['text'])
                info = entry['sources'][p]['lines'][p+'#a6']
                assert info['within_text_cap'] and not info['repeated']
                tok, _ = tokenizer()
                base = requests[c['actions']['STOP']['id']]
                original = requests[other['id']]
                content = original['messages'][1]['content']
                assert content.count(other['text']) == 1
                # Count a local string only; do not save, issue or replace any request.
                local = {'messages':[original['messages'][0],dict(role='user',content=content.replace(other['text'],line))]}
                delta = tok(local) - tok(base)
                assert 0 < delta <= 256
                print(q, 'same-report core fits the pair gates with B; incremental prompt tokens', delta)
    assert result.keys()==cases.keys()
    return dict(sorted(result.items()))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--show',action='store_true',help='print authorized original source lines locally')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--probe',action='store_true',help='optional post hoc decimal and offline budget checks')
    args = parser.parse_args()
    data = json.dumps(audit(args.root,args.show,args.probe), indent=2)+'\n'
    path = HERE/'positions.json'
    if args.check:
        assert data == path.read_text()
    elif not args.show:
        with path.open('x') as f:
            f.write(data)
    print(digest(data.encode()))
