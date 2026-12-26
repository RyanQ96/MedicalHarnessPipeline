"""Neutral CPU controls for S24b using the original fictional loom fixtures."""

from copy import deepcopy
import json
import unittest

from medharness import _writer_contract as wc, full_writer
from research import writer_lineage26 as lineage
from . import anchors
from .test_store import BOTH, CONTRAST, add_report, aliases, baseline, state_for, typed_state


SHARED = ("Sparkle at day 7 by weighted analysis: Dawn −.30%; 95% CI −.40% to −.10%; P = .04; "
          "Dusk −.30%; CI [−.50%, +.20%]; P=.21.")
PARALLEL = ("Sparkle was +1.25 (95% CI 1.01–1.34; P=.02) in raw analysis and "
            "+1.25 (95% CI 0.81–1.40; P=.13) in weighted analysis.")
PAIR = "Sparkle: Dawn (n=32) versus Dusk (n=49), ratio +.72; 95% CI .2–1.2; P < .05."


def row(estimate=1, **changes):
    values = dict(card="U1", result="S1", estimate=estimate, endpoint="Sparkle",
                  arms=[], measure="", analysis="", time="", need="sparkle")
    return dict(values, **changes)


def shared(i):
    return row(i, time="day 7", analysis="weighted analysis", arms=[("Dawn", "Dusk")[i-1]])


def pair(**changes):
    return dict(row(arms=["Dawn", "Dusk"], measure="ratio"), **changes)


