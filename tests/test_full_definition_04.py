"""Warehouse-only D1 fixtures. No saved State, engine, index or model."""

from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
import unittest

from medharness import corpus, export
from medharness.definition_export import render_definition

NAME = "Automatic Bin Control"
DEF = "Automatic Bin Control (ABC) is a warehouse routing system."
CLAIM = "Automatic Bin Control routed the packages."
OBS = "The ABC route carried packages."
SECOND = "Pallet Route Monitor (PRM) is a loading dock sensor."


def fixture(definition=DEF, source=OBS, claim=CLAIM):
    state = SimpleNamespace(qid="inventory", question="Where were the boxes?", docs={}, spans={}, answer=[])
    add(state, "11", definition, source)
    state.answer.append(dict(text=claim, spans=["11#a0"]))
    return state


def add(s, key, definition, source):
    doc = dict(
        key=key,
        pmid=key,
        pmcid="PMC" + key,
        title="Inventory " + key,
        year=2026,
        passages={},
        abstract=source + "\n" + definition,
    )
    s.docs[key] = doc
    sid = key + "#a0"
    s.spans[sid] = dict(text=source, id=sid, key=key, view="abstract", section="Abstract")
    return sid


def wire(row):
    return (json.dumps(row, ensure_ascii=False) + "\n").encode()


