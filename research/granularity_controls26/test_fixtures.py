"""Check only the two frozen E24 files, including deliberately corrupted copies."""

import json
import re
import unittest
from copy import deepcopy
from fractions import Fraction
from itertools import combinations, product
from pathlib import Path


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate JSON key")
    return data


def read(name):
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"), object_pairs_hook=unique)


RECORDS = read("items.json")
ITEMS = {x["id"]: x for x in RECORDS}
KEY = read("oracle.json")
CASES, ATOMS, MODELS = KEY["items"], KEY["atoms"], KEY["countermodels"]

# Source, variant, axis, sentence, old token, new token.
EDITS = [
    ("2d461596b7", "148feec306", "arm_rate", 2, "65%", "60%"),
    ("625907311a", "dcc9b0f4eb", "orientation", 1, "numerator", "denominator"),
    ("0ad97fc760", "7663336873", "decision_set", 1, "pilot", "validation"),
]
# Slashes separate sentences or documents. Facts are in their own order.
LAYOUT = {
    "gliders": ("wide_first narrow_first/narrow_second wide_second", "narrow_second wide_first wide_second narrow_first",
                "narrow_first narrow_second/wide_first wide_second"),
    "finishes": ("matte_gloss", "matte_gloss", "matte_gloss"),
    "sorting": ("pilot_ni", "pilot_ni", "protocol/pilot_limit validation_limit"),
}
# Scenario, answer substitution, sole false P/E position and sole false R position (0 means none).
PLAN = {
    "2d461596b7": ("gliders", None, 0, 0),
    "148feec306": ("gliders", ("narrow_second", "narrow_copy"), 3, 1),
    "625907311a": ("finishes", None, 0, 0),
    "dcc9b0f4eb": ("finishes", ("matte_gloss", "gloss_matte"), 1, 1),
    "0ad97fc760": ("sorting", None, 0, 0),
    "7663336873": ("sorting", ("pilot_ni", "validation_ni"), 1, 1),
}

RATES = dict(wide_first=75, narrow_first=60, narrow_second=65, wide_second=80, narrow_copy=60)
DOMAINS = {
    "gliders": dict(per_tail=[20], wide_first=[15, 16], narrow_first=[12, 13],
                    narrow_second=[12, 13, 14], wide_second=[15, 16]),
    "finishes": dict(matte_over_gloss=[["0.50", "0.80"], ["1.25", "2.00"], ["0.50", "0.90"], ["0.60", "0.80"]]),
    "sorting": dict(margin=[2, 3, 4], pilot_upper=[2, 3, 4], validation_upper=[2, 3, 4]),
}


def holds(scene, v):
    """Exact truth sets on constructed worlds, independent of labels and proofs."""
    if scene == "gliders":
        return {a for a, p in RATES.items()
                if 100 * v["narrow_second" if a == "narrow_copy" else a] == p * v["per_tail"]}
    if scene == "finishes":
        low, high = map(Fraction, v["matte_over_gloss"])
        intervals = {"matte_gloss": (low, high), "gloss_matte": (1 / high, 1 / low)}
        return {a for a, bounds in intervals.items() if bounds == (Fraction(1, 2), Fraction(4, 5))}
    if scene != "sorting":
        raise ValueError(scene)
    margin = v["margin"]
    true = {"protocol"} if margin == 3 else set()
    for group, reported in (("pilot", 2), ("validation", 3)):
        upper = v[group + "_upper"]
        if upper == reported:
            true.add(group + "_limit")
        if margin == 3 and upper < margin:
            true.add(group + "_ni")
    return true


WORLDS = {s: [holds(s, dict(zip(d, vs))) for vs in product(*d.values())] for s, d in DOMAINS.items()}


def minimal(worlds, sources, target):
    proofs = []
    for n in range(len(sources) + 1):
        for subset in combinations(sources, n):
            needed = set().union(*(sources[j] for j in subset))
            if all(target in w for w in worlds if needed <= w) and not any(set(p) <= set(subset) for p in proofs):
                proofs.append(list(subset))
    return proofs


