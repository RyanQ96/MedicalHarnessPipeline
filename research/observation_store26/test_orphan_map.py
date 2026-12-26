"""CPU-only S32 tests with fictional tiles and hand-written ID selections."""

from copy import deepcopy
import json
import unittest

from medharness import _writer_contract as wc, full_writer
from research.writer_lineage26.adapter import Request

from . import adapter, choices, orphan_map
from .test_store import Harness, State  # Import-only index stub under -S.


QUESTION = "What did FABLE observe for gloss and tilt in blue tiles at dawn?"
ABSTRACT = [
    "FABLE compared matte and polished tiles.",
    "The spare crate was silver.",
    "The dawn run tested only blue tiles.",
    "At dusk a subset of green tiles lost gloss.",
    "Gloss was measured against a mirror.",
    "The storehouse was empty.",
    "A spare lamp was orange.",
    "At dawn the polished tiles retained 82% of their gloss.",
    "The crate was square.",
    "A map was drawn in chalk.",
    "Tilt in those same tiles held steady at 6°.",
]
LEADS = ["tile#a3", "tile#a10", "tile#a7"]
HELD = [10, 2, 7, 3, 0, 4]


def fixture(lines=ABSTRACT, held=HELD, leads=LEADS):
    state = State("private-key", QUESTION)
    for key, body in (("reed", ["Reed gloss was 41%."]), ("flax", ["Flax gloss was 29%."]),
                      ("tile", lines)):
        doc = dict(key=key, pmid=key, title=key + " workshop", year=2047,
                   abstract="\n".join(body), passages={})
        if key == "tile":
            doc.update(pmcid="PMCtile", passages={"PMCtile:1": dict(
                section="Setup", text="The workbench was green.")})
        state.docs[key] = doc
        for sp in Harness.spans_of(None, doc):
            state.spans[sp["id"]] = sp
    state.answer = [dict(text="Reed gloss was 41%.", spans=["reed#a0", "reed#t"]),
                    dict(text="Two workshops.", spans=["reed#a0", "flax#a0"]),
                    dict(text="Flax gloss was 29%.", spans=["flax#a0"])]
    state.evidence = ["reed#a0", "tile#t", "flax#a0", "reed#t", "PMCtile:1.s0"]
    state.evidence.extend(f"tile#a{i}" for i in held)
    state.events = [dict(stage="scope_merge", answer=state.answer, private="private note")]
    return inputs(state, leads)


def inputs(state, leads=LEADS):
    native = full_writer.project(state)
    obs = choices.offer(state, native)
    if obs is None:
        return state, native, list(leads), None, None
    selection = dict(decisions={v["id"]: v["cards"][0] for v in obs.data["menu"]}, labels=[])
    return state, native, list(leads), obs.wire, selection


def pick(lead, *context):
    return dict(lead=lead, context=[dict(line=line, role=role) for line, role in context])


GLOSS = pick("a7", ("a4", "endpoint"), ("a0", "identity"), ("a2", "population"))
TILT = pick("a10", ("a7", "arms"), ("a2", "population"), ("a0", "identity"))


def control(args):
    state, native, _, wire, selection = args
    return choices.render(state, native, wire, selection)


def propose(args, *rows):
    menu = orphan_map.offer(*args[:3])
    return orphan_map.prepare(*args, menu.wire, dict(results=list(rows)))


