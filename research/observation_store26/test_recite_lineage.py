"""S37 offline tests using invented paper boat races."""

from collections import defaultdict
from copy import deepcopy
import json
import unittest

from medharness import _writer_contract, study_binding
from medharness.pipeline import Harness, State
from research.observation_store26 import source_companions
from research.observation_store26.recite_lineage import project


OLD, CURRENT, WIND = "bay#a4", "bay#a2", "bay#a3"
SAIL, TURN, TWIN, NOTE = "lake#a1", "lake#a2", "lake#a4", "book-lake:note.s0"
THIRD = "pond#a1"


def finding(text, *spans):
    return dict(text=text, spans=list(spans))


def recite(origin, after, *before):
    return dict(origin=origin, before=finding(after["text"], *before), after=deepcopy(after))


def report(state, key, code):
    distance = "The boat sailed nine lengths."
    doc = state.docs[key] = dict(
        key=key, pmid=key, pmcid=f"book-{key}", year=2032, title="Paper boat races",
        abstract="\n".join([f"Boat race registration {code}.", distance,
                             "The boat turned at the buoy.", "The course was sheltered.",
                             distance, "The flag was blue."]),
        passages={f"book-{key}:note": dict(section="Weather", text="The breeze was steady.")})
    lines = Harness.spans_of(None, doc)
    state.spans.update({sp["id"]: sp for sp in lines})
    proposals = [dict(text=lines[i]["text"], result=[i + 1], context=[]) for i in (2, 3, 5)]
    node = study_binding.graph(lines, dict(conditions=5, findings=proposals))
    return dict(node, stage="study_map", error=None)


def check(row, key, count, stage="study_check"):
    event = dict(stage=stage, key=key, accepted=True, flags=[], error=None,
                 candidate=deepcopy(row), result_ids=row["spans"][:count])
    if stage == "study_check":
        event["repair"] = False
    else:
        event["context_ids"] = row["spans"][count:]
    return event