class Controls(unittest.TestCase):
    def exact(self, actual, expected):
        # JSON booleans must never alias integer identifiers or counts.
        self.assertEqual(json.dumps(actual, sort_keys=True), json.dumps(expected, sort_keys=True))

    def packets(self, records):
        self.assertEqual([x["id"] for x in records], sorted(PLAN))
        self.assertEqual(len({(x["question"], tuple(x["answer"])) for x in records}), 6)
        for x in records:
            self.assertEqual(set(x), {"id", "question", "answer", "facts", "excerpts", "links", "bibliography"})
            self.assertRegex(x["question"], r"^What [a-zA-Z ]+\?$")
            for field in ("answer", "facts", "excerpts"):
                self.assertIsInstance(x[field], list)
                for line in x[field]:
                    self.assertTrue(line.strip() == line and line.endswith(".") and line.replace("·", ".").isascii())
                    if field != "excerpts":
                        self.assertNotRegex(line[:-1], r"\.(?!\d)")
            self.assertEqual(len(x["bibliography"]), len(x["excerpts"]))
            for b in x["bibliography"]:
                self.assertEqual(set(b), {"title", "year"})
                self.assertIs(type(b["year"]), int)
                self.assertTrue(b["title"].strip())
            self.exact(x["links"], [list(range(1, 1 + len(x["excerpts"])))] * len(x["answer"]))
            visible = " ".join([x["question"], *x["answer"], *x["facts"], *x["excerpts"],
                                *(b["title"] for b in x["bibliography"])])
            self.assertNotRegex(visible.lower(), r"oracle|fixture|proof|countermodel|variant|e24|dq24|[{}\[\]_/<>]")
            self.assertFalse(any(k in visible for k in PLAN))

    def test_schema_and_single_edits(self):
        self.packets(RECORDS)
        self.assertEqual(set(KEY), {"version", "rules", "pairs", "atoms", "countermodels", "items"})
        self.assertEqual(KEY["version"], "E24")
        self.assertEqual(set(KEY["rules"]), {"same", "strict_limit"})
        self.assertEqual(set(CASES), set(PLAN))
        self.assertEqual(len(KEY["pairs"]), 3)
        for pair, (a, b, axis, s, old, new) in zip(KEY["pairs"], EDITS):
            self.assertTrue(pair["expected_change"].strip())
            self.exact(pair, dict(source=a, variant=b, axis=axis, field="answer", sentence=s,
                                  expected_change=pair["expected_change"]))
            lines = ITEMS[a]["answer"].copy()
            self.assertEqual(lines[s - 1].count(old), 1)
            lines[s - 1] = lines[s - 1].replace(old, new)
            self.exact(ITEMS[b], dict(ITEMS[a], id=b, answer=lines))

    def case(self, k, case):
        x = ITEMS[k]
        scene, swap, bad_unit, bad_ref = PLAN[k]
        self.assertEqual(set(case), {"group", "scenario", "expected_decomposition", "references",
                                     "excerpt_atoms", "M", "E"})
        self.assertEqual((case["group"], case["scenario"]), ("main", scene))
        answer, facts, reports = LAYOUT[scene]
        if swap:
            answer = answer.replace(*swap)
        units, refs = case["expected_decomposition"], case["references"]
        self.exact([(u["sentence"], u["atom"]) for u in units],
                   [(s, a) for s, line in enumerate(answer.split("/"), 1) for a in line.split()])
        self.assertEqual(len(x["answer"]), len(answer.split("/")))
        self.exact([(r["fact"], r["atom"]) for r in refs], list(enumerate(facts.split(), 1)))
        self.assertEqual(x["facts"], [ATOMS[a]["proposition"] for a in facts.split()])
        docs = [line.split() for line in reports.split("/")]
        self.assertEqual(case["excerpt_atoms"], docs)
        self.assertEqual(len(x["excerpts"]), len(docs))
        quotes = {}
        for names, excerpt in zip(docs, x["excerpts"]):
            lines = re.split(r"(?<=\.) ", excerpt)
            self.assertEqual(len(names), len(lines))
            quotes.update(zip(names, lines))
        for u in units:
            self.assertEqual(set(u), {"sentence", "atom", "P", "P_by", "E", "E_by"})
            self.assertIn(ATOMS[u["atom"]]["literal"], x["answer"][u["sentence"] - 1])
        for r in refs:
            self.assertEqual(set(r), {"fact", "atom", "R", "R_by"})
        self.assertEqual(set(case["M"]), {"precision", "recall"})
        used = set()
        for axis, rows, bad, counts in (("P", units, bad_unit, case["M"]["precision"]),
                                        ("E", units, bad_unit, case["E"]), ("R", refs, bad_ref, case["M"]["recall"])):
            self.exact(counts, {"true": len(rows) - int(bool(bad)), "total": len(rows)})
            for i, row in enumerate(rows, 1):
                self.assertIs(row[axis], i != bad)
                if axis == "E":
                    sources = {j: set(docs[j - 1]) for j in x["links"][row["sentence"] - 1]}
                else:
                    sources = {j: {v["atom"]} for j, v in enumerate(refs if axis == "P" else units, 1)}
                self.certificate(scene, axis, row, sources, quotes)
                if i == bad:
                    used.add(row[axis + "_by"]["countermodel"])
        return used

    def certificate(self, scene, axis, row, sources, quotes):
        goal, by = row["atom"], row[axis + "_by"]
        required = set().union(*sources.values())
        possible = [w for w in WORLDS[scene] if required <= w]
        self.assertTrue(possible)
        proofs = minimal(WORLDS[scene], sources, goal)
        self.assertIs(bool(proofs), row[axis])
        if proofs:
            names = ["protocol", "pilot_limit"] if goal == "pilot_ni" and axis == "E" else [goal]
            expected = {"rule": "strict_limit" if len(names) == 2 else "same",
                        "from": [p[0] for p in proofs if len(p) == 1],
                        "proof_sets": proofs}
        else:
            name = by["countermodel"]
            model = MODELS[name]
            self.assertEqual(set(model), {"scenario", "values", "reason"})
            self.assertEqual(model["scenario"], scene)
            self.assertTrue(model["reason"].strip())
            self.assertEqual(set(model["values"]), set(DOMAINS[scene]))
            for field, value in model["values"].items():
                self.assertIn(value, DOMAINS[scene][field])
            world = holds(scene, model["values"])
            self.assertTrue(required <= world)
            self.assertNotIn(goal, world)
            relation = "underdetermined" if any(goal in w for w in possible) else "contradicted"
            expected = dict(proof_sets=[], countermodel=name, relation=relation)
            # Point to the decoy or conflict. The world must still cover every premise.
            names = {"narrow_copy": ["narrow_second", "narrow_first"],
                     "narrow_second": ["narrow_copy"],
                     "validation_ni": ["protocol", "validation_limit"] if axis == "E" else ["pilot_ni"]
                     }.get(goal, sorted(required))
        anchors = []
        for a in names:
            j, = [j for j in sources if a in sources[j]]
            anchor = dict(atom=a, source=j, literal=ATOMS[a]["literal"])
            if axis == "E":
                anchor.update(quote=quotes[a], literal=anchor["literal"].replace(".", "·"))
                self.assertIn(anchor["literal"], quotes[a])
            anchors.append(anchor)
        expected["anchors" if proofs else "insufficient"] = anchors
        self.exact(by, expected)

    def test_decomposition_proofs_and_witnesses(self):
        used = set()
        for k, case in CASES.items():
            with self.subTest(packet=k):
                used.update(self.case(k, case))
        self.assertEqual(used, set(MODELS))
        self.assertEqual(len(used), 6)

    def conditions(self, atoms):
        expected = {}
        for a, value in RATES.items():
            arm, flight = a.replace("copy", "second").split("_")
            expected[a] = dict(study="Kestrelune", population="paper gliders with both flights recorded",
                               outcome="landed inside the ring", arm=arm + " tail", flight=flight, value=value, unit="percent")
            self.assertEqual(atoms[a]["literal"], f"{value}%")
        for a in ("matte_gloss", "gloss_matte"):
            top, bottom = a.split("_")
            expected[a] = dict(study="Glintmere", analysis="primary", population="all matte and gloss panels",
                               outcome="first-pass scan success proportion", numerator=top, denominator=bottom,
                               confidence="95%", lower="0.50", upper="0.80")
            self.assertIn(f"{top} divided by {bottom}", atoms[a]["proposition"])
            self.assertEqual(atoms[a]["literal"], "95% confidence interval of 0.50 to 0.80")
        endpoint = dict(study="Pinewick", outcome="mean sorting time per tray", unit="seconds")
        decision = dict(endpoint, candidate="Swift", comparator="Plain", margin=3)
        limit = dict(difference="Swift minus Plain", limit="upper 95% confidence limit")
        expected["protocol"] = dict(decision, **limit, comparison="strictly below", analyses=["pilot", "validation"])
        for group, value in (("pilot", 2), ("validation", 3)):
            expected[group + "_ni"] = dict(decision, analysis=group)
            expected[group + "_limit"] = dict(endpoint, **limit, analysis=group, value=value)
        self.exact({a: obj["conditions"] for a, obj in atoms.items()}, expected)
        for a, obj in atoms.items():
            self.assertEqual(set(obj), {"predicate", "proposition", "conditions", "literal"})
            self.assertTrue(obj["predicate"].strip() and obj["literal"].strip())
            self.assertIn(obj["literal"], obj["proposition"])

    def test_context_orientation_and_strict_boundary(self):
        self.conditions(ATOMS)
        first, second = ITEMS["2d461596b7"]["answer"]
        self.assertIn("paper gliders with both flights recorded in Kestrelune", first)
        self.assertIn("inside the ring on the first flight were 75% with a wide tail and 60% with a narrow tail", first)
        self.assertIn("second flight in that same set, the corresponding proportions for narrow and wide tails "
                      "were 65% and 80%, respectively", second)
        self.assertIn("matte proportion as the numerator", ITEMS["625907311a"]["answer"][0])
        self.assertIn("matte first-pass scan success proportion divided by the gloss proportion",
                      ITEMS["625907311a"]["excerpts"][0])
        decision = "Swift met the noninferiority criterion against Plain for mean sorting time per tray"
        for k, group in [("0ad97fc760", "pilot"), ("7663336873", "validation")]:
            self.assertEqual(ITEMS[k]["answer"], [
                f"In Pinewick's {group} set, {decision} at the prespecified margin of 3 seconds."
            ])
            self.assertEqual(ATOMS[group + "_ni"]["proposition"],
                             f"In the Pinewick {group} set, {decision} at the prespecified margin of 3 seconds.")
        protocol, results = ITEMS["0ad97fc760"]["excerpts"]
        self.assertIn(f"disjoint analysis sets (pilot and validation), {decision}", protocol)
        self.assertIn("if and only if the upper 95% confidence limit for Swift minus Plain was strictly below "
                      "the prespecified margin of 3 seconds", protocol)
        for group, value in (("pilot", 2), ("validation", 3)):
            self.assertIn(f"{group} set, the upper 95% confidence limit for the difference in mean sorting time "
                          f"per tray (Swift minus Plain) was {value} seconds", results)

    def test_reject_corruptions_in_memory(self):
        with self.assertRaises(ValueError):
            json.loads('{"id":1,"id":2}', object_pairs_hook=unique)
        for change in (dict(links=[[True, 2]]), dict(oracle=True), dict(answer=ITEMS["7663336873"]["answer"])):
            with self.assertRaises(AssertionError):
                self.packets([dict(RECORDS[0], **change), *RECORDS[1:]])
        for k, attack in [
            ("148feec306", lambda u: u.pop()),                                    # lose the correct arm
            ("625907311a", lambda u: u.append(dict(u[0], atom="matte"))),         # split the ratio
            ("7663336873", lambda u: u.append(dict(u[0], atom="protocol"))),      # award the margin
            ("0ad97fc760", lambda u: u[0]["E_by"].update(proof_sets=[[1], [2]])),
            ("0ad97fc760", lambda u: u[0]["E_by"].update({"from": [1, 2]})),
            ("7663336873", lambda u: u[0].update(E=True)),                        # pass at equality
            ("148feec306", lambda u: u[2]["P_by"].update(countermodel="twelve")),
            ("dcc9b0f4eb", lambda u: u[0]["E_by"]["insufficient"][0].update(quote="0·50")),
        ]:
            case = deepcopy(CASES[k])
            attack(case["expected_decomposition"])
            with self.assertRaises(AssertionError):
                self.case(k, case)
        for a, field in [("pilot_ni", f) for f in ("candidate", "comparator", "analysis", "outcome", "margin")] + [
                ("matte_gloss", "upper"), ("matte_gloss", "lower"), ("narrow_second", "population")]:
            atoms = deepcopy(ATOMS)
            del atoms[a]["conditions"][field]
            with self.assertRaises(AssertionError):
                self.conditions(atoms)


if __name__ == "__main__":
    unittest.main()
