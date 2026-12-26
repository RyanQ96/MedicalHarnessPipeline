"""Offline W1 contract tests using only fictional tiles and disks."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from medharness import _writer_contract as wc, full_writer
from research import writer_lineage26 as lineage
from . import adapter, choices, condition_links, condition_projection
from . import test_condition_links as tile
from . import writer_methods as wm


DAWN = "At dawn the blue tiles retained 92% of their gloss."
COOLED = "At dawn the polished blue tiles retained 92% of their gloss after cooling."
PLATE = "The dawn run used a matte reference plate and showed high gloss retention."
EDGES = dict(population=4, conditions=4, comparator=7)


def inputs(*, edges=EDGES, **kwargs):
    with patch.multiple(tile, DAWN=DAWN, SECOND="The blue tiles showed high gloss retention at dawn."):
        state = tile.fixture(edges=edges, **kwargs)
    native = full_writer.project(state)
    menu = choices.offer(state, native)
    return state, native, menu.wire, dict(decisions={"V1": "U2"}, labels=[])


def sentence(*methods, uses=("U2",), text=COOLED):
    return dict(uses=list(uses), methods=list(methods), text=text)


class WriterMethods(unittest.TestCase):
    def setUp(self):
        self.args = inputs()
        self.state, self.native = self.args[:2]
        self.original = tile.snapshot(self.state), deepcopy(self.args[1:])
        self.control = choices.render(*self.args)
        self.request = wm.render(*self.args)

    def tearDown(self):
        self.assertEqual(self.original, (tile.snapshot(self.state), self.args[1:]))
        self.assertIs(self.state.answer[2], tile.event(self.state, "study_check")["candidate"])
        self.assertEqual(self.native, full_writer.project(self.state))

    def bind(self, *rows):
        return wm.bind(*self.args, self.request.wire, dict(sentences=list(rows)))

    def test_full_request_and_exact_candidate_set(self):
        for args in (self.args, inputs(early=True)):
            state, native, *_ = args
            old, new = choices.render(*args), wm.render(*args)
            offered = condition_projection.offer(state, native)
            paths = condition_links.validate(state, native, None, None)["candidates"]
            self.assertIs(type(new), lineage.Request)
            self.assertEqual(new.wire, wc.wire("write", *new[:3]))
            self.assertTrue(adapter._fits(new.wire, "write"))
            self.assertTrue(new.system.startswith(old.system))
            self.assertEqual({k: new.data[k] for k in old.data}, old.data)
            self.assertEqual(new.data["anchors"][0]["estimate"], "92%")
            menu = new.data["method_menu"]
            self.assertEqual(list(menu), list(paths))
            fields = new.schema["properties"]["sentences"]["items"]
            self.assertEqual(list(fields["properties"]), ["uses", "methods", "text"])
            self.assertEqual(fields["required"], list(fields["properties"]))
            self.assertEqual(fields["properties"]["methods"]["items"]["enum"], list(paths))
            for name, path in paths.items():
                item = offered.data["candidates"][name]
                results = [native[1][a] for a in menu[name]["results"]]
                self.assertEqual(results, path["result_ids"])
                self.assertEqual(menu[name], dict(item, results=menu[name]["results"]))
                src = new.data["method_passages"][item["passage"]]
                self.assertEqual(src["text"], state.spans[path["span_id"]]["text"])
                self.assertEqual(src["record_id"], "PMID: tile")
            for private in ("private check", "private-key", tile.UNUSED, tile.EDGE, "votes_"):
                self.assertNotIn(private.encode(), new.wire)

    def test_numeric_abstention_preserves_unanchored_control_content(self):
        args = (*self.args[:3], dict(decisions={"V1": "skip"}, labels=[]))
        old = choices.render(*args)
        self.assertNotIn("anchors", old.data)
        req = wm.render(*args)
        self.assertTrue(req.system.startswith(old.system))
        self.assertEqual({k: req.data[k] for k in old.data}, old.data)
        self.assertEqual(req.data["method_menu"], self.request.data["method_menu"])
        changed = dict(decisions={"V1": "uncertain"}, labels=[])
        self.assertEqual(old, choices.render(*args[:3], changed))
        with self.assertRaises(ValueError):
            wm.bind(*args[:3], changed, req.wire, dict(sentences=[sentence()]))

    def test_three_sentences_on_one_card(self):
        first = sentence("C04", text=PLATE)
        b = self.bind(first, sentence("C03"), sentence(text=DAWN))
        base, aliases, excluded = self.native
        payload, actual, positions = b.native
        self.assertEqual(positions, excluded)
        self.assertEqual(payload.keys(), base.keys())
        self.assertEqual(payload["cards"], base["cards"])
        self.assertEqual(actual, dict(aliases, S6=tile.EDGE, S7="tile#a5"))
        for a in aliases:
            self.assertEqual(payload["sources"][a], base["sources"][a])
        for a, text in (("S6", tile.METHOD), ("S7", tile.EXTRA)):
            self.assertEqual(payload["sources"][a], dict(record_id="PMID: tile", year=2044,
                             title="AZUR tile runs", text=text, section="Abstract", view="abstract"))
        self.assertEqual(b.draft, dict(sentences=[dict(uses=["U2"], text=text)
                                                for text in (PLATE, COOLED, DAWN)]))
        original = full_writer.expand(base, b.draft)
        self.assertEqual(b.rows, [dict(row, source_ids=row["source_ids"] + additions)
                                  for row, additions in zip(original, [["S7"], ["S6"], []])])
        self.assertEqual(json.loads(wc.line(b.audit)), b.audit)
        self.assertEqual((b.audit["status"], b.audit["reason"]), ("proposed", "unverified"))
        self.assertEqual(b.audit["trial_identity"], "unknown")
        self.assertEqual(b.audit["writer_sha256"], sha256(self.request.wire).hexdigest())
        self.assertEqual([r["methods"] for r in b.audit["sentences"]], [["C04"], ["C03"], []])
        self.assertEqual(b.audit["address_map"], dict({a: a for a in aliases}, C03="S6", C04="S7"))
        self.assertEqual(b.audit["actual_aliases"], actual)
        b.native[0]["cards"].clear()
        b.native[1].clear()
        b.rows[0]["source_ids"].clear()
        self.assertEqual(first, sentence("C04", text=PLATE))

    def test_reuse_across_sentences_only_and_no_unused_source(self):
        args = inputs(method="Both the dawn and dusk runs used only polished tiles.")
        reply = dict(sentences=[sentence("C01", uses=["U1"], text="Polished red tiles dulled."),
                                sentence("C03", text="Polished blue tiles retained gloss.")])
        b = wm.bind(*args, wm.render(*args).wire, reply)
        self.assertEqual(b.native[1], dict(args[1][1], S6=tile.EDGE))
        self.assertEqual([r["source_ids"][-1] for r in b.rows], ["S6", "S6"])
        self.assertEqual(len(b.native[0]["sources"]), 6)
        self.assertNotIn(tile.EXTRA, str(b.native))

    def test_pair_order_and_duplicate_normalization(self):
        for uses in (["U2", "U2"], ["U1", "U2"], ["U2", "U1"], ["U3", "U2"]):
            text = "  The dawn run used a matte plate and the cooled blue tiles retained 92% of their gloss.  "
            b = self.bind(sentence("C04", "C03", uses=uses, text=text))
            self.assertEqual(b.draft, dict(sentences=[dict(uses=uses, text=text)]))
            normalized = dict(sentences=[dict(uses=list(dict.fromkeys(uses)), text=text)])
            row, = full_writer.expand(self.native[0], normalized)
            self.assertEqual(b.rows, [dict(text=text, source_ids=row["source_ids"] + ["S6", "S7"])])
            self.assertEqual(b.audit["sentences"][0]["methods"], ["C04", "C03"])

    def test_real_w1_empty_methods(self):
        b = self.bind(sentence(text=DAWN), sentence(uses=["U2", "U2"], text=DAWN))
        self.assertIs(b.native, self.native)
        self.assertEqual(b.audit["status"], "abstain")
        self.assertEqual(b.draft["sentences"][1]["uses"], ["U2", "U2"])
        self.assertEqual(b.rows, full_writer.expand(self.native[0], dict(
            sentences=[dict(text=DAWN, uses=["U2"])] * 2)))
        self.assertNotEqual(self.control.wire, self.request.wire)
        self.assertEqual(b.audit["writer_sha256"], sha256(self.request.wire).hexdigest())

    def assert_control(self, args, reason="no_menu"):
        request = wm.render(*args)
        self.assertEqual(request, choices.render(*args))
        draft = dict(sentences=[dict(uses=["U2"], text=DAWN)])
        b = wm.bind(*args, request.wire, draft)
        self.assertEqual((b.audit["status"], b.audit["reason"]), ("control", reason))
        self.assertIs(b.native, args[1])
        self.assertEqual(b.draft, draft)
        self.assertEqual(b.rows, full_writer.expand(args[1][0], draft))
        with self.assertRaises(ValueError):
            wm.bind(*args, request.wire, dict(sentences=[sentence("C01")]))

    def test_no_menu_mapped_result_or_unavailable(self):
        self.assert_control(inputs(edges={}))
        self.assert_control(inputs(edges=dict(conditions=4), mapped=True))
        self.assert_control(inputs(edges=dict(conditions=3)))
        with patch.object(condition_projection, "offer", return_value=None):
            self.assert_control(self.args)

    def test_identity_edge_even_when_merged_with_condition(self):
        args = inputs(edges=dict(conditions=4), method="AZUR defined the blue tile batch.")
        node = tile.event(args[0], "study_map")
        node["edges"]["identity"] = [tile.EDGE]
        self.assertTrue(lineage.project(args[0]).inventory[1].proof)
        self.assert_control(args)

    def test_budget_keeps_every_control_byte(self):
        state = deepcopy(self.state)
        state.question += "x" * (32768 - wc.CAP["write"] - 1024 - len(self.request.wire))

        def current():
            native = full_writer.project(state)
            return state, native, choices.offer(state, native).wire, self.args[3]

        limit = wm.render(*current())
        self.assertIn("method_menu", limit.data)
        self.assertEqual(len(limit.wire) + wc.CAP["write"] + 1024, 32768)
        state.question += "x"
        self.assert_control(current(), "writer_budget")
        with self.assertRaises(ValueError):
            wm.bind(*current(), limit.wire, dict(sentences=[sentence("C03")]))

    def test_reject_whole_reply_on_bad_sentence(self):
        for row in (sentence("C01"), sentence("C03", uses=["U3"]), sentence("C03", uses=["U1", "U3"]),
                    sentence("C01", "C03", uses=["U1", "U2"]), sentence("C03", "C03"),
                    sentence("S5"), sentence("E1"), sentence(tile.EDGE), sentence("C05"),
                    sentence("C03", uses=[]), sentence(uses=["U4"]), sentence(uses=["U2"] * 3),
                    sentence(text=" "), sentence(text=False), sentence(text="\ud800"),
                    dict(uses=["U2"], text=DAWN), dict(uses=["U2"], text=DAWN, methods=[]),
                    dict(sentence(), extra=True), dict(sentence(), uses=("U2",)),
                    *[dict(sentence(), methods=x) for x in (None, "C03", {}, (), [None], [1], [[]])]):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.bind(sentence("C03"), row)

    def test_envelope_and_stale_bytes(self):
        valid = dict(sentences=[sentence()])
        for reply in (None, [], {}, dict(valid, votes=[]), dict(sentences=[]),
                      dict(sentences=[sentence()] * 11), dict(sentences=(sentence(),))):
            with self.assertRaises(ValueError):
                wm.bind(*self.args, self.request.wire, reply)
        for sent in (None, self.control.wire, self.request.wire + b" ", bytearray(self.request.wire)):
            with self.assertRaises(ValueError):
                wm.bind(*self.args, sent, valid)
        for wire, reply in ((b"wrong", self.args[3]), (self.args[2], {}), (None, self.args[3])):
            with self.assertRaises(ValueError):
                wm.bind(self.state, self.native, wire, reply, self.request.wire, valid)
        with self.assertRaises(ValueError):
            json.loads('{"methods":[],"methods":["C03"]}', object_pairs_hook=full_writer._unique)

    def test_stale_projection_and_graph(self):
        for edit in (
            lambda s, n: s.evidence.reverse(),
            lambda s, n: s.events.insert(0, dict(stage="select")),
            lambda s, n: s.events.append(dict(stage="full_writer_write")),
            lambda s, n: tile.event(s, "study_check").update(accepted=False),
            lambda s, n: tile.event(s, "study_map")["edges"].update(population=["other#a0"]),
            lambda s, n: s.spans[tile.EDGE].update(key="other"),
            lambda s, n: n[1].update(S5="other#a0"),
            lambda s, n: n[0]["cards"][1]["source_ids"].reverse(),
            lambda s, n: n[0]["sources"]["S1"].update(text="Different lamp."),
            lambda s, n: n[2].clear(),
        ):
            args = deepcopy(self.args)
            edit(*args[:2])
            with self.assertRaises(ValueError):
                wm.bind(*args, self.request.wire, dict(sentences=[sentence("C03")]))

    def test_detached_request_and_edited_menu(self):
        changed = self.request
        changed.data["method_menu"]["C01"]["card"] = "U2"
        changed.data["method_passages"]["E1"]["record_id"] = "PMID: other"
        sent = wc.wire("write", *changed[:3])
        with self.assertRaises(ValueError):
            wm.bind(*self.args, sent, dict(sentences=[sentence("C01")]))
        self.assertEqual(wm.render(*self.args).wire, changed.wire)
        with self.assertRaises(ValueError):
            self.bind(sentence("C01"))

    def test_ambiguous_original_cannot_inherit_a_check(self):
        state = deepcopy(self.state)
        state.answer.append(deepcopy(state.answer[2]))
        native = full_writer.project(state)
        menu = choices.offer(state, native)
        args = state, native, menu.wire, self.args[3]
        req = wm.render(*args)
        self.assertEqual({p["card"] for p in req.data["method_menu"].values()}, {"U1"})
        with self.assertRaises(ValueError):
            wm.bind(*args, req.wire, dict(sentences=[sentence("C01", uses=["U2", "U4"])]))

    def test_same_words_different_addresses(self):
        args = inputs(edges=dict(conditions=4), method=tile.EXTRA)
        old = wm.render(*args)
        tile.event(args[0], "study_map")["edges"]["conditions"] = ["tile#a5"]
        new = wm.render(*args)
        self.assertEqual(old.data["method_passages"], new.data["method_passages"])
        self.assertNotEqual(old.wire, new.wire)
        with self.assertRaises(ValueError):
            wm.bind(*args, old.wire, dict(sentences=[sentence("C02")]))

    def test_contradictory_replay_is_fatal(self):
        baseline = condition_links.validate(self.state, self.native, None, None)
        for change in (dict(card="U1"), dict(report="other"), dict(position=1),
                       dict(result_ids=["tile#a1"]), dict(result_ids=["other#a0"]),
                       dict(span_id="tile#a0"), dict(span_id="other#a0"), dict(map_event=1)):
            broken = deepcopy(baseline)
            broken["candidates"]["C03"].update(change)
            offer = condition_projection.offer(self.state, self.native)
            with patch.object(condition_projection, "offer", return_value=offer), \
                    patch.object(condition_links, "validate", return_value=broken), \
                    self.assertRaises(ValueError):
                self.bind(sentence("C03"))

    def test_native_expand_drift(self):
        rows = [dict(text=COOLED, source_ids=["S5", "S2", "S1"])]
        with patch.object(full_writer, "expand", return_value=rows), self.assertRaises(ValueError):
            self.bind(sentence("C03"))
