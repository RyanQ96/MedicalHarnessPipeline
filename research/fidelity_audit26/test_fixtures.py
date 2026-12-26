"""Independent checks on two frozen synthetic files. No reader or generator imports."""

import json
import re
import unittest
from itertools import combinations, product
from pathlib import Path


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def read(name):
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"), object_pairs_hook=unique)


RECORDS = read("items.json")
ITEMS = {x["id"]: x for x in RECORDS}
KEY = read("oracle.json")
CASES = KEY["items"]
ATOMS = KEY["atoms"]

# Independent inventories in sentence order, fact order, then document order.
LAYOUT = {
    "directions": ("sites/card_itt card_pp/map_pp/conclusion", "sites map_pp card_pp card_itt conclusion",
                   "sites sets card_itt map_itt card_pp map_pp conclusion"),
    "diaries": ("registration/text mail/rural_mail rural_text", "registration mail rural_text text rural_mail",
                "registration/text mail rural_text rural_mail"),
    "calls": ("callback_count hold_count/callback_first hold_first", "hold_count callback_count hold_first callback_first",
              "callback_count hold_count callback_first hold_first callback_all"),
    "shuttles": ("drift_wait drift_use/marsh_wait marsh_use/agreement", "drift_use marsh_wait marsh_use drift_wait",
                 "drift_wait drift_use/marsh_wait marsh_use"),
}

# P, R, E. R is indexed by the original facts, never by sentence or claim number.
EXPECTED = {
    "97f5de992f": ("directions", "11111", "11111", "11111"),
    "7b2a42a298": ("directions", "11111", "10111", "11111"),
    "05bb311c5a": ("diaries",    "11111", "11111", "11111"),
    "d8b04c46e7": ("diaries",    "11110", "11011", "11110"),
    "6734af7224": ("calls",      "1111",  "1111",  "1111"),
    "53a2718d15": ("calls",      "1101",  "1110",  "1111"),
    "df963a5457": ("shuttles",   "11111", "1111",  "11110"),
    "993d665ba4": ("shuttles",   "11111", "1111",  "11111"),
}


def truth(scenario, v):
    """Evaluate the fixed propositions on constructed alternatives using exact arithmetic."""
    if scenario == "directions":
        true = {"sets": True, "sites": v["region"] == "Upper Bay",
                "card_itt": v["card_itt"] == "9.3", "map_itt": v["map_itt"] == "9.6",
                "card_pp": v["card_pp"] == "8.2", "map_pp": v["map_pp"] == "8.7",
                "map_some": "8.7" in (v["map_itt"], v["map_pp"]),
                "conclusion": v["author_conclusion"] == "non-inferior"}
    elif scenario == "diaries":
        n = v["per_cell"]
        true = {"registration": v["identifier"] == "TLR-8042",
                "text": 100 * (v["rural_text"] + v["other_text"]) == 82 * 2 * n,
                "mail": 100 * (v["rural_mail"] + v["other_mail"]) == 76 * 2 * n,
                "rural_text": 100 * v["rural_text"] == 78 * n,
                "rural_alt": 100 * v["rural_text"] == 82 * n,
                "rural_mail": 100 * v["rural_mail"] == 71 * n}
    elif scenario == "calls":
        calls = v["callback_minutes"]
        true = {"callback_count": v["callback_count"] == 68, "hold_count": v["hold_count"] == 73,
                "callback_first": calls[0] == 6, "hold_first": v["hold_minutes"][0] == 9,
                "callback_all": sum(calls) == 6 * len(calls)}
    elif scenario == "shuttles":
        d = v["drift_open"] - v["drift_timed"]
        m = v["marsh_open"] - v["marsh_timed"]
        true = {"drift_wait": d == 4, "marsh_wait": m == 7, "agreement": d * m > 0,
                "drift_use": v["drift_use"] == 84, "marsh_use": v["marsh_use"] == 91}
    else:
        raise ValueError(scenario)
    return {k for k, ok in true.items() if ok}


