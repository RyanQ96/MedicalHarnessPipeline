"""Offline consistency checks for E63b. Use python3 -IBS test_fixtures.py."""
import copy
import hashlib
import itertools
import json
import re
import unittest
from pathlib import Path
from statistics import mean, median


HERE = Path(__file__).resolve().parent
ITEMS = json.loads((HERE / "items.json").read_bytes())
ORACLE = json.loads((HERE / "oracle.json").read_bytes())
DATA = {p["id"]: p for p in ITEMS}
KEY = ORACLE["items"]
PAIRS = ORACLE["pairs"]
AXES = ("alias", "registration", "design")
DIRECTION = {"P": ("F", "U"), "AP": ("F", "core"), "E": ("D", "U"), "R": ("U", "F")}

# E63 at 08fb277f. Everything after ", and " is retained verbatim in E63b.
PARENT_QUESTIONS = {
    "Vilren": ("What was the other name of study Vilren, and "
               "what were the mean length and mass of the pins?"),
    "Kavro": ("Where did the team register study Kavro, and "
              "what were the mean depth and width of the grooves?"),
    "Pemri": ("What design was used in study Pemri, and "
              "what were the mean speed and flight time of the darts?"),
    "Jovil": ("What was the alternate name for study Jovil, and "
              "what were the mean height and spacing of the ridges?"),
    "Tebral": ("In which region did the team register study Tebral, and "
               "what were the mean diameter and mass of the pellets?"),
    "Zorli": ("What design did the team use in study Zorli, and "
              "what were the mean power draw and speed of the drills?"),
}


def content_id(item):
    body = {k: v for k, v in item.items() if k != "id"}
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:10]


def numbered(xs):
    return enumerate(xs, 1)


def subsets(xs):
    for n in range(len(xs) + 1):
        yield from itertools.combinations(xs, n)


# Independent reading of this vocabulary. Retain the entire scoped measurement
# as one literal except for explicit conjunctions and paired arm values.
APPOSITIVE = re.compile(
    r"(Study \w+), (also known as \w+|registered in \w+|a (?:randomized|crossover) experiment), "
    r"(reported a mean .+)"
)


def meaning(s, project=False):
    m = APPOSITIVE.fullmatch(s)
    if m:
        study, detail, report = m.groups()
        point = f"{study} {report}"
        return [point] if project else [point, f"{study} was {detail}."]
    m = re.fullmatch(r"In study (\w+), the mean (.+) of (the \w+) was (.+)\.", s)
    if m:
        study, metric, group, value = m.groups()
        return [f"Study {study} reported a mean {metric} of {value} for {group}."]
    m = re.fullmatch(r"In the (?:first|second) (\w+) study, (.+?), (the mean .+)", s)
    if m:
        series, selector, report = m.groups()
        if selector.startswith("which was "):
            design = selector.split()[-1]
            return [f"In the {design} {series} study, {report}"]
        return [f"In the {series} study {selector}, {report}"]
    if s.startswith("Across all panels in the Pidren test,"):
        return [s.replace("Across all panels in the Pidren test, the mean thickness",
                          "In the Pidren test, the mean thickness across all panels")]
    m = re.fullmatch(r"In the Nevri test, mean stopping distance was (.+)\.", s)
    if m:
        arms = [side.split(" for ") for side in m[1].split(" versus ")]
        return [f"In the Nevri test, {arm} had a mean stopping distance of {value}."
                for value, arm in arms]
    if " versus " in s:
        prefix, values = s.split(" was ")
        return [prefix + " was " + side + "." for side in values[:-1].split(" versus ")]
    return [s]


def decompose(answer):
    """Yield sentence, exact focus and all standalone readings in text order."""
    for i, s in numbered(answer):
        if s.startswith("In the Nevri test, the elm skids"):
            mass, dist = s[:-1].split(" and ")
            yield i, mass.split(", ")[1], [mass + "."]
            yield i, dist, ["In the Nevri test, the elm skids had " + dist + "."]
        elif s.startswith("The tower"):
            names = re.findall(r"tower (\w+)", answer[i-2])
            if "named first" in s:
                names = names[:1]
            tail = s.split(" was ")[1]
            yield i, s, [f"In Kelmin, tower {name} was {tail}" for name in names]
        else:
            t = s
            if s.startswith("The same study "):
                t = s.replace("The same study", re.match(r"Study \w+", answer[i-2])[0])
            t = t.replace("The cork skids in the same test", "In the Nevri test, the cork skids")
            t = t.replace("The glass bell in that test", "In the Osvan test, the glass bell")
            yield i, s, [t]


