"""Standard-library checks of the frozen data and its stated interpretation."""

import json
import re
import unittest
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path


HERE = Path(__file__).resolve().parent


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"), object_pairs_hook=unique)


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


RECORDS = read("items.json")
PACKETS = {r["id"]: r for r in RECORDS}
KEY = read("oracle.json")
ATOMS = KEY["atoms"]
MODELS = KEY["countermodels"]
FLEX = KEY["granularity"]

# Both reference facts are in set order. Only the indicated variant rows differ.
PAIRS = [
    ("labels", "4003f21e74", "763e4cb9e1", "two_sentences_to_shared", ["round", "square"]),
    ("tiles", "a732403592", "1394556ff8", "repeated_to_shared", ["hexagonal", "triangular"]),
    ("envelopes", "a752184e01", "de714e7859", "transpose_arms", ["blue", "white"]),
    ("disks", "7f468ae43b", "144f2f036f", "extend_noninferiority", ["brass", "copper"]),
]
EDITS = {"blue": "blue_swapped", "copper": "copper_success"}
PLAN = {}
for scene, left, right, _, refs in PAIRS:
    PLAN[left] = (scene, refs, refs)
    PLAN[right] = (scene, refs, [EDITS.get(n, n) for n in refs])


def finding(name):
    c = ATOMS[name]["conditions"]
    verb = "met" if c["noninferiority_met"] else "did not meet"
    arm, other = c["arms"]
    return f"{arm} {verb} the noninferiority criterion against {other} for the {c['outcome']}"


def parts(name):
    """Independent, single-valued reported fields. Scope survives every split."""
    c = ATOMS[name]["conditions"]
    scope = (c["study"], c["population"], c["outcome"], tuple(c["arms"]))
    arm, other = c["arms"]
    a, b = c["rates"]
    return {
        "finding": (scope, "noninferiority", c["noninferiority_met"]),
        "arm": (scope, arm, a),
        "comparator": (scope, other, b),
    }


def whole(name):
    return set(parts(name).values())


def partitions(fields):
    """All lossless groupings of a sentence's scoped fields, for a stress check."""
    if not fields:
        yield []
        return
    first, *rest = fields
    for groups in partitions(rest):
        yield [{first}, *groups]
        for i, group in enumerate(groups):
            yield groups[:i] + [group | {first}] + groups[i + 1:]


def proofs(sources, target):
    # Only explicit fields entail a field. Omitted decisions and rates can vary freely.
    result = []
    for size in range(1, len(sources) + 1):
        for subset in combinations(range(1, len(sources) + 1), size):
            fields = set().union(*(sources[i - 1] for i in subset))
            if target <= fields and not any(set(p) <= set(subset) for p in result):
                result.append(list(subset))
    return result