def serialized(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode()


class ReciteLineageTests(unittest.TestCase):
    def setUp(self):
        s = self.state = State("toy", "What happened in the paper boat races?")
        # Synthetic registration tokens exercise the native graph and witness index.
        self.maps = {k: report(s, k, f"NCT9900000{i}")
                     for i, k in enumerate(("bay", "lake", "pond", "cove"), 1)}
        s.events = list(self.maps.values())
        s.evidence = list(s.spans)
        self.lead = finding("The boats took contrasting routes.", WIND, CURRENT)
        self.side = finding("The boat turned after sailing nine lengths.", TURN, SAIL, NOTE)
        self.candidates = dict(side=self.side, lead=self.lead)
        self.retained = ["side", "lead"]
        s.answer = deepcopy([self.lead, self.side])
        s.events.append(check(self.side, "lake", 2))
        self.history = [recite("draft-7", self.lead, OLD, "lake#a5", SAIL)]

    def add(self, cid, row, count=0, stage="study_check"):
        self.candidates[cid] = row
        self.retained.append(cid)
        self.state.answer.append(deepcopy(row))
        if count:
            key = self.state.spans[row["spans"][0]]["key"]
            self.state.events.append(check(row, key, count, stage))

    def inputs(self, **changes):
        args = dict(state=self.state, candidates=self.candidates, eligible=list(self.candidates),
                    selected=self.retained, retained=self.retained)
        return dict(args, **changes)

    def baseline(self, **changes):
        return source_companions.project(**self.inputs(**changes))

    def projection(self, recites=..., **changes):
        args = self.inputs(recites=self.history if recites is ... else recites, **changes)
        before = repr(args)
        try:
            return project(**args)
        finally:
            self.assertEqual(repr(args), before)

    def unchanged(self, recites=..., **changes):
        expected = self.baseline(**changes)
        actual = self.projection(recites, **changes)
        self.assertEqual(serialized(actual), serialized((*expected, [])))

    def test_pair_changes_one_slot_and_only_uses_existing_excerpts(self):
        s = self.state
        s.answer.insert(0, finding("A mixed lead.", OLD, SAIL))
        s.answer.append(finding("An additional description.", WIND, CURRENT))
        s.evidence.remove(OLD)
        s.evidence.remove("lake#a5")
        expected = self.baseline()
        payload, aliases, excluded, companions, audit = self.projection()
        self.assertEqual(excluded, [1])
        self.assertEqual(audit, [dict(origin="draft-7", card="U1", report="bay",
                                     donors=[dict(report="lake", card="U2", sid=SAIL)],
                                     added=[TURN, SAIL, NOTE])])
        lead = payload["cards"][0]
        self.assertEqual([aliases[s] for s in lead["source_ids"]], [WIND, CURRENT, TURN, SAIL, NOTE])
        self.assertIn("only if", lead["text"])
        self.assertIn("uncertainty", lead["text"])
        self.assertIn("significance alone does not establish", lead["text"])
        for hidden in (self.lead["text"], "draft-7", "accepted", "study_check", "NCT99"):
            self.assertNotIn(hidden, json.dumps(payload))
        self.assertTrue({OLD, "lake#a5"}.isdisjoint(aliases.values()))
        self.assertEqual(_writer_contract.schema(payload, "B"), _writer_contract.schema(expected[0], "B"))
        original, donor = expected[0]["cards"][:2]
        original["text"] = lead["text"]
        original["source_ids"].extend(donor["source_ids"])
        self.assertEqual(serialized((payload, aliases, excluded, companions)), serialized(expected))

    def test_triple_uses_first_report_encounter_and_complete_donor_paths(self):
        self.add("third", finding("The boat sailed on a sheltered course.", THIRD, "pond#a3"),
                 1, "report_check")
        self.history = [recite("draft-12", self.lead, "pond#a5", SAIL, OLD, THIRD, "lake#a5")]
        payload, aliases, _, _, audit = self.projection()
        added = [THIRD, "pond#a3", TURN, SAIL, NOTE]
        self.assertEqual(audit, [dict(origin="draft-12", card="U1", report="bay", donors=[
            dict(report="pond", card="U3", sid=THIRD),
            dict(report="lake", card="U2", sid=SAIL)], added=added)])
        self.assertEqual([aliases[s] for s in payload["cards"][0]["source_ids"]],
                         self.lead["spans"] + added)
        self.unchanged([recite("wrong", self.lead, OLD, SAIL, "pond#a4")])
        self.unchanged(retained=["side", "lead"])
        self.state.events.pop()
        self.unchanged()

    def test_companion_renumbering_uses_final_aliases_and_does_not_promote_companions(self):
        native = self.baseline()
        extra = self.candidates["extra"] = finding("The race had a second log.", TWIN, SAIL, "lake#a3")
        self.state.events.append(check(extra, "lake", 2))
        baseline = self.baseline()
        payload, aliases, excluded, companions, audit = self.projection()
        self.assertNotEqual(native[0]["cards"][0]["source_ids"], payload["cards"][0]["source_ids"][:2])
        self.assertEqual((aliases, excluded, companions), baseline[1:])
        self.assertEqual([item["card"] for item in companions], ["U3"])
        self.assertEqual(payload["sources"], baseline[0]["sources"])
        self.assertEqual(payload["cards"][1:], baseline[0]["cards"][1:])
        self.assertEqual([aliases[s] for s in payload["cards"][0]["source_ids"]],
                         [WIND, CURRENT, TURN, SAIL, NOTE])
        self.assertEqual(audit[0]["added"], [TURN, SAIL, NOTE])
        self.unchanged([recite("companion-donor", self.lead, OLD, TWIN)])
        self.unchanged([recite("companion-target", extra, CURRENT, TWIN)])
        self.unchanged([])

    def test_audit_in_u_order_and_no_reassignment_by_text_or_path(self):
        self.add("other", finding(self.lead["text"], THIRD))
        self.add("same-path", finding("A different account.", WIND, CURRENT))
        self.history.insert(0, recite("draft-3", self.candidates["other"], SAIL, THIRD))
        payload, _, _, _, repairs = self.projection()
        self.assertEqual([(r["origin"], r["card"]) for r in repairs],
                         [("draft-7", "U1"), ("draft-3", "U3")])
        self.assertEqual(payload["cards"][3], self.baseline()[0]["cards"][3])
        self.assertEqual(self.projection(self.history[::-1])[-1], repairs)

    def test_targets_never_donate_to_each_other(self):
        self.add("third", finding("The boat sailed nine lengths.", THIRD), 1)
        self.history.append(recite("draft-8", self.side, SAIL, THIRD))
        for records in (self.history, self.history[::-1]):
            payload, _, _, _, repairs = self.projection(records)
            self.assertEqual(repairs, [dict(origin="draft-8", card="U2", report="lake",
                                            donors=[dict(report="pond", card="U3", sid=THIRD)],
                                            added=[THIRD])])
            self.assertEqual(payload["cards"][0], self.baseline()[0]["cards"][0])
        self.state.events.append(check(self.lead, "bay", 2))
        self.unchanged([self.history[0], recite("cycle", self.side, SAIL, CURRENT)])

    def test_only_an_exact_unique_after_row_on_one_retained_report(self):
        for row in (finding("Prefix " + self.lead["text"], WIND, CURRENT),
                    finding(self.lead["text"], CURRENT, WIND),
                    finding(self.lead["text"], CURRENT)):
            with self.subTest(row=row):
                self.unchanged([recite("other", row, OLD, SAIL)])
        self.unchanged(retained=["side"])
        self.unchanged([*self.history, recite("another", self.lead, SAIL, OLD)])
        self.unchanged([*self.history, recite("single", self.lead, OLD)])
        self.unchanged([recite("single", self.lead, OLD, CURRENT)])
        self.unchanged([recite("elsewhere", self.lead, THIRD, SAIL)])
        self.add("third", finding("The race at the pond.", THIRD), 1)
        self.add("fourth", finding("The race at the cove.", "cove#a1"), 1)
        self.unchanged([recite("four", self.lead, THIRD, OLD, SAIL, "cove#a1")])
        mixed = finding(self.lead["text"], CURRENT, SAIL)
        self.add("mixed", mixed)
        self.unchanged([recite("mixed", mixed, OLD, SAIL, THIRD)])

    def test_registry_overlap_between_any_two_reports_vetoes_the_lead(self):
        s = self.state
        self.add("third", finding("Another boat turned.", THIRD), 1)
        self.history = [recite("three", self.lead, OLD, SAIL, THIRD)]
        self.assertEqual(len(self.projection()[-1]), 1)
        s.events[2] = report(s, "pond", "NCT99000002")  # Same race as the other donor.
        self.unchanged()
        self.history = [recite("pair", self.lead, OLD, SAIL)]
        s.events[1] = report(s, "lake", "NCT99000001")  # A follow-up to the target.
        self.unchanged()
        s.events[1] = report(s, "lake", "NCT99000002")
        s.docs["lake"]["doi"], s.docs["bay"]["doi"] = "paper/one", "PAPER/ONE"
        self.unchanged()

    def test_each_card_needs_its_own_registered_result(self):
        self.add("other", finding("Additional race notes.", "bay#a1"))
        self.add("more", finding("Another log at the lake.", TWIN), 1)
        for i in (0, 1):
            for patch in (dict(registrations={}), dict(registrations={"unbound": ["bay#a0"]}),
                          dict(findings=[]), dict(error="unavailable")):
                with self.subTest(report=i, patch=patch):
                    s = deepcopy(self.state)
                    s.events[i].update(patch)
                    self.unchanged(state=s)
            s = deepcopy(self.state)
            s.events.append(deepcopy(s.events[i]))
            self.unchanged(state=s)
        # Another U on the same report still has its own registered result.
        self.maps["bay"]["edges"]["comparator"] = [CURRENT]
        self.unchanged()
        del self.maps["bay"]["edges"]["comparator"]
        self.maps["lake"]["edges"]["comparator"] = [SAIL]
        self.unchanged()

    def test_same_report_or_identical_excerpts_cannot_replace_the_exact_sid(self):
        self.assertEqual(self.state.spans[SAIL]["text"], self.state.spans[TWIN]["text"])
        self.state.question = self.lead["text"] + " " + self.state.spans[SAIL]["text"]
        self.unchanged([recite("different", self.lead, OLD, TWIN)])
        self.unchanged([recite("context", self.lead, OLD, NOTE)])
        self.unchanged([recite("unseen", self.lead, OLD, "lake#a5")])

    def test_graph_and_check_must_certify_the_same_sid_on_the_same_row(self):
        s = self.state
        event = s.events.pop()
        self.unchanged()
        for patch in (dict(accepted=False), dict(result_ids=[TURN]), dict(repair=True),
                      dict(candidate=dict(self.side, text="Another description.")),
                      dict(candidate=finding(self.side["text"], SAIL, TURN, NOTE))):
            with self.subTest(patch=patch):
                s.events.append(dict(event, **patch))
                self.unchanged()
                s.events.pop()
        s.events.extend([event, deepcopy(event)])
        self.unchanged()
        s.events.pop()
        # The exact check covers SAIL, but only TURN has a registered result on this U.
        self.maps["lake"]["findings"] = [dict(result=[TURN])]
        self.unchanged()

    def test_multiple_verified_sids_or_full_cards_are_ambiguous(self):
        self.unchanged([recite("two-lines", self.lead, OLD, SAIL, TURN)])
        self.add("alternate", finding("The boat covered nine lengths.", SAIL, "lake#a3"), 1)
        self.unchanged()
        self.state.events.pop()
        self.assertEqual(self.projection()[-1][0]["donors"],
                         [dict(report="lake", card="U2", sid=SAIL)])
        self.add("alias", finding("Another description of the same route.", TURN, SAIL, NOTE), 2)
        self.unchanged()

    def test_only_the_intersection_of_original_registered_and_checked_results_counts(self):
        history = [recite("two-lines", self.lead, OLD, SAIL, TURN, TWIN)]
        self.state.events[-1] = check(self.side, "lake", 1)
        repairs = self.projection(history)[-1]
        self.assertEqual(repairs[0]["donors"], [dict(report="lake", card="U2", sid=TURN)])
        self.assertEqual(repairs[0]["added"], [TURN, SAIL, NOTE])
        self.assertNotIn(TWIN, repairs[0]["added"])

    def test_withheld_extra_and_excluded_rows_do_not_donate(self):
        self.unchanged(retained=["lead"])  # Checked and visible but outside the safe subset.
        self.state.answer.pop()
        self.unchanged(retained=["lead"])  # Removed after selection.
        self.add("mixed", finding("Two boats sailed together.", SAIL, THIRD), 1)
        self.unchanged(retained=["lead", "mixed"])
        self.state.answer.append(finding("A different lake description.", TURN, SAIL, NOTE))
        self.state.events.append(check(self.state.answer[-1], "lake", 2))
        self.unchanged(retained=["lead", "mixed"])

    def test_every_appended_line_must_be_held_even_when_visible(self):
        for sid in self.side["spans"]:
            with self.subTest(sid=sid):
                s = deepcopy(self.state)
                s.evidence.remove(sid)
                self.assertIn(sid, self.baseline(state=s)[1].values())
                self.unchanged(state=s)

    def test_reject_malformed_recites_including_irrelevant_entries(self):
        event, = self.history
        for invalid in (None, {}, (), (event,), [None], [{}], [dict(event, extra=True)],
                        [dict(event, origin=" ")], [dict(event, origin=7)],
                        [event, recite("draft-7", self.side, TURN)],
                        [dict(event, before=event["after"])],
                        [dict(event, after=dict(self.lead, text=self.lead["text"] + " "))]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.projection(invalid)
        for name in ("before", "after"):
            row = event[name]
            malformed = [None, {}, dict(row, extra=None), dict(row, text=1), dict(row, text=" ")]
            malformed.extend(dict(row, spans=path) for path in
                             ([], [OLD, OLD], [CURRENT, ""], [None], [3], [SAIL, "missing"],
                              OLD, (CURRENT,), [[CURRENT]]))
            for bad in malformed:
                with self.subTest(name=name, bad=bad), self.assertRaises(ValueError):
                    self.projection([dict(event, **{name: bad})])
        with self.assertRaises(ValueError):
            self.projection([event, recite("unused", finding("Spare.", THIRD), "unknown")])

    def test_replay_before_only_full_text_and_unmatched_after_paths(self):
        page = "book-bay:note.s0"
        record = recite("unused", finding("Another row.", THIRD), page, OLD)
        self.unchanged([record])
        for sid in (page, OLD, THIRD):
            with self.subTest(sid=sid), self.assertRaises(ValueError):
                s = deepcopy(self.state)
                s.spans[sid]["text"] = "Stale."
                self.projection([record], state=s)
        s = deepcopy(self.state)
        s.docs["bay"]["passages"].clear()
        with self.assertRaises(ValueError):
            self.projection([record], state=s)
        s.spans = defaultdict(dict, self.state.spans)
        del s.spans[OLD]
        with self.assertRaises(ValueError):
            self.projection(state=s)
        self.assertNotIn(OLD, s.spans)

    def test_reject_string_membership_or_default_insertion_in_graph_inputs(self):
        for patch in (dict(sources=SAIL + "000 lake#a0"), dict(findings=[dict(result=SAIL + "000")]),
                      dict(sources=[SAIL, SAIL]), dict(edges={"conditions": "lake#a30"})):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                s = deepcopy(self.state)
                s.events[1].update(patch)
                self.projection(state=s)
        for field in ("key", "sources", "registrations", "edges", "findings"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                s = deepcopy(self.state)
                node = s.events[1] = defaultdict(list, s.events[1])
                del node[field]
                self.projection(state=s)
            self.assertNotIn(field, node)
        s = deepcopy(self.state)
        anchor = s.spans["lake#a0"] = defaultdict(str, s.spans["lake#a0"])
        del anchor["text"]
        with self.assertRaises(ValueError):
            self.projection(state=s)
        self.assertNotIn("text", anchor)

    def test_s36_still_rejects_duplicate_or_modified_native_rows(self):
        with self.assertRaises(ValueError):
            self.projection(candidates=dict(self.candidates, extra=deepcopy(self.side)))
        with self.assertRaises(ValueError):
            self.projection(retained=["lead", "lead"])
        self.state.answer.append(deepcopy(self.lead))
        with self.assertRaises(ValueError):
            self.projection()
        self.state.answer.pop()
        self.state.answer[0]["spans"].reverse()
        with self.assertRaises(ValueError):
            self.projection()

    def test_output_mutation_cannot_change_inputs_fallback_or_a_second_projection(self):
        self.candidates["extra"] = finding("The course was sheltered.", SAIL, "lake#a3")
        self.state.answer.append(finding("Both boats sailed.", CURRENT, SAIL))
        before = repr((self.state, self.candidates, self.history))
        fallback = self.baseline()
        projection = self.projection()
        original = serialized(projection)
        payload, aliases, excluded, companions, repairs = projection
        payload["cards"][0]["source_ids"].clear()
        payload["cards"][1].clear()
        payload["sources"]["S1"].clear()
        aliases.clear()
        excluded.clear()
        companions[0]["anchors"].clear()
        repairs[0]["donors"][0].clear()
        repairs[0]["added"].clear()
        self.assertEqual(repr((self.state, self.candidates, self.history)), before)
        self.assertEqual(self.baseline(), fallback)
        self.assertEqual(serialized(self.projection()), original)