class Anchors(unittest.TestCase):
    def prepare(self, source):
        self.state = state_for(source) if isinstance(source, str) else source
        self.native = full_writer.project(self.state)
        self.review = anchors.offer(self.state, self.native)
        self.assertIsInstance(self.review, anchors.Review)
        self.sent = self.review.wire

    def run_rows(self, *rows):
        value = dict(observations=list(rows))
        args = self.state, self.native, self.sent, value
        audit = anchors.validate(*args)
        self.writer = anchors.render(*args)
        if audit["bindings"]:
            self.assertEqual(audit["reason"], "unverified")
            self.assertEqual(len(audit["bindings"]), len(self.writer.data["anchors"]))
        else:
            self.assertEqual(self.writer.wire, baseline(self.native))
        return audit

    def reject(self, *rows):
        audit = self.run_rows(*rows)
        self.assertEqual(audit["status"], "no_op")
        self.assertTrue(audit["invalid"])

    def test_repeated_estimates_shared_roles_semicolon_and_exact_offsets(self):
        self.prepare(SHARED)
        self.assertEqual(self.review.data["numbers"], {"S1": ["1=−.30%", "2=−.30%"]})
        audit = self.run_rows(shared(2), shared(1))
        first, second = audit["bindings"]
        self.assertEqual([b["at"][0] for b in (first, second)],
                         [SHARED.index("−.30%"), SHARED.rindex("−.30%")])
        self.assertEqual(first["adjacent"]["ci"]["text"], "95% CI −.40% to −.10%")
        self.assertEqual(second["adjacent"]["ci"]["text"], "CI [−.50%, +.20%]")
        self.assertEqual([b["adjacent"]["p"]["text"] for b in (first, second)], ["P = .04", "P=.21"])
        for role in ("endpoint", "analysis", "time"):
            self.assertEqual(second["unverified"][role]["scope"], "opening")
        for b in (first, second):
            a, z = b["at"]
            self.assertEqual(SHARED[a:z], b["estimate"])
            for x in [*b["adjacent"].values(), *b["unverified"]["arms"],
                      *(b["unverified"][k] for k in ("endpoint", "analysis", "time"))]:
                self.assertEqual(SHARED[slice(*x["at"])], x["text"])
            self.assertFalse({"arm", "reference", "direction", "analysis", "endpoint"} & b.keys())
        cues = self.writer.data["anchors"][1]["unverified"]
        self.assertEqual(cues["opening"], ["Sparkle", "weighted analysis", "day 7"])
        self.assertFalse({"time", "analysis", "endpoint"} & cues.keys())
        self.assertFalse(audit["invalid"])
        self.assertTrue({"study", "subgroup", "arm", "reference", "direction"} <= set(audit["unknown"]))
        for key in ("bias", "independence", "appraisal"):
            self.assertEqual(audit[key], "unknown")

    def test_parallel_triplets_and_no_transfer(self):
        self.prepare(PARALLEL)
        raw = row(analysis="raw analysis")
        weighted = row(2, analysis="weighted analysis")
        a, b = self.run_rows(raw, weighted)["bindings"]
        self.assertEqual([x["adjacent"]["p"]["text"] for x in [a, b]], ["P=.02", "P=.13"])
        self.reject(dict(raw, estimate=2), dict(weighted, estimate=1), row(3))
        self.reject(dict(raw, uncertainty=b["adjacent"]["ci"]["text"]))
        self.reject(dict(weighted, time="P=.02"))
        self.prepare(BOTH)
        first = row(endpoint="sparkle", analysis="weighted analysis", arms=["Dawn"], time="day 3")
        second = row(2, endpoint="sparkle", analysis="raw analysis", arms=["Dusk"], time="day 8")
        self.assertEqual(len(self.run_rows(first, second)["bindings"]), 2)
        for k in ("time", "analysis", "arms"):
            with self.subTest(role=k):
                self.reject(dict(first, **{k: second[k]}), dict(second, **{k: first[k]}))

    def test_counts_and_direct_order_not_reference(self):
        for text in (PAIR, PAIR.replace("(n=32)", "4/32").replace("(n=49)", "5/49"),
                     PAIR.replace("(n=32)", "(32)").replace("(n=49)", "(49)")):
            self.prepare(text)
            self.assertEqual(self.review.data["numbers"]["S1"], ["1=+.72"])
            b, = self.run_rows(pair())["bindings"]
            self.assertEqual([x["text"] for x in b["unverified"]["arms"]], ["Dawn", "Dusk"])
            self.assertNotIn("reference", wc.line(self.writer.data["anchors"]))
            self.reject(pair(arms=["Dusk", "Dawn"]), pair(arms=["Dawn"]), pair(arms=["Dawn", "Dawn"]),
                        pair(estimate=2), pair(measure=""), pair(arms=["Dawn (n=32)", "Dusk"]))
        self.prepare(CONTRAST)
        self.assertTrue(self.run_rows(pair(endpoint="sparkle"))["bindings"])
        self.prepare(PAIR.replace("versus", "and"))
        self.reject(pair())

    def test_effect_after_two_absolute_outcomes_and_count_only_pair(self):
        self.prepare("Sparkle: Dawn 10/80 (12.5%) vs Dusk 7/70 (10%), ratio 1.25; 95% CI 1.1–1.4.")
        a, b, effect = self.run_rows(row(arms=["Dawn"]), row(2, arms=["Dusk"]),
                                     pair(estimate=3))["bindings"]
        self.assertEqual([x["estimate"] for x in (a, b, effect)], ["12.5%", "10%", "1.25"])
        self.assertFalse(a["adjacent"] or b["adjacent"])
        self.assertEqual(effect["adjacent"]["ci"]["text"], "95% CI 1.1–1.4")
        self.reject(pair(estimate=3, arms=["Dusk", "Dawn"]), pair(estimate=2))
        self.prepare(PAIR.replace(", ratio", "; ratio"))
        self.assertTrue(self.run_rows(pair())["bindings"])
        self.prepare(PAIR.replace(", ratio", "; new analysis, ratio"))
        self.reject(pair())
        self.assertTrue(self.run_rows(row(endpoint="", measure="ratio"))["bindings"])

    def test_repeated_order_is_local_and_new_heading_stops_sharing(self):
        self.prepare("Sparkle: Dawn vs Dusk ratio .75; Tilt: Dusk vs Dawn ratio .75.")
        reverse = pair(estimate=2, arms=["Dusk", "Dawn"], endpoint="Tilt")
        self.assertEqual(len(self.run_rows(pair(), reverse)["bindings"]), 2)
        self.reject(dict(reverse, endpoint="Sparkle"), dict(reverse, arms=["Dawn", "Dusk"]),
                    pair(arms=["Dusk", "Dawn"]))

    def test_paired_absolutes_and_unresolved_list(self):
        for text in ("Sparkle: Dawn 12 (14%) versus Dusk 7 (8%).",
                     "Sparkle: Dawn 12/80 (14%) versus Dusk 7/90 (8%).",
                     "Sparkle: 14% in Dawn and 8% in Dusk.",
                     "Sparkle: Dawn (n=31), 14% vs Dusk (n=49), 8%."):
            with self.subTest(text=text):
                self.prepare(text)
                self.assertEqual(self.review.data["numbers"]["S1"], ["1=14%", "2=8%"])
                a, b = row(arms=["Dawn"]), row(2, arms=["Dusk"])
                self.assertEqual(len(self.run_rows(a, b)["bindings"]), 2)
                self.reject(dict(a, estimate=2), dict(b, estimate=1), pair(measure="Sparkle"))
        for sep in (" versus ", " and ", ", "):
            self.prepare("Sparkle: Dawn versus Dusk rates 14%" + sep + "8%, respectively.")
            self.reject(pair(measure="rates"), row(arms=["Dusk"]), row(2, arms=["Dawn"]))
            a, b = self.run_rows(row(), row(2))["bindings"]
            self.assertTrue(all("arms" not in x["unverified"] for x in (a, b)))

    def test_numeric_roles_and_protected_boundaries(self):
        self.prepare("Sparkle: ±.4, n=54, day 3, 4 weeks, 7 mg, 2021, 3/8, 16 of 41, A12, "
                     "SD 3.8, 95% CI .32–.56, P=.21; <−.07 %, +2.0e-4, 1·90%, − 4.22, .50%.")
        self.assertEqual(self.review.data["numbers"]["S1"],
                         ["1=<−.07 %", "2=+2.0e-4", "3=1·90%", "4=− 4.22", "5=.50%"])
        self.reject(row(6), row(estimate=True), row(1.0), row(-1), row("2"), row(0))
        for text in ("Dawn (n=20) vs Dusk (n=30).", "At day 7 the lamps dimmed.",
                     "CI .52–.63; P<.02.", "Sparkle was steady.", "CI [.9], P=.04.",
                     "SD (3.4); n = 42.", "At 3 and 6 months.", "P = 1 × 10⁻⁵."):
            state = state_for(text)
            native = full_writer.project(state)
            self.assertIsNone(anchors.offer(state, native))
            self.assertEqual(anchors.render(state, native).wire, baseline(native))

    def test_integer_followed_by_confidence_level_is_not_a_count(self):
        self.prepare("Sparkle 14 (95% CI: 12 to 16); P=1.2e-04.")
        b, = self.run_rows(row())["bindings"]
        self.assertEqual(b["estimate"], "14")
        self.assertEqual(b["adjacent"]["ci"]["text"], "95% CI: 12 to 16")
        self.assertEqual(b["adjacent"]["p"]["text"], "P=1.2e-04")
        self.prepare("Sparkle .84; 95% CI .5 and .97; P=.02.")
        self.assertEqual(self.review.data["numbers"]["S1"], ["1=.84"])
        self.assertFalse(self.run_rows(row())["bindings"][0]["adjacent"])

    def test_partial_and_misplaced_statistics(self):
        for suffix in ("; separate CI .1–.9.", "; CI .5.", "; CI .1–.4x.", "; P=.05x.",
                       "; (n=9), CI 0.1–0.5.", "; other P=.23.", " (.1, .6)."):
            with self.subTest(suffix=suffix):
                self.prepare("Sparkle .3" + suffix)
                b, = self.run_rows(row())["bindings"]
                self.assertEqual(b["adjacent"], {})
        self.prepare("Sparkle .3; Dusk .5; CI .2–.8; P=.02.")
        a, b = self.run_rows(row(), row(2, arms=["Dusk"]))["bindings"]
        self.assertFalse(a["adjacent"])
        self.assertEqual(set(b["adjacent"]), {"ci", "p"})

    def test_unique_or_disambiguated_literals_and_overlap(self):
        self.prepare("Sparkle: raw signal for raw analysis 7%.")
        self.reject(row(analysis="raw"), row(analysis="aw"), row(analysis=" raw analysis"),
                    row(analysis="7%"), row(analysis="raw analysis", measure="analysis"))
        self.assertTrue(self.run_rows(row(analysis="raw analysis"))["bindings"])
        self.prepare(SHARED)
        self.reject(dict(shared(1), time="day 99"), dict(shared(1), arms=["Dusk"]))
        audit = self.run_rows(shared(1), shared(1), shared(2))
        self.assertEqual([b["id"] for b in audit["bindings"]], [2])
        self.assertEqual([x["row"] for x in audit["invalid"]], [1, 2])

    def test_question_is_audit_only_and_rows_fail_independently(self):
        self.prepare(SHARED)
        audit = self.run_rows(dict(shared(1), need="made up"), shared(2), row(source="S2"))
        first, second = audit["bindings"]
        self.assertNotIn("need", first)
        self.assertEqual(second["need"], "sparkle")
        self.assertEqual([x["row"] for x in audit["invalid"]], [1, 3])
        self.assertNotIn("made up", wc.line(audit))
        self.assertNotIn("need", wc.line(self.writer.data["anchors"]))
        self.assertNotIn("day 99", wc.line(self.writer.data["anchors"]))
        self.assertEqual(self.run_rows()["reason"], "abstain")

    def test_original_roles_exact_paths_and_visibility(self):
        state = typed_state(SHARED)
        self.prepare(state)
        s = aliases(self.native)
        a, b, c, t = (s["loom#" + k] for k in ("a0", "a1", "a2", "t"))
        self.assertEqual(set(self.review.data["numbers"]), {a, b})
        self.assertEqual(self.review.data["roles"]["U1"], dict(result=[a], context=[b, c, t]))
        for private in ("Hidden gold", "private reason", "unseen note", "loom#a", "not-for-review"):
            self.assertNotIn(private.encode(), self.sent)
        self.reject(pair(result=b, endpoint="sparkle"), row(result=t), row(result=c),
                    row(result=a, card="U2"), pair(result=b, card="U3", endpoint="sparkle"))
        one = dict(shared(1), result=a)
        two = pair(card="U2", result=b, endpoint="sparkle")
        three = dict(shared(2), result=a, card="U3")
        audit = self.run_rows(three, one, two)
        self.assertEqual([(b["card"], b["origin"]) for b in audit["bindings"]],
                         [("U1", "result_pointer"), ("U2", "result_pointer"), ("U3", "lead")])
        self.reject(one, dict(one, card="U3"))
        state.events.clear()
        self.reject(one)

    def test_context_only_number_cannot_return_through_a_lead(self):
        state = typed_state(SHARED)
        state.answer.pop(1)
        state.answer.append(dict(text="Another lead.", spans=["loom#a1"]))
        self.prepare(state)
        s = aliases(self.native)
        self.assertIn("U1", self.review.data["roles"])
        self.assertEqual(set(self.review.data["numbers"]), {s["loom#a0"]})
        self.reject(pair(result=s["loom#a1"], card="U3", endpoint="sparkle"))
        state.answer.clear()
        self.assertIsNone(anchors.render(state, full_writer.project(state)))

    def test_original_triple_detachment_and_request_replay(self):
        state = state_for(SHARED)
        add_report(state, "gear", PAIR)
        state.answer.insert(0, dict(text="Cross report.", spans=["loom#a0", "gear#a0"]))
        self.prepare(state)
        old = deepcopy((state, self.native))
        a, b = (aliases(self.native)[k+"#a0"] for k in ("loom", "gear"))
        self.assertEqual(self.native[2], [1])
        self.assertNotIn(b"Cross report", self.sent)
        self.reject(pair(result=b), dict(shared(1), result=a, card="U2"))
        good = dict(shared(1), result=a)
        audit = self.run_rows(good, pair(result=b, card="U2"))
        audit["bindings"][0]["estimate"] = "forged"
        self.review.data["numbers"][a].clear()
        self.assertNotIn(b"forged", anchors.render(state, self.native, self.sent,
                                                  dict(observations=[good])).wire)
        self.assertEqual(anchors.offer(state, self.native).wire, self.sent)
        self.assertEqual(old, (state, self.native))
        for raw in (self.review.wire, bytearray(self.sent), self.sent+b" ", None):
            req = anchors.render(state, self.native, raw, dict(observations=[good]))
            self.assertEqual(req.wire, baseline(self.native))
        for i in range(3):
            stale = deepcopy(self.native)
            stale[i].clear()
            self.assertIsNone(anchors.offer(state, stale))
            self.assertIsNone(anchors.render(state, stale))
        state.events.append(dict(stage="full_writer_write"))
        self.assertIsNone(anchors.offer(state, self.native))
        self.assertIsNone(anchors.render(state, self.native))

    def test_wire_and_closed_contract(self):
        self.prepare(SHARED)
        request = json.loads(self.sent)
        self.assertEqual((wc.GPT, 0, 0, 3072), tuple(request[k] for k in
                         ("model", "seed", "temperature", "max_tokens")))
        self.assertEqual(self.sent, wc.wire("local", *self.review))
        native_w1 = anchors.render(self.state, self.native)
        self.assertIsInstance(native_w1, lineage.Request)
        self.assertEqual(native_w1.wire, baseline(self.native))
        self.run_rows(shared(1), shared(2))
        self.assertEqual(self.writer.schema, native_w1.schema)
        self.assertTrue(self.writer.system.startswith(native_w1.system))
        data = deepcopy(self.writer.data)
        data.pop("anchors")
        self.assertEqual(wc.line(data), wc.line(self.native[0]))
        self.assertEqual(self.writer.wire, wc.wire("write", *self.writer[:3]))
        for value in (None, [], {}, dict(observations=[row()], verified=True), dict(observations=None),
                      dict(observations=[row()]*17), dict(observations=[row(direction="up")])):
            args = self.state, self.native, self.sent, value
            self.assertFalse(anchors.validate(*args)["bindings"])
            self.assertEqual(anchors.render(*args).wire, native_w1.wire)

    def test_byte_budgets(self):
        state = state_for(SHARED)
        for i in range(9):
            add_report(state, f"loom{i}", SHARED)
        self.prepare(state)
        rows = [dict(shared(i), card=c["id"], result=c["source_ids"][0])
                for c in self.native[0]["cards"][:8] for i in (1, 2)]
        self.assertEqual(16, len(self.run_rows(*rows)["bindings"]))
        self.assertLessEqual(len(self.writer.wire) + wc.CAP["write"] + 1024, 32768)
        state.question += "x" * (32768 - 3072 - 1024 - len(self.sent))
        self.prepare(state)
        self.assertEqual(len(self.sent) + 3072 + 1024, 32768)
        self.assertEqual(self.run_rows(*rows)["reason"], "writer_budget")
        state.question += "x"
        self.assertIsNone(anchors.offer(state, full_writer.project(state)))


if __name__ == "__main__":
    unittest.main()