def worlds(atoms):
    # Each point can have its given value or another. Exact bell durations
    # constrain the existential bound. Other durations can still meet it.
    bounds = [a for a in atoms if "at least one bell" in a]
    for subset in subsets(sorted(atoms)):
        live = frozenset(subset)
        if bounds and bounds[0] not in live:
            limit = int(re.search(r"more than (\d+)", bounds[0])[1])
            if any(int(n) > limit for a in live for n in re.findall(r"rang for (\d+)", a)):
                continue
        yield live


def truth_table(item):
    parts = list(decompose(item["answer"]))
    facts = list(map(meaning, item["facts"]))
    docs = list(map(meaning, item["excerpts"]))
    atoms = set(itertools.chain.from_iterable(facts + docs))
    rows = []
    choices = list(itertools.product(*(r for _, _, r in parts)))
    for chosen in choices:
        for t in chosen:
            atoms.update(meaning(t))
    for k, chosen in numbered(choices):
        groups = dict(F=facts, D=docs, U=list(map(meaning, chosen)),
                      core=[meaning(t, project=True) for t in chosen])
        for world in worlds(atoms):
            truth = {side: {i for i, literals in numbered(forms) if world.issuperset(literals)}
                     for side, forms in groups.items()}
            rows.append((k, world, truth))
    return parts, atoms, rows


def proofs(rows, field, target, allowed):
    source, goal = DIRECTION[field]
    bad = [truth[source] for _, _, truth in rows if target not in truth[goal]]
    minimal = []
    for group in subsets(allowed):
        if any(set(old).issubset(group) for old in minimal):
            continue
        if not any(live.issuperset(group) for live in bad):
            minimal.append(list(group))
    return minimal


