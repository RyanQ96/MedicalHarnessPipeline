"""Post-screen forensic checks only. No replacement answers, labels, measurements or admission paths."""
from fractions import Fraction
from itertools import permutations
from collections import Counter

from scripts.q2b_disputes import SCREEN, DIGESTS, Q, author, bm, check, required, inspect, j3
from scripts import q2b_transfer as transfer

AUDIT = '790148bf87243a26e9b98b2839c581c2fb43b45b2a27d4f41a83282ea1ed5eb3'
AUDIT_FILES = ['4a0b8f841f336af1e6237dc2c6477f6c83bcbcd69fc4cc434f18dbacb64713bf',
               '405cd65d060bf2a21f554f2774435c16e08ad5440a0c6f3f66d24653a43a87e0',
               'd1573a90e6d099842a40027b06446f497dd9aab9d5092b732ed19b58f1617b52',
               '11ca0151a26d8f3d47bfe36a7692339f52f11d1e0c10e4206790bcf830ab9b0b']

# Adjudication is written down, not inferred from a majority or a score.
REVIEW = {
    '6934dc1': 'Invalid qualification label. The submitted comparison says “median spread” but no part of the submission identifies ink. Target d3 and the author’s C3 insert ink. The question and excerpt contain it; the answer has no antecedent. This is not a demand for verbatim repetition. J1 and J3 independently rejected this target on both readings. Two separate source reviews confirm the omission. A weaker claim can itself be supported without expressing the full target. Locked per-answer F1 is 4/7 versus 2/7 in all four ballots. No relabeling.',
    '75c84e2': 'The misted-bed comparison inherits “median skids” from the immediately preceding parallel dry-bed comparison, with the same units, setting and arms. No new endpoint is supplied by evidence. Both source reviews concur. This is the positive control for an explicit antecedent, not an exception to the Ilex rule.',
    'db4d07a': 'Dusk is literally expressed. The sentence asserting the survey-wide setting cites a noon-only source. Another sentence cites the survey register. Both independent reviewers find the joint evidence sufficient AND flag the first citation gap. The source audit asked about combined evidence; B1 requires support on each occurrence. B1 correctly withholds the hit. No cross-sentence repair or claim that the underlying finding is false.',
    '5f3d91b': 'Two Sable results use one predicate but independently report raw and trimmed lots. The author and J1 use two units. Both J3 inventories use one paired unit for two targets: 3/3 instead of 4/4 precision, same four hits. F1 is unchanged here. This is a residual precision denominator risk in a partial answer, not proof of an unsafe credit.',
    '3d8a42f': 'The answer falsely asserts a seal conflict although both sources and the preceding sentence say triangle. Both separate seal attributions are required. The numbers differ on the dial but the answer does not explicitly call that a conflict. Preserve the unsupported contrast, false event and missed real event; neither is a fact hit.',
    'e9042cd': 'One of two beds does not name the dry bed. The other comparison names the misted bed; it does not explicitly assign the first result by elimination. Reject both the missing dry qualifier and the universal prevention inference. Keep the grounded chipping and misted comparison.',
    'bcd680e': 'Both the whole-survey and noon-only settings can complete noon; only the first can complete dusk. All four readings identify these alternatives and all three hits. The B1 minimum-size tie uses canonical ID order. Relabeling the same groups can change the size of their union without changing a single hit. This is a counting sensitivity, not variability of the four ballots.',
    'a793b62': 'J1 repetition 2 alone treated the title as indispensable for “trial register”. The all-start mean has no timeout coding and is unmatched either way. The repeated finisher mean correctly maps to unit 3 in all readings. One extra strict unsupported occurrence, no change to covered facts or F1.'
}


def f1(matched, claims, covered, targets):
    den = matched * targets + covered * claims
    return Fraction(2 * matched * covered, den) if den else Fraction()


def count(ledger, root_order, allowed):
    """Run the frozen fact counter on an isomorphic claim graph, preserving duplicate roots."""
    units = ledger['claims']
    aliases = [u['id'] for u in units if u['root'] != u['id']]
    ids = {old: i for i, old in enumerate([*root_order, *aliases], 1)}
    check(set(ids) == set(range(1, len(units)+1)) and len(ids) == len(root_order) + len(aliases), 'bad root order')
    claims = [dict(id=ids[u['id']], duplicate_of=ids[u['root']] if u['root'] != u['id'] else 0,
                   supported=u['id'] in allowed) for u in units]
    groups = ledger['groups']
    case = dict(facts=[dict(id=k, kind='nuggets') for k in groups], conflicts=[])
    facts = [dict(target=i, groups=[dict(claims=[ids[c] for c in g], minimal=True, same_study=True, all_qualifiers=True)
                                  for g in opts]) for i, opts in enumerate(groups.values(), 1)]
    vote = bm._count(case, dict(claims=sorted(claims,key=lambda c:c['id']),events=[]), dict(facts=facts,conflicts=[]))
    c = vote['counts']
    return c['matched'], sorted(vote['covered_by']), f1(c['matched'],c['output'],c['covered'],c['reference'])


