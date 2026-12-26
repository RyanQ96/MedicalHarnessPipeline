"""Offline checks of E37's frozen readings. No reader or scoring code."""

from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import re
import unittest
from copy import deepcopy


HERE = Path(__file__).resolve().parent


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


RECORDS = read(HERE / "items.json")
PACKETS = {p["id"]: p for p in RECORDS}
KEY = read(HERE / "oracle.json")

# Independent transcription of the one allowed edit and the two readings, in U order.
# The reference and document order below do not come from the oracle.
EDITS = {
    "beads": ("542d24a42e", "078a3b640e", "reported_interval",
              "64 seconds.", "64 seconds (95% confidence interval 59 to 71 seconds).",
              ["settling"], ["settling_ci"]),
    "plates": ("84411692e4", "181e648a10", "measurement_method",
               "43 micrometers.", "43 micrometers, measured by optical profilometry.",
               ["depth"], ["depth_method"]),
    "relays": ("075324ce83", "22ab5e6611", "timepoint",
               "at startup", "at shutdown", ["startup"], ["shutdown"]),
    "gliders": ("3a6604ef7f", "16f26e7ff3", "additional_outcome",
                "32 meters.", "32 meters, and the mean mass of all paper gliders was 18 grams.",
                ["distance"], ["distance", "mass"]),
    "chimes": ("2be5d89dfd", "19f3506c84", "interval_binding",
               "364 to 381", "359 to 384", ["frequency_ci"], ["frequency_other_ci"]),
}
PLAN = {k: (scene, names) for scene, (a, b, _, _, _, left, right) in EDITS.items()
        for k, names in ((a, left), (b, right))}
SOURCES = {
    "beads": ("settling", ["settling", "settling_bounds"]),
    "plates": ("depth", ["depth_method"]),
    "relays": ("startup", ["shutdown", "startup"]),
    "gliders": ("distance", ["mass", "distance"]),
    "chimes": ("frequency", ["frequency", "evening_bounds", "morning_bounds"]),
}

# A slot is a single reported attribute of one scoped measurement. Bounds do
# not determine points, and the two sessions never share a slot.
DOMAINS = {
    "beads": dict(settling=[64, 65], interval=[[59, 71], [58, 72], None]),
    "plates": dict(depth=[42, 43], method=["optical profilometry", "stylus profilometry"]),
    "relays": dict(startup=[26, 28], shutdown=[28, 31]),
    "gliders": dict(distance=[32, 33], mass=[18, 21]),
    "chimes": dict(frequency=[372, 373], morning=[[364, 381], [359, 384], [362, 383], None],
                   evening=[[359, 384], [364, 381], None]),
}
CLAIMS = {
    "settling": dict(settling=64),
    "settling_bounds": dict(interval=[59, 71]),
    "settling_ci": dict(settling=64, interval=[59, 71]),
    "depth": dict(depth=43),
    "depth_method": dict(depth=43, method="optical profilometry"),
    "startup": dict(startup=28),
    "shutdown": dict(shutdown=28),
    "distance": dict(distance=32),
    "mass": dict(mass=18),
    "frequency": dict(frequency=372),
    "morning_bounds": dict(morning=[364, 381]),
    "evening_bounds": dict(evening=[359, 384]),
    "frequency_ci": dict(frequency=372, morning=[364, 381]),
    "frequency_other_ci": dict(frequency=372, morning=[359, 384]),
}
# Only these attached attributes may be elided for semantic AP. No documents here.
CORES = {"settling_ci": "settling", "depth_method": "depth",
         "frequency_ci": "frequency", "frequency_other_ci": "frequency"}


def worlds(scene):
    domain = DOMAINS[scene]
    for values in product(*domain.values()):
        world = dict(zip(domain, values))
        true = {name for name, fields in CLAIMS.items()
                if all(world.get(k) == v for k, v in fields.items())}
        yield world, true


def possible(scene, premises):
    return [(w, t) for w, t in worlds(scene) if set(premises) <= t]


def proofs(scene, sources, target):
    """Exhaust all source subsets, including the empty set. Reject vacuous entailment."""
    groups = []
    for size in range(len(sources) + 1):
        for subset in combinations(sources, size):
            models = possible(scene, [sources[i] for i in subset])
            if models and all(target in t for _, t in models):
                if not any(set(g) <= set(subset) for g in groups):
                    groups.append(list(subset))
    return groups


