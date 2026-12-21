"""Finite synthetic graph checks for benchmark_directional.count; no judge or data.

One character denotes one unit. A string in a tuple is a conjunction; the
strings in that tuple are alternatives. Repeated answer characters denote
separate occurrences of the same unit, each with its own support bit.
"""
import unittest
from itertools import permutations, product

from medharness import benchmark_directional as d
from medharness import benchmark_metrics as bm


def graph(answer, support, targets, reverse, forward):
    """Encode named edges in the two distinct, one-based ID spaces."""
    assert len(answer) == len(support) and set(answer) == reverse.keys()
    assert len(set(targets)) == len(targets) and set(targets) == forward.keys()
    refs = {name: i for i, name in enumerate(targets, 1)}
    case = dict(facts=[dict(id="ref-" + t, kind="nuggets", text="Fact " + t)
                       for t in targets], conflicts=[])
    first = dict(claims=[], events=[])
    roots = {}
    for i, (unit, grounded) in enumerate(zip(answer, support), 1):
        first["claims"].append(dict(id=i, duplicate_of=roots.get(unit, 0),
                                    supported=grounded))
        roots.setdefault(unit, i)
    precision = dict(claims=[
        dict(claim=root, groups=[[refs[t] for t in group] for group in reverse[u]],
             reason="Synthetic reverse decision for " + u)
        for u, root in roots.items()
    ])
    recall = dict(facts=[
        dict(target=index, groups=[
            dict(claims=[roots[u] for u in group], same_study=True,
                 all_qualifiers=True, minimal=True) for group in forward[t]
        ], reason="Synthetic forward decision for " + t)
        for t, index in refs.items()
    ], conflicts=[])
    return case, first, precision, recall


class DirectionalProperties(unittest.TestCase):
    def check(self, inputs, *, output, reference, matched, covered,
              unsupported=0, duplicates=0):
        case, first, precision, recall = inputs
        counts = d.count(case, first, precision, recall)["counts"]
        self.assertEqual(counts, dict(
            raw_output=output, output=output, reference=reference,
            matched=matched, covered=covered, unsupported=unsupported,
            duplicates=duplicates, neutralized=0, tp=0, fp=0, fn=0,
        ))
        metrics = bm._metrics(counts)
        # Independent F1 identity, including asymmetric and zero numerators.
        denom = matched * reference + covered * output
        f1 = 2 * matched * covered / denom if denom else 0.0
        self.assertAlmostEqual(metrics["gnr"], covered / reference)
        for prefix in ("", "raw_"):
            self.assertAlmostEqual(metrics[prefix + "gnp"], matched / output if output else 0.0)
            self.assertAlmostEqual(metrics[prefix + "gnf1"], f1)

    def test_no_complete_target_can_still_have_response_precision(self):
        # A supported part of x and a unit jointly implied by y and z.
        inputs = graph("abc", [True] * 3, "xyz",
                       {"a": ("x",), "b": ("yz",), "c": ()},
                       {"x": (), "y": (), "z": ()})
        self.check(inputs, output=3, reference=3, matched=2, covered=0)

    def test_recall_never_creates_reverse_credit(self):
        # A more specific unit can entail several targets without being
        # entailed by any combination of those targets.
        for groups, matched in [((), 0), (("xy",), 1)]:
            with self.subTest(groups=groups):
                inputs = graph("a", [True], "xy", {"a": groups},
                               {"x": ("a",), "y": ("a",)})
                self.check(inputs, output=1, reference=2, matched=matched, covered=2)

    def test_singleton_and_pair_are_alternatives_not_competing_credits(self):
        # x can be covered by a OR (b AND c). All three reverse matches
        # count independently, even if the shortest recall witness is a.
        for a, b, c in product((False, True), repeat=3):
            with self.subTest(a=a, b=b, c=c):
                inputs = graph("abc", [a, b, c], "x",
                               {u: ("x",) for u in "abc"}, {"x": ("a", "bc")})
                self.check(inputs, output=3, reference=1, matched=a + b + c,
                           covered=int(a or (b and c)), unsupported=3 - (a + b + c))

    def test_no_splicing_between_incomplete_alternatives(self):
        # Two supported members suffice only when they belong to the same pair.
        for bits in product((False, True), repeat=4):
            with self.subTest(support=bits):
                a, b, c, e = bits
                inputs = graph("abce", bits, "x", {u: () for u in "abce"},
                               {"x": ("ab", "ce")})
                self.check(inputs, output=4, reference=1, matched=0,
                           covered=int((a and b) or (c and e)), unsupported=4 - sum(bits))

    def test_repetitions_cost_output_but_any_supported_occurrence_suffices(self):
        # b is canonical ID 3, not 2. Neither the first nor last a has to
        # be supported. Unsupported counts are by occurrence, not by root.
        for bits in product((False, True), repeat=4):
            with self.subTest(support=bits):
                a1, a2, b, a3 = bits
                a = a1 or a2 or a3
                inputs = graph("aaba", bits, "x", {"a": ("x",), "b": ("x",)},
                               {"x": ("ab",)})
                self.check(inputs, output=4, reference=1, matched=a + b,
                           covered=int(a and b), unsupported=4 - sum(bits), duplicates=2)

    def test_renumber_claims_and_references_and_reverse_group_order(self):
        # Only b and c earn precision. The supported stronger unit e covers
        # y without reverse credit. x uses bc because a is unsupported.
        for order, targets, flip in product(permutations("abce"), permutations("xyz"),
                                            (False, True)):
            with self.subTest(order=order, targets=targets, flip=flip):
                reverse = {"a": ("x",), "b": ("x", "yz"), "c": ("x",), "e": ()}
                forward = {"x": ("a", "bc"), "y": ("e",), "z": ()}
                if flip:
                    reverse["b"] = ("zy", "x")
                    forward["x"] = ("cb", "a")
                inputs = graph(order, [u != "a" for u in order], targets, reverse, forward)
                self.check(inputs, output=4, reference=3, matched=2, covered=2, unsupported=1)

    def test_empty_answer(self):
        self.check(graph("", [], "x", {}, {"x": ()}),
                   output=0, reference=1, matched=0, covered=0)

    def test_decisions_are_complete_ordered_and_canonical(self):
        for side, bad_ids in [("claims", [[1], [1, 1], [3, 1], [1, 2], [1, 2, 3]]),
                              ("facts", [[1], [1, 1], [2, 1], [1, 2, 3]])]:
            for ids in bad_ids:
                with self.subTest(side=side, ids=ids):
                    case, first, precision, recall = graph(
                        "aab", [True] * 3, "xy", {"a": (), "b": ()}, {"x": (), "y": ()})
                    decisions, key = ((precision, "claim") if side == "claims"
                                      else (recall, "target"))
                    decisions[side] = [{key: i, "groups": [], "reason": "No match"} for i in ids]
                    with self.assertRaises(ValueError):
                        d.count(case, first, precision, recall)

    def test_reverse_group_requires_real_one_based_reference_positions(self):
        for group in ([], [0], [-1], [2], [1, 2]):
            with self.subTest(group=group):
                case, first, precision, recall = graph("a", [True], "x", {"a": ()}, {"x": ()})
                precision["claims"][0]["groups"] = [group]
                with self.assertRaises(ValueError):
                    d.count(case, first, precision, recall)