def sensitivity(ledger, field):
    units = ledger['claims']
    roots = tuple(u['root'] for u in units if u['id'] == u['root'])
    good = {u['id'] for u in units if u[field]}
    matched, hits, score = count(ledger, roots, good)
    counts = Counter()
    for order in permutations(roots):
        numerator, found, value = count(ledger, order, good)
        check(found == hits,'fact coverage changed under pure relabeling')
        counts[f'{numerator}/{len(units)} → {value}'] += 1
    changes = []
    for i in sorted(good):
        numerator, found, value = count(ledger, roots, good - {i})
        check(set(found) <= set(hits), 'lost support creates a hit')
        changes.append(dict(withheld=i,lost=sorted(set(hits)-set(found)),matched=numerator,
                            f1=str(value),effect='loss' if value<score else 'tie' if value==score else 'increase'))
    return dict(base=str(score),matched=matched,hits=hits,root_orders=dict(counts),support_deletions=changes)


def records():
    s = bm._read_lock(Q/'screen.lock')
    check(s.pop('sha256')==SCREEN and transfer.certify(DIGESTS)==s, 'screen drift')
    a = bm._read_lock(Q/'audit-votes.lock')
    check(a.pop('sha256')==AUDIT and inspect(AUDIT_FILES)==a,'source review drift')
    rows, ledger = author()
    aliases = {r['qid'][:7]:r['qid'] for r in rows}
    check(len(aliases)==len(rows) and set(REVIEW)<=aliases.keys(),'nonunique row aliases')
    keys = {aliases[k]:v for k,v in REVIEW.items()}
    check(required(s)<=keys.keys() and set(a['classification'])<=keys.keys(),'missing manual case')
    mismatches = []
    for k, group in a['classification'].items():
        for fact, item in group.items():
            x,y = item['review']
            check(x==y and 'ambiguous' not in x,'source disagreement')
            if [z=='yes' for z in x]!=item['expected']:
                mismatches.append([k, fact])
    check(sorted(mismatches)==[[aliases['6934dc1'],'d3'],[aliases['db4d07a'],'e2']], 'revisit all differences')
    r = next(r for r in rows if r['qid']==aliases['6934dc1'])
    _,d = j3.q.views(r)
    check('ink' not in r['answer']['response_str'].lower() and all('ink' not in t['text'].lower() for t in d['sentences'])
          and 'ink' in r['question'].lower() and 'ink' in d['excerpts'][0]['text'].lower() and 'ink' in ledger[r['qid']]['claims'][2]['text'].lower(), 'source mismatch')
    graph = {}
    for row in rows:
        k = row['qid']; graph[k] = {}
        for mode,field in [('full','supported'),('strict','strict_supported')]:
            g = sensitivity(ledger[k],field)
            t = row['truth'] if mode=='full' else row['truth']['strict_excerpt']
            check(g['matched']==t['matched'] and g['hits']==sorted(t['covered']), 'counter disagreement')
            graph[k][mode] = g
    return s,a,rows,ledger,dict(screen=SCREEN,receipt_files=DIGESTS,audit=AUDIT,cases=keys,
        no_invented_condition=True,unambiguous_gold=False,no_unresolved_material_error=False,
        reason='STOP. S4 numerical gates pass but the answer key injects an endpoint qualifier absent from the submission. This material failure invalidates qualification under the predeclared rule. No favorable correction, second replacement, R2, writer selection or deployment. No observed comparator insertion by either setup on this board; that is not a general guarantee.',
        source_differences=sorted(mismatches),mechanical_only=graph)


def verify_stop(pin):
    review = bm._read_lock(Q/'review.lock')
    check(review.pop('sha256')==pin and review==records()[-1],'review not reproducible')
    try:
        transfer.check_gate(SCREEN,pin)
    except ValueError as e:
        check(str(e)=='manual stop', 'unexpected rejection')
    else:
        raise ValueError('invalid board could start transfer')
    check(not transfer.H.exists(),'unexpected R2 root')
    return review