class DefinitionTest(unittest.TestCase):
    def check(self, state, n=0, field="record_id"):
        saved = deepcopy(state)
        base = export.render(state, "T", "S", field)
        row, log = render_definition(state, "T", "S", field)
        self.assertEqual(saved, state)
        self.assertEqual(base, export.render(state, "T", "S", field))
        self.assertEqual(log["changed"], n)
        self.assertFalse(log["semantic_verified"])
        self.assertEqual(log["role"], "background_definition_only")
        self.assertEqual(log["added_chars"], sum(r["added_chars"] for r in log["references"]))
        expected = deepcopy(base)
        for old, new, ref in zip(expected["references"], row["references"], log["references"], strict=True):
            a, b = old["ref_excerpt"], new["ref_excerpt"]
            self.assertEqual(ref["old_sha256"], sha256(a.encode()).hexdigest())
            self.assertEqual(ref["new_sha256"], sha256(b.encode()).hexdigest())
            self.assertEqual(ref["added_chars"], len(b) - len(a))
            if a != b:
                self.assertTrue(ref["links"])
                self.assertLessEqual(len(b) - len(a), 420)
                abstract = state.docs[ref["key"]]["abstract"]
                piece = abstract[ref["start"] : ref["end"]]
                self.assertEqual(b, a + " ... " + piece)
                self.assertEqual(
                    ref["sid"], ref["key"] + "#a" + str(corpus.sentences(abstract).index(piece))
                )
                old["ref_excerpt"] = b
            else:
                self.assertIsNone(ref["sid"])
                self.assertEqual(ref["links"], [])
        self.assertEqual(wire(expected), wire(row))
        if n == 0:
            self.assertEqual(wire(base), wire(row))
        return log["references"]

    def test_positive_source_position_and_offsets(self):
        s = fixture(source="Cartons marked 青 went to ABC.")
        (entry,) = self.check(s, 1)
        self.assertEqual(entry["links"], [dict(position=1, source_sid="11#a0")])
        self.assertEqual(entry["sid"], "11#a1")
        self.assertEqual(entry["start"], len(s.spans["11#a0"]["text"]) + 1)
        self.assertEqual((entry["short"], entry["long_form"]), ("ABC", NAME))
        self.assertNotIn("11#a1", s.spans)
        self.check(s, 1, "citation")
        self.check(fixture(claim=CLAIM.lower()), 1)
        self.check(fixture(definition="BACKGROUND: " + DEF), 1)
        self.check(fixture(definition="METHODS: We used Automatic Bin Control (ABC) to route boxes."), 1)

    def test_each_side_bound_independently_not_by_position_alone(self):
        s = fixture(claim="Automatic Bin Control and Pallet Route Monitor tracked cartons.")
        sid = add(s, "22", SECOND, "PRM logged the pallets.")
        s.answer[0]["spans"].append(sid)
        a, b = self.check(s, 2)
        self.assertEqual([x["links"][0]["source_sid"] for x in (a, b)], ["11#a0", "22#a0"])
        s.answer[0]["text"] = CLAIM
        a, b = self.check(s, 1)
        self.assertEqual((a["sid"], b["sid"]), ("11#a1", None))
        s = fixture(definition=SECOND)
        sid = add(s, "22", DEF, "Other cartons were checked.")
        s.answer[0]["spans"].append(sid)
        self.check(s)  # acronym in 11, matching definition only in 22

    def test_cannot_borrow_other_answer_or_question(self):
        s = fixture(claim="The route carried cartons.")
        s.question = CLAIM
        s.plan = dict(facets=[CLAIM])
        sid = add(s, "22", SECOND, "Other pallets were loaded.")
        s.answer.append(dict(text=CLAIM, spans=[sid]))
        self.check(s)
        s = fixture(claim="A short cargo route.")
        s.docs["11"]["abstract"] += "\nCartons arrived."
        s.spans["11#a2"] = dict(s.spans["11#a0"], id="11#a2", text="Cartons arrived.")
        s.answer.append(dict(text=CLAIM, spans=["11#a2"]))
        self.check(s)  # same reference, but no common position/source edge

    def test_repeated_reference_one_append_and_all_positions(self):
        s = fixture()
        s.answer.extend([dict(text="The boxes were queued.", spans=["11#a0"]), deepcopy(s.answer[0])])
        (row,) = self.check(s, 1)
        self.assertEqual(row["positions"], [1, 2, 3])
        self.assertEqual([x["position"] for x in row["links"]], [1, 3])
        self.assertEqual(row["added_chars"], len(DEF) + 5)

    def test_no_partial_or_normalized_admission(self):
        for term in (
            "AB",
            "ABCDEFGHIJK",
            "abc",
            "AbC",
            "ABCs",
            "ABC2",
            "2ABC",
            "ABC_X",
            "éABC",
            "ABCβ",
            "XABC",
            "ABC-Other",
            "ABC/DEF",
            "A.B.C.",
            "ＡＢＣ",
            "ABC+",
            "ABC–D",
        ):
            with self.subTest(term=term):
                self.check(fixture(source="Bins were routed by " + term + "."))
        for phrase in (
            "Automatic Bin",
            "Automatic Container Control",
            "Automatic  Bin Control",
            "nonAutomatic Bin Control",
            "Automatic Bin ControlX",
            "Automatic-Bin Control",
            "Automatic Bin Controls",
            "Automatic Bin Control-based",
            "A B C",
            "ABC",
        ):
            with self.subTest(phrase=phrase):
                self.check(fixture(claim=phrase + " routed pallets."))
        self.check(
            fixture(
                definition="Alpha Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliet (ABCDEFGHIJ) is a label.",
                source="The ABCDEFGHIJ route carried pallets.",
                claim="Alpha Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliet was used.",
            ),
            1,
        )

    def test_bad_initials_spacing_and_other_notations(self):
        for text in (
            "Automatic Bin Controller (ABC) is a system.",
            "Automatic Bin Control(ABC) is a system.",
            "Automatic Bin Control  (ABC) is a system.",
            "Automatic Bin Control (abc) is a system.",
            "Automatic Bin Control ( ABC ) is a system.",
            "Automatic Bin Control [ABC] is a system.",
            "ABC (Automatic Bin Control) is a system.",
            "ABC means Automatic Bin Control.",
            "Automatic Bin Control (ACB) is a system.",
            "Automatic Bin and Control (ABC) is a system.",
            "Automatic Bin Control (ABC)was used for routing.",
            "Automatic Bin Control (ABC) was used",
        ):
            with self.subTest(text=text):
                self.check(fixture(definition=text))
        other = "Automatic Cart Position"
        self.check(fixture(definition=f"{other} (ABC) is a system.", claim=other + " routed bins."))

    def test_ambiguity_before_filtering_and_duplicate(self):
        for other in (
            DEF,
            "Alternative Box Count (ABC) is a quantity.",
            "ABC (Alternate Bin Category) was observed.",
            "ABC stands for Alternate Bin Category.",
            "Funding: Another Box Company (ABC) paid.",
        ):
            with self.subTest(other=other):
                self.check(fixture(definition=DEF + "\n" + other))
        s = fixture(
            definition=DEF + "\n" + SECOND,
            source="Both ABC and PRM were active.",
            claim="Automatic Bin Control and Pallet Route Monitor were active.",
        )
        (row,) = self.check(s)
        self.assertEqual(row["candidate_count"], 2)

    def test_explanation_already_printed(self):
        self.check(fixture(source="Automatic Bin Control, also known as ABC, routed boxes."))
        s = fixture()
        s.docs["11"]["title"] = NAME
        self.check(s)
        s = fixture()
        s.spans["11#a1"] = dict(s.spans["11#a0"], id="11#a1", text=DEF)
        s.answer[0]["spans"].append("11#a1")
        self.check(s)

    def test_exclude_outcomes_declarations_and_unrelated_context(self):
        for extra in (
            "RESULTS: " + DEF,
            "DISCLOSURES: " + DEF,
            "Funding: A sponsor paid. " + DEF,
            "CONCLUSION: " + DEF,
            "Other department: " + DEF,
            "Copyright: " + DEF,
            "The staff thanked Automatic Bin Control (ABC) for support.",
            NAME + " (ABC) was used to increase throughput.",
            NAME + " (ABC) is a sponsor.",
            NAME + " (ABC) is a system that doubled output.",
            NAME + " (ABC) is a system with 3 racks.",
            NAME + " (ABC) is a system; another site failed.",
            NAME + " (ABC) is a system. another site failed.",
            NAME + " (ABC) is a system... ",
            NAME + " (ABC) is a system\u200b.",
            NAME + " (ABC) is a system?",
            NAME + " (ABC) is a system",
        ):
            with self.subTest(extra=extra):
                self.check(fixture(definition=extra))

    def test_fulltext_trigger_and_forged_address(self):
        s = fixture(source="The warehouse stored boxes.")
        sid = "PMC11:2.s0"
        s.docs["11"]["passages"]["PMC11:2"] = dict(section="Intake", text=OBS)
        s.spans[sid] = dict(key="11", id=sid, section="Intake", view="fulltext", text=OBS)
        s.answer[0]["spans"] = [sid]
        self.check(s, 1)
        for field, v in [
            ("id", "PMC22:2.s0"),
            ("key", "22"),
            ("section", "Other"),
            ("text", "ABC was replaced."),
        ]:
            t = deepcopy(s)
            t.spans[sid][field] = v
            with self.subTest(field=field), self.assertRaises((ValueError, KeyError)):
                render_definition(t, "T", "S")
        s.docs["11"]["pmcid"] = "PMC22"
        with self.assertRaises(ValueError):
            render_definition(s, "T", "S")

    def test_candidate_cache_conflicts(self):
        s = fixture()
        sid = "11#a1"
        s.spans[sid] = dict(s.spans["11#a0"], id=sid, text=DEF)
        self.check(s, 1)
        for k, v in [
            ("id", "11#a2"),
            ("key", "22"),
            ("view", "title"),
            ("section", "Fake"),
            ("text", DEF + " "),
        ]:
            t = deepcopy(s)
            t.spans[sid][k] = v
            self.check(t)

    def test_budget_no_truncation(self):
        prefix = NAME + " (ABC) is a "
        for size in (415, 416):
            sentence = prefix + "x" * (size - len(prefix) - 1) + "."
            self.check(fixture(definition=sentence), int(size == 415))

    def test_noop_empty_and_title_only(self):
        s = fixture()
        s.answer = []
        self.check(s)
        s = fixture()
        s.docs["11"]["title"] = OBS
        s.spans["11#t"] = dict(id="11#t", key="11", section="Title", view="title", text=OBS)
        s.answer[0]["spans"] = ["11#t"]
        self.check(s)
        with self.assertRaises(ValueError):
            render_definition(s, "T", "S", "ref_excerpt")

    def test_other_expansion_and_background_only(self):
        self.check(fixture(source="Automatic Bin-Control was recorded as ABC."))
        self.check(fixture(definition=DEF + "\nABC is short for Another Box Count."))
        self.check(fixture(definition=DEF + "\nABC is an acronym for Another Box Count."))
        self.check(fixture(source="Funding: ABC sponsored the site."))
        self.check(fixture(source="Cartons were labeled ABC\u200bD."))
        self.check(fixture(claim=NAME + "\u0301 routes pallets."))
        self.check(fixture(definition="METHODS: The investigator declared an interest. " + DEF))
        self.check(fixture(definition="BACKGROUND: Automatic Bin Control (ABC) is used for routing."), 1)

    def test_no_amount_or_foreign_record_signal(self):
        # Vary quantities and the question; only the explicit same-edge name matters.
        for count in ("zero", "9000"):
            s = fixture(
                source="The ABC route carried " + count + " boxes.", claim="They moved " + count + " boxes."
            )
            s.question = NAME + " (ABC) " + count
            add(s, "22", DEF, OBS)
            self.check(s)
            s.answer[0]["text"] = NAME + " moved " + count + " boxes."
            self.check(s, 1)

    def test_conflicting_answer_gloss_is_not_a_link(self):
        self.check(fixture(claim=NAME + " was compared with Another Box Count (ABC)."))
        self.check(fixture(claim=NAME + " was compared with ABC (Another Box Count)."))
        (row,) = self.check(fixture(claim=NAME + " (ABC) was used."), 1)
        self.assertEqual(
            (row["token_count"], row["parenthetical_count"], row["candidate_count"]), (1, 1, 1)
        )
        self.check(fixture(source="ABC: Cartons arrived."))

    def test_link_does_not_verify_claim(self):
        # Even a baseless assertion containing the correct name can match. D1
        # cannot conclude that the linked source supports any predicate/number.
        s = fixture(claim=NAME + " delivered 9000 extra pallets per hour.")
        self.check(s, 1)
