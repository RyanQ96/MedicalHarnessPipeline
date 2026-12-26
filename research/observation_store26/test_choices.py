"""CPU-only S24e controls with fictional looms and explicit decoded replies."""

from copy import deepcopy
import inspect
import json
import unittest

from medharness import _writer_contract as wc, full_writer

from . import anchors, choices as store
from .test_anchors import SHARED, shared
from .test_store import add_report, aliases, baseline, state_for, typed_state


def label(i, **changes):
    fields = dict(candidate=f"V{i}", endpoint="", arms=[], measure="", analysis="", time="")
    return dict(fields, **changes)


def response(*cards, labels=()):
    return dict(decisions={f"V{i}": u for i, u in enumerate(cards, 1)}, labels=list(labels))


class Choices(unittest.TestCase):
    def prepare(self, source):
        self.state = state_for(source) if isinstance(source, str) else source
        self.native = full_writer.project(self.state)
        self.review = store.offer(self.state, self.native)
        self.sent = self.review.wire
        self.menu = self.review.data["menu"]
        self.assertEqual(self.sent, wc.wire("local", *self.review))
        self.assertEqual(self.sent, store.offer(self.state, self.native).wire)

    def check(self, reply, reason="unverified"):
        args = self.state, self.native, self.sent, reply
        audit = store.validate(*args)
        self.writer = store.render(*args)
        self.assertEqual(audit["reason"], reason, audit)
        self.assertEqual(audit.keys(), anchors._audit("").keys())
        if reason == "unverified":
            self.assertEqual(self.writer.data["anchors"], list(map(store._hint, audit["bindings"])))
        else:
            self.assertEqual(audit["status"], "no_op")
            self.assertFalse(audit["bindings"])
            self.assertEqual(self.writer.wire, baseline(self.native))
        return audit

    def parity(self, audit, *rows):
        old = anchors.offer(self.state, self.native)
        args = self.state, self.native, old.wire, dict(observations=list(rows))
        self.assertEqual(audit, anchors.validate(*args))
        self.assertEqual(self.writer.wire, anchors.render(*args).wire)

    def test_single_occurrence_replay(self):
        self.prepare("Sparkle was 14%.")
        self.assertEqual(self.menu, [dict(id="V1", result="S1", estimate=1,
                                          value="14%", cards=["U1"])])
        reply = {"decisions": {"V1": "U1"}, "labels": []}
        self.assertTrue(store.base._matches(self.review.schema, reply))
        self.assertEqual(store.render(self.state, self.native).wire, baseline(self.native))
        audit = self.check(reply)
        self.assertEqual(audit["bindings"][0]["at"], [12, 15])
        self.assertFalse(audit["bindings"][0]["unverified"])
        self.parity(audit, dict(card="U1", result="S1", estimate=1, need="", endpoint="",
                                arms=[], analysis="", measure="", time=""))
        for name in ("offer", "validate", "render"):
            self.assertEqual(inspect.signature(getattr(store, name)),
                             inspect.signature(getattr(anchors, name)))

    def test_repeated_values_distinct_arms_and_original_writer(self):
        self.prepare(SHARED)
        cues = [label(i, arms=[arm], endpoint="Sparkle", time="day 7", analysis="weighted analysis")
                for i, arm in enumerate(("Dawn", "Dusk"), 1)]
        reply = response("U1", "U1", labels=reversed(cues))
        reply["decisions"] = dict(reversed(reply["decisions"].items()))
        audit = self.check(reply)
        a, b = audit["bindings"]
        self.assertEqual((a["at"], b["at"]), ([44, 49], [88, 93]))
        self.assertEqual([x["adjacent"]["p"]["text"] for x in (a, b)], ["P = .04", "P=.21"])
        self.parity(audit, *(dict(shared(i), need="") for i in (1, 2)))
        cues[0]["arms"], cues[1]["arms"] = ["Dusk"], ["Dawn"]
        self.assertEqual(len(self.check(reply, "no_eligible_result")["invalid"]), 2)

    def test_ordered_effect_after_counts_and_rates(self):
        self.prepare("Sparkle: Dawn 10/80 (12.5%) vs Dusk 7/70 (10%), ratio 1.25; 95% CI 1.1–1.4.")
        self.assertEqual([v["value"] for v in self.menu], ["12.5%", "10%", "1.25"])
        cue = label(3, arms=["Dawn", "Dusk"], measure="ratio")
        reply = response("skip", "uncertain", "U1", labels=[cue])
        binding, = self.check(reply)["bindings"]
        self.assertEqual(binding["id"], 3)
        self.assertEqual(binding["adjacent"]["ci"]["text"], "95% CI 1.1–1.4")
        self.assertNotIn("reference", wc.line(self.writer.data["anchors"]))
        cue["arms"].reverse()
        self.assertEqual(self.check(reply, "no_eligible_result")["invalid"][0]["row"], 3)
        cue.update(measure="", arms=["Dawn", "Dusk"])
        self.check(reply, "no_eligible_result")

    def test_parallel_values_allow_only_unassigned_pointers(self):
        self.prepare("Sparkle: Dawn versus Dusk rates 14% and 8%, respectively.")
        cues = [label(1, arms=["Dawn"]), label(2, arms=["Dusk"])]
        self.check(response("U1", "U1", labels=cues), "no_eligible_result")
        audit = self.check(response("U1", "U1"))
        self.assertTrue(all(not b["unverified"] for b in audit["bindings"]))

    def test_closed_envelope_abstentions_and_duplicate_keys(self):
        self.prepare(SHARED)
        for word in ("skip", "uncertain"):
            reply = response(word, word)
            self.assertTrue(store.base._matches(self.review.schema, reply))
            self.assertFalse(self.check(reply, "abstain")["invalid"])
        for bad in (None, [], {}, {"observations": []}, response(), response("U1"),
                    response("U1", "skip", "U1"), dict(response("U1", "U1"), need="sparkle"),
                    response("U1", "U1", labels=[label(9)]), response("U1", "U1", labels=[{}]),
                    response("U1", "U1", labels=[label(1)] * 3)):
            self.check(bad, "invalid_reply")
        with self.assertRaises(ValueError):
            json.loads('{"decisions":{"V1":"U1","V1":"skip"},"labels":[]}',
                       object_pairs_hook=full_writer._unique)

    def test_bad_targeted_rows_never_become_bare_pointers(self):
        self.prepare(SHARED)
        for cues in ([label(1, arms=["Dusk"])], [label(1, endpoint="a" * 81)],
                     [label(1, need="sparkle")], [label(1), label(1)], [dict(candidate="V1")],
                     [label(1, arms="Dawn")], [label(1, analysis="invented")]):
            audit = self.check(response("U1", "U1", labels=cues))
            self.assertEqual([b["id"] for b in audit["bindings"]], [2])
            self.assertEqual([x["row"] for x in audit["invalid"]], [1])
        for card in ("unknown", "U9", True, [], None, "skip"):
            audit = self.check(response(card, "U1", labels=[label(1)]))
            self.assertEqual([b["id"] for b in audit["bindings"]], [2])
            self.assertEqual(audit["invalid"][0]["row"], 1)

    def test_exact_roles_all_paths_and_wrong_source(self):
        self.prepare(typed_state(SHARED))
        a, b = (aliases(self.native)["loom#a" + i] for i in "01")
        self.assertEqual([(x["result"], x["cards"]) for x in self.menu],
                         [(a, ["U1", "U3"]), (a, ["U1", "U3"]), (b, ["U2"])])
        for k, v in anchors.offer(self.state, self.native).data.items():
            self.assertEqual(self.review.data[k], v)
        self.assertNotIn(b"Hidden gold", self.sent)
        self.check(response("U2", "U2", "U1"), "no_eligible_result")
        audit = self.check(response("U1", "U3", "U2"))
        self.assertEqual([(x["card"], x["origin"]) for x in audit["bindings"]],
                         [("U1", "result_pointer"), ("U2", "result_pointer"), ("U3", "lead")])
        self.state.events.clear()
        self.check(response("U1", "U3", "U2"), "unavailable_or_stale")
        state = typed_state(SHARED)
        state.answer.pop(1)
        state.answer.append(dict(text="Second lead.", spans=["loom#a1"]))
        self.prepare(state)
        self.assertEqual({v["result"] for v in self.menu}, {aliases(self.native)["loom#a0"]})

    def test_detached_and_stale(self):
        self.prepare(SHARED)
        reply = response("U1", "skip")
        old = deepcopy((self.state, self.native, reply))
        self.check(reply)["bindings"][0]["estimate"] = "forged"
        self.menu[0]["cards"].clear()
        self.writer.data["anchors"].clear()
        self.assertNotIn(b"forged", wc.line(self.check(reply)).encode())
        self.assertEqual(old, (self.state, self.native, reply))
        for sent in (None, bytearray(self.sent), self.sent+b" ", self.review.wire,
                     anchors.offer(self.state, self.native).wire):
            args = self.state, self.native, sent, reply
            self.assertEqual(store.validate(*args)["reason"], "unavailable_or_stale")
            self.assertEqual(store.render(*args).wire, baseline(self.native))
        stale = deepcopy(self.native)
        stale[1].clear()
        self.assertIsNone(store.offer(self.state, stale))
        self.assertIsNone(store.render(self.state, stale, self.sent, reply))
        self.state.events.append(dict(stage="full_writer_write"))
        self.assertIsNone(store.offer(self.state, self.native))

    def test_priority_rounds_preserve_full_sources_and_original_ids(self):
        state = state_for("Sparkle: " + "; ".join(f"{i}%" for i in range(1, 19))
                          + "; 19% (CI 15–20%); 20% (P=.03).")
        state.answer[0]["text"] = "Sparkle 17% and 116%."
        add_report(state, "gear", "Dusk 88%.")
        self.prepare(state)
        self.assertEqual([v["estimate"] for v in self.menu], [*range(1, 13), 17, 19, 20, 1])
        self.assertEqual(self.menu[-1]["cards"], ["U2"])
        for k in ("cards", "sources"):
            self.assertEqual(self.review.data[k], self.native[0][k])
        spec = self.review.schema["properties"]["decisions"]
        self.assertEqual(spec["required"], [f"V{i}" for i in range(1, 17)])
        reply = response(*(["skip"] * 12 + ["U1"] * 3 + ["U2"]))
        self.assertEqual([b["id"] for b in self.check(reply)["bindings"]], [17, 19, 20, 1])

    def test_omitted_neighbor_still_limits_label_window(self):
        state = state_for("Sparkle: " + "; ".join(f"{i}%" for i in range(1, 16))
                          + "; raw analysis 16% and weighted analysis 17%.")
        state.answer[0]["text"] = "Sparkle 17%."
        self.prepare(state)
        self.assertEqual([v["estimate"] for v in self.menu], [*range(1, 16), 17])
        cue = label(16, analysis="raw analysis")
        reply = response(*(["skip"] * 15 + ["U1"]), labels=[cue])
        issue, = self.check(reply, "no_eligible_result")["invalid"]
        self.assertEqual(issue, dict(row=16, reason="nonlocal analysis"))
        cue["analysis"] = "weighted analysis"
        self.assertEqual(self.check(reply)["bindings"][0]["id"], 17)

    def test_overflow_prefers_adjacent_statistics_and_typographic_matches(self):
        source = 'Sparkle: ' + '; '.join(str(i) for i in range(21, 38))
        state = state_for(source + '; 4·3%; 4·5%; −2.71 (CI −3.2 to −2.1).')
        state.answer[0]['text'] = source + '; 4.5%.'
        add_report(state, 'gear', 'Dusk 88%.')
        self.prepare(state)
        values = [item['value'] for item in self.menu]
        self.assertEqual(len(values), 16)
        self.assertEqual(values[-3:], ['4·5%', '−2.71', '88%'])
        self.assertNotIn('4·3%', values)
        self.assertEqual(self.menu[-3]['estimate'], 19)
        self.assertIn('4·3%', self.review.data['sources'][self.menu[-3]['result']]['text'])
        self.assertNotEqual(store._key('4.5%'), store._key('4.5'))
        self.assertNotEqual(store._key('−2.71'), store._key('2.71'))

    def test_local_and_writer_budgets(self):
        empty = state_for("Sparkle was steady.")
        self.assertIsNone(store.offer(empty, full_writer.project(empty)))
        state = state_for(SHARED)
        for i in range(9):
            add_report(state, f"loom{i}", SHARED)
        self.prepare(state)
        self.assertEqual(len({v["result"] for v in self.menu}), 10)
        cues = [label(i, endpoint="Sparkle", analysis="weighted analysis", time="day 7",
                      arms=shared(v["estimate"])["arms"]) for i, v in enumerate(self.menu, 1)]
        reply = response(*(v["cards"][0] for v in self.menu), labels=cues)
        self.assertEqual(len(self.check(reply)["bindings"]), 16)
        state.question += "x" * (32768 - wc.CAP["local"] - 1024 - len(self.sent))
        self.prepare(state)
        self.assertEqual(len(self.sent) + wc.CAP["local"] + 1024, 32768)
        self.check(reply, "writer_budget")
        state.question += "x"
        self.assertIsNone(store.offer(state, full_writer.project(state)))
