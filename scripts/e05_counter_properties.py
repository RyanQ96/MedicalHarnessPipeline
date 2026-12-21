"""E-05: pure finite property audit of the unchanged B1 fact counter. No case or ballot I/O."""
from collections import Counter
from fractions import Fraction
from functools import reduce
from hashlib import sha256
from itertools import combinations, permutations, product
import json
from operator import or_
from pathlib import Path

from medharness import benchmark_metrics as bm

RULES = '82281b048ffd59864a484959df20a5c236741a382e9c5163b4535c105c232194'
COUNTER = 'aeeddf3319adc043c2a50178405e5668fbe858de0060d482c07fe4e4adb1f48a'
ROOT = Path(__file__).resolve().parents[1]


def require(test, reason):
    if not test:
        raise ValueError(reason)


def families(n):
    """Encode a group by bits, and a target by all its inclusion-minimal groups."""
    require(type(n) is int and 1 <= n <= 3, 'outside locked domain')
    masks = range(1, 1 << n)
    for size in range(len(masks) + 1):
        for family in combinations(masks, size):
            if all((a & b) not in (a, b) for a, b in combinations(family, 2)):
                yield family


def f1(m, n, k, r):
    return Fraction(2*m*k, m*r + k*n) if k else Fraction()


def choices(graph, good):
    """All shortest choices per satisfied target, not just those possible in one ID order."""
    options = {}
    for i, family in enumerate(graph):
        live = [group for group in family if group & good == group]
        if live:
            size = min(group.bit_count() for group in live)
            options[i] = tuple(group for group in live if group.bit_count() == size)
    return options


def envelope(n, graph, good):
    options = choices(graph, good)
    # Different choices can have the same union size. This does not impose a global ID order.
    sizes = {reduce(or_, assignment, 0).bit_count() for assignment in product(*options.values())}
    values = [f1(m, n, len(options), len(graph)) for m in sizes]
    return min(values), max(values), all(len(v) == 1 for v in options.values())


def measured(graph, good, order):
    """order[i] gives old node i's new 1-based ID. No change in the underlying relation."""
    n = len(order)
    require(sorted(order) == list(range(1, n+1)), 'ID map must be a bijection')
    def ids(mask):
        return sorted(label for i, label in enumerate(order) if mask & (1 << i))
    claims = [dict(id=i, supported=i in ids(good), duplicate_of=0) for i in range(1, n+1)]
    facts = [dict(id=i, kind='nuggets') for i in range(len(graph))]
    matches = [dict(target=i, groups=[dict(claims=ids(g), same_study=True, all_qualifiers=True,
                                         minimal=True) for g in family])
               for i, family in enumerate(graph, 1)]
    result = bm._count(dict(facts=facts, conflicts=[]), dict(claims=claims, events=[]),
                       dict(facts=matches, conflicts=[]))
    c = result['counts']
    metric = bm._metrics(c)
    possible = choices(graph, good)
    expected = {i:min(ids(group) for group in groups) for i, groups in possible.items()}
    matched = len({v for group in expected.values() for v in group})
    require(result['covered_by'] == expected, 'different selected group')
    require((c['matched'],c['output'],c['covered'],c['reference']) ==
            (matched,n,len(expected),len(graph)), 'different accounting')
    score = f1(matched,n,len(expected),len(graph))
    require(abs(float(score)-metric['gnf1']) < 1e-12, 'floating result differs from exact fraction')
    return score, frozenset(expected)


def grid(n, t):
    require(t in (1,2),'outside locked domain')
    orders = tuple(permutations(range(1, n+1)))
    counts = Counter(dict(graphs=0,states=0,computations=0,id_sensitive=0,local_choice_sensitive=0,
                          support_edges=0,loss=0,tie=0,gain=0,forced_gain=0,unique_forced_gain=0,
                          coverage_gain=0))
    for graph in product(families(n), repeat=t):
        counts['graphs'] += 1
        base = {}; limits = {}
        for good in range(1 << n):
            counts['states'] += 1
            reads = [measured(graph,good,o) for o in orders]
            counts['computations'] += len(reads)
            scores = {s for s,_ in reads}
            require(len({v for _,v in reads}) == 1,'coverage changed with ID order')
            lo, hi, unique = envelope(n,graph,good)
            require(lo <= min(scores) <= max(scores) <= hi,'permutation escaped envelope')
            counts['id_sensitive'] += len(scores)>1
            counts['local_choice_sensitive'] += lo!=hi
            limits[good] = lo,hi,unique
            base[good] = reads[0]
        for good,(before,hits) in base.items():
            for i in range(n):
                if not good & (1 << i):
                    continue
                lost = good ^ (1 << i)
                after, remaining = base[lost]
                require(remaining <= hits,'withholding support added a target')
                counts['support_edges'] += 1
                counts['loss' if after < before else 'tie' if after == before else 'gain'] += 1
                if limits[lost][0] > limits[good][1]:
                    require(after>before,'wrong direction')
                    counts['forced_gain'] += 1
                    counts['unique_forced_gain'] += limits[lost][2] and limits[good][2]
    require(counts['support_edges']==counts['graphs']*n*(1 << (n-1))==sum(counts[k] for k in ('loss','tie','gain')),
            'incomplete support edges')
    return dict(counts)


def run():
    for file,pin in [(ROOT/'docs/benchmark/E05-counting-contract.md',RULES),(Path(bm.__file__),COUNTER)]:
        require(sha256(file.read_bytes()).hexdigest()==pin, 'changed rules or implementation')
    shape = {f'{n}x{t}':grid(n,t) for n in range(1,4) for t in (1,2)}
    totals = Counter()
    for value in shape.values():
        totals.update(value)
    return dict(contract=RULES, scorer=COUNTER, domain='structural only; no observations or grading',
                by_units_x_targets=shape, totals=dict(totals))


if __name__ == '__main__':
    print(json.dumps(run(), sort_keys=True, indent=2))
