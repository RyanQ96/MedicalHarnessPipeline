"""Static checks of the E17 fixtures and proof certificates. No evaluator interface."""

import json
import unittest
from pathlib import Path


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def read(name):
    text = Path(__file__).with_name(name).read_text(encoding="utf-8")
    return json.loads(text, object_pairs_hook=unique)


RECORDS = read("items.json")
ITEMS = {item["id"]: item for item in RECORDS}
KEY = read("oracle.json")
CASES = KEY["items"]
ATOMS = KEY["atoms"]
MODELS = KEY["countermodels"]

# Handwritten expectations, in U order for P/E and fact order for R.
# Each vector is a string of booleans in the column order P, R, E.
EXPECTED = {
    "63aeba9b7a": ("loading full",                 "11",   "11",  "11"),
    "be0d792db1": ("loading full",                 "11",   "11",  "11"),
    "97234ad393": ("loading full",                 "11",   "11",  "11"),
    "44cf6f59e6": ("loading full",                 "11",   "11",  "11"),
    "c9e74dc7f3": ("loading novice",               "10",   "10",  "11"),
    "14787b6478": ("loading reversed",             "10",   "10",  "10"),
    "ef69e6169b": ("report some",                  "11",   "11",  "11"),
    "3c75473807": ("entry some",                   "01",   "01",  "01"),
    "8f840c6d9b": ("report six",                   "10",   "11",  "11"),
    "39991d51f4": ("report six",                   "10",   "11",  "01"),
    "7346868710": ("estimate_n estimate_e no_detection review", "1110", "111", "1111"),
    "cf0cb22828": ("estimate_n estimate_e proof review",        "1100", "110", "1101"),
}
# Each row fixes sentence ownership, reference meanings and excerpt meanings.
LAYOUT = {
    "shelf": ([1, 2], ["loading", "full"], [["full", "novice"], ["loading"]]),
    "stencil": ([1, 2], ["report", "some"], [["both", "report", "six"], ["six"]]),
    "grid": ([1, 1, 2, 3], ["estimate_n", "estimate_e", "no_detection"],
             [["estimate_n", "estimate_e", "no_detection", "disclaimer"], ["review"]]),
}


def holds(world):
    """Interpret only the eleven hand-built countermodels, with exact numbers."""
    v = world["values"]
    if world["scenario"] == "shelf":
        n, e = v["novice_s"], v["experienced_s"]
        # One observation per cell suffices. Compare sums to twice the mean.
        novice = n["level"] - n["tilted"]
        total = novice + e["level"] - e["tilted"]
        truth = {"loading": v["loading_s"] == 36, "novice": novice == 4,
                 "full": total == 8, "reversed": total == -8}
    elif world["scenario"] == "stencil":
        scores = v["apprentice_means_by_week"]
        truth = {"entry": v["eligible"] == ["apprentices"],
                 "both": set(v["eligible"]) == {"apprentices", "instructors"},
                 "report": v["reporting_rule"] == "apprentices only",
                 "some": 17 in scores.values(), "six": scores["6"] == 17}
    elif world["scenario"] == "grid":
        truth = {"estimate_n": v["novice_estimate_s"] == 2,
                 "estimate_e": v["experienced_estimate_s"] == 3,
                 "review": v["review_certainty"] == "low"}
        for claim in ("no_detection", "proof", "disclaimer"):
            truth[claim] = claim in v["author_statements"]
    else:
        raise ValueError(world["scenario"])
    return {atom for atom, value in truth.items() if value}


