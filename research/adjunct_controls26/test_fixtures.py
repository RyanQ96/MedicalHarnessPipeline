"""Offline consistency checks for the eight frozen packets. Standard library only."""

import json
import re
import unittest
from copy import deepcopy
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path

HERE = Path(__file__).resolve().parent


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


RECORDS = read(HERE / "items.json")
PACKETS = {x["id"]: x for x in RECORDS}
KEY = read(HERE / "oracle.json")
ATOMS, CASES, MODELS = KEY["atoms"], KEY["items"], KEY["countermodels"]
ALT = KEY["adjunct_tolerant"]

# Source, variant, one replacement in the sole sentence, answer order before and after.
EDITS = {
    "ribbons": ("2b05d7641b", "586ecc2b04", "width_ratio", "1.64", "1.54",
                "length width", "length other_width"),
    "candles": ("b054d5356b", "0146107077", "reported_interval", "83 minutes.",
                "83 minutes (95% confidence interval 79 to 87 minutes).", "burn", "burn_ci"),
    "tiles": ("fd46231770", "6ded79b999", "population", "all tiles", "striped tiles",
              "batch", "striped"),
    "bells": ("a1a8e32219", "38f9023fee", "side_result", "apart.",
              "apart, and the Nemi tower had 57 steps.", "distance", "distance steps"),
}
# Reference order and evidence order are independent. Each inner list is one document.
SOURCES = {
    "ribbons": (["width", "length"], [["length"], ["width"]]),
    "candles": (["burn"], [["burn"], ["limits"]]),
    "tiles": (["batch"], [["batch", "striped"]]),
    "bells": (["distance"], [["distance", "steps"]]),
}
PLAN = {k: (scene, answer.split()) for scene, (a, b, _, _, _, u, v) in EDITS.items()
        for k, answer in ((a, u), (b, v))}

# Variables are explicit reports except for the two individual tile weights.
# Intervals are free to vary independently of the point. No midpoint rule.
DOMAINS = {
    "ribbons": dict(length=[16, 17], width=["1.64", "1.54"],
                    interval=[["1.42", "1.86"], ["1.41", "1.87"]]),
    "candles": dict(mean=[82, 83], interval=[[79, 87], [78, 88], None]),
    "tiles": dict(striped=[244, 246], plain=[246, 248]),
    "bells": dict(distance=[37, 38], steps=[56, 57]),
}


def truths(scene, v):
    if scene == "ribbons":
        interval = v["interval"] == ["1.42", "1.86"]
        return dict(length=v["length"] == 17, width=interval and v["width"] == "1.64",
                    other_width=interval and v["width"] == "1.54")
    if scene == "candles":
        mean, ci = v["mean"] == 83, v["interval"] == [79, 87]
        return dict(burn=mean, limits=ci, burn_ci=mean and ci)
    if scene == "tiles":
        return dict(batch=v["striped"] + v["plain"] == 492, striped=v["striped"] == 246)
    if scene == "bells":
        return dict(distance=v["distance"] == 38, steps=v["steps"] == 57)
    raise ValueError(scene)


def worlds(scene):
    domain = DOMAINS[scene]
    for values in product(*domain.values()):
        v = dict(zip(domain, values))
        yield v, {a for a, holds in truths(scene, v).items() if holds}


def compatible(scene, sources, indices):
    required = set().union(*(sources[i] for i in indices))
    return [(v, w) for v, w in worlds(scene) if required <= w]


def minimal(indices, sufficient):
    proofs = []
    for size in range(len(indices) + 1):
        for subset in combinations(indices, size):
            if sufficient(subset) and not any(set(p) <= set(subset) for p in proofs):
                proofs.append(list(subset))
    return proofs


def entails(scene, sources, indices, goal):
    possible = compatible(scene, sources, indices)
    return bool(possible) and all(goal in w for _, w in possible)


