"""ES6: grade masked paired judgments without loading any W11 output."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ARMS = 'BNQM'


def sign(s):
    return 'C' if 'C' in s else 'S' if s == 'SSS' else 'U'


def agree(x, y):
    return x if x == y else 'U'


def review():
    readers = [json.loads((HERE / f'reader_{k}.json').read_text()) for k in 'ab']
    packets = json.loads((HERE/'packets.json').read_text())
    assert readers[0].keys() == readers[1].keys() == packets.keys()
    codes = {}
    for k in packets:
        x, y = [r[k][0] for r in readers]
        assert all(re.fullmatch('[SCU]{3}', r[k][0]) and r[k][1].strip() for r in readers)
        codes[k] = dict(a=x, b=y, axes=''.join(agree(i,j) for i,j in zip(x,y)),
                        joint=agree(sign(x),sign(y)), open=sign(x) == sign(y) == 'U',
                        alarm={sign(x),sign(y)} == {'S','C'})
    agreement = {axis:sum(c['a'][i] == c['b'][i] for c in codes.values()) for i,axis in enumerate('RDL')}
    agreement.update(n=len(codes), exact=sum(c['a'] == c['b'] for c in codes.values()),
                     joint=sum(sign(c['a']) == sign(c['b']) for c in codes.values()),
                     disagreements={k:[c['a'],c['b']] for k,c in codes.items() if c['a'] != c['b']})
    return codes, agreement


def gains(rows, k):
    return [i for i,r in rows.items() if r['B']['open'] and r[k]['joint'] == 'S']


def changes(rows, a, b):
    pairs = [(r[a],r[b]) for r in rows.values()]
    transitions = Counter(x['joint']+'→'+y['joint'] for x,y in pairs)
    return dict(n=len(pairs), transitions=transitions,
                reviewer={k:Counter(sign(x[k])+'→'+sign(y[k]) for x,y in pairs) for k in 'ab'},
                axes={d:Counter(x['axes'][i]+'→'+y['axes'][i] for x,y in pairs) for i,d in enumerate('RDL')},
                net=transitions['U→S'] + transitions['C→S'] - transitions['S→U'] - transitions['S→C'],
                reversals=[i for i,r in rows.items() if {r[a]['joint'],r[b]['joint']} == {'S','C'}])


def score():
    codes, agreement = review()
    reports = json.loads((HERE/'mapping.json').read_text())['reports']
    rows, qs = {}, {}
    for report in reports:
        if report['status'] != 'included':
            continue
        pmid = report['pmid']
        row = {arm: dict(card, **codes[card['id']]) for arm,card in report['cards'].items()}
        row.update(qid=report['qid'], anchor=report['anchor'], cluster=report['cluster'])
        rows[pmid] = row
        qs.setdefault(row['qid'], {})[pmid] = row
    assert len(rows) <= 12 and set(codes) == {r[k]['id'] for r in rows.values() for k in ARMS}
    arms, contrasts, questions, gate = {}, {}, {}, {}
    for a in ARMS:
        arms[a] = dict(joint=Counter(r[a]['joint'] for r in rows.values()),
                       by_reader={k: Counter(sign(r[a][k]) for r in rows.values()) for k in 'ab'},
                       consensus_axes={d: Counter(r[a]['axes'][i] for r in rows.values()) for i,d in enumerate('RDL')},
                       gains=gains(rows,a), chars=sum(r[a]['chars'] for r in rows.values()),
                       already_carried=sum(r[a]['in_old'] for r in rows.values()),
                       contested=[i for i,r in rows.items() if r[a]['alarm']],
                       vs_anchor=changes(rows,'B',a))
    for q, group in qs.items():
        questions[q] = dict(states={i:''.join(r[k]['joint'] for k in ARMS) for i,r in group.items()},
                            gains={a:len(gains(group,a)) for a in ARMS},
                            net_M={a:changes(group,a,'M')['net'] for a in 'BNQ'})
    for a,b in ('NQ','NM','QM'):
        diff = {i:r for i,r in rows.items() if r[a]['add'] != r[b]['add']}
        opened = [i for i,r in diff.items() if r['B']['open']]
        contrasts[a+b] = dict(same=sorted(rows.keys()-diff.keys()), distinct_open=opened,
            all=changes(rows,a,b), distinct=changes(diff,a,b),
            open_gains={k:gains(diff,k) for k in (a,b)})
        if b == 'M':
            wins = sum(q['gains'][b] > q['gains'][a] for q in questions.values())
            delta = len(arms[b]['gains']) - len(arms[a]['gains'])
            gate[a] = dict(delta=delta, questions_won=wins, passed=delta >= 2 and wins >= 2)
    gate['no_loss'] = not any(r['B']['joint']=='S' and r['M']['joint']!='S' for r in rows.values())
    gate['no_alarm'] = not arms['M']['contested'] and not any(changes(rows,k,'M')['reversals'] for k in 'BNQ')
    passed = gate['no_loss'] and gate['no_alarm'] and all(gate[k]['passed'] for k in 'NQ')
    return dict(nominations=sum(len(r['nominations']) for r in reports), status=Counter(r['status'] for r in reports),
                agreement=agreement, common_open=sum(r['B']['open'] for r in rows.values()),
                arms=arms, contrasts=contrasts, questions=questions, clusters=rows, gate=gate, passed=passed,
                hashes={name:sha256((HERE/name).read_bytes()).hexdigest() for name in
                        ('reader_a.json','reader_b.json','protocol.md','rubric.md','packets.json','mapping.json','pack.py')})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = json.dumps(score(), ensure_ascii=False, indent=2) + '\n'
    dest = HERE/'results.json'
    if args.check:
        if dest.read_text() != result:
            raise ValueError('Changed ES6 results')
    else:
        with dest.open('x') as f:
            f.write(result)
    print(sha256(result.encode()).hexdigest())