class Bank(unittest.TestCase):
    def verify_record(self, record, fields, i, item, rows, atoms):
        failures = []
        for field in fields:
            source, goal = DIRECTION[field]
            if field == "E":
                allowed = item["links"][record["sentence"]-1]
            else:
                forms = item["facts"] if source == "F" else list(decompose(item["answer"]))
                allowed = range(1, len(forms)+1)
            groups = proofs(rows, field, i, allowed)
            self.assertEqual(record[field], groups, (field, i))
            if groups:
                continue
            failures.append(field)
            possible = {(k, w): i in t[goal] for k, w, t in rows if t[source].issuperset(allowed)}
            self.assertEqual(set(possible.values()), {True, False}, (field, i))
            witnesses = [c for c in record["counterexamples"] if field in c["for_tests"]]
            self.assertEqual(len(witnesses), 1)
            c = witnesses[0]
            self.assertEqual(c["status"], "underdetermined")
            state = (c["reading"], frozenset(atoms[a] for a in c["true"]))
            self.assertIs(possible.get(state), False)
        self.assertCountEqual(failures, [f for c in record.get("counterexamples", [])
                                         for f in c["for_tests"]])

    def verify(self, pair, item, key):
        parts, vocab, rows = truth_table(item)
        atoms = pair["atoms"]
        self.assertLessEqual(vocab, set(atoms.values()))
        self.assertEqual(len(atoms), len(set(atoms.values())))
        for field in ("facts", "excerpts"):
            texts = item[field]
            self.assertEqual([meaning(t) for t in texts],
                             [[atoms[k] for k in group] for group in pair[field]])
            flat = [a for s in texts for a in meaning(s)]
            self.assertEqual(len(flat), len(set(flat)))
        us, rs = key["units"], key["references"]
        self.assertEqual(len(us), len(parts))
        self.assertEqual(len(rs), len(item["facts"]))
        for i, (unit, (sent, focus, readings)) in numbered(zip(us, parts)):
            self.assertEqual((unit["sentence"], unit["focus"]), (sent, focus))
            self.assertEqual(item["answer"][sent-1].count(focus), 1)
            self.assertEqual(len(unit["readings"]), len(readings))
            for r, text in zip(unit["readings"], readings):
                core = [atoms[a] for a in r["result"]]
                full = core + ([atoms[r["descriptor"]]] if "descriptor" in r else [])
                self.assertEqual(meaning(text, project=True), core)
                self.assertEqual(meaning(text), full)
                self.assertEqual(meaning(r["text"]), full)
                self.assertTrue(r["text"].endswith("."))
            self.verify_record(unit, ("P", "AP", "E"), i, item, rows, atoms)
            self.assertIs(unit["GP"], bool(unit["P"] and unit["E"]))
            self.assertIs(unit["GAP"], bool(unit["AP"] and unit["E"]))
        for i, ref in numbered(rs):
            self.verify_record(ref, ("R",), i, item, rows, atoms)
            grounded = [g for g in ref["R"] if all(us[j-1]["E"] for j in g)]
            self.assertEqual(ref["grounded"], grounded)
            self.assertIs(ref["GR"], bool(grounded))
        for choice in itertools.product(*(r for _, _, r in parts)):
            live = [a for s in choice for a in meaning(s)]
            self.assertEqual(len(live), len(set(live)))
        return vocab

    def test_every_reading_proof_and_counterexample(self):
        for pair in PAIRS:
            joint_vocab = set()
            for version in ("base", "variant"):
                pid = pair[version]
                with self.subTest(packet=pid):
                    joint_vocab.update(self.verify(pair, DATA[pid], KEY[pid]))
            self.assertEqual(set(pair["atoms"].values()), joint_vocab)
            # The bank never gives two competing values for one scoped measure.
            scopes = {re.sub(r"\d+", "#", s) for s in joint_vocab}
            self.assertEqual(len(scopes), len(joint_vocab))

    def test_frozen_interface(self):
        self.assertEqual(ORACLE["version"], "E63b")
        for name, digest in (
            ("items", "969ed3bfd55059badf3f096421ebaf4b200588fbc4451b046e101cabaf9dd382"),
            ("oracle", "462a7d3d0871d053909ae3cd6e4628c517a791a3593f42c413f45aff22187d26"),
        ):
            self.assertEqual(hashlib.sha256((HERE / (name + ".json")).read_bytes()).hexdigest(), digest)
        self.assertEqual(len(DATA), 32)
        self.assertEqual(list(KEY), sorted(KEY))
        self.assertEqual([x["id"] for x in ITEMS], sorted(KEY))
        self.assertCountEqual(DATA, [p[v] for p in PAIRS for v in ("base", "variant")])
        for item in ITEMS:
            self.assertEqual(set(item), {"id", "question", "answer", "facts", "links",
                                         "excerpts", "bibliography"})
            self.assertEqual(item["id"], content_id(item))
            self.assertTrue(item["question"].endswith("?"))
            self.assertGreaterEqual(len(item["answer"]), 2)
            for s in item["answer"] + item["facts"] + item["excerpts"]:
                self.assertEqual(s.count("."), 1)
                self.assertTrue(s.endswith("."))
            self.assertEqual(len(item["answer"]), len(item["links"]))
            self.assertEqual(len(item["bibliography"]), len(item["excerpts"]))
            for source in item["bibliography"]:
                self.assertEqual(set(source), {"title", "year"})
            for links in item["links"]:
                self.assertEqual(links, sorted(set(links)))
                self.assertTrue(1 <= min(links) <= max(links) <= len(item["excerpts"]))

    def test_parent_equivalence(self):
        """Undo only the six paired question edits, derived IDs and version."""
        packets = copy.deepcopy(DATA)
        parent = copy.deepcopy(ORACLE)
        parent["version"] = "E63"
        self.assertEqual([p["scenario"] for p in parent["pairs"][:6]], list(PARENT_QUESTIONS))
        for pair in parent["pairs"][:6]:
            study = pair["scenario"]
            original = PARENT_QUESTIONS[study]
            _, measurements = original.split(", and ")
            for side in ("base", "variant"):
                pid = pair[side]
                item = packets.pop(pid)
                self.assertEqual(item["question"], f"In study {study}, {measurements}")
                item["question"] = original
                old_id = content_id(item)
                self.assertNotIn(old_id, DATA)
                self.assertNotIn(old_id, packets)
                pair[side] = item["id"] = old_id
                packets[old_id] = item
                parent["items"][old_id] = parent["items"].pop(pid)
        self.assertEqual(len(packets.keys() & DATA.keys()), 20)
        items = [packets[pid] for pid in sorted(packets)]
        parent["items"] = dict(sorted(parent["items"].items()))
        for data, digest in (
            (items, "d57dab27f2ac985b2389e83988a5369ee44aaec2b8115a58799b963c26801af1"),
            (parent, "177f6929616af78093fe25018d032d1cf3bbc67d75ea3bd7ea9f9e29ce6597bb"),
        ):
            raw = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)

        # Both lexical orders occurred in each descriptor group in E63.
        for kind in ("addition", "switch", "withdrawal"):
            group = [p for p in parent["pairs"] if p["axis"] in AXES and p["condition"] == kind]
            self.assertEqual({p["base"] < p["variant"] for p in group}, {True, False})

    def test_pairs_and_balance(self):
        cells = [(p["axis"], p["condition"]) for p in PAIRS]
        grid = itertools.product(AXES, ("addition", "switch", "withdrawal"))
        self.assertCountEqual(cells, list(grid) + [
            ("coordination", "analysis"), ("antecedent", "competition"),
            ("population", "switch"), ("time", "switch"), ("comparison", "swap"),
            ("contrast", "omission"), ("question", "presupposition")])
        self.assertEqual(len({p["scenario"] for p in PAIRS}), 16)
        self.assertEqual(sum(p["base"] < p["variant"] for p in PAIRS), 8)
        # Record the observed storage order. Allocation is randomized externally.
        for kind, base_first in (("addition", 0), ("switch", 2), ("withdrawal", 3)):
            group = [p for p in PAIRS if p["axis"] in AXES and p["condition"] == kind]
            self.assertEqual(sum(p["base"] < p["variant"] for p in group), base_first)
            self.assertEqual({p["edit"]["position"] for p in group}, {1, 2})
            targets = [KEY[p["base"]]["units"][p["edit"]["position"]-1] for p in group]
            self.assertEqual({u["AP"][0][0] for u in targets}, {1, 2})
        positions = [p["edit"]["position"] for p in PAIRS if p["axis"] != "question"]
        self.assertCountEqual(positions, [1]*7 + [2]*8)
        for p in PAIRS:
            a, b = DATA[p["base"]], DATA[p["variant"]]
            e, kind = p["edit"], p["condition"]
            f, i = e["field"], e["position"]-1
            self.assertEqual(f, {"withdrawal": "links", "presupposition": "question"}.get(kind, "answer"))
            self.assertEqual({k for k in a if a[k] != b[k]}, {"id", f})
            x, y = (obj[f] if f != "question" else [obj[f]] for obj in (a, b))
            self.assertEqual([j for j in range(len(x)) if x[j] != y[j]], [i])
            old, new = e["before"], e["after"]
            if f == "links":
                self.assertEqual((old, new), (x[i], y[i]))
                self.assertLess(set(new), set(old))
                removed, = set(old) - set(new)
                self.assertIn(removed, a["links"][1-i])
                self.assertEqual(p["excerpts"][removed-1], [p["axis"]])
            elif old:
                self.assertEqual(x[i].count(old), 1)
                self.assertEqual(x[i].replace(old, new), y[i])
            else:
                self.assertTrue(new)
                self.assertEqual(y[i].count(new), 1)
                self.assertEqual(y[i].replace(new, ""), x[i])
            self.check_effect(p)

    def check_effect(self, p):
        a, b = (KEY[p[k]] for k in ("base", "variant"))
        kind = p["condition"]
        if kind == "presupposition":
            self.assertEqual(a, b)
            self.assertIn("81 decibels", DATA[p["variant"]]["question"])
            self.assertEqual(a["references"][1]["R"], [[1], [2]])
            self.assertEqual(a["references"][1]["grounded"], [[1]])
            return
        changed, = [(u, v) for u, v in zip(a["units"], b["units"]) if u != v]
        u, v = changed
        self.assertEqual(u["sentence"], p["edit"]["position"])
        self.assertEqual(v["sentence"], u["sentence"])
        prior, after = (r["readings"][0]["result"] for r in changed)
        before, later = a["references"], b["references"]
        if kind in ("addition", "withdrawal"):
            self.assertEqual(prior, after)
            self.assertEqual(v["readings"][0]["descriptor"], p["axis"])
            self.assertTrue(u["AP"] == v["AP"] and v["AP"])
            self.assertEqual([f["R"] for f in before], [f["R"] for f in later])
            self.assertFalse(v["P"])
            self.assertTrue(u["GAP"])
            if kind == "addition":
                self.assertTrue(u["P"] and v["GAP"])
                self.assertEqual(before, later)
                self.assertEqual(len(v["E"][0]), 2)
            else:
                self.assertEqual(u["readings"], v["readings"])
                self.assertFalse(u["P"] or v["E"] or v["GAP"])
                self.assertEqual(sum(f["GR"] for f in later), len(later)-1)
            return
        self.assertTrue(u["P"] and u["E"])
        self.assertTrue(all(f["R"] for f in before))
        self.assertTrue(any(not f["R"] for f in later))
        for old, new in zip(before, later):
            if new["R"]:
                self.assertEqual(old, new)
        if kind == "omission":
            self.assertEqual(after, prior[1:])
            self.assertTrue(v["GP"] and v["GAP"])
            self.assertEqual(len(u["E"][0]), 2)
            self.assertIn("Orvi and Lazet", v["focus"])
            self.assertNotIn("8 watts", v["focus"])
            return
        self.assertFalse(v["P"] or v["AP"] or v["GP"] or v["GAP"])
        if kind in ("switch", "swap"):
            self.assertTrue(set(prior).isdisjoint(after))
            self.assertTrue(v["E"] and u["E"] != v["E"])
            self.assertEqual(re.findall(r"\d+", u["focus"]), re.findall(r"\d+", v["focus"]))
            if kind == "swap":
                x, y = [p["edit"][k].split(" against reference ") for k in ("before", "after")]
                self.assertEqual(x, y[::-1])
                self.assertEqual(len(u["P"][0]), 2)
                # The reference arm leads in the facts, the test arm in prose.
                self.assertEqual(p["facts"][0], prior[1:])
                self.assertEqual(p["facts"][-1], prior[:1])
        else:
            self.assertFalse(v["E"])
            if kind == "analysis":
                self.assertEqual([r["sentence"] for r in a["units"]], [1, 1, 2])
                self.assertEqual(before[0]["R"], [[2, 3]])
            else:
                self.assertEqual(len(u["readings"]), 1)
                self.assertEqual(len(v["readings"]), 2)

    def test_isolation_and_fault_injection(self):
        # Mutate copies only. No rehashing or scoring of new inputs.
        for p in PAIRS:
            pid = p["variant"]
            item, key = DATA[pid], KEY[pid]
            bad = copy.deepcopy(key)
            bad["units"][0]["P"].append([1, 2])
            with self.assertRaises(AssertionError):
                self.verify(p, item, bad)
            if p["condition"] in ("switch", "swap"):
                # A matching number under the original scope cannot license E.
                wrong = copy.deepcopy(item)
                j = p["edit"]["position"]-1
                wrong["links"][j] = KEY[p["base"]]["units"][j]["E"][0]
                self.assertFalse(proofs(truth_table(wrong)[2], "E", j+1, wrong["links"][j]))
            if p["condition"] == "withdrawal":
                j = p["edit"]["position"]-1
                # The neighbor still has the descriptor. Put its entire
                # text in the question and linked title as well.
                decoy = copy.deepcopy(item)
                detail = p["atoms"][p["axis"]]
                decoy["question"] = detail + " " + decoy["question"]
                decoy["bibliography"][decoy["links"][j][0]-1]["title"] = detail
                self.verify(p, decoy, key)
                for field in ("E", "P"):
                    leak = copy.deepcopy(key)
                    leak["units"][j][field] = KEY[p["base"]]["units"][j]["E"]
                    with self.assertRaises(AssertionError):
                        self.verify(p, item, leak)
            if p["condition"] == "analysis":
                base = copy.deepcopy(DATA[p["base"]])
                for side in (2, 3):
                    rows = truth_table(base)[2]
                    self.assertFalse(proofs(rows, "R", 1, [side]))
                # Leave both quantified arms in the answer but drop evidence
                # for one. No grounded joint proof may survive.
                base["links"][1] = [4]
                rows = truth_table(base)[2]
                self.assertEqual(proofs(rows, "R", 1, [1, 2, 3]), [[2, 3]])
                supported = [i for i, (s, _, _) in numbered(decompose(base["answer"]))
                             if proofs(rows, "E", i, base["links"][s-1])]
                self.assertEqual(supported, [1, 2])
                self.assertFalse(proofs(rows, "R", 1, supported))
            if p["condition"] == "competition":
                broken = copy.deepcopy(key)
                broken["units"][1]["counterexamples"][0]["reading"] = 1
                with self.assertRaises(AssertionError):
                    self.verify(p, item, broken)
            if p["condition"] == "presupposition":
                for field, value in (("R", [[1]]), ("grounded", [[1], [2]]), ("GR", False)):
                    broken = copy.deepcopy(key)
                    broken["references"][1][field] = value
                    with self.assertRaises(AssertionError):
                        self.verify(p, item, broken)

    def test_numeric_realizability(self):
        # Check independence assumptions that involve the same raw quantities.
        all_pairs = set(itertools.product((False, True), repeat=2))
        self.assertEqual({(mean((temli, other)) == 84, temli == 84)
                          for temli, other in itertools.product(range(83, 87), repeat=2)}, all_pairs)
        self.assertEqual({(mean(sample) == 63, median(sample) == 63)
                          for sample in itertools.combinations_with_replacement(range(60, 67), 3)},
                         all_pairs)
        observed = {(x == 34, y == 29, max(x, y) > 25)
                    for x, y in itertools.product((23, 26, 29, 34), repeat=2)}
        self.assertEqual(observed, {(x, y, True) for x, y in all_pairs} | {(False, False, False)})


if __name__ == "__main__":
    unittest.main()
