"""Fictional tile tests with native spans, graph, projection and serialization."""
from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict
import json
import sys
from types import ModuleType, SimpleNamespace
import unittest

from . import BASELINE, project, render

_stub = ModuleType("tantivy")
sys.modules.setdefault("tantivy", _stub)
try:
    from medharness import _writer_contract as protocol, full_writer, study_binding
    from medharness.pipeline import Harness
finally:
    if sys.modules.get("tantivy") is _stub:
        del sys.modules["tantivy"]


def article(state, key, title, body, **fields):
    doc = state.docs[key] = dict(key=key, pmid=key, title=title, year=None, abstract="\n".join(body))
    lines = Harness.spans_of(None, doc)
    state.spans.update((sp["id"], sp) for sp in lines)
    node = study_binding.graph(lines, fields)
    state.events.append(dict(stage="report_read", key=key, sources=node["sources"][:], error=None))
    return dict(stage="study_map", error=None, **node)


def check(key, row, split, cid=None, *, accepted=True, repair=False):
    event = dict(key=key, accepted=accepted, flags=[], error=None, candidate=deepcopy(row),
                 result_ids=row["spans"][:split], response=dict(supported=accepted, reason=""))
    if cid is None:
        return dict(event, stage="report_check", context_ids=row["spans"][split:])
    return dict(event, stage="study_check", candidate_id=cid, repair=repair)


def events(state, stage):
    return [e for e in state.events if e["stage"] == stage]


def fixture():
    s = SimpleNamespace(question="How did the fictional tiles behave?", docs={}, spans={}, events=[])

    # Reader proposals are independent of the later graph. The title is context only.
    note = "Glazed tiles retained their color."
    a = article(s, "ash", "The GLAZE study", [note, "We heated glazed tiles."],
                name="GLAZE", identity=1)
    report = dict(text=note, spans=["ash#a0", "ash#a1", "ash#t"])
    s.events.append(check("ash", report, 1))

    # Two observations and two context lines, both groups in non-document order.
    start = "At dawn, 3 amber and 6 slate tiles cracked."
    end = "At dusk, 4 amber and 7 slate tiles cracked."
    method = "Only polished tiles entered the analysis."
    count = "We counted first cracks after heating."
    claim = "At dusk, 4 amber and 7 slate tiles cracked, versus 3 and 6 at dawn."
    p = dict(text=claim, spans=["kiln#a1", "kiln#a0", "kiln#a3", "kiln#a2"])
    b = article(s, "kiln", "Firing tiles", [start, end, method, count], population=4, conditions=5,
                findings=[dict(text="All tiles entered the analysis.", result=[4], context=[]),
                          dict(text=claim, result=[3, 2], context=[5, 4])])
    failed = dict(text=b["findings"][0]["text"], spans=["kiln#a2"])
    repaired = dict(text=method, spans=["kiln#a2"])
    s.events.extend([a, b, dict(stage="study_pick", error=None, selected=["P2R2", "P2R1"]),
                     check("kiln", p, 2, "P2R2"), check("kiln", failed, 1, "P2R1", accepted=False),
                     dict(stage="study_repair", candidate_id="P2R1", submitted=True),
                     check("kiln", repaired, 1, "P2R1", repair=True)])

    # Scope includes two old slots. Pick in reverse paper order.
    papers = ["snow", "kiln", "ash", "ice"]
    s.events.append(dict(stage="scope_selection", papers=papers[:], before=["ash", "kiln"],
                         added=["snow", "ice"]))
    cold = "The cold tiles remained intact."
    c = article(s, "snow", "Frozen tiles", [cold],
                findings=[dict(text=cold, result=[2], context=[])])
    u0 = dict(text=cold, spans=["snow#a0"])
    freeze = "We froze the coated tiles."
    chip = "The coating chipped after thawing."
    d = article(s, "ice", "The FROST study", [freeze, chip, "Uncited storage notes."],
                name="FROST", identity=1, conditions=2,
                findings=[dict(text=freeze, result=[2], context=[]),
                          dict(text=chip, result=[3], context=[2])])
    u3 = dict(text=chip, spans=["ice#a1", "ice#a0"])
    s.events.extend([c, d, dict(stage="study_pick", error=None, selected=["U3R1", "U0R0"]),
                     check("ice", u3, 1, "U3R1"), check("snow", u0, 1, "U0R0"),
                     dict(stage="scope_review"), dict(stage="scope_pool", new_reports=papers)])

    cross = dict(text="The batches differed.", spans=["ice#a0", "ash#a0"])
    title = dict(text="A report on frozen tiles.", spans=["snow#t"])
    unproven = dict(text="Cooling changed the glaze.", spans=["ice#a1", "ice#a0"])
    s.answer = [u3, cross, repaired, p, title, report, unproven, u0]
    return s