class OrphanMap(unittest.TestCase):
    def setUp(self):
        self.args = fixture()
        self.state, self.native, self.leads, self.obs, self.selection = self.args
        self.before = deepcopy(self.args)
        self.old = control(self.args)
        self.menu = orphan_map.offer(*self.args[:3])
        self.sent = wc.wire("local", *self.menu)

    def tearDown(self):
        self.assertEqual(self.args, self.before)
        self.assertEqual(full_writer.project(self.state), self.native)

    def unchanged(self, args, sent, reply, reason):
        before = deepcopy(args)
        expected = control(args)
        result = orphan_map.prepare(*args, sent, reply)
        self.assertEqual(result.audit, dict(status="no_op", reason=reason, cards=[]))
        self.assertIs(result.native, args[1])
        self.assertIs(type(result.request), Request)
        self.assertEqual(result.request.wire, expected.wire)
        self.assertEqual(result.request, expected)
        self.assertEqual(args, before)

    def test_one_report_held_only_in_abstract_order(self):
        self.assertEqual(self.sent, self.menu.wire)
        self.assertEqual(self.menu, orphan_map.offer(*self.args[:3]))
        self.assertEqual(self.menu.data, dict(
            question=QUESTION, title="tile workshop", year=2047,
            record_id="PMID: tile, PMCID: PMCtile", leads=["a3", "a10", "a7"],
            lines=[dict(id=f"a{i}", text=ABSTRACT[i]) for i in sorted(HELD)]))
        raw = json.loads(self.sent)
        self.assertEqual(raw["model"], wc.GPT)
        self.assertEqual(json.loads(raw["messages"][1]["content"]), self.menu.data)
        for absent in ("tile#", "private", "Reed", "Flax", ABSTRACT[1], "workbench", "anchors"):
            self.assertNotIn(absent.encode(), self.sent)
        self.assertTrue(adapter._matches(self.menu.schema, dict(results=[TILT, GLOSS])))
        self.assertTrue(adapter._matches(self.menu.schema, dict(results=[])))

    def test_one_nonfirst_lead_with_no_context_and_native_schema(self):
        result = propose(self.args, pick("a7"))
        payload, aliases, excluded = result.native
        self.assertEqual(excluded, [2])
        self.assertEqual(aliases, dict(self.native[1], S4="tile#a7"))
        self.assertEqual(payload["cards"][-1], dict(id="U3", text=ABSTRACT[7], source_ids=["S4"]))
        self.assertEqual(payload["sources"]["S4"], dict(
            record_id="PMID: tile, PMCID: PMCtile", title="tile workshop", year=2047,
            view="abstract", section="Abstract", text=ABSTRACT[7]))
        req = result.request
        self.assertIs(type(req), Request)
        self.assertTrue(req.system.startswith(self.old.system))
        self.assertIn("unverified", req.system[len(self.old.system):])
        self.assertEqual(req.schema, wc.schema(payload, "B"))
        sentence = req.schema["properties"]["sentences"]["items"]
        self.assertEqual(list(sentence["properties"]), ["uses", "text"])
        self.assertEqual(sentence["required"], ["text", "uses"])
        self.assertEqual(sentence["properties"]["uses"]["items"]["enum"], ["U1", "U2", "U3"])
        self.assertEqual(req.wire, wc.wire("write", *req[:3]))
        self.assertEqual(req.data, dict(self.old.data, **payload))
        self.assertEqual(payload.keys(), self.native[0].keys())
        for absent in (ABSTRACT[0], ABSTRACT[3], ABSTRACT[10], "tile#", "private", "method_menu",
                       "proposed_context", "snapshot", "sha256"):
            self.assertNotIn(absent.encode(), req.wire)

    def test_several_cards_shared_context_stable_aliases_and_expand(self):
        result = propose(self.args, TILT, GLOSS)
        reverse = [dict(row, context=row["context"][::-1]) for row in (GLOSS, TILT)]
        self.assertEqual(result, propose(self.args, *reverse))
        payload, aliases, excluded = result.native
        base, original, positions = self.native
        self.assertEqual(excluded, positions)
        self.assertEqual(payload["cards"][:2], base["cards"])
        self.assertEqual(list(payload["sources"].items())[:3], list(base["sources"].items()))
        expected = dict(original, S4="tile#a0", S5="tile#a2", S6="tile#a4", S7="tile#a7", S8="tile#a10")
        self.assertEqual(list(aliases.items()), list(expected.items()))
        self.assertEqual(list(aliases), list(payload["sources"]))
        self.assertEqual(payload["cards"][2:], [
            dict(id="U3", text=ABSTRACT[7], source_ids=["S7", "S4", "S5", "S6"]),
            dict(id="U4", text=ABSTRACT[10], source_ids=["S8", "S4", "S5", "S7"])])
        self.assertEqual(result.audit["status"], "proposed")
        self.assertEqual(result.audit["reason"], "unverified")
        self.assertEqual(result.audit["cards"][1], dict(card="U4", lead="tile#a10", context=[
            dict(span_id="tile#a0", role="identity"), dict(span_id="tile#a2", role="population"),
            dict(span_id="tile#a7", role="arms")]))
        self.assertEqual(result.request.data["anchors"], self.old.data["anchors"])
        self.assertEqual(len(result.request.data["anchors"]), 2)
        for row in result.request.data["anchors"]:
            text = payload["sources"][row["result"]]["text"]
            self.assertEqual(row["estimate"], text[slice(*row["at"])])
        draft = dict(sentences=[dict(uses=u, text="The tiles were measured.")
                                for u in (["U1"], ["U3"], ["U4"], ["U4", "U3"], ["U2", "U3"])])
        rows = full_writer.expand(payload, draft)
        self.assertEqual(rows, full_writer.expand(result.request.data, draft))
        self.assertEqual(rows[0], full_writer.expand(base, dict(sentences=draft["sentences"][:1]))[0])
        self.assertEqual([aliases[s] for s in rows[1]["source_ids"]], [
            "tile#a7", "tile#a0", "tile#a2", "tile#a4"])
        self.assertEqual([aliases[s] for s in rows[2]["source_ids"]], [
            "tile#a10", "tile#a0", "tile#a2", "tile#a7"])
        self.assertEqual(rows[3]["source_ids"], ["S8", "S4", "S5", "S7", "S6"])
        self.assertEqual(rows[4]["source_ids"], base["cards"][1]["source_ids"] + rows[1]["source_ids"])

    def test_single_native_card_gains_two_card_uses_and_keeps_labels(self):
        state = deepcopy(self.state)
        state.answer.pop()
        state.docs["tile"].update(year=None, pmcid=None)
        args = inputs(state)
        args[4]["labels"].append(dict(candidate="V1", endpoint="gloss", analysis="",
                                      time="", arms=[], measure=""))
        old = control(args)
        result = propose(args, TILT)
        self.assertEqual(old.data["anchors"][0]["unverified"]["endpoint"], "gloss")
        self.assertEqual(old.data["anchors"], result.request.data["anchors"])
        self.assertIsNone(result.request.data["sources"]["S3"]["year"])
        self.assertEqual(result.request.data["sources"]["S3"]["record_id"], "PMID: tile")
        self.assertEqual(len(result.native[0]["cards"]), 2)
        # a7 supplies context only. There is no automatic promotion to a card.
        self.assertEqual(result.native[0]["cards"][-1]["text"], ABSTRACT[10])
        for req, limit in ((old, 1), (result.request, 2)):
            fields = req.schema["properties"]["sentences"]["items"]["properties"]
            self.assertEqual(fields["uses"]["maxItems"], limit)
        old_only = dict(sentences=[dict(uses=["U1"], text="Reed gloss was 41%.")])
        self.assertEqual(full_writer.expand(result.native[0], old_only),
                         full_writer.expand(args[1][0], old_only))

    def test_detached_outputs_and_no_mutation(self):
        reply = deepcopy(dict(results=[TILT, GLOSS]))
        result = orphan_map.prepare(*self.args, self.sent, reply)
        result.request.data["cards"].clear()
        self.assertEqual(len(result.native[0]["cards"]), 4)
        result.native[0]["cards"][0]["source_ids"].clear()
        result.native[0]["sources"]["S1"].clear()
        result.native[1].clear()
        result.native[2].clear()
        result.audit["cards"][0]["context"][0]["role"] = "edited"
        self.assertEqual(reply, dict(results=[TILT, GLOSS]))
        self.assertEqual(self.old, control(self.args))
        self.assertEqual(self.sent, orphan_map.offer(*self.args[:3]).wire)

    def test_invalid_reply_never_keeps_a_valid_prefix(self):
        for row in (GLOSS, pick("a4"), pick("tile#a10"), pick(True), pick("a10", ("a10", "time")),
                    pick("a10", ("a2", "identity"), ("a2", "population")),
                    pick("a10", ("a2", "arms"), ("a2", "arms")),
                    pick("a10", ("a1", "time")), pick("a10", ("a2", "effect")),
                    pick("a10", ("reed#a0", "time")), pick("a10", ("S1", "arms")),
                    pick("a10", (True, "time")), dict(TILT, context=()), dict(TILT, text="72%"),
                    dict(TILT, context=[dict(line="a0", role="identity", claim="new")])):
            with self.subTest(row=row):
                self.unchanged(self.args, self.sent, dict(results=[GLOSS, row]), "invalid_reply")
        for reply in (None, [], {}, dict(results=None), dict(results=(GLOSS,)),
                      dict(results=[GLOSS], reason="ok"), dict(results=[GLOSS] * 4)):
            self.unchanged(self.args, self.sent, reply, "invalid_reply")
        self.unchanged(self.args, self.sent, dict(results=[]), "abstain")

    def test_invalid_or_absent_nomination(self):
        for leads in ([], None, "tile#a7", ("tile#a7",), [True], ["absent#a9"], ["tile#t"],
                      ["tile#a1"], ["PMCtile:1.s0"], ["reed#a0"], ["tile#a7", "reed#a0"],
                      ["tile#a7", "tile#a7"], ["tile#a7", "tile#a1"]):
            with self.subTest(leads=leads):
                args = self.state, self.native, leads, self.obs, self.selection
                self.assertIsNone(orphan_map.offer(*args[:3]))
                reason = "no_menu" if not leads else (
                    "already_represented" if leads == ["reed#a0"] else "invalid_input")
                self.unchanged(args, self.sent, dict(results=[GLOSS]), reason)

    def test_represented_even_by_title_or_shared_record_identifier(self):
        for edit in (lambda s: s.answer.append(dict(text="Workshop title.", spans=["tile#t"])),
                     lambda s: s.docs["reed"].update(pmcid="PMCtile")):
            state = deepcopy(self.state)
            edit(state)
            args = inputs(state)
            self.assertIsNone(orphan_map.offer(*args[:3]))
            self.unchanged(args, self.sent, dict(results=[TILT]), "already_represented")

    def test_no_observation_menu_preserves_plain_writer(self):
        state = deepcopy(self.state)
        state.answer[:] = [dict(text="The reed workshop.", spans=["reed#t"])]
        args = inputs(state)
        self.assertEqual(args[3:], (None, None))
        self.assertIsNone(orphan_map.offer(*args[:3]))
        self.unchanged(args, None, None, "no_observation_menu")

    def test_bad_held_address_or_metadata_fails_whole_window(self):
        for edit in (
            lambda s: s.evidence.append("tile#a2"),
            lambda s: s.evidence.append("missing"),
            lambda s: s.evidence.remove("tile#a10"),
            lambda s: s.spans["tile#a7"].update(id="tile#a4"),
            lambda s: s.spans["tile#a0"].update(key="reed"),
            lambda s: s.spans["tile#a0"].update(view="title"),
            lambda s: s.spans["tile#a2"].update(section="Results"),
            lambda s: s.spans["tile#a2"].update(text=ABSTRACT[0]),
            lambda s: s.docs["tile"].update(abstract="\n".join(reversed(ABSTRACT))),
            lambda s: s.docs["tile"].update(key="other"),
            lambda s: s.docs["tile"].update(pmid="other"),
            lambda s: s.docs["tile"].update(title=None),
            lambda s: s.docs["tile"].update(year=True),
        ):
            args = deepcopy(self.args)
            edit(args[0])
            self.assertIsNone(orphan_map.offer(*args[:3]))
            self.unchanged(args, self.sent, dict(results=[TILT]), "invalid_input")

    def test_native_provenance_or_post_writer_cannot_be_restored(self):
        for edit in (lambda s, n: n[1].update(S1="tile#a7"),
                     lambda s, n: n[0]["sources"]["S1"].update(year=2020),
                     lambda s, n: n[0]["cards"].reverse(),
                     lambda s, n: n[2].clear(),
                     lambda s, n: s.events.append(dict(stage="full_writer_write"))):
            args = deepcopy(self.args)
            edit(*args[:2])
            self.assertIsNone(orphan_map.offer(*args[:3]))
            with self.assertRaises(ValueError):
                orphan_map.prepare(*args, self.sent, dict(results=[GLOSS]))

    def test_replay_binds_exact_local_wire_and_address(self):
        reply = dict(results=[GLOSS])
        self.menu.data["lines"][0]["text"] = "A different coating."
        for sent in (None, bytearray(self.sent), self.sent + b" ", self.obs, self.menu.wire):
            self.unchanged(self.args, sent, reply, "stale_offer")
        for edit in (lambda s, leads: s.docs["tile"].update(title="Workshop"),
                     lambda s, leads: s.docs["tile"].update(year=2046),
                     lambda s, leads: s.docs["tile"].update(pmcid=None),
                     lambda s, leads: s.evidence.remove("tile#a2"),
                     lambda s, leads: leads.reverse()):
            args = deepcopy(self.args)
            edit(args[0], args[2])
            self.unchanged(args, self.sent, reply, "stale_offer")
        lines = ["A blue tile.", "A blue tile.", "Gloss held steady."]
        first = fixture(lines, [0, 2], ["tile#a2"])
        other = fixture(lines, [1, 2], ["tile#a2"])
        wire = orphan_map.offer(*first[:3]).wire
        self.unchanged(other, wire, dict(results=[pick("a2")]), "stale_offer")

    def test_question_and_lines_bound_independently_of_evidence_order(self):
        state = deepcopy(self.state)
        state.evidence.reverse()
        self.assertEqual(orphan_map.offer(state, self.native, self.leads).wire, self.sent)
        state.question = "Which finishes kept their gloss in FABLE?"
        args = inputs(state)
        self.assertNotEqual(args[3], self.obs)
        self.assertNotEqual(orphan_map.offer(*args[:3]).wire, self.sent)
        self.unchanged(args, self.sent, dict(results=[GLOSS]), "stale_offer")
        changed = fixture([*ABSTRACT[:7], "Gloss reached 17%.", *ABSTRACT[8:]])
        self.assertEqual(changed[3], self.obs)
        self.unchanged(changed, self.sent, dict(results=[GLOSS]), "stale_offer")

    def test_exact_observation_input_and_partial_selection(self):
        for wire in (None, self.obs + b" ", bytearray(self.obs), self.sent):
            args = (*self.args[:3], wire, self.selection)
            self.unchanged(args, self.sent, dict(results=[GLOSS]), "stale_observation")
        bad = deepcopy(self.selection)
        bad["labels"].append(dict(candidate="V1", arms=[], measure="", time="", analysis="",
                                  endpoint="not in the text"))
        self.assertTrue(adapter._matches(choices.offer(self.state, self.native).schema, bad))
        self.assertTrue(choices.validate(self.state, self.native, self.obs, bad)["invalid"])
        for selection in ({}, None, bad, dict(self.selection, extra="forged")):
            self.unchanged((*self.args[:4], selection), self.sent, dict(results=[GLOSS]),
                           "invalid_selection")
        skip = dict(decisions=dict.fromkeys(self.selection["decisions"], "skip"), labels=[])
        result = propose((*self.args[:4], skip), GLOSS)
        self.assertEqual(result.audit["status"], "proposed")
        self.assertNotIn("anchors", result.request.data)

    def test_whole_window_limit_and_review_bytes(self):
        lines = [f"Tile number {i} was blue." for i in range(25)]
        args = fixture(lines, range(24))
        self.assertEqual(len(orphan_map.offer(*args[:3]).data["lines"]), 24)
        self.assertEqual(propose(args, GLOSS).audit["status"], "proposed")
        too_many = fixture(lines, range(25))
        self.assertIsNone(orphan_map.offer(*too_many[:3]))
        self.unchanged(too_many, None, None, "window_too_large")
        huge = fixture(["Å" * 16000, *ABSTRACT[1:]])
        self.assertIsNone(orphan_map.offer(*huge[:3]))
        self.unchanged(huge, None, None, "review_budget")

    def test_actual_writer_bytes_at_limit_and_overflow(self):
        def single(size):
            return fixture(["x" * size], [0], ["tile#a0"])

        row = pick("a0")
        base = propose(single(1), row)
        limit = 32768 - wc.CAP["write"] - 1024
        size = 1 + (limit - len(base.request.wire)) // 2  # result in both card and source
        fit = propose(single(size), row)
        self.assertEqual(fit.audit["status"], "proposed")
        self.assertIn(len(fit.request.wire), (limit, limit - 1))
        overflow = single(size + 1)
        sent = orphan_map.offer(*overflow[:3]).wire
        self.unchanged(overflow, sent, dict(results=[row]), "writer_budget")