# Vary each relevant quantity. The same sign can have different magnitudes.
# Each caller makes two calls and each diary cell contains 100 participants.
DOMAINS = {
    "directions": dict(region=["Upper Bay", "Lower Bay"], author_conclusion=["non-inferior", "inconclusive"],
                       card_itt=["9.3", "9.4"], map_itt=["9.6", "8.7"], card_pp=["8.2", "8.9"], map_pp=["8.7", "8.5"]),
    "diaries": dict(identifier=["TLR-8042", "TLR-8052"], per_cell=[100],
                    rural_text=[78, 82, 80], other_text=[86, 82, 84], rural_mail=[71, 75], other_mail=[81, 77]),
    "calls": dict(callback_count=[68, 69], hold_count=[73, 74],
                  callback_minutes=list(product([5, 6], [6, 7, 8])), hold_minutes=[[9, 10], [8, 10]]),
    "shuttles": dict(drift_open=[12], drift_timed=[8, 9, 16], drift_use=[84, 83],
                     marsh_open=[10], marsh_timed=[3, 4, 17], marsh_use=[91, 90]),
}
WORLDS = {s: [truth(s, dict(zip(d, values))) for values in product(*d.values())] for s, d in DOMAINS.items()}


def proofs(worlds, sources, goal):
    """Try every source subset. Return only inclusion-minimal sufficient sets."""
    result = []
    for n in range(len(sources) + 1):
        for subset in combinations(sorted(sources), n):
            if any(set(p) <= set(subset) for p in result):
                continue
            required = set().union(*(sources[i] for i in subset))
            if all(goal in w for w in worlds if required <= w):
                result.append(list(subset))
    return result