class Fixtures(unittest.TestCase):
    def test_blind_schema_and_references(self):
        self.assertEqual(len(RECORDS), 12)
        self.assertEqual(set(ITEMS), set(EXPECTED))
        self.assertEqual(set(ITEMS), set(CASES))
        for key, item in ITEMS.items():
            with self.subTest(key=key):
                self.assertRegex(key, r"^[a-f0-9]{10}$")
                self.assertEqual(set(item), {"id", "question", "answer", "facts",
                                             "links", "excerpts", "bibliography"})
                self.assertRegex(item["question"], r"^What [^?!.0-9]+\?$")
                for field in ("answer", "facts", "excerpts"):
                    self.assertIsInstance(item[field], list)
                    self.assertTrue(item[field])
                    for s in item[field]:
                        self.assertTrue(s.isascii() and s.strip() == s and s.endswith("."))
                        if field != "excerpts":
                            self.assertEqual(s.count("."), 1)
                self.assertEqual(len(item["answer"]), len(item["links"]))
                self.assertEqual(len(item["bibliography"]), len(item["excerpts"]))
                for doc in item["bibliography"]:
                    self.assertEqual(set(doc), {"title", "year"})
                    self.assertTrue(doc["title"].isascii() and doc["title"].strip())
                    self.assertIs(type(doc["year"]), int)
                for links in item["links"]:
                    self.assertIsInstance(links, list)
                    self.assertTrue(links and len(set(links)) == len(links))
                    for i in links:
                        self.assertIs(type(i), int)
                        self.assertIn(i, range(1, len(item["excerpts"]) + 1))

    def test_complete_decomposition_and_polarity(self):
        seen = set()
        for key, case in CASES.items():
            with self.subTest(key=key):
                self.assertEqual(case["group"], "main")
                sentences, facts, docs = LAYOUT[case["scenario"]]
                units, refs = case["expected_decomposition"], case["references"]
                self.assertEqual([u["sentence"] for u in units], sentences)
                self.assertEqual(set(sentences), set(range(1, len(ITEMS[key]["answer"]) + 1)))
                self.assertEqual([r["fact"] for r in refs], list(range(1, len(ITEMS[key]["facts"]) + 1)))
                self.assertEqual([r["atom"] for r in refs], facts)
                self.assertEqual(case["excerpt_atoms"], docs)
                self.assertEqual(len(ITEMS[key]["excerpts"]), len(docs))
                atoms, p, r, e = EXPECTED[key]
                self.assertEqual([u["atom"] for u in units], atoms.split())
                for rows, axis, bits in [(units, "P", p), (refs, "R", r), (units, "E", e)]:
                    for row in rows:
                        self.assertIs(type(row[axis]), bool)
                    self.assertEqual("".join(str(int(row[axis])) for row in rows), bits)
                seen.update(atoms.split() + facts)
                seen.update(a for doc in docs for a in doc)
        self.assertEqual(seen, set(ATOMS))
        for atom in ATOMS.values():
            self.assertTrue(atom["predicate"] and atom["conditions"] and atom["proposition"])

    def test_shared_conditions(self):
        for key, case in CASES.items():
            units = case["expected_decomposition"]
            s = ITEMS[key]["answer"]
            if case["scenario"] == "shelf":
                b = units[1]["binding"]
                self.assertEqual(b, {"phrase": "this design", "antecedent": "the tilted shelf",
                                     "sentence": 1})
                self.assertIn(b["antecedent"], s[0].lower())
                self.assertIn(b["phrase"], s[1])
                self.assertEqual(ATOMS[units[1]["atom"]]["conditions"]["outcome"], "unloading time")
            if case["scenario"] == "grid":
                for i, group in enumerate(("novice operators", "experienced operators")):
                    a = ATOMS[units[i]["atom"]]
                    self.assertEqual(a["predicate"], "estimated reduction")
                    self.assertEqual(a["conditions"]["population"], group)
                    self.assertEqual(a["conditions"]["reduction"], i + 2)
                    self.assertEqual(a["conditions"]["comparison"], "grid versus plain display")
                self.assertIn("2 seconds for novice operators and 3 seconds for experienced operators", s[0])

    def test_scientific_contrasts(self):
        c = {name: atom["conditions"] for name, atom in ATOMS.items()}
        self.assertEqual((c["loading"]["value"], c["loading"]["unit"]), (36, "seconds"))
        self.assertEqual(c["full"], dict(population="full sample of operators", outcome="unloading time",
                                         shorter="tilted", longer="level", difference=4, unit="seconds"))
        self.assertEqual(c["novice"], dict(c["full"], population="novice operators"))
        self.assertEqual(c["reversed"], dict(c["full"], shorter="level", longer="tilted"))
        self.assertEqual(c["report"]["restriction"], "reporting of mean copying scores")
        self.assertEqual(c["entry"], dict(c["report"], restriction="eligibility for enrollment"))
        self.assertEqual(c["some"], dict(study="stencil", population="apprentices", outcome="copying score",
                                         value=17, unit="points", session="at least one follow-up session"))
        self.assertEqual(c["six"], dict(c["some"], session="the six-week follow-up session"))
        self.assertEqual(c["no_detection"]["content"], "found no evidence of effect modification")
        self.assertEqual(c["proof"], dict(c["no_detection"], content="proved exact equality of effects"))
        self.assertEqual(c["review"]["certainty"], "low")

    def test_exact_minimal_edits(self):
        # Only the named replacement is permitted, including for the link-only pair.
        edits = {
            "word_order": ("With the tilted shelf, the study team recorded a mean loading time of 36 seconds.",
                           "The study team recorded a mean loading time of 36 seconds with the tilted shelf."),
            "unit_spelling": ("36 seconds", "36 s"),
            "voice": ("the study team recorded a mean loading time of 36 seconds",
                      "a mean loading time of 36 seconds was recorded by the study team"),
            "population": ("For the full sample of operators", "Among novice operators"),
            "arm_order": ("with this design than with a level shelf", "with a level shelf than with this design"),
            "protocol_scope": ("required mean copying scores to be reported for apprentices only",
                               "restricted eligibility for enrollment to apprentices"),
            "follow_up": ("one or more follow-up sessions", "the six-week follow-up session"),
            "citation": ([1], [2]),
            "author_conclusion": (
                "found no evidence that the grid's effect on mean search time differed between novice and experienced operators",
                "proved that the grid had exactly the same effect on mean search time for novice and experienced operators"),
        }
        pairs = KEY["pairs"]
        self.assertCountEqual([p["axis"] for p in pairs], list(edits))
        self.assertEqual({p[k] for p in pairs for k in ("source", "variant")}, set(ITEMS))
        for pair in pairs:
            with self.subTest(axis=pair["axis"]):
                a, b = ITEMS[pair["source"]], ITEMS[pair["variant"]]
                field, i = pair["field"], pair["sentence"] - 1
                self.assertEqual({k for k in a if a[k] != b[k]}, {"id", field})
                self.assertIn(i, range(len(a["answer"])))
                before, after = edits[pair["axis"]]
                changed = a[field].copy()
                if pair["axis"] == "citation":
                    self.assertEqual(field, "links")
                    self.assertEqual(changed[i], before)
                    changed[i] = after
                else:
                    self.assertEqual(field, "answer")
                    self.assertEqual(changed[i].count(before), 1)
                    changed[i] = changed[i].replace(before, after)
                self.assertEqual(changed, b[field])

    def test_derivations_and_full_premise_countermodels(self):
        used = set()
        for key, case in CASES.items():
            units, refs = case["expected_decomposition"], case["references"]
            # Keep indices in the original lists. E uses document numbers, even
            # if only the second excerpt is attached to the current sentence.
            answers = {i: [u["atom"]] for i, u in enumerate(units, 1)}
            facts = {r["fact"]: [r["atom"]] for r in refs}
            for axis, rows in [("P", units), ("R", refs), ("E", units)]:
                for i, row in enumerate(rows, 1):
                    with self.subTest(key=key, axis=axis, index=i):
                        if axis == "E":
                            links = ITEMS[key]["links"][row["sentence"] - 1]
                            sources = {j: case["excerpt_atoms"][j - 1] for j in links}
                        else:
                            sources = facts if axis == "P" else answers
                        by = row[axis + "_by"]
                        goal = row["atom"]
                        if row[axis]:
                            self.assertIn(by["rule"], {"same", "witness"})
                            need = goal
                            if by["rule"] == "witness":
                                self.assertEqual(goal, "some")
                                need = "six"
                            self.assertTrue(by["from"])
                            for j in by["from"]:
                                self.assertIn(j, sources)
                                self.assertIn(need, sources[j])
                        else:
                            name = by["countermodel"]
                            world = MODELS[name]
                            used.add(name)
                            self.assertTrue(world["reason"])
                            self.assertEqual(world["scenario"], case["scenario"])
                            true = holds(world)
                            required = {a for group in sources.values() for a in group}
                            self.assertLessEqual(required, true)
                            self.assertNotIn(goal, true)
        self.assertEqual(used, set(MODELS))

    def test_citation_isolation(self):
        case = CASES["39991d51f4"]
        item = ITEMS["39991d51f4"]
        self.assertEqual(item["links"], [[2], [1, 2]])
        self.assertIn("report", case["excerpt_atoms"][0])
        self.assertNotIn("report", case["excerpt_atoms"][1])
        self.assertIn("required mean copying scores", item["excerpts"][0])
        self.assertEqual(item["excerpts"][1], item["answer"][1])
        first, second = case["expected_decomposition"]
        self.assertTrue(first["P"] and not first["E"])
        self.assertTrue(second["E"] and not second["P"])
        self.assertTrue(all(r["R"] for r in case["references"]))


if __name__ == "__main__":
    unittest.main()