def indices(names):
    return dict(enumerate(names, 1))


def counts(bits):
    return {"true": sum(bits), "total": len(bits)}


class FrozenBank(unittest.TestCase):
    def exact(self, actual, expected):
        # Also reject boolean source numbers and numeric decisions.
        self.assertEqual(canonical(actual), canonical(expected))

    def test_freeze_and_separation(self):
        with self.assertRaises(ValueError):
            json.loads('{"id":0,"id":1}', object_pairs_hook=unique)
        for filename, digest in (
            ("items.json", "47039b83e5f5a5689c2b85cab08bba02b26aefd66eda1a3a431d03962733d5c9"),
            ("oracle.json", "7eeb617427348b76c6f413557010fa86684f43f740f62b4be804238130a4f088"),
        ):
            self.assertEqual(sha256((HERE / filename).read_bytes()).hexdigest(), digest)
        self.assertEqual([p["id"] for p in RECORDS], sorted(PLAN))
        self.assertEqual(len(PACKETS), 10)
        self.assertEqual(len({p["answer"][0] for p in RECORDS}), 10)
        for field in ("question", "facts", "excerpts", "bibliography"):
            self.assertEqual(len({canonical(p[field]) for p in RECORDS}), 5)

        def materials(rows):
            return {text for p in rows for text in
                    (p["id"], p["question"], *p["answer"], *p["facts"], *p["excerpts"],
                     *(b["title"] for b in p["bibliography"]))}

        for folder in ("relation_controls26", "adjunct_controls26"):
            prior = read(HERE.parent / folder / "items.json")
            self.assertTrue(materials(RECORDS).isdisjoint(materials(prior)))
            for study in ("Talvero", "Arvessa", "Renvik", "Kestalo", "Ormelle"):
                self.assertNotIn(study.casefold(), canonical(prior).casefold())

    def test_materials(self):
        points = set()
        for k, (scene, names) in PLAN.items():
            p = PACKETS[k].copy()
            self.assertEqual(p.pop("id"), sha256(canonical(p).encode()).hexdigest()[:10])
            self.assertEqual(set(p), {"question", "answer", "facts", "links", "excerpts", "bibliography"})
            self.assertRegex(p["question"], r"^What [A-Za-z ]+\?$")
            fact, documents = SOURCES[scene]
            self.exact(p["links"], [list(indices(documents))])
            self.assertEqual(len(p["bibliography"]), len(documents))
            for book in p["bibliography"]:
                self.assertEqual(set(book), {"title", "year"})
                self.assertIs(type(book["year"]), int)
                self.assertTrue(book["title"].strip())
            answer, = p["answer"]
            reference, = p["facts"]
            self.assertEqual(reference, KEY["atoms"][fact]["proposition"])
            self.assertEqual(len(p["excerpts"]), len(documents))
            visible = " ".join([p["question"], answer, reference, *p["excerpts"],
                                *(b["title"] for b in p["bibliography"])])
            self.assertTrue(visible.isascii())
            self.assertNotRegex(visible.lower(), r"oracle|fixture|proof|variant|strict|adjunct|countermodel|"
                                                 r"\b(ap|e37|pair|control|shadow)\b|[{}\[\]_/<>]")
            self.assertFalse(any(i in visible for i in PLAN))
            # Each independent answer clause has a single point outside its bounds.
            clauses = answer.split(", and ")
            self.assertEqual(len(clauses), len(names))
            for clause, name in zip(clauses, names):
                value = KEY["atoms"][name]["conditions"]["value"]
                self.assertEqual(re.findall(r"\d+", clause.split("(")[0]), [str(value)])
                points.add(value)
                self.assertIn(KEY["atoms"][name]["literal"], clause)
            for text, atoms in [(answer, names), (reference, [fact]), *zip(p["excerpts"], [[d] for d in documents])]:
                self.assertRegex(text, r"^[^.]+\.$")
                for name in atoms:
                    self.check_text(text, name)
        self.assertEqual(len(points), 6)  # Five requested points and the separate mass result.

    def check_text(self, text, name):
        atom = KEY["atoms"][name]
        self.assertIn(atom["literal"], text)
        c = atom["conditions"]
        for field in ("study", "population", "run", "time", "setting", "outcome", "unit", "method"):
            if field in c:
                self.assertIn(c[field], text)
        if "value" in c:
            self.assertIn(f"{c['value']} {c['unit']}", text)
        if "lower" in c:
            self.assertIn(f"{c['confidence']} confidence interval", text)
            self.assertIn(f"{c['lower']} to {c['upper']} {c['unit']}", text)

    def test_pair_edits(self):
        self.assertEqual(KEY["version"], "E24")
        self.assertEqual(set(KEY), {"version", "rules", "pairs", "atoms", "countermodels",
                                    "items", "AP", "after_E"})
        self.assertEqual(set(KEY["rules"]), {"same", "join", "project"})
        self.assertEqual(len(KEY["pairs"]), 5)
        self.assertEqual(set(KEY["items"]), set(PLAN))
        for section in ("AP", "after_E"):
            self.assertEqual(set(KEY[section]), {"policy", "items"})
            self.assertEqual(set(KEY[section]["items"]), set(PLAN))
            self.assertTrue(KEY[section]["policy"].strip())
        for pair, (a, b, axis, old, new, _, _) in zip(KEY["pairs"], EDITS.values()):
            self.assertTrue(pair["expected_change"].strip())
            self.exact(pair, dict(source=a, variant=b, axis=axis, field="answer", sentence=1,
                                  expected_change=pair["expected_change"]))
            text, = PACKETS[a]["answer"]
            self.assertEqual(text.count(old), 1)
            self.exact(PACKETS[b], dict(PACKETS[a], id=b, answer=[text.replace(old, new)]))

    def test_scoped_attributes(self):
        beads = dict(study="Talvero", population="all glass beads", run="Amber run",
                     outcome="mean settling time", unit="seconds")
        plates = dict(study="Arvessa", population="all copper plates",
                      outcome="mean groove depth", unit="micrometers")
        relays = dict(study="Renvik", population="all relay modules",
                      outcome="mean signal delay", unit="milliseconds")
        gliders = dict(study="Kestalo", population="all paper gliders", setting="hall test")
        chimes = dict(study="Ormelle", population="all bronze chimes", time="morning session",
                      outcome="mean peak frequency", unit="hertz")
        scopes = dict(settling=beads, interval=beads, depth=plates, method=plates,
                      startup=dict(relays, time="startup"), shutdown=dict(relays, time="shutdown"),
                      distance=dict(gliders, outcome="mean flight distance", unit="meters"),
                      mass=dict(gliders, outcome="mean mass", unit="grams"),
                      frequency=chimes, morning=chimes, evening=dict(chimes, time="evening session"))
        self.assertEqual(set(KEY["atoms"]), set(CLAIMS))
        for name, fields in CLAIMS.items():
            atom = KEY["atoms"][name]
            self.assertEqual(set(atom), {"conditions", "proposition", "predicate", "literal"})
            scope = scopes[next(iter(fields))]
            c = scope.copy()
            for slot, value in fields.items():
                self.exact(scopes[slot], scope)
                if isinstance(value, list):
                    c.update(confidence="95%", lower=value[0], upper=value[1])
                elif slot == "method":
                    c.update(method=value)
                else:
                    c.update(value=value)
            self.exact(atom["conditions"], c)
            prefix = "" if "value" in c else "reported interval for "
            self.assertEqual(atom["predicate"], prefix + c["outcome"])
            self.check_text(atom["proposition"], name)
            if name in CORES:
                self.exact({k: v for k, v in c.items() if k not in {"confidence", "lower", "upper", "method"}},
                           KEY["atoms"][CORES[name]]["conditions"])
        method, = PACKETS[EDITS["plates"][1]]["answer"]
        self.assertIn("measured by optical profilometry", method)
        self.assertIn("how was it measured", PACKETS[EDITS["plates"][0]]["question"])
        self.assertIn("on every plate", PACKETS[EDITS["plates"][0]]["excerpts"][0])
        self.assertIn("sole estimate", PACKETS[EDITS["beads"][0]]["excerpts"][1])
        self.assertIn("only reported", PACKETS[EDITS["chimes"][1]]["excerpts"][2])

    def certificate(self, k, axis, sources, name, by):
        scene, _ = PLAN[k]
        goal = CORES.get(name, name) if axis == "AP" else name
        groups = proofs(scene, sources, goal)
        models = possible(scene, sources.values())
        self.assertTrue(models)
        if groups:
            self.assertEqual(len(groups), 1)
            selected, = groups
            rule = "join" if len(selected) > 1 else "same"
            if goal != name:
                rule = "exact_core"
            elif len(selected) == 1 and sources[selected[0]] != goal:
                rule = "project"
            expected = {"rule": rule, "proof_sets": groups, "from": [g[0] for g in groups if len(g) == 1]}
        else:
            selected = list(sources)
            witness = by["countermodel"]
            model = KEY["countermodels"][witness]
            self.assertEqual(set(model), {"scenario", "values", "reason"})
            self.assertEqual(model["scenario"], scene)
            self.assertTrue(model["reason"].strip())
            self.assertIn(canonical(model["values"]), {canonical(w) for w, t in models if goal not in t})
            relation = "underdetermined" if any(goal in t for _, t in models) else "contradicted"
            expected = dict(proof_sets=[], countermodel=witness, relation=relation)
        if axis == "AP":
            expected["core"] = goal
        anchors = []
        for i in selected:
            name = sources[i]
            anchor = dict(source=i, atom=name, literal=KEY["atoms"][name]["literal"])
            if axis == "E":
                anchor.update(quote=PACKETS[k]["excerpts"][i - 1])
            anchors.append(anchor)
        expected["anchors" if groups else "insufficient"] = anchors
        self.exact(by, expected)
        return groups

    def check_case(self, k, case, shadow, gated):
        scene, names = PLAN[k]
        fact, docs = SOURCES[scene]
        linked = {i: docs[i - 1] for i in PACKETS[k]["links"][0]}
        self.assertEqual(set(case), {"group", "scenario", "expected_decomposition", "references",
                                     "excerpt_atoms", "M", "E"})
        self.assertEqual((case["group"], case["scenario"]), ("main", scene))
        self.exact(case["excerpt_atoms"], [[d] for d in docs])
        units = case["expected_decomposition"]
        ref, = case["references"]
        self.exact([(u["sentence"], u["atom"]) for u in units], [(1, n) for n in names])
        self.assertEqual(set(ref), {"fact", "atom", "R", "R_by"})
        self.exact([ref["fact"], ref["atom"]], [1, fact])
        self.assertEqual(len(shadow["AP_by"]), len(names))
        used = set()

        def verify(axis, premises, name, by):
            groups = self.certificate(k, axis, premises, name, by)
            if not groups:
                used.add(by["countermodel"])
            return groups

        p, e, ap, conditional = [], [], [], []
        for name, u, alternative in zip(names, units, shadow["AP_by"]):
            self.assertEqual(set(u), {"sentence", "atom", "P", "P_by", "E", "E_by"})
            strict = verify("P", {1: fact}, name, u["P_by"])
            core = verify("AP", {1: fact}, name, alternative)
            evidence = verify("E", linked, name, u["E_by"])
            self.assertIs(u["P"], bool(strict))
            self.assertIs(u["E"], bool(evidence))
            p.append(bool(strict))
            ap.append(bool(core))
            e.append(bool(evidence))
            conditional.append([dict(facts=f, documents=d) for f in core for d in evidence])

        recall = verify("R", indices(names), fact, ref["R_by"])
        self.assertIs(ref["R"], bool(recall))
        self.exact(case["M"], dict(precision=counts(p), recall=counts([bool(recall)])))
        self.exact(case["E"], counts(e))
        self.exact(shadow, dict(AP=ap, AP_by=shadow["AP_by"]))
        supported = any(all(e[i - 1] for i in group) for group in recall)
        self.exact(gated, dict(P=[x and y for x, y in zip(p, e)], R=[supported],
                               AP=[bool(g) for g in conditional], AP_proof_sets=conditional))
        return used

    def test_all_proofs_and_countermodels(self):
        used = set()
        for k in PLAN:
            with self.subTest(packet=k):
                used.update(self.check_case(k, KEY["items"][k], KEY["AP"]["items"][k],
                                            KEY["after_E"]["items"][k]))
        self.assertEqual(used, set(KEY["countermodels"]))

    def test_paired_invariants(self):
        # Each row is strict P, R, exact E groups in U order, AP, then P/R/AP after E.
        clean = ("1", "1", [[[1]]], "1", "1", "1", "1")
        second = ("1", "1", [[[2]]], "1", "1", "1", "1")
        expected = {
            "beads": (clean, ("0", "1", [[[1, 2]]], "1", "0", "1", "1")),
            "plates": (clean, ("0", "1", [[[1]]], "1", "0", "1", "1")),
            "relays": (second, ("0", "0", [[[1]]], "0", "0", "0", "0")),
            "gliders": (second, ("10", "1", [[[2]], [[1]]], "10", "10", "1", "10")),
            "chimes": (("0", "1", [[[1, 3]]], "1", "0", "1", "1"),
                       ("0", "1", [[]], "1", "0", "0", "0")),
        }

        def bits(values):
            return "".join("1" if x else "0" for x in values)

        for scene, pair in expected.items():
            for k, reading in zip(EDITS[scene][:2], pair):
                case, shadow, after = (section["items"][k] for section in (KEY, KEY["AP"], KEY["after_E"]))
                units = case["expected_decomposition"]
                self.exact((bits(u["P"] for u in units), bits(r["R"] for r in case["references"]),
                            [u["E_by"]["proof_sets"] for u in units], bits(shadow["AP"]),
                            bits(after["P"]), bits(after["R"]), bits(after["AP"])), reading)
        a, b = EDITS["gliders"][:2]
        for section in ("expected_decomposition", "references"):
            self.exact(KEY["items"][a][section][0], KEY["items"][b][section][0])
        a, b = EDITS["chimes"][:2]
        self.exact(KEY["AP"]["items"][a], KEY["AP"]["items"][b])

    def test_missing_or_misbound_premises(self):
        # Vary the allowed document subset in memory, keeping the answer and fact fixed.
        for scene, target, required in (("beads", "settling_ci", [1, 2]),
                                        ("chimes", "frequency_ci", [1, 3])):
            _, docs = SOURCES[scene]
            for missing in required:
                remaining = {i: d for i, d in indices(docs).items() if i != missing}
                self.assertEqual(proofs(scene, remaining, target), [])
        self.assertEqual(proofs("chimes", {1: "frequency", 2: "evening_bounds"}, "frequency_other_ci"), [])
        self.assertEqual(proofs("plates", {1: "depth"}, "depth_method"), [])
        self.assertEqual(proofs("relays", {2: "startup"}, "shutdown"), [])
        self.assertEqual(proofs("gliders", {2: "distance"}, "mass"), [])

    def test_corrupt_keys_are_rejected(self):
        for scene, damage in (
            ("beads", lambda u, r, a, g: u[0].update(P=True)),
            ("beads", lambda u, r, a, g: u[0]["E_by"].update(proof_sets=[[1], [2]])),
            ("beads", lambda u, r, a, g: a["AP_by"][0].update(proof_sets=[[1, 2]])),
            ("plates", lambda u, r, a, g: u[0]["P_by"].update(relation="contradicted")),
            ("plates", lambda u, r, a, g: u[0]["E_by"]["anchors"][0].update(quote="43 micrometers")),
            ("relays", lambda u, r, a, g: a["AP_by"][0].update(core="startup", proof_sets=[[1]])),
            ("relays", lambda u, r, a, g: u[0]["E_by"].update(proof_sets=[[2]])),
            ("gliders", lambda u, r, a, g: u.pop()),
            ("gliders", lambda u, r, a, g: a.update(AP=[True, True])),
            ("chimes", lambda u, r, a, g: u[0]["E_by"].update(proof_sets=[[1, 2]])),
            ("chimes", lambda u, r, a, g: r.update(R=False)),
            ("chimes", lambda u, r, a, g: a.update(AP=[False])),
            ("chimes", lambda u, r, a, g: g.update(AP=[True])),
            ("chimes", lambda u, r, a, g: g.update(R=[True])),
        ):
            k = EDITS[scene][1]
            case, shadow, after = (deepcopy(s["items"][k]) for s in (KEY, KEY["AP"], KEY["after_E"]))
            damage(case["expected_decomposition"], case["references"][0], shadow, after)
            with self.assertRaises(AssertionError):
                self.check_case(k, case, shadow, after)


if __name__ == "__main__":
    unittest.main()