class Fixtures(unittest.TestCase):
    def test_staged_boundary(self):
        self.assertEqual(len(RECORDS), 8)
        self.assertEqual([x["id"] for x in RECORDS], sorted(EXPECTED))
        self.assertEqual(set(CASES), set(EXPECTED))
        for k, x in ITEMS.items():
            self.assertRegex(k, r"^[0-9a-f]{10}$")
            self.assertEqual(set(x), {"id", "question", "answer", "facts", "links", "excerpts", "bibliography"})
            self.assertRegex(x["question"], r"^What [a-zA-Z ]+\?$")
            for field in ("answer", "facts", "excerpts"):
                self.assertIsInstance(x[field], list)
                for s in x[field]:
                    self.assertTrue(s.strip() == s and s.endswith(".") and s.replace("·", ".").isascii())
                    if field != "excerpts":
                        self.assertNotRegex(s[:-1], r"\.(?![0-9])")
            self.assertEqual(len(x["links"]), len(x["answer"]))
            self.assertEqual(len(x["excerpts"]), len(x["bibliography"]))
            for b in x["bibliography"]:
                self.assertEqual(set(b), {"title", "year"})
                self.assertTrue(b["title"].strip())
                self.assertIs(type(b["year"]), int)
            for docs in x["links"]:
                self.assertIsInstance(docs, list)
                self.assertTrue(docs and docs == sorted(set(docs)))
                for j in docs:
                    self.assertIs(type(j), int)
                    self.assertIn(j, range(1, len(x["excerpts"]) + 1))
            prose = " ".join([x["question"], *x["answer"], *x["facts"], *x["excerpts"],
                              *(b["title"] for b in x["bibliography"])])
            self.assertNotRegex(prose.lower(), r"oracle|calibrat|proof|fixture|dq24|e23|countermodel|variant|"
                                                r"\b(?:pair|claim|judge|score|precision|recall|synthetic)\b|[{}\[\]_/<>]")
            self.assertFalse(any(i in prose for i in ITEMS))

    def test_only_declared_edits(self):
        edits = [
            ("97f5de992f", "7b2a42a298", "analysis_set", "answer", 3,
             "the per-protocol set", "at least one analysis set"),
            ("05bb311c5a", "d8b04c46e7", "subgroup_value", "answer", 3, "78%", "82%"),
            ("6734af7224", "53a2718d15", "event_scope", "facts", 4,
             "only the first call from each caller", "all calls, including repeat calls"),
            ("df963a5457", "993d665ba4", "summary_links", "links", 3, [1], [1, 2]),
        ]
        self.assertEqual(len(KEY["pairs"]), len(edits))
        for pair, (a, b, axis, field, pos, old, new) in zip(KEY["pairs"], edits):
            self.assertEqual((pair["source"], pair["variant"], pair["axis"], pair["field"]), (a, b, axis, field))
            self.assertEqual(pair["fact" if field == "facts" else "sentence"], pos)
            self.assertTrue(pair["expected_change"])
            values = ITEMS[a][field].copy()
            if field == "links":
                self.assertEqual(values[pos - 1], old)
                values[pos - 1] = new
            else:
                self.assertEqual(values[pos - 1].count(old), 1)
                values[pos - 1] = values[pos - 1].replace(old, new)
            self.assertEqual(dict(ITEMS[a], id=b, **{field: values}), ITEMS[b])

    def test_decomposition_and_verdicts(self):
        seen = set()
        for k, (scenario, p, r, e) in EXPECTED.items():
            x, case = ITEMS[k], CASES[k]
            self.assertEqual((case["group"], case["scenario"]), ("main", scenario))
            answers, facts, docs = LAYOUT[scenario]
            if k == "7b2a42a298":
                answers = answers.replace("map_pp", "map_some")
            if k == "d8b04c46e7":
                answers = answers.replace("rural_text", "rural_alt")
            if k == "53a2718d15":
                facts = facts.replace("callback_first", "callback_all")
            units, refs = case["expected_decomposition"], case["references"]
            self.assertEqual([(u["sentence"], u["atom"]) for u in units],
                             [(i, a) for i, s in enumerate(answers.split("/"), 1) for a in s.split()])
            self.assertEqual(len(answers.split("/")), len(x["answer"]))
            self.assertEqual([(f["fact"], f["atom"]) for f in refs], list(enumerate(facts.split(), 1)))
            self.assertEqual([ATOMS[a]["proposition"] for a in facts.split()], x["facts"])
            self.assertEqual(case["excerpt_atoms"], [s.split() for s in docs.split("/")])
            self.assertEqual(len(case["excerpt_atoms"]), len(x["excerpts"]))
            for axis, rows, bits, count in (("P", units, p, case["M"]["precision"]),
                                            ("R", refs, r, case["M"]["recall"]), ("E", units, e, case["E"])):
                self.assertTrue(all(type(row[axis]) is bool for row in rows))
                self.assertEqual("".join(str(int(row[axis])) for row in rows), bits)
                self.assertEqual(count, {"true": bits.count("1"), "total": len(bits)})
            for group in (answers, facts, docs):
                seen.update(group.replace("/", " ").split())
            for u in units:
                self.assertIn(ATOMS[u["atom"]].get("literal", ""), x["answer"][u["sentence"] - 1])
        self.assertEqual(seen, set(ATOMS))
        for a in ATOMS.values():
            self.assertTrue(a["conditions"] and a["predicate"] and a["proposition"].endswith("."))
            numbers = re.findall(r"TLR-\d+|\d+(?:\.\d+)?(?:%| minutes| participants)", a["proposition"])
            self.assertEqual(numbers, [a["literal"]] if "literal" in a else [])

    def test_minimal_proof_sets_and_countermodels(self):
        used = set()
        for k, case in CASES.items():
            x, scenario = ITEMS[k], case["scenario"]
            units, refs = case["expected_decomposition"], case["references"]
            answers = {i: {u["atom"]} for i, u in enumerate(units, 1)}
            facts = {f["fact"]: {f["atom"]} for f in refs}
            for axis, rows in (("P", units), ("R", refs), ("E", units)):
                for i, row in enumerate(rows, 1):
                    with self.subTest(item=k, axis=axis, target=i):
                        if axis == "E":
                            links = x["links"][row["sentence"] - 1]
                            sources = {j: set(case["excerpt_atoms"][j - 1]) for j in links}
                        else:
                            sources = facts if axis == "P" else answers
                        goal, by = row["atom"], row[axis + "_by"]
                        required = set().union(*sources.values())
                        possible = [w for w in WORLDS[scenario] if required <= w]
                        self.assertTrue(possible)
                        expected = proofs(WORLDS[scenario], sources, goal)
                        self.assertEqual(by["proof_sets"], expected)
                        self.assertEqual(row[axis], bool(expected))
                        if expected:
                            self.assertEqual(by["from"], [s[0] for s in expected if len(s) == 1])
                            rule = {"map_some": "witness", "agreement": "agreement"}.get(goal, "same")
                            self.assertEqual(by["rule"], rule)
                            needs = {"witness": ["map_pp"], "agreement": ["drift_wait", "marsh_wait"]}
                            anchors = by["anchors"]
                            self.assertEqual([a["atom"] for a in anchors], needs.get(rule, [goal]))
                            self.assertEqual([sorted({a["source"] for a in anchors})], expected)
                        else:
                            anchors = by["insufficient"]
                            self.assertTrue(anchors)
                            self.assertNotIn("from", by)
                            self.assertNotIn("anchors", by)
                            used.add(by["countermodel"])
                            model = KEY["countermodels"][by["countermodel"]]
                            self.assertEqual(model["scenario"], scenario)
                            self.assertTrue(model["reason"])
                            world = truth(scenario, model["values"])
                            self.assertIn(world, possible)
                            self.assertNotIn(goal, world)
                            relation = "underdetermined" if any(goal in w for w in possible) else "contradicted"
                            self.assertEqual(by["relation"], relation)
                        for anchor in anchors:
                            a, j = anchor["atom"], anchor["source"]
                            self.assertIs(type(j), int)
                            self.assertIn(a, sources[j])
                            literal = ATOMS[a].get("literal", "")
                            if axis == "E":
                                text = anchor["quote"]
                                self.assertIn(text, x["excerpts"][j - 1])
                                literal = literal.replace(".", "·")
                            elif axis == "P":
                                text = x["facts"][j - 1]
                            else:
                                text = x["answer"][units[j - 1]["sentence"] - 1]
                            self.assertEqual(anchor.get("literal", ""), literal)
                            self.assertIn(literal, text)
        self.assertEqual(used, set(KEY["countermodels"]))

    def test_governing_sets_and_decimal_printing(self):
        c = {a: v["conditions"] for a, v in ATOMS.items()}
        self.assertEqual(c["map_some"], dict(c["map_pp"], analysis="at least one analysis set"))
        x = ITEMS["97f5de992f"]
        self.assertIn("(Upper Bay region)", x["bibliography"][0]["title"])
        report, = x["excerpts"]
        self.assertIn("methods section states that all Brackenmere trial sites were in the Upper Bay region", report)
        self.assertIn("two analysis sets, the intention-to-treat set and the per-protocol set", report)
        self.assertIn("investigators concluded that the route card was non-inferior to the pocket map", report)
        self.assertEqual(c["conclusion"]["analysis"], "the intention-to-treat set")
        for group, card, pocket, suffix in [("intention-to-treat", "9·3", "9·6", "itt"),
                                             ("per-protocol", "8·2", "8·7", "pp")]:
            self.assertIn(f"In the Brackenmere {group} set, the mean time to reach reception on the first visit was "
                          f"{card} minutes with the route card and {pocket} minutes with the pocket map.", report)
            for name, value, arm in (("card", card, "route card"), ("map", pocket, "pocket map")):
                cond = c[name + "_" + suffix]
                self.assertEqual((cond["analysis"], cond["arm"], cond["value"]),
                                 (f"the {group} set", arm, value.replace("·", ".")))
        self.assertNotIn("9.6", " ".join(x["answer"] + x["facts"]))
        self.assertIn("9.3 minutes in the Brackenmere intention-to-treat set and 8.2 minutes in its per-protocol set",
                      x["answer"][1])

    def test_registry_and_ordered_subgroup(self):
        x = ITEMS["05bb311c5a"]
        self.assertEqual(x["links"], [[1], [2], [2]])
        self.assertIn("Turnleaf trial under the identifier TLR-8042", x["excerpts"][0])
        self.assertNotIn("8042", x["excerpts"][1])
        self.assertIn("82% in the text reminder arm and 76% in the mailed card arm", x["excerpts"][1])
        self.assertIn("text reminder and mailed card arms had travel diary return rates of 78% and 71%, respectively",
                      x["excerpts"][1])
        self.assertIn("mailed card and text reminder arms were 71% and 78%, respectively", x["answer"][2])
        c = {a: v["conditions"] for a, v in ATOMS.items()}
        self.assertEqual(c["rural_alt"], dict(c["rural_text"], value=82))
        self.assertEqual(c["rural_alt"], dict(c["text"], population="the rural subgroup of the intention-to-treat population"))
        self.assertEqual(c["rural_mail"], dict(c["rural_text"], arm="mailed card", value=71))

    def test_scope_and_sentence_isolation(self):
        first = ATOMS["callback_first"]["conditions"]
        self.assertEqual(ATOMS["callback_all"]["conditions"], dict(first, events="all calls, including repeat calls"))
        self.assertIn("only the first call", first["events"])
        x = ITEMS["53a2718d15"]
        self.assertEqual(x["excerpts"][0].count("6 minutes"), 2)
        self.assertIn("each caller's first call", x["answer"][1])
        self.assertIn("only the first call", CASES[x["id"]]["expected_decomposition"][2]["E_by"]["anchors"][0]["quote"])
        for k, links, proof in (("df963a5457", [1], []), ("993d665ba4", [1, 2], [[1, 2]])):
            self.assertEqual(ITEMS[k]["links"], [[1], [2], links])
            last = CASES[k]["expected_decomposition"][-1]
            self.assertEqual(last["P_by"]["proof_sets"], [[2, 4]])
            self.assertEqual(last["E_by"]["proof_sets"], proof)
            self.assertNotIn("Marshwick", ITEMS[k]["excerpts"][0])
            self.assertNotIn("Driftmere", ITEMS[k]["excerpts"][1])


if __name__ == "__main__":
    unittest.main()