class Lineage(unittest.TestCase):
    def test_full_inventory(self):
        s = fixture()
        current = full_writer.project(s)
        view = project(s, native=current, option=dict(BASELINE))
        payload, aliases, excluded = view.native
        self.assertEqual(view.native, current)
        self.assertEqual(excluded, [2])
        items = view.inventory
        self.assertEqual([i.card for i in items], [f"U{j}" for j in range(1, 8)])
        self.assertEqual([i.original_position for i in items], [1, 3, 4, 5, 6, 7, 8])
        self.assertEqual([i.reason for i in items], [
            None, "repaired finding", None, "metadata only", None,
            "no check for exact text and ordered path", None])
        for i, card in zip(items, payload["cards"], strict=True):
            self.assertEqual(i.card, card["id"])
            self.assertEqual(i.proof is None, i.reason is not None)
            if i.proof:
                proof = i.proof
                path = list(proof.result + proof.context)
                self.assertEqual(path, card["source_ids"])
                row = s.answer[i.original_position - 1]
                self.assertEqual([aliases[a] for a in path], row["spans"])
                self.assertEqual(s.events[proof.check_event - 1]["candidate"], row)
                self.assertEqual(s.events[proof.read_event - 1]["key"], proof.report)
                self.assertEqual(s.events[proof.map_event - 1]["key"], proof.report)
                self.assertEqual(proof.trial_identity, "unknown")
                if proof.pick_event:
                    self.assertIn(proof.candidate_id, s.events[proof.pick_event - 1]["selected"])
        u3, p, report, u0 = (i.proof for i in items if i.proof)
        self.assertEqual([(i.report, i.candidate_id) for i in (u3, p, report, u0)],
                         [("ice", "U3R1"), ("kiln", "P2R2"), ("ash", None), ("snow", "U0R0")])
        self.assertEqual(report.stage, "report_check")
        self.assertIsNone(report.pick_event)
        self.assertLess(report.check_event, report.map_event)
        self.assertEqual(aliases[report.map_identity_alias], "ash#t")
        self.assertIsNone(u3.map_identity_alias)  # named but uncited
        self.assertIsNone(u0.map_identity_alias)  # anonymous, no registration
        self.assertEqual(u0.context, ())
        self.assertEqual([aliases[a] for a in p.result], ["kiln#a1", "kiln#a0"])
        self.assertEqual([aliases[a] for a in p.context], ["kiln#a3", "kiln#a2"])
        self.assertEqual([aliases[a] for a in report.context], ["ash#a1", "ash#t"])
        self.assertNotIn("effect_id", asdict(p))

    def test_request(self):
        s = fixture()
        payload, _, _ = full_writer.project(s)
        view = project(s)
        control = render(view)
        alternate = render(view, lineage=True)
        schema = protocol.schema(payload, "B")
        self.assertEqual(control.wire, protocol.wire("write", protocol.WRITE, payload, schema))
        self.assertEqual(control.data, payload)
        self.assertNotEqual(alternate.wire, control.wire)
        self.assertTrue(alternate.system.startswith(control.system))
        self.assertEqual(alternate.schema, schema)
        self.assertEqual(alternate.wire, protocol.wire("write", *alternate[:3]))
        wire = json.loads(alternate.wire)
        self.assertEqual(json.loads(wire["messages"][1]["content"]), alternate.data)
        self.assertEqual(wire["max_tokens"], protocol.CAP["write"])
        sentence = wire["response_format"]["json_schema"]["schema"]["properties"]["sentences"]
        self.assertEqual(sentence["maxItems"], 10)
        self.assertEqual(list(sentence["items"]["properties"]), ["uses", "text"])
        self.assertEqual(sentence["items"]["properties"]["uses"]["maxItems"], 2)
        expected = deepcopy(payload)
        for card, item in zip(expected["cards"], view.inventory, strict=True):
            if item.proof:
                proof = item.proof
                card["source_roles"] = dict(via=proof.stage, result=list(proof.result),
                                            context=list(proof.context))
        self.assertEqual(alternate.data, expected)
        self.assertNotIn(b"Uncited storage", alternate.wire)
        self.assertNotIn(b"U3R1", alternate.wire)
        self.assertNotIn(b"supported\":true", alternate.wire)
        self.assertEqual(render(view), control)

    def test_detached_snapshot(self):
        s = fixture()
        native = full_writer.project(s)
        before = deepcopy((s, native))
        view = project(s, native=native)
        alternate = render(view, lineage=True)
        expected = alternate.wire
        alternate.data["cards"][0]["source_roles"]["context"].clear()
        alternate.data["sources"].clear()
        alternate.schema.clear()
        view.native[1].clear()
        with self.assertRaises(FrozenInstanceError):
            view.inventory[0].proof.result = ()
        self.assertEqual((s, native), before)
        native[0]["cards"].reverse()
        s.answer.clear()
        s.events.clear()
        self.assertEqual(render(view, lineage=True).wire, expected)
        self.assertEqual(view.native, before[1])

    def test_stale_native(self):
        s = fixture()
        for mutate in (
            lambda p, a, x: a.update(S1=a["S2"]),
            lambda p, a, x: a.update(S99="ash#t"),
            lambda p, a, x: p["cards"].reverse(),
            lambda p, a, x: p["cards"][0]["source_ids"].reverse(),
            lambda p, a, x: p["cards"][0].update(text="Another finding."),
            lambda p, a, x: p["sources"]["S1"].update(text="Different excerpt."),
            lambda p, a, x: p.update(question="Another question?"),
            lambda p, a, x: x.clear(),
            lambda p, a, x: x.__setitem__(0, 2.0),
        ):
            native = full_writer.project(s)
            mutate(*native)
            with self.assertRaisesRegex(ValueError, "stale"):
                project(s, native=native)

    def test_options(self):
        s = fixture()
        for change in (dict(enabled=1), dict(enabled=False), dict(order="text_first"),
                       dict(revision="original"), dict(outcome_map="map"), dict(relation_completion=1),
                       dict(relation_completion=False), dict(reminder=False)):
            with self.assertRaises(ValueError):
                project(s, option=dict(BASELINE, **change))
        with self.assertRaises(ValueError):
            project(s, option={})
        with self.assertRaises(ValueError):
            render(project(s), lineage=1)

    def test_history_boundary_and_masking(self):
        s = fixture()
        expected = project(s)
        for e in events(s, "study_check") + events(s, "report_check"):
            e["response"]["reason"] = object()
            e["usage"] = object()
        events(s, "scope_review")[0]["response"] = object()
        events(s, "scope_pool")[0]["candidates"] = object()
        s.events.insert(0, dict(stage="unused", response=object()))
        before = project(s)
        self.assertEqual(render(before, lineage=True), render(expected, lineage=True))
        self.assertEqual(before.inventory[0].proof.check_event, expected.inventory[0].proof.check_event + 1)
        report = events(s, "report_check")[0]
        s.events.extend([events(s, "study_check")[-1], object()])
        self.assertEqual(project(s), before)
        s.events.remove(report)
        self.assertIsNone(project(s).inventory[4].proof)

    def test_control_is_exact_fallback(self):
        s = fixture()
        s.answer = [s.answer[i] for i in (1, 2, 4, 6)]
        view = project(s)
        self.assertTrue(all(item.reason for item in view.inventory))
        control = render(view)
        self.assertIsNotNone(control)
        self.assertEqual(render(view, lineage=True), control)
        self.assertEqual(control.system, protocol.WRITE)
        self.assertEqual(control.data, full_writer.project(s)[0])
        self.assertEqual(control.schema["properties"]["sentences"]["items"]["properties"]
                         ["uses"]["items"]["enum"], ["U1", "U2", "U3"])
        s.answer = s.answer[:1]
        view = project(s)
        self.assertEqual(view.native[2], [1])
        self.assertFalse(view.inventory)
        self.assertIsNone(render(view, lineage=True))
        self.assertIsNone(render(view))

    def test_direct_and_repaired_are_local(self):
        for change in (
            dict(response=dict(supported=False, reason="")), dict(response=dict(supported=1, reason="")),
            dict(response=dict(supported=True)), dict(response=dict(supported=True, reason="", other=True)),
            dict(orientation="match", orientation_span="ice#a1"), dict(accepted=1),
            dict(flags=["bad"]), dict(error="error"), dict(repair=True), dict(repair=0),
            dict(result_ids=["ice#a0"]), dict(result_ids=["ice#a1", "ice#a0"]),
            dict(context_ids=["ice#a0"]), dict(key="snow"),
        ):
            with self.subTest(change=change):
                s = fixture()
                events(s, "study_check")[-2].update(change)
                view = project(s)
                self.assertTrue(view.inventory[0].reason)
                self.assertIsNotNone(view.inventory[2].proof)
                self.assertIsNotNone(view.inventory[4].proof)
                data = render(view, lineage=True).data
                self.assertEqual(data["cards"][0], view.native[0]["cards"][0])
                self.assertIn("source_roles", data["cards"][2])
        s = fixture()
        s.events.insert(-2, dict(stage="study_repair", candidate_id="P2R2"))
        self.assertEqual(project(s).inventory[2].reason, "check lineage")

    def test_scope_must_replay(self):
        for change in (
            lambda s: s.events.remove(events(s, "scope_selection")[0]),
            lambda s: s.events.remove(events(s, "scope_pool")[0]),
            lambda s: s.events.remove(events(s, "study_pick")[-1]),
            lambda s: events(s, "scope_pool")[0]["new_reports"].reverse(),
            lambda s: events(s, "scope_selection")[0]["papers"].reverse(),
            lambda s: events(s, "scope_selection")[0]["added"].reverse(),
            lambda s: events(s, "study_pick")[-1]["selected"].reverse(),
            lambda s: events(s, "study_pick")[-1].update(error="error"),
            lambda s: s.events.insert(-3, dict(stage="out_of_order")),
            lambda s: s.events.insert(-2, deepcopy(events(s, "study_pick")[-1])),
        ):
            s = fixture()
            change(s)
            view = project(s)
            self.assertTrue(view.inventory[0].reason)
            self.assertTrue(view.inventory[-1].reason)
            self.assertIsNotNone(view.inventory[4].proof)
            if events(s, "scope_selection"):
                self.assertIsNotNone(view.inventory[2].proof)
            else:
                self.assertEqual(view.inventory[2].reason, "pick count")
        s = fixture()
        a, b = events(s, "study_map")[-2:]
        i, j = s.events.index(a), s.events.index(b)
        s.events[i], s.events[j] = b, a
        self.assertEqual(project(s).inventory[0].reason, "map order")

    def test_pick_address_spaces(self):
        for batch, index, addresses in (
            (0, 2, ("P1R1", "P2R1", "P02R2", "P2R0", "U1R1")),
            (1, 0, ("U4R2", "U1R1", "U3R0", "P3R1", "U03R1", "policy-ice")),
        ):
            for address in addresses:
                with self.subTest(address=address):
                    s = fixture()
                    pick = events(s, "study_pick")[batch]
                    pick["selected"][0] = address
                    s.events[s.events.index(pick) + 1]["candidate_id"] = address
                    view = project(s)
                    self.assertTrue(view.inventory[index].reason)
                    self.assertIsNotNone(view.inventory[4].proof)

    def test_strict_graph_and_ordered_original(self):
        for change in (
            lambda s: s.answer[3].update(text=s.answer[3]["text"] + " "),
            lambda s: s.answer[3]["spans"].reverse(),
            lambda s: s.answer[3]["spans"].append("kiln#t"),
            lambda s: events(s, "study_map")[1]["findings"][1]["context"].reverse(),
            lambda s: events(s, "study_map")[1]["findings"][1].update(bindings={}),
            lambda s: events(s, "study_check")[0]["result_ids"].reverse(),
            lambda s: events(s, "report_read")[1]["sources"].reverse(),
            lambda s: s.spans["kiln#a3"].update(text="Changed context."),
            lambda s: s.docs["kiln"].update(abstract="Changed abstract."),
        ):
            s = fixture()
            change(s)
            view = project(s)
            self.assertTrue(view.inventory[2].reason)
            self.assertIsNotNone(view.inventory[4].proof)
        s = fixture()
        p = s.answer[3]
        p["spans"][2:] = reversed(p["spans"][2:])
        events(s, "study_check")[0]["candidate"] = deepcopy(p)
        self.assertEqual(project(s).inventory[2].reason, "study witness")

    def test_report_order_roles_and_ambiguity(self):
        for change in (
            dict(context_ids=[]), dict(context_ids=["ash#t", "ash#a1"]), dict(context_ids=["ice#a1"]),
            dict(result_ids=["ash#a1"]), dict(result_ids=[]), dict(candidate_id="P1R1"),
            dict(repair=False), dict(accepted=False), dict(key="ice"),
        ):
            s = fixture()
            events(s, "report_check")[0].update(change)
            view = project(s)
            self.assertTrue(view.inventory[4].reason)
            self.assertIsNotNone(view.inventory[0].proof)
        s = fixture()
        r = events(s, "report_check")[0]
        s.events.remove(r)
        s.events.insert(-2, r)
        self.assertTrue(project(s).inventory[4].reason)
        for split in (1, 2):
            s = fixture()
            s.events.insert(2, check("ash", s.answer[5], split))
            self.assertEqual(project(s).inventory[4].reason, "ambiguous checks")
        s = fixture()
        s.answer.append(deepcopy(s.answer[5]))
        view = project(s)
        self.assertEqual(view.inventory[4].reason, "duplicate original")
        self.assertEqual(view.inventory[-1].reason, "duplicate original")

    def test_same_alias_has_card_local_roles(self):
        s = fixture()
        method = dict(text="We heated glazed tiles.", spans=["ash#a1"])
        s.events.insert(2, check("ash", method, 1))
        s.answer.append(method)
        view = project(s)
        a, b = view.inventory[4].proof, view.inventory[-1].proof
        self.assertEqual(b.result, a.context[:1])
        self.assertFalse(b.context)
        cards = render(view, lineage=True).data["cards"]
        self.assertNotIn(b.result[0], cards[4]["source_roles"]["result"])
        self.assertEqual(cards[-1]["source_roles"]["result"], list(b.result))

    def test_unrepresented_prior_scope_slot_and_attached_identity(self):
        s = SimpleNamespace(question="What happened to tiles?", docs={}, spans={}, events=[])
        claim = "The tiles in GLAZE retained color."
        node = article(s, "ash", "The GLAZE study", ["The tiles retained color."],
                       name="GLAZE", identity=1, findings=[dict(text=claim, result=[2], context=[])])
        s.docs["skip"] = dict(key="skip", pmid="skip", title="No abstract", year=None, abstract="")
        papers = ["skip", "ash"]
        row = dict(text=claim, spans=["ash#a0", "ash#t"])
        s.answer = [row]
        s.events.extend([node, dict(stage="study_pick", selected=[], error=None),
                         dict(stage="scope_selection", papers=papers[:]),
                         dict(stage="study_pick", selected=["U1R0"], error=None),
                         check("ash", row, 1, "U1R0"),
                         dict(stage="scope_pool", new_reports=papers)])
        view = project(s)
        item, = view.inventory
        self.assertEqual(item.proof.candidate_id, "U1R0")
        self.assertEqual(item.proof.context, (item.proof.map_identity_alias,))
        self.assertEqual(view.native[1][item.proof.map_identity_alias], "ash#t")
        data = render(view, lineage=True).data
        self.assertEqual(set(data["cards"][0]["source_ids"]), set(data["sources"]))
        self.assertEqual(render(view).schema["properties"]["sentences"]["items"]["properties"]
                         ["uses"]["maxItems"], 1)
        s.events.insert(1, check("ash", dict(text="The tiles retained color.", spans=["ash#a0"]), 1))
        self.assertEqual(project(s).inventory[0].reason, "selected address")

    def test_batch_phase_and_incomplete_unrelated_check(self):
        s = fixture()
        del events(s, "study_check")[0]["candidate"]
        view = project(s)
        self.assertTrue(view.inventory[2].reason)
        self.assertIsNotNone(view.inventory[0].proof)
        self.assertIsNotNone(view.inventory[4].proof)
        s = fixture()
        first_map = events(s, "study_map")[0]
        s.events.remove(first_map)
        s.events.insert(s.events.index(events(s, "report_read")[1]), first_map)
        self.assertEqual(project(s).inventory[2].reason, "batch read order")

    def test_numeric_context_is_never_promoted(self):
        s = SimpleNamespace(question="What happened to painted discs?", docs={}, spans={}, events=[])
        text = "The painted discs faded in sunlight."
        node = article(s, "clay", "Painted discs",
                       [text, "A separate coating had 9 cracks after 8 days."])
        row = dict(text=text, spans=["clay#a0", "clay#a1"])
        s.answer = [row]
        s.events.extend([check("clay", row, 1), node, dict(stage="scope_pool", new_reports=[])])
        view = project(s)
        payload, aliases, _ = view.native
        card, = render(view, lineage=True).data["cards"]
        first, second = payload["cards"][0]["source_ids"]
        self.assertEqual(aliases[second], "clay#a1")
        self.assertEqual(card["source_roles"], dict(via="report_check", result=[first], context=[second]))
        row["spans"][0] = "clay#t"
        s.events[1] = check("clay", row, 1)
        self.assertEqual(project(s).inventory[0].reason, "report witness")