class FrozenControls(unittest.TestCase):
    def exact(self, actual, expected):
        # Keep booleans distinct from source indices and integer counts.
        self.assertEqual(canonical(actual), canonical(expected))

    def test_identities_and_disjointness(self):
        inherited = {
            "granularity_controls26": "094df2ac9521fd9e23054e388fc447ec9c4527e766ece394632cf1398c82ab3d",
            "fidelity_audit26": "a52bc06002c5dee194545b8f3122c87560141dac41d7b03bd5754eb976f3b55a",
        }
        self.assertEqual([x["id"] for x in RECORDS], sorted(PLAN))
        self.assertEqual(len({(x["question"], *x["answer"]) for x in RECORDS}), 8)
        self.assertEqual(set(CASES), set(PLAN))
        for d, digest in inherited.items():
            path = HERE.parent / d / "items.json"
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), digest)
            old = read(path)
            self.assertTrue(set(PLAN).isdisjoint(x["id"] for x in old))
            for field in ("question", "answer", "facts", "excerpts", "bibliography"):
                def entries(rows):
                    return {canonical(v) for x in rows for v in
                            ([x[field]] if field == "question" else x[field])}
                self.assertTrue(entries(RECORDS).isdisjoint(entries(old)))
            for name in "Vellora Torvane Pellorin Zandrel".split():
                self.assertNotIn(name.casefold(), canonical(old).casefold())

    def test_packet_boundary(self):
        for x in RECORDS:
            payload = x.copy()
            k = payload.pop("id")
            self.assertEqual(k, sha256(canonical(payload).encode()).hexdigest()[:10])
            self.assertEqual(set(payload), {"question", "answer", "facts", "links", "excerpts", "bibliography"})
            self.assertRegex(x["question"], r"^What [A-Za-z ]+\?$")
            self.assertEqual(len(x["answer"]), 1)
            for field in ("answer", "facts", "excerpts"):
                self.assertIsInstance(x[field], list)
                for line in x[field]:
                    self.assertTrue(line == line.strip() and line.endswith("."))
                    if field != "excerpts":
                        self.assertNotRegex(line[:-1], r"\.(?!\d)")
            self.exact(x["links"], [list(range(1, len(x["excerpts"]) + 1))])
            self.assertEqual(len(x["bibliography"]), len(x["excerpts"]))
            for book in x["bibliography"]:
                self.assertEqual(set(book), {"title", "year"})
                self.assertIs(type(book["year"]), int)
                self.assertTrue(book["title"].strip())
            visible = " ".join([x["question"], *x["answer"], *x["facts"], *x["excerpts"],
                                *(b["title"] for b in x["bibliography"])])
            self.assertTrue(visible.replace("·", ".").isascii())
            self.assertNotRegex(visible.lower(), r"oracle|fixture|proof|countermodel|variant|strict|adjunct|e24|[{}\[\]_/<>]")
            self.assertFalse(any(i in visible for i in PLAN))

    def test_one_edit_per_pair(self):
        self.assertEqual(set(KEY), {"version", "rules", "pairs", "atoms", "countermodels", "items", "adjunct_tolerant"})
        self.assertEqual(KEY["version"], "E24")
        self.assertEqual(set(KEY["rules"]), {"same", "join", "project"})
        self.assertEqual(len(KEY["pairs"]), 4)
        for pair, (a, b, axis, old, new, _, _) in zip(KEY["pairs"], EDITS.values()):
            self.assertTrue(pair["expected_change"].strip())
            self.exact(pair, dict(source=a, variant=b, axis=axis, field="answer", sentence=1,
                                  expected_change=pair["expected_change"]))
            line, = PACKETS[a]["answer"]
            self.assertEqual(line.count(old), 1)
            self.exact(PACKETS[b], dict(PACKETS[a], id=b, answer=[line.replace(old, new)]))

    def test_conditions_and_signatures(self):
        ribbon = dict(study="Vellora", time="day ten", population="all ribbons")
        ratio = dict(ribbon, numerator="Reed", denominator="Flax", confidence="95%", lower="1.42", upper="1.86")
        burn = dict(study="Torvane", time="first test", population="all Luma candles",
                    outcome="mean burn time", unit="minutes")
        limits = dict(burn, confidence="95%", lower=79, upper=87)
        tile = dict(study="Pellorin", batch="striped and plain tiles", value=246, unit="grams")
        expected = dict(length=dict(ribbon, comparison="Reed minus Flax", value=17, unit="mm"),
                        width=dict(ratio, value="1.64"), other_width=dict(ratio, value="1.54"),
                        burn=dict(burn, value=83), limits=limits, burn_ci=dict(limits, value=83),
                        batch=dict(tile, population="all tiles"), striped=dict(tile, population="striped tiles"),
                        distance=dict(site="Zandrel", bells=["Oriel", "Kivo"], value=38, unit="meters"),
                        steps=dict(site="Zandrel", tower="Nemi", value=57, unit="steps"))
        self.exact({k: a["conditions"] for k, a in ATOMS.items()}, expected)
        for a in ATOMS.values():
            self.assertEqual(set(a), {"conditions", "predicate", "proposition", "literal"})
            self.assertTrue(a["predicate"].strip() and a["literal"].strip())
            self.assertIn(a["literal"], a["proposition"])
        for scene, (x, y) in {"ribbons": ("length", "width"), "bells": ("distance", "steps"),
                              "tiles": ("batch", "striped"), "candles": ("burn", "limits")}.items():
            self.assertEqual({(x in w, y in w) for _, w in worlds(scene)}, set(product([True, False], repeat=2)))

    def certificate(self, k, row, axis, sources):
        scene = PLAN[k][0]
        target, by = row["atom"], row[axis + "_by"]
        possible = compatible(scene, sources, sources)
        self.assertTrue(possible)
        proofs = minimal(sources, lambda ids: entails(scene, sources, ids, target))
        self.assertIs(row[axis], bool(proofs))
        witness = None
        if proofs:
            if target == "burn_ci":
                rule, names = "join", ["burn", "limits"]
            elif target == "burn" and axis == "R" and "burn_ci" in sources[1]:
                rule, names = "project", ["burn_ci"]
            else:
                rule, names = "same", [target]
            expected = {"proof_sets": proofs, "rule": rule, "from": [p[0] for p in proofs if len(p) == 1]}
        else:
            witness = by["countermodel"]
            model = MODELS[witness]
            self.assertEqual(set(model), {"scenario", "values", "reason"})
            self.assertEqual(model["scenario"], scene)
            self.assertTrue(model["reason"].strip())
            self.assertIn(canonical(model["values"]), {canonical(v) for v, w in possible if target not in w})
            relation = "underdetermined" if any(target in w for _, w in possible) else "contradicted"
            expected = dict(proof_sets=[], relation=relation, countermodel=witness)
            names = [{"width": "other_width", "other_width": "width", "burn_ci": "burn",
                      "striped": "batch", "batch": "striped", "steps": "distance"}[target]]
        anchors = []
        for name in names:
            j, = [i for i in sources if name in sources[i]]
            literal = ATOMS[name]["literal"]
            anchor = dict(source=j, atom=name, literal=literal)
            packet = PACKETS[k]
            if axis == "E":
                lines = re.split(r"(?<=\.) ", packet["excerpts"][j - 1])
                self.assertEqual(len(lines), len(sources[j]))
                premise = lines[sources[j].index(name)]
                anchor.update(quote=premise, literal=literal.replace(".", "·"))
            else:
                premise = packet["facts"][j - 1] if axis == "P" else packet["answer"][0]
            self.assertIn(anchor["literal"], premise)
            anchors.append(anchor)
        expected["anchors" if proofs else "insufficient"] = anchors
        self.exact(by, expected)
        return witness

    def check_case(self, k, case):
        scene, answer = PLAN[k]
        facts, docs = SOURCES[scene]
        packet = PACKETS[k]
        self.assertEqual(set(case), {"group", "scenario", "expected_decomposition", "references", "excerpt_atoms", "M", "E"})
        self.assertEqual((case["group"], case["scenario"]), ("main", scene))
        units, refs = case["expected_decomposition"], case["references"]
        self.exact([(u["sentence"], u["atom"]) for u in units], [(1, a) for a in answer])
        self.exact([(r["fact"], r["atom"]) for r in refs], list(enumerate(facts, 1)))
        self.assertEqual(packet["facts"], [ATOMS[a]["proposition"] for a in facts])
        self.assertEqual(case["excerpt_atoms"], docs)
        self.assertEqual(len(docs), len(packet["excerpts"]))
        for u in units:
            self.assertEqual(set(u), {"sentence", "atom", "P", "P_by", "E", "E_by"})
            self.assertIn(ATOMS[u["atom"]]["literal"], packet["answer"][0])
        for r in refs:
            self.assertEqual(set(r), {"fact", "atom", "R", "R_by"})
        used = set()
        self.assertEqual(set(case["M"]), {"precision", "recall"})
        for axis, rows, counts, sources in (
            ("P", units, case["M"]["precision"], {i: [a] for i, a in enumerate(facts, 1)}),
            ("E", units, case["E"], {i: docs[i - 1] for i in packet["links"][0]}),
            ("R", refs, case["M"]["recall"], {i: [a] for i, a in enumerate(answer, 1)}),
        ):
            self.exact(counts, {"true": sum(r[axis] for r in rows), "total": len(rows)})
            for row in rows:
                witness = self.certificate(k, row, axis, sources)
                if witness:
                    used.add(witness)
        return used

    def test_all_minimal_proofs_and_countermodels(self):
        used = set()
        for k, case in CASES.items():
            with self.subTest(packet=k):
                used.update(self.check_case(k, case))
        self.assertEqual(used, set(MODELS))
        self.assertEqual(len(used), 6)

    def test_sensitivity_only_for_verified_interval(self):
        self.assertEqual(set(ALT), {"policy", "items", "exceptions"})
        self.assertTrue(ALT["policy"].strip())
        self.assertEqual(set(ALT["items"]), set(PLAN))
        qualified = EDITS["candles"][1]
        for k, case in CASES.items():
            units = case["expected_decomposition"]
            precision = [u["P"] for u in units]
            if k == qualified:
                self.assertEqual(precision, [False])
                precision = [True]
            self.exact(ALT["items"][k], dict(P=precision, E=[u["E"] for u in units],
                                              R=[r["R"] for r in case["references"]]))

        # Typed sources keep the fact and the two reports in separate premise spaces.
        # Check all eight subsets without modifying or creating any input record.
        docs = dict(enumerate(SOURCES["candles"][1], 1))

        def eligible(subset):
            return "fact" in subset and entails("candles", docs, [j for j in subset if j != "fact"], "burn_ci")

        proofs = minimal(["fact", 1, 2], eligible)
        self.assertEqual(proofs, [["fact", 1, 2]])
        self.assertFalse(eligible(["fact", 1]))  # Reported mean, unknown interval
        self.assertFalse(eligible(["fact", 2]))  # Interval alone cannot verify the point
        u, = CASES[qualified]["expected_decomposition"]
        self.exact(ALT["exceptions"], [dict(
            id=qualified, unit=1, core="burn", detail="limits", rule="reference_core_and_verified_interval",
            proof_sets=[dict(facts=[1], documents=[1, 2])],
            anchors=dict(facts=[dict(source=1, atom="burn", literal="83 minutes")], documents=u["E_by"]["anchors"]))])

    def test_reject_damaged_certificates(self):
        with self.assertRaises(ValueError):
            json.loads('{"id":1,"id":2}', object_pairs_hook=unique)
        for scene, damage in (
            ("ribbons", lambda u: u.pop(0)),
            ("ribbons", lambda u: u[1]["E_by"].update(countermodel="narrow")),
            ("candles", lambda u: u[0].update(P=True)),
            ("candles", lambda u: u[0]["E_by"].update(proof_sets=[[1], [2]])),
            ("candles", lambda u: u[0]["E_by"].update({"from": [1, 2]})),
            ("tiles", lambda u: u[0]["P_by"].update(relation="contradicted")),
            ("bells", lambda u: u.append(u[0])),
            ("bells", lambda u: u[1]["E_by"]["anchors"][0].update(quote="57 steps")),
        ):
            k = EDITS[scene][1]
            case = deepcopy(CASES[k])
            damage(case["expected_decomposition"])
            with self.assertRaises(AssertionError):
                self.check_case(k, case)


if __name__ == "__main__":
    unittest.main()
