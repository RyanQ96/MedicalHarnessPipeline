"""Synthetic inanimate observations, native graphs and hand-authored votes only."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from .test_store import Harness, State  # includes the import-only index stub under -S
from . import adapter, condition_links as cl
from medharness import _writer_contract as wc, full_writer, study_binding
from research import writer_lineage26 as lineage


DAWN = "At dawn the blue tiles retained their gloss."
DUSK = "At dusk the red tiles lost their gloss."
METHOD = "The dawn run used only polished blue tiles after cooling."
CONTEXT = "Gloss was assessed under a lamp."
SECOND = "The blue tiles showed no loss of gloss at dawn."
EXTRA = "The dawn run used a matte reference plate."
UNUSED = "The spare box was violet."
EDGE = "tile#a2"


def fixture(*, edges=None, method=METHOD, mapped=False, early=False):
    state = State("private-key", "Which tiles retained gloss at dawn after cooling and at dusk?")
    lines = [DAWN, DUSK, method, CONTEXT, SECOND, EXTRA, UNUSED]
    for key, body in (("tile", lines), ("other", ["The copper disks dulled."])):
        doc = state.docs[key] = dict(key=key, pmid=key, title=f"AZUR {key} runs",
                                     year=2044, abstract=" ".join(body), passages={})
        pieces = Harness.spans_of(None, doc)
        assert [sp["text"] for sp in pieces] == [doc["title"], *body]
        state.spans.update((sp["id"], sp) for sp in pieces)
    window = [sp for sp in state.spans.values()
              if sp["key"] == "tile" and len(sp["text"]) <= 1600]
    state.events.append(dict(stage="report_read", key="tile", error=None,
                             sources=[sp["id"] for sp in window]))
    if edges is None:
        edges = dict(population=4, conditions=4)
    findings = [dict(text=DUSK, result=[3], context=[]),
                dict(text=DAWN, result=[6, 2], context=[5])]
    if mapped:
        findings.append(dict(text=method, result=[4], context=[]))
    node = study_binding.graph(window, dict(name="AZUR", identity=1, findings=findings, **edges))
    checks = []
    for i in (2, 1):
        f = node["findings"][i-1]
        result, context, flags = study_binding.witness(node, f, state.spans)
        row = dict(text=f["text"], spans=[sp["id"] for sp in result + context])
        check = dict(key="tile", candidate=row, result_ids=f["result"], accepted=True,
                     error=None, flags=flags, response=dict(supported=True, reason="private check"))
        if early:
            checks.append(dict(check, stage="report_check", context_ids=f["context"]))
        else:
            checks.append(dict(check, stage="study_check", candidate_id=f"P1R{i}", repair=False))
    if early:
        state.events.extend(checks)
    state.events.append(dict(stage="study_map", error=None, **node))
    if not early:
        state.events.append(dict(stage="study_pick", error=None, selected=["P1R2", "P1R1"]))
        state.events.extend(checks)

    # Native rows, the selection log and check candidates intentionally share objects.
    other = dict(text="Copper disks dulled.", spans=["other#a0"])
    cross = dict(text="Different materials were used.", spans=["other#a0", "tile#a1"])
    state.answer = [checks[1]["candidate"], cross, checks[0]["candidate"], other]
    state.evidence = list(dict.fromkeys(s for row in state.answer for s in row["spans"]))
    state.events.append(dict(stage="scope_merge", answer=state.answer, marks=state.evidence))
    return state


def event(s, stage):
    return next(e for e in s.events if e["stage"] == stage)


def snapshot(s):
    return json.dumps(s.to_json(), ensure_ascii=False, separators=(",", ":")).encode()


def request(s):
    native = full_writer.project(s)
    review = cl.offer(s, native)
    return native, review


def votes(review, **changes):
    key, = review.schema["required"]
    return {key: dict(dict.fromkeys(review.data["candidates"], "uncertain"), **changes)}


class ConditionLinks(unittest.TestCase):
    def no_change(self, s, native, sent, reply, reason=None):
        before = snapshot(s)
        audit = cl.validate(s, native, sent, reply)
        self.assertEqual((audit["status"], audit["links"]), ("no_op", []))
        if reason:
            self.assertEqual(audit["reason"], reason)
        self.assertIs(cl.apply(s, native, sent, reply), s)
        self.assertEqual(snapshot(s), before)

    def test_replay_and_sibling_scope(self):
        for early in (True, False):
            with self.subTest(early=early):
                s = fixture(early=early)
                before = snapshot(s)
                native, review = request(s)
                self.assertIs(type(review), adapter.Review)
                self.assertEqual(review.wire, wc.wire("local", *review))
                self.assertEqual(review, cl.offer(s, native))
                self.assertEqual(review.data["cards"], native[0]["cards"])
                self.assertEqual(review.data["sources"], native[0]["sources"])
                self.assertEqual(review.data["passages"], {"E1": METHOD})
                self.assertEqual(review.data["candidates"], {
                    "C01": dict(card="U1", passage="E1", roles=["population", "conditions"]),
                    "C02": dict(card="U2", passage="E1", roles=["population", "conditions"])})
                for private in [UNUSED, EXTRA, "private check", "private-key", EDGE]:
                    self.assertNotIn(private.encode(), review.wire)
                example = json.loads(review.system.splitlines()[-1])
                self.assertEqual(example, votes(review))
                self.assertTrue(adapter._matches(review.schema, example))
                self.assertTrue(adapter._fits(review.wire, "local"))
                reply = votes(review, C01="different_scope", C02="required_population")
                audit = cl.validate(s, native, review.wire, reply)
                self.assertEqual((audit["status"], audit["reason"]), ("proposed", "unverified"))
                self.assertEqual(audit["request_sha256"], sha256(review.wire).hexdigest())
                link, = audit["links"]
                self.assertEqual((link["card"], link["position"], link["span_id"]), ("U2", 3, EDGE))
                self.assertEqual(link["roles"], ["population", "conditions"])
                self.assertEqual(link["result_ids"], ["tile#a4", "tile#a0"])
                proof = audit["paths"]["U2"]["proof"]
                self.assertEqual(proof["stage"], "report_check" if early else "study_check")
                self.assertEqual(proof["trial_identity"], "unknown")
                self.assertEqual(proof["map_event"], link["map_event"])
                self.assertEqual(proof["candidate_id"], None if early else "P1R2")
                self.assertTrue(audit["paths"]["U3"]["reason"])
                self.assertEqual(audit["excluded_positions"], [2])
                revised = cl.apply(s, native, review.wire, reply)
                self.assertIsNot(revised, s)
                self.assertEqual(snapshot(s), before)
                expected = s.to_json()
                expected["answer"][2]["spans"].append(EDGE)
                expected["evidence"].append(EDGE)
                self.assertEqual(revised.to_json(), expected)
                updated = full_writer.project(revised)
                self.assertEqual(updated[1], audit["augmented_aliases"])
                self.assertEqual(updated[2], [2])
                self.assertNotEqual(native[1]["S1"], updated[1]["S1"])
                for i, card in enumerate(updated[0]["cards"]):
                    path = audit["paths"][card["id"]]
                    for field, triple in (("original", native), ("augmented", updated)):
                        row = triple[0]["cards"][i]
                        self.assertEqual(row["text"], card["text"])
                        self.assertEqual(row["source_ids"], path[field]["source_ids"])
                        self.assertEqual([triple[1][a] for a in row["source_ids"]],
                                         path[field]["spans"])
                view = lineage.project(revised, native=updated)
                self.assertIsNone(view.inventory[1].proof)
                self.assertEqual(audit["writer_sha256"], sha256(lineage.render(view).wire).hexdigest())
                self.assertIsNotNone(lineage.project(s, native=native).inventory[1].proof)

    def test_independent_copies_and_replay(self):
        s = fixture()
        native, review = request(s)
        sent, reply = review.wire, votes(review, C02="required_scope")
        before = snapshot(s)
        audit = cl.validate(s, native, sent, reply)
        audit["links"][0]["span_id"] = "other#a0"
        audit["paths"]["U2"]["original"]["spans"].clear()
        review.data["candidates"]["C01"]["card"] = "U3"
        review.schema.clear()
        new = cl.apply(s, native, sent, reply)
        self.assertEqual(new.answer[2]["spans"], s.answer[2]["spans"] + [EDGE])
        self.assertEqual(event(new, "scope_merge")["answer"], s.answer)
        self.assertEqual(event(new, "scope_merge")["marks"], s.evidence)
        new.docs.clear()
        new.spans.clear()
        new.events.clear()
        new.answer[0]["spans"].clear()
        new.evidence.clear()
        self.assertEqual(snapshot(s), before)
        self.assertEqual(native, full_writer.project(s))

    def test_multiple_edges_and_existing_evidence(self):
        s = fixture(edges=dict(conditions=4, comparator=7, intervention=4))
        s.evidence.insert(0, EDGE)
        native, review = request(s)
        reply = votes(review, C04="required_comparator", C03="required_intervention")
        new = cl.apply(s, native, review.wire, reply)
        self.assertEqual(new.answer[2]["spans"], s.answer[2]["spans"] + [EDGE, "tile#a5"])
        self.assertEqual(new.evidence, s.evidence + ["tile#a5"])
        self.assertEqual(new.answer[0], s.answer[0])

    def test_no_duplicate_evidence_for_individually_selected_cards(self):
        s = fixture(method="Both the dawn and dusk runs used only polished tiles.")
        native, review = request(s)
        reply = votes(review, C01="required_population", C02="required_population")
        new = cl.apply(s, native, review.wire, reply)
        self.assertEqual(new.evidence.count(EDGE), 1)
        for i in (0, 2):
            self.assertEqual(new.answer[i]["spans"], s.answer[i]["spans"] + [EDGE])

    def test_structural_exclusions(self):
        for kwargs in [dict(edges={}), dict(edges=dict(population=1)),
                       dict(edges=dict(comparator=3)), dict(mapped=True),
                       dict(method="The dawn run used polished tiles at minute 35.", mapped=True)]:
            with self.subTest(kwargs=kwargs):
                self.assertIsNone(request(fixture(**kwargs))[1])
        s = fixture()
        s.answer.append(dict(text="An unchecked lead.", spans=[EDGE]))
        self.assertIsNone(request(s)[1])  # global alias veto includes untyped U cards
        s = fixture(method="AZUR defined the blue batch.")
        node = event(s, "study_map")
        node["edges"]["identity"] = [EDGE]
        self.assertTrue(lineage.project(s).inventory[0].proof)
        self.assertIsNone(request(s)[1])
        s = fixture(method="The dye samples had serial NCT00000000.")
        self.assertTrue(event(s, "study_map")["registrations"])
        self.assertIsNone(request(s)[1])

    def test_window_report_and_check_invalidation(self):
        for edit in (
            lambda s: event(s, "study_map")["edges"].update(population=["other#a0"]),
            lambda s: event(s, "study_map")["edges"].update(population=["tile#t"]),
            lambda s: event(s, "study_map")["edges"].update(conditions=[EDGE, EDGE]),
            lambda s: event(s, "study_map")["sources"].reverse(),
            lambda s: event(s, "study_map").update(key="other"),
            lambda s: event(s, "report_read")["sources"].pop(),
            lambda s: event(s, "study_pick")["selected"].reverse(),
            lambda s: s.events.insert(2, deepcopy(event(s, "study_map"))),
            lambda s: s.events.append(dict(stage="full_writer_write")),
            lambda s: s.spans[EDGE].update(key="other"),
            lambda s: s.spans[EDGE].update(id="tile#a0"),
            lambda s: s.spans[EDGE].update(text=" "),
            lambda s: s.evidence.append("dangling"),
            lambda s: s.evidence.append(s.evidence[0]),
            lambda s: s.spans["other#a0"].update(text="Different material."),
        ):
            s = fixture()
            native, review = request(s)
            edit(s)
            self.assertIsNone(cl.offer(s, full_writer.project(s)))
            self.no_change(s, native, review.wire, votes(review, C02="required_scope"))

    def test_concrete_but_outside_window(self):
        s = fixture()
        doc = s.docs["tile"]
        doc["abstract"] += " " + "Sealed " * 240 + "tiles."
        outside = Harness.spans_of(None, doc)[-1]
        self.assertGreater(len(outside["text"]), 1600)
        s.spans[outside["id"]] = outside
        self.assertIsNotNone(request(s)[1])
        node = event(s, "study_map")
        for group in node["edges"].values():
            if group == [EDGE]:
                group[0] = outside["id"]
        self.assertIsNone(request(s)[1])
        node["sources"].append(outside["id"])
        event(s, "report_read")["sources"].append(outside["id"])
        self.assertIsNone(request(s)[1])

    def test_existing_historical_candidate_cannot_supply_a_new_check(self):
        for accepted in (False, True):
            s = fixture()
            row = deepcopy(s.answer[2])
            row["spans"].append(EDGE)
            s.events.insert(1, dict(stage="report_check", key="tile", candidate=row,
                                    result_ids=row["spans"][:2], context_ids=row["spans"][2:],
                                    accepted=accepted, error=None, flags=[],
                                    response=dict(supported=accepted, reason="")))
            native, review = request(s)
            self.no_change(s, native, review.wire, votes(review, C02="required_scope"),
                           "invalid_projection_or_budget")

    def test_equal_passages_at_distinct_addresses_invalidate_votes(self):
        s = fixture(method=EXTRA)
        native, review = request(s)
        reply = votes(review, C02="required_scope")
        event(s, "study_map")["edges"].update(conditions=["tile#a5"], population=["tile#a5"])
        fresh, updated = request(s)
        self.assertEqual(fresh, native)
        self.assertEqual(review.data, updated.data)
        self.assertNotEqual(review.wire, updated.wire)
        self.no_change(s, fresh, review.wire, reply, "unavailable_or_stale")
        self.no_change(s, fresh, updated.wire, reply, "invalid_reply")

    def test_refused_card_preserved_but_unavailable(self):
        for change in [dict(accepted=False), dict(flags=["flag"]), dict(response={}),
                       dict(response=dict(supported=False, reason="")), dict(result_ids=[])]:
            s = fixture()
            event(s, "study_check").update(change)
            native, review = request(s)
            if review:
                self.assertEqual([v["card"] for v in review.data["candidates"].values()], ["U1"])
                self.assertEqual(review.data["cards"], native[0]["cards"])
                audit = cl.validate(s, native, review.wire, votes(review))
                self.assertTrue(audit["paths"]["U2"]["reason"])
            else:
                self.assertFalse(any(i.proof for i in lineage.project(s).inventory))

    def test_stale_proposal_and_named_reply(self):
        s = fixture()
        native, review = request(s)
        reply = votes(review, C02="required_scope")
        for sent in (None, bytearray(review.wire), review.wire + b" "):
            self.no_change(s, native, sent, reply, "unavailable_or_stale")
        for change in (lambda s: s.evidence.reverse(),
                       lambda s: s.events.insert(0, dict(stage="select")),
                       lambda s: s.answer.reverse(),
                       lambda s: setattr(s, "question", "Which tiles lost gloss at dusk?")):
            other = deepcopy(s)
            change(other)
            fresh, new = request(other)
            self.assertNotEqual(review.wire, new.wire)
            self.no_change(other, native, review.wire, reply)
            self.no_change(other, fresh, new.wire, reply, "invalid_reply")
        stale = deepcopy(native)
        stale[1]["S1"] = EDGE
        self.assertIsNone(cl.offer(s, stale))
        self.no_change(s, stale, review.wire, reply)

    def test_closed_reply_and_conflict(self):
        s = fixture()
        native, review = request(s)
        key, = review.schema["required"]
        good = votes(review, C02="required_scope")
        for bad in [None, [], {}, json.dumps(good), dict(good, extra=True),
                    {key: {"C02": "required_scope"}}, votes(review, C03="required_scope"),
                    *[votes(review, C02=v) for v in (True, 1, None, [], {}, EDGE, "S1",
                                                       "required_comparator", "required_scope ",
                                                       ["uncertain", "required_scope"])]]:
            self.no_change(s, native, review.wire, bad, "invalid_reply")
        with self.assertRaises(ValueError):
            json.loads('{"C02":"uncertain","C02":"required_scope"}',
                       object_pairs_hook=full_writer._unique)
        self.no_change(s, native, review.wire,
                       votes(review, C01="another_result", C02="required_scope"), "conflicting_votes")
        for vote in ("incidental", "another_result", "uncertain", "different_scope"):
            self.no_change(s, native, review.wire, votes(review, C02=vote), "abstain")

    def test_reprojection_must_match_exactly(self):
        s = fixture()
        native, review = request(s)
        project = full_writer.project
        for edit in (lambda p, a, x: p["cards"].pop(),
                     lambda p, a, x: p["cards"][0].update(text="Changed."),
                     lambda p, a, x: p["cards"][0]["source_ids"].append("S1"),
                     lambda p, a, x: p["cards"][1]["source_ids"].pop(),
                     lambda p, a, x: p["sources"]["S1"].update(text="Changed."),
                     lambda p, a, x: a.update(S1="dangling"),
                     lambda p, a, x: x.append(3)):
            def broken(state):
                triple = project(state)
                if state is not s:
                    edit(*triple)
                return triple
            with patch.object(full_writer, "project", broken):
                self.no_change(s, native, review.wire, votes(review, C02="required_scope"),
                               "invalid_projection_or_budget")

    def test_whole_menu_or_abstain(self):
        s = fixture()
        s.answer.extend(dict(text=f"Unverified disk note {i}.", spans=["other#a0"])
                        for i in range(7))
        native, review = request(s)
        self.assertEqual(len(review.data["cards"]), 10)
        baseline = lineage.render(lineage.project(s)).wire
        unchanged = cl.apply(s, native, review.wire, votes(review))
        self.assertEqual(lineage.render(lineage.project(unchanged)).wire, baseline)
        s.answer.append(dict(text="Another disk note.", spans=["other#a0"]))
        self.assertIsNone(request(s)[1])
        s.answer.pop()
        for row in s.answer[-7:]:
            row["text"] = "Ink. " * 700
        native, review = request(s)
        self.assertIsNone(review)
        self.no_change(s, native, None, None, "review_budget")

    def test_budget_no_truncation(self):
        s = fixture()
        s.question *= 800
        self.assertIsNone(request(s)[1])
        s = fixture()
        native, review = request(s)
        fits = adapter._fits
        original = lineage.render(lineage.project(s)).wire
        with patch.object(adapter, "_fits", lambda wire, tag: fits(wire, tag) and
                          (tag != "write" or wire == original)):
            self.no_change(s, native, review.wire, votes(review, C02="required_scope"),
                           "invalid_projection_or_budget")
        self.assertEqual(lineage.render(lineage.project(s)).wire, original)


if __name__ == "__main__":
    unittest.main()