class Controls(unittest.TestCase):
    def exact(self, a, b):
        self.assertEqual(canonical(a), canonical(b))  # Distinguish true from 1.

    def test_native_ids_and_boundaries(self):
        with self.assertRaises(ValueError):
            json.loads('{"id":0,"id":1}', object_pairs_hook=unique)
        self.assertEqual([r["id"] for r in RECORDS], sorted(PLAN))
        self.assertEqual(len({(r["question"], *r["answer"]) for r in RECORDS}), 8)
        for packet in RECORDS:
            payload = packet.copy()
            k = payload.pop("id")
            self.assertEqual(k, sha256(canonical(payload).encode("utf-8")).hexdigest()[:10])
            self.assertEqual(set(payload), {"question", "answer", "facts", "links", "excerpts", "bibliography"})
            self.assertRegex(packet["question"], r"^What [A-Za-z ]+\?$")
            self.exact(packet["links"], [[1] for _ in packet["answer"]])
            book, = packet["bibliography"]
            self.assertEqual(set(book), {"title", "year"})
            self.assertIs(type(book["year"]), int)
            self.assertFalse(any(i in canonical(payload) for i in PLAN))
            self.assertNotRegex(canonical(payload).lower(), "oracle|fixture|variant|countermodel|proof")

    def test_frozen_pairs(self):
        self.assertEqual(set(KEY), {"version", "rules", "pairs", "atoms", "countermodels",
                                    "items", "adjunct_tolerant", "granularity"})
        self.assertEqual(KEY["version"], "E24")
        self.assertEqual(set(KEY["rules"]), {"same", "join", "project"})
        for section in (KEY, FLEX, KEY["adjunct_tolerant"]):
            self.assertEqual(set(section["items"]), set(PLAN))
        self.exact(KEY["adjunct_tolerant"]["exceptions"], [])
        self.assertEqual(set(ATOMS), {n for _, _, names in PLAN.values() for n in names})
        self.assertEqual(len(KEY["pairs"]), 4)
        for field in ("question", "facts", "excerpts", "bibliography"):
            self.assertEqual(len({canonical(p[field]) for p in RECORDS}), 4)
        for pair, (scene, a, b, axis, refs) in zip(KEY["pairs"], PAIRS):
            self.assertTrue(pair["expected_change"].strip())
            self.exact(pair, dict(source=a, variant=b, axis=axis, field="answer", sentence=1,
                                  expected_change=pair["expected_change"]))
            before, after = PACKETS[a], PACKETS[b]
            self.exact(after, dict(before, id=b, answer=after["answer"], links=[[1]]))
            head, tail = [ATOMS[n]["literal"] for n in refs]
            prefix, _ = after["answer"][0].split(" in both ")
            first = prefix + " in " + head
            second = prefix + " in " + tail + "."
            if scene == "labels":
                self.exact(before["answer"], [first + ".", second])
            elif scene == "tiles":
                self.exact(before["answer"], [first + ", and " + second])
            elif scene == "envelopes":
                line, = before["answer"]
                self.exact(after["answer"], [line.replace("Birch glue 84%, Cedar glue 86%",
                                                         "Birch glue 86%, Cedar glue 84%")])
            else:
                self.exact(before["answer"], [first + " but " + finding("copper") + " in " + tail + "."])

    def test_bindings_in_answer_facts_and_report(self):
        for k, (_, refs, claims) in PLAN.items():
            packet = PACKETS[k]
            study = ATOMS[refs[0]]["conditions"]["study"]
            self.assertIn(study, packet["question"])
            self.assertIn(study, packet["bibliography"][0]["title"])
            self.assertEqual(len(set(re.findall(r"\d+%", " ".join(packet["facts"])))), 4)
            self.assertEqual(len(re.findall(r"\d+", " ".join(packet["answer"]))), 4)
            sentences = []
            for n in set(refs + claims):
                atom = ATOMS[n]
                c = atom["conditions"]
                arm, other = c["arms"]
                x, y = c["rates"]
                self.assertEqual(c["study"], study)
                self.assertIn(f"{arm} versus {other}", packet["question"])
                self.assertIn(c["outcome"] + "s", packet["question"])
                self.assertIs(c["noninferiority_met"], n != "copper")
                literal = f"the {c['population']} ({arm} {x}, {other} {y})"
                self.assertEqual(atom["literal"], literal)
                self.assertEqual(atom["proposition"], f"For {literal}, {study} reported that {finding(n)}.")
            for n in refs:
                atom = ATOMS[n]
                sentences.append(f"{study} reported {atom['conditions']['outcome']}s for {atom['literal']} "
                                 f"and concluded that {finding(n)}.")
            self.exact(packet["facts"], [ATOMS[n]["proposition"] for n in refs])
            self.exact(packet["excerpts"], [" ".join(sentences)])
            if " in both " in packet["answer"][0]:
                a, b = claims
                self.assertEqual(finding(a), finding(b))
                self.exact(packet["answer"], [f"{study} reported that {finding(a)} in both "
                                              f"{ATOMS[a]['literal']} and {ATOMS[b]['literal']}."])
        for name, edit in EDITS.items():
            c = ATOMS[name]["conditions"]
            changed = dict(c, rates=c["rates"][::-1]) if name == "blue" else dict(c, noninferiority_met=True)
            self.exact(ATOMS[edit]["conditions"], changed)

    def check_certificate(self, k, axis, j, row, sources, target):
        scene, refs, claims = PLAN[k]
        packet = PACKETS[k]
        name = claims[j] if axis == "R" else refs[j]
        source = 1 if axis == "E" else j + 1
        literal = ATOMS[name]["literal"]
        decision = finding(name)
        if axis == "R" and " in both " in packet["answer"][0]:
            decision += " in both"
        anchor = dict(source=source, atom=name, literal=literal, finding=decision)
        if axis == "E":
            anchor["quote"] = packet["excerpts"][0].split(". ")[j].rstrip(".") + "."
        minimal = proofs(sources, target)
        self.assertIs(row[axis], bool(minimal))
        if minimal:
            expected = {"proof_sets": minimal, "from": [source], "anchors": [anchor], "rule": "same"}
        else:
            witness = scene + ("_answer" if axis == "R" else "_report")
            expected = dict(proof_sets=[], countermodel=witness, relation="contradicted", insufficient=[anchor])
            self.check_witness(witness, scene, sources, target)
        self.exact(row[axis + "_by"], expected)

    def check_witness(self, witness, scene, sources, target):
        model = MODELS[witness]
        self.assertEqual(model["scenario"], scene)
        self.assertTrue(model["reason"].strip())
        # A complete assignment satisfying ALL premises, including the unaffected set.
        values = {}
        premises = set().union(*sources)
        for (_, population, _, _), field, value in premises:
            row = values.setdefault(population, {"rates": {}})
            if field == "noninferiority":
                row["noninferiority_met"] = value
            else:
                row["rates"][field] = value
        self.exact(model["values"], values)
        assignment = {(scope, field): value for scope, field, value in premises}
        self.assertEqual(len(assignment), len(premises))
        self.assertTrue(any(assignment[scope, field] != value for scope, field, value in target))

    def test_whole_facts_and_certificates(self):
        self.assertEqual(set(MODELS), {"envelopes_answer", "envelopes_report", "disks_answer", "disks_report"})
        for k, (scene, refs, claims) in PLAN.items():
            case = KEY["items"][k]
            units, rows = case["expected_decomposition"], case["references"]
            self.assertEqual((case["scenario"], case["group"]), (scene, "main"))
            self.exact(case["excerpt_atoms"], [refs])
            self.exact([(u["sentence"], u["atom"]) for u in units],
                       [(1, claims[0]), (len(PACKETS[k]["answer"]), claims[1])])
            self.exact([(r["fact"], r["atom"]) for r in rows], list(enumerate(refs, 1)))
            facts, answer = list(map(whole, refs)), list(map(whole, claims))
            docs = [facts[0] | facts[1]]
            flags = [ref == claim for ref, claim in zip(refs, claims)]
            for j in range(2):
                self.check_certificate(k, "P", j, units[j], facts, answer[j])
                self.check_certificate(k, "E", j, units[j], docs, answer[j])
                self.check_certificate(k, "R", j, rows[j], answer, facts[j])
                self.assertIs(rows[j]["R"], flags[j])
            counts = {"true": sum(flags), "total": 2}
            self.exact(case["M"], dict(precision=counts, recall=counts))
            self.exact(case["E"], counts)
            self.exact(KEY["adjunct_tolerant"]["items"][k], dict(P=flags, E=flags, R=flags))

    def test_alternative_units_and_joint_proofs(self):
        slots = [f"{i}.{part}" for i in (1, 2) for part in ("finding", "arm", "comparator")]
        self.exact(FLEX["layouts"], dict(
            paired_rates=[slots[:1], slots[1:3], slots[3:4], slots[4:]],
            separate_rates=[[slot] for slot in slots],
            shared_finding=[[slots[0], slots[3]], slots[1:3], slots[4:]],
        ))
        for k, (scene, refs, claims) in PLAN.items():
            readings = FLEX["items"][k]
            names = {"paired_rates", "separate_rates"}
            if " in both " in PACKETS[k]["answer"][0]:
                names.add("shared_finding")
            self.assertEqual(set(readings), names)
            fields = {f"{i}.{key}": val for i, name in enumerate(claims, 1)
                      for key, val in parts(name).items()}
            facts = list(map(whole, refs))
            docs = [facts[0] | facts[1]]
            for name, reading in readings.items():
                units = [{fields[p] for p in group} for group in FLEX["layouts"][name]]
                for axis, sources, targets in (("P", facts, units), ("E", docs, units), ("R", units, facts)):
                    minimal = [proofs(sources, t) for t in targets]
                    self.exact(reading[axis + "_proof_sets"], minimal)
                    self.exact(reading[axis], list(map(bool, minimal)))
                    for target, proof in zip(targets, minimal):
                        if not proof:
                            witness = scene + ("_answer" if axis == "R" else "_report")
                            self.check_witness(witness, scene, sources, target)
                self.exact(reading["R"], [r["R"] for r in KEY["items"][k]["references"]])

    def test_whole_facts_under_all_lossless_groupings(self):
        for k, (_, refs, claims) in PLAN.items():
            sentences = [list(parts(n).values()) for n in claims]
            if len(PACKETS[k]["answer"]) == 1:
                sentences = [sentences[0] + sentences[1]]
            expected = [r["R"] for r in KEY["items"][k]["references"]]
            count = 0
            for grouping in product(*(partitions(s) for s in sentences)):
                units = [u for sentence in grouping for u in sentence]
                self.assertEqual([bool(proofs(units, whole(n))) for n in refs], expected)
                count += 1
            self.assertEqual(count, 203 if len(sentences) == 1 else 25)

    def test_incomplete_or_misbound_joins(self):
        for _, _, _, _, refs in PAIRS:
            for name, other in (refs, refs[::-1]):
                target = whole(name)
                for component, field in parts(name).items():
                    rest = target - {field}
                    self.assertFalse(proofs([rest], target))
                    self.assertFalse(proofs([rest, whole(other)], target))
                    scope, role, value = field
                    for i in range(len(scope)):
                        wrong = list(scope)
                        wrong[i] = scope[i][::-1] if i == 3 else "different"
                        self.assertFalse(proofs([rest, {(tuple(wrong), role, value)}], target))
                    if component == "finding":
                        self.assertFalse(proofs([rest, {(scope, role, not value)}], target))


if __name__ == "__main__":
    unittest.main()
