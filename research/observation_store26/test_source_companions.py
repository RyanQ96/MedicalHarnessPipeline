"""S36 synthetic tests. All reports describe fictional kites."""

from collections import OrderedDict, defaultdict
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import unittest

from medharness import full_writer
from medharness.pipeline import Harness, State
from research.observation_store26.source_companions import project


HIGH, WIND, FIELD, TURN, COST, TWIN = (f"kite#a{i}" for i in range(6))
PAGE, OTHER = "atlas:wind.s0", "lake#a0"


def finding(text, *path):
    return dict(text=text, spans=list(path))


def check(row, *results, stage="study_check"):
    event = dict(stage=stage, candidate=deepcopy(row), key="kite", result_ids=list(results),
                 accepted=True, flags=[], error=None)
    if stage == "study_check":
        event["repair"] = False
    else:
        event["context_ids"] = row["spans"][len(results):]
    return event


def serialized(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode()


class SourceCompanionsTests(unittest.TestCase):
    def setUp(self):
        s = self.state = State("toy", "What happened to the kites?")
        height = "The blue kite reached 8 meters."
        s.docs["kite"] = dict(
            key="kite", pmid="kite", pmcid="atlas", title="Field kites", year=2031,
            abstract="\n".join([height, "There was a west wind.", "The field was flat.",
                                "The kite turned left.", "The tail cost 8 tokens.", height]),
            passages={"atlas:wind": dict(section="Wind", text="The wind lasted all afternoon.")})
        s.docs["lake"] = dict(key="lake", pmid="lake", title="Lake kites", year=2032,
                              abstract=height)
        for doc in s.docs.values():
            s.spans.update({sp["id"]: sp for sp in Harness.spans_of(None, doc)})
        s.evidence = list(s.spans)
        self.candidates = OrderedDict(
            height=finding("The kite reached 8 meters on a flat field.", HIGH, FIELD),
            wind=finding("The kite rose in a west wind that afternoon.", WIND, HIGH, PAGE))
        s.answer = [deepcopy(self.candidates["height"])]
        s.events = [dict(stage="study_map", key="kite", edges={"conditions": [FIELD]}),
                    check(s.answer[0], HIGH)]

    def run_projection(self, **changes):
        args = dict(state=self.state, candidates=self.candidates, eligible=list(self.candidates),
                    selected=["height"], retained=["height"])
        args.update(changes)
        before = repr(args)
        try:
            return project(**args)
        finally:
            self.assertEqual(repr(args), before)

    def assert_native(self, **changes):
        native = full_writer.project(changes.get("state", self.state))
        actual = self.run_projection(**changes)
        self.assertEqual(serialized(actual[:3]), serialized(native))
        self.assertEqual(actual[3], [])
        return actual

    def test_complete_separate_lead_rebinds_every_alias_and_preserves_fallback(self):
        s = self.state
        s.answer.insert(0, finding("Both kites reached 8 meters.", HIGH, OTHER, PAGE))
        s.answer.append(finding("The lake kite reached 8 meters.", OTHER))
        original = repr((s, self.candidates))
        native = full_writer.project(s)
        p, aliases, excluded, audit = self.run_projection()
        lead = self.candidates["wind"]
        expected = full_writer.project(replace(s, answer=s.answer + [lead]))
        self.assertEqual(serialized((p, aliases, excluded)), serialized(expected))
        self.assertEqual(excluded, [1])
        # PAGE occurs on an excluded comparison only. It is new to Writer.
        self.assertEqual(audit, [dict(cid="wind", card="U3", report="kite",
                                      anchors={"height": [HIGH]}, added=[WIND, PAGE])])
        ids = sorted([HIGH, FIELD, OTHER, WIND, PAGE], key=lambda sid: sha256(sid.encode()).digest())
        self.assertEqual(list(aliases.items()), [(f"S{i}", sid) for i, sid in enumerate(ids, 1)])
        self.assertNotEqual(native[0]["cards"][0]["source_ids"], p["cards"][0]["source_ids"])
        for i, row in enumerate([*s.answer[1:], lead], 1):
            card = p["cards"][i - 1]
            self.assertEqual((card["id"], card["text"]), (f"U{i}", row["text"]))
            self.assertEqual([aliases[a] for a in card["source_ids"]], row["spans"])
        for alias, sid in aliases.items():
            self.assertEqual(p["sources"][alias]["text"], s.spans[sid]["text"])

        p["cards"][0]["source_ids"].clear()
        p["cards"][-1]["source_ids"].clear()
        p["sources"]["S1"].clear()
        aliases.clear()
        excluded.clear()
        audit[0]["anchors"]["height"].clear()
        audit[0]["added"].clear()
        self.assertEqual(repr((s, self.candidates)), original)
        self.assertEqual(self.run_projection()[:3], expected)
        self.assertEqual(full_writer.project(s), native)

    def test_ranked_selection_multiple_anchors_partial_overlap_and_no_second_hop(self):
        c, s = self.candidates, self.state
        c.update(turn=finding("The kite turned and reached 8 meters.", TURN, HIGH, FIELD),
                 indirect=finding("The wind changed the cost.", WIND, COST),
                 joint=finding("It rose and turned in the wind.", HIGH, WIND, TURN),
                 short=finding("It rose in the wind.", WIND, HIGH),
                 parallel=finding("A second description of the wind.", WIND, HIGH, PAGE))
        s.answer.insert(0, deepcopy(c["turn"]))
        s.events.extend([check(c["turn"], TURN, HIGH, stage="report_check"), check(c["wind"], WIND)])
        ranked = ["turn", "height"]
        p, aliases, _, audit = self.run_projection(selected=ranked, retained=ranked)
        self.assertEqual([a["cid"] for a in audit], ["wind", "joint", "short", "parallel"])
        self.assertEqual([a["added"] for a in audit], [[WIND, PAGE], [WIND], [WIND], [WIND, PAGE]])
        for i, item in enumerate(audit, 3):
            self.assertEqual(item["card"], f"U{i}")
            shared = [TURN, HIGH] if item["cid"] == "joint" else [HIGH]
            self.assertEqual(list(item["anchors"].items()), [("turn", shared), ("height", [HIGH])])
            card = p["cards"][i - 1]
            row = c[item["cid"]]
            self.assertEqual(card["text"], row["text"])
            self.assertEqual([aliases[a] for a in card["source_ids"]], row["spans"])
        self.assertNotIn(COST, aliases.values())

    def test_post_preservation_veto_and_question_eligibility(self):
        self.candidates["fill"] = finding("The kite turned as it rose.", HIGH, TURN)
        self.candidates["outside"] = finding("The kite had a costly tail.", HIGH, COST)
        self.assert_native(eligible=["height", "wind", "fill"], selected=["fill", "height", "wind"])
        self.assert_native(selected=["height"], retained=[])
        self.assert_native(eligible=[], selected=[], retained=[])
        self.assert_native(candidates={}, eligible=[], selected=[], retained=[])

    def test_two_reports_keep_distinct_anchors_and_candidate_order(self):
        c, s = self.candidates, self.state
        c.update(lake=finding("The lake kite reached 8 meters.", OTHER),
                 mixed=finding("Both flew.", HIGH, OTHER, TURN),
                 shore=finding("An account from the lake.", OTHER, "lake#t"))
        s.answer.insert(0, deepcopy(c["lake"]))
        s.events.append(dict(check(c["lake"], OTHER), key="lake"))
        ranked = ["lake", "height"]
        audit = self.run_projection(selected=ranked, retained=ranked)[3]
        self.assertEqual(audit, [
            dict(cid="wind", card="U3", report="kite", anchors={"height": [HIGH]}, added=[WIND, PAGE]),
            dict(cid="shore", card="U4", report="lake", anchors={"lake": [OTHER]}, added=["lake#t"]),
        ])
        s.events[-1]["repair"] = True
        self.assertEqual(self.run_projection(selected=ranked, retained=ranked)[3], audit[:1])

    def test_context_same_numbers_identical_excerpts_and_mixed_reports_do_not_match(self):
        c = self.candidates
        del c["wind"]
        c.update(context=finding("The field was windy.", FIELD, WIND),
                 different=finding("It turned at a cost of 8.", TURN, COST),
                 repeated=finding("Again it reached 8 meters.", TWIN, COST),
                 elsewhere=finding("It reached 8 meters at the lake.", OTHER, "lake#t"),
                 mixed=finding("The kites rose in the wind.", HIGH, WIND, OTHER))
        self.assertEqual(self.state.spans[HIGH]["text"], self.state.spans[TWIN]["text"])
        self.assert_native()

    def test_extra_singles_are_visible_but_cannot_anchor_even_with_a_check(self):
        c, s = self.candidates, self.state
        s.answer.append(deepcopy(c["wind"]))
        s.events.append(check(c["wind"], WIND))
        c["already_visible"] = finding("A shorter wind account.", HIGH, PAGE)
        c["unretained"] = finding("It turned in the wind.", WIND, TURN)
        self.assert_native()
        # A checked extra with the same path as a retained row cannot stand in for it.
        extra = finding("A different claim.", HIGH, FIELD)
        s.answer = [s.answer[0], extra]
        s.events = [check(extra, HIGH)]
        self.assert_native()

    def test_multi_report_retained_row_is_excluded_even_with_result_prefix(self):
        mixed = self.candidates["height"] = finding("They flew at both sites.", HIGH, OTHER)
        self.state.answer = [deepcopy(mixed), finding("It turned.", TURN)]
        self.state.events = [check(mixed, HIGH)]
        self.assertEqual(self.assert_native()[2], [1])

    def test_only_a_unique_unmodified_accepted_check_supplies_results(self):
        s = self.state
        node, event = s.events
        proposal = self.candidates["height"]
        changes = [
            dict(repair=True), dict(repair=0), dict(accepted=1), dict(accepted=False),
            dict(error="failed"), dict(flags=["flag"]), dict(orientation="match"),
            dict(role_witness="stamp"), dict(orientation_span=HIGH), dict(key="lake"),
            dict(result_ids=[]), dict(result_ids=[FIELD]), dict(context_ids=[]),
            dict(candidate=dict(proposal, text="Edited.")),
            dict(candidate=dict(proposal, spans=[FIELD, HIGH])),
        ]
        cases = [[], [event, deepcopy(event)], [event, dict(event, accepted=False)],
                 [{k: v for k, v in event.items() if k != "repair"}]]
        cases.extend([[dict(event, **change)] for change in changes])
        for events in cases:
            with self.subTest(events=events):
                self.assert_native(state=replace(s, events=[node, *events]))

    def test_missing_any_held_line_withholds_whole_lead(self):
        for sid in self.candidates["wind"]["spans"]:
            with self.subTest(sid=sid):
                held = [x for x in self.state.evidence if x != sid]
                self.assert_native(state=replace(self.state, evidence=held))

    def test_ten_singles_allowed_but_overflow_is_atomic(self):
        s = self.state
        self.candidates["turn"] = finding("It turned as it rose.", TURN, HIGH)
        s.answer.insert(0, finding("A comparison.", HIGH, OTHER))
        s.answer.extend(finding(f"Lake account {i}.", OTHER) for i in range(7))
        p, _, excluded, audit = self.run_projection()
        self.assertEqual(len(p["cards"]), 10)
        self.assertEqual([a["card"] for a in audit], ["U9", "U10"])
        self.assertEqual(excluded, [1])
        s.answer.append(finding("One more account.", OTHER))
        p, aliases, excluded, _ = self.assert_native()
        self.assertEqual(len(p["cards"]), 9)
        p["cards"].clear()
        aliases.clear()
        excluded.clear()
        self.assertEqual(len(s.answer), 10)
        self.assert_native()

    def test_invalid_lists_membership_and_order(self):
        for field in ("eligible", "selected", "retained"):
            for value in (None, "height", ("height",), ["height", "height"], [1], [[]], ["unknown"]):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.run_projection(**{field: value})
        for args in [dict(eligible=["wind", "height"]), dict(eligible=["wind"]),
                     dict(selected=["wind"]), dict(candidates=[]), dict(candidates={1: {}}),
                     dict(candidates={" ": {}}), dict(state=object())]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.run_projection(**args)
        self.state.answer.append(self.candidates["wind"])
        with self.assertRaises(ValueError):
            self.run_projection(selected=["wind", "height"], retained=["height", "wind"])

    def test_reject_missing_modified_ambiguous_or_malformed_rows(self):
        row = self.candidates["height"]
        for answer in ([], [row, deepcopy(row)], [dict(row, text="Edited.")],
                       [dict(row, spans=[FIELD, HIGH])], [row, dict(row, extra=True)]):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                self.run_projection(state=replace(self.state, answer=answer))
        bad = [None, {}, deepcopy(row), dict(row, text=1), dict(row, text=" "), dict(row, extra=True)]
        bad.extend(dict(row, spans=path) for path in
                   ([], HIGH, (HIGH,), [None], [HIGH, HIGH], [HIGH, "missing"], [HIGH, " "]))
        for proposal in bad:
            with self.subTest(proposal=proposal), self.assertRaises(ValueError):
                self.run_projection(candidates=dict(self.candidates, wind=proposal))

    def test_reject_stale_document_or_path_even_when_native_would_project(self):
        for sid, change in [(HIGH, dict(text="New height.")), (WIND, dict(text="No wind.")),
                            (FIELD, dict(id=HIGH)), (WIND, dict(key="lake")), (PAGE, dict(section="X"))]:
            with self.subTest(sid=sid, change=change), self.assertRaises(ValueError):
                s = deepcopy(self.state)
                s.spans[sid].update(change)
                self.run_projection(state=s)
        for change in (dict(abstract="New."), dict(pmcid="elsewhere"), dict(passages={}),
                       dict(pmid="lake"), dict(year=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                s = deepcopy(self.state)
                s.docs["kite"].update(change)
                self.run_projection(state=s)
        for attr, key in (("spans", HIGH), ("docs", "kite")):
            incomplete = defaultdict(dict, getattr(self.state, attr))
            del incomplete[key]
            with self.assertRaises(ValueError):
                self.run_projection(state=replace(self.state, **{attr: incomplete}))
            self.assertNotIn(key, incomplete)

    def test_missing_writer_metadata_cannot_insert_a_default_on_fallback(self):
        doc = self.state.docs["kite"] = defaultdict(str, self.state.docs["kite"])
        del doc["year"]
        with self.assertRaises(ValueError):
            self.run_projection()
        self.assertNotIn("year", doc)

    def test_invalid_state_and_late_history(self):
        for patch in (dict(answer=()), dict(evidence=[HIGH, HIGH]), dict(evidence=[1]),
                      dict(events=None), dict(events=[{}]), dict(events=[dict(stage="scope_pool")]),
                      dict(events=[dict(stage="contrast_check")]), dict(events=[dict(stage="full_writer_write")])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.run_projection(state=replace(self.state, **patch))


if __name__ == "__main__":
    unittest.main()
