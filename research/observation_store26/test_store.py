"""Offline controls on fictional looms, ribbons and lamps. No search or model calls."""

from copy import deepcopy
import json
import sys
from types import ModuleType
import unittest

# pipeline imports the retrieval index even for spans_of. Under -S provide only
# its unused import name. Any attempt to search would fail.
if sys.flags.no_site and "tantivy" not in sys.modules:
    sys.modules["tantivy"] = ModuleType("tantivy")
    try:
        from medharness.pipeline import Harness, State
    finally:
        del sys.modules["tantivy"]
else:
    from medharness.pipeline import Harness, State

from medharness import _writer_contract as wc, full_writer, study_binding
from research.observation_store26 import Review, offer, render, validate


QUESTION = "Compare sparkle and tilt for Dawn and Dusk in all looms at day 99."
LEFT = "Dawn sparkle in brass looms at day 3 by weighted analysis was 14% (CI 10–18%)"
RIGHT = "Dusk sparkle in mist looms at day 8 by raw analysis was 7% (CI 6–9%)"
BOTH = LEFT + "; " + RIGHT + "."
CONTRAST = "Luma study reported sparkle ratio for Dawn versus Dusk of 0.72 (CI 0.60–0.88)."
METHOD = "Dawn in brass looms used weighted analysis at day 3."
NEED = dict(endpoint="sparkle", conditions=["all looms", "day 99"])


def state_for(*lines, question=QUESTION, key="loom"):
    state = State("not-for-review", question)
    add_report(state, key, *lines)
    return state


def add_report(state, key, *lines):
    doc = dict(key=key, pmid=key, title="The 64% ribbon " + key, year=2042,
               abstract=" ".join(lines), passages={}, private="unseen note")
    state.docs[key] = doc
    for sp in Harness.spans_of(None, doc):
        state.spans[sp["id"]] = sp
    state.answer.append(dict(text="Candidate only, perhaps 92%.",
                             spans=[f"{key}#a{i}" for i in range(len(lines))]))


def typed_state(result_line=BOTH):
    """A real lineage replay, with the two original checks reversing pointer roles."""
    state = state_for(result_line, CONTRAST, METHOD, "Hidden gold gears reached 53%.")
    lines = Harness.spans_of(None, state.docs["loom"])
    state.answer.clear()
    state.events.append(dict(stage="report_read", key="loom", error=None,
                             sources=[s["id"] for s in lines]))
    for result, contexts in [(1, [2, 3, 0]), (2, [1])]:
        ids = [lines[i]["id"] for i in [result, *contexts]]
        card = dict(text=lines[result]["text"], spans=ids)
        state.answer.append(card)
        state.events.append(dict(stage="report_check", key="loom", error=None, candidate=card,
                                 accepted=True, flags=[], result_ids=ids[:1], context_ids=ids[1:],
                                 response=dict(supported=True, reason="private reason")))
    node = study_binding.graph(lines, dict(name="", findings=[]))
    state.events.append(dict(stage="study_map", error=None, **node))
    state.answer.append(dict(text="Fallible third lead.", spans=["loom#a0"]))
    return state


def observation(**changes):
    row = dict(need=1, card="U1", result="S1", kind="arm", clause=LEFT,
               study="", population="brass looms", analysis="weighted analysis", time="day 3",
               endpoint="sparkle", arm="Dawn", reference="", measure="", estimate="14%",
               uncertainty="CI 10–18%", context=[])
    row.update(changes)
    return row


def other(**changes):
    row = observation(clause=RIGHT, arm="Dusk", population="mist looms", analysis="raw analysis",
                      time="day 8", estimate="7%", uncertainty="CI 6–9%")
    row.update(changes)
    return row


def contrast(**changes):
    row = observation(kind="contrast", study="Luma study", clause="", reference="Dusk", analysis="",
                      population="", time="", measure="ratio", estimate="0.72",
                      uncertainty="CI 0.60–0.88")
    row.update(changes)
    return row


def simple(**changes):
    row = observation(clause="", analysis="", population="", time="", uncertainty="")
    row.update(changes)
    return row


def reply(*rows, needs=None):
    return dict(needs=deepcopy([NEED] if needs is None else needs), observations=list(rows))


def aliases(native):
    return {s: a for a, s in native[1].items()}


def baseline(native):
    payload = native[0]
    option = dict(enabled=True, order="uses_first", revision="preserve_explicit",
                  outcome_map="off", relation_completion=True)
    return wc.wire("write", full_writer.instruction(option), payload, wc.schema(payload, "B"))


class Store(unittest.TestCase):
    def prepare(self, state):
        native = full_writer.project(state)
        review = offer(state, native)
        self.assertIsInstance(review, Review)
        return native, review.wire

    def rejected(self, state, value):
        native, sent = self.prepare(state)
        audit = validate(state, native, sent, value)
        self.assertEqual("no_op", audit["status"])
        self.assertTrue(audit["invalid"])
        self.assertFalse(audit["bindings"])
        self.assertEqual(baseline(native), render(state, native, sent, value).wire)

    def test_two_arms_one_line_unknown_conditions_and_native_w1(self):
        state = state_for(BOTH)
        native, sent = self.prepare(state)
        original = deepcopy((state, native))
        value = reply(other(), observation(), needs=[NEED, dict(endpoint="tilt", conditions=[])])
        audit = validate(state, native, sent, value)
        self.assertEqual(audit["status"], "proposed")
        a, b = audit["bindings"]
        self.assertEqual([(x["arm"], x["result"], x["need"], x["origin"]) for x in (a, b)],
                         [("Dawn", "S1", 1, "lead"), ("Dusk", "S1", 1, "lead")])
        for row in (a, b):
            start, end = row["at"]
            self.assertEqual(BOTH[start:end], row["estimate"])
        self.assertEqual([2], audit["missing"]["needs"])
        self.assertIn("study", audit["missing"]["fields"][1])
        self.assertFalse(audit["invalid"])
        self.assertTrue(all(audit[k] == "unknown" for k in ("bias", "independence", "appraisal")))
        request = render(state, native, sent, value)
        self.assertNotEqual(request.wire, baseline(native))
        self.assertEqual(request.schema, wc.schema(native[0], "B"))
        self.assertEqual(list(request.schema["properties"]["sentences"]["items"]["properties"]),
                         ["uses", "text"])
        self.assertEqual(request.wire, wc.wire("write", request.system, request.data, request.schema))
        data = deepcopy(request.data)
        proposals = data.pop("proposals")
        self.assertEqual(["sparkle", "sparkle"], [p["need"] for p in proposals])
        self.assertNotIn("99", wc.line(proposals))
        self.assertEqual(wc.line(data), wc.line(native[0]))
        self.assertEqual((state, native), original)

    def test_contrast_requires_explicit_same_order(self):
        state = state_for(CONTRAST)
        native, sent = self.prepare(state)
        audit = validate(state, native, sent, reply(contrast()))
        self.assertEqual("Luma study", audit["bindings"][0]["study"])
        for edits in (dict(arm="Dusk", reference="Dawn"), dict(reference=""),
                      dict(reference="Dawn"), dict(reference="other"),
                      dict(estimate="1.39"), dict(estimate="0.60", uncertainty=""),
                      dict(reference="", kind="arm")):
            with self.subTest(edits=edits):
                self.rejected(state, reply(contrast(**edits)))
        self.rejected(state_for(CONTRAST.replace("versus", "and")), reply(contrast()))
        self.rejected(state_for("Dawn sparkle 14% versus Dusk 7%."),
                      reply(simple(kind="contrast", reference="Dusk")))

    def test_comma_separated_rates_cannot_supply_a_contrast_or_uncertainty(self):
        line = "Dawn sparkle 14%, Dusk 7%."
        for changes in (dict(uncertainty="7%"), dict(uncertainty="Dusk 7%"),
                        dict(clause="sparkle 14%, Dusk", arm="Dusk"),
                        dict(estimate="14%, Dusk", clause="Dawn sparkle 14%, Dusk")):
            self.rejected(state_for(line), reply(simple(**changes)))
        self.rejected(state_for("Dawn 14% versus Dusk sparkle rate 7%."),
                      reply(simple(kind="contrast", arm="Dawn 14%", reference="Dusk",
                                   measure="rate", estimate="7%")))
        self.rejected(state_for("Dawn versus Dusk sparkle 7%."),
                      reply(simple(kind="contrast", reference="Dusk", estimate="7%")))
        for connector in ("vs.", "vs", "compared with", "relative to"):
            line = CONTRAST.replace("versus", connector)
            state = state_for(line)
            native, sent = self.prepare(state)
            self.assertTrue(validate(state, native, sent, reply(contrast()))["bindings"])
            self.rejected(state, reply(contrast(arm="Dusk", reference="Dawn")))

    def test_truncated_contrast_and_non_estimate_numbers(self):
        first = "Dawn vs Dusk sparkle rates 14%"
        row = simple(kind="contrast", reference="Dusk", measure="rates", clause=first)
        for rest in (" and 7%, respectively.", ", 7%.", " vs 7%."):
            self.rejected(state_for(first + rest), reply(row))
        self.rejected(state_for("Dawn sparkle at day 3 was 14%."),
                      reply(simple(estimate="3", clause="Dawn sparkle at day 3")))
        self.rejected(state_for("Dawn sparkle 14% (CI 10–18%)."),
                      reply(simple(estimate="10", clause="Dawn sparkle 14% (CI 10", time="14%")))

    def test_original_roles_are_local_and_hidden_text_never_enters_review(self):
        state = typed_state()
        native, sent = self.prepare(state)
        s = aliases(native)
        a, b, c, title = [s["loom#" + k] for k in ("a0", "a1", "a2", "t")]
        data = offer(state, native).data
        self.assertEqual(native[0]["cards"], data["cards"])
        self.assertEqual(data["roles"], {
            "U1": dict(result=[a], context=[b, c, title]),
            "U2": dict(result=[b], context=[a]),
        })
        for text in ("Hidden gold", "53%", "private reason", "unseen note", "not-for-review",
                     "loom#a", "study_map"):
            self.assertNotIn(text.encode(), sent)
        for card, source in [("U1", b), ("U2", a), ("U1", title), ("U1", "S9")]:
            with self.subTest(card=card, source=source):
                row = contrast if source == b else observation
                self.rejected(state, reply(row(card=card, result=source)))
        value = reply(contrast(card="U2", result=b), observation(result=a),
                      other(card="U3", result=a))
        rows = validate(state, native, sent, value)["bindings"]
        self.assertEqual([(r["card"], r["origin"]) for r in rows],
                         [("U1", "result_pointer"), ("U2", "result_pointer"), ("U3", "lead")])
        self.assertEqual(native[0]["cards"], render(state, native, sent, value).data["cards"])

    def test_possible_context_stays_separate_and_missing(self):
        clause = LEFT.replace(" at day 3", "")
        state = typed_state(clause + "; " + RIGHT + ".")
        native, sent = self.prepare(state)
        s = aliases(native)
        cue = dict(role="time", source=s["loom#a2"], quote=METHOD)
        row = observation(result=s["loom#a0"], clause=clause, time="", context=[cue])
        audit = validate(state, native, sent, reply(row))
        self.assertEqual([dict(source=cue["source"], role="time", at=[0, len(METHOD)])],
                         audit["bindings"][0]["context"])
        self.assertIn("time", audit["missing"]["fields"][1])
        self.assertNotIn("time", audit["bindings"][0])
        for bad in (dict(row, time="day 3"), other(result=row["result"], time="", context=[cue]),
                    dict(row, context=[dict(cue, source=s["loom#t"])]),
                    dict(row, context=[dict(cue, role="estimate")]),
                    dict(row, context=[dict(cue, quote="day 3")])):
            self.rejected(state, reply(bad))

    def test_context_requires_the_same_scope_and_card(self):
        result = "Dawn sparkle in brass looms by weighted analysis was 14%."
        for definition in (METHOD.replace("Dawn", "Dusk"), METHOD.replace("brass", "mist"),
                           METHOD.replace("weighted", "raw")):
            state = state_for(result, definition)
            s = aliases(full_writer.project(state))
            cue = dict(role="time", source=s["loom#a1"], quote=definition)
            self.rejected(state, reply(observation(clause="", result=s["loom#a0"], time="",
                                                   uncertainty="", context=[cue])))
        state = state_for(result, METHOD)
        state.answer[0]["spans"].pop()
        state.answer.append(dict(text="Separate lead.", spans=["loom#a1"]))
        s = aliases(full_writer.project(state))
        cue = dict(role="time", source=s["loom#a1"], quote=METHOD)
        self.rejected(state, reply(observation(clause="", result=s["loom#a0"], time="",
                                               uncertainty="", context=[cue])))

    def test_visible_title_is_never_a_result_and_unused_spans_are_invisible(self):
        state = state_for(BOTH, "Dawn sparkle was 51%.")
        state.answer[0]["spans"] = ["loom#a0", "loom#t"]
        native, sent = self.prepare(state)
        s = aliases(native)
        self.assertNotIn(b"51%", sent)
        self.assertNotIn("loom#a1", native[1].values())
        self.rejected(state, reply(simple(result=s["loom#t"], kind="single", arm="",
                                          endpoint="ribbon", estimate="64%")))
        self.rejected(state, reply(simple(result=s["loom#a0"], estimate="51%")))
        self.rejected(state, reply(simple(result=s["loom#a0"], estimate="64%")))

    def test_different_reports_and_excluded_cards(self):
        state = state_for(BOTH)
        add_report(state, "mint", METHOD, CONTRAST)
        state.answer.insert(0, dict(text="Excluded lead.", spans=["loom#a0", "mint#a0"]))
        native, sent = self.prepare(state)
        self.assertEqual(native[2], [1])
        self.assertNotIn(b"Excluded lead", sent)
        s = aliases(native)
        valid = observation(result=s["loom#a0"])
        bad = contrast(result=s["mint#a1"])
        self.rejected(state, reply(bad))
        self.rejected(state, reply(dict(valid, time="", context=[
            dict(source=s["mint#a0"], role="time", quote=METHOD)])))
        mixed = reply(valid, bad)
        audit = validate(state, native, sent, mixed)
        self.assertEqual(1, len(audit["bindings"]))
        self.assertEqual([2], [item["row"] for item in audit["invalid"]])
        self.assertEqual(1, len(render(state, native, sent, mixed).data["proposals"]))
        rows = validate(state, native, sent, reply(valid, dict(bad, card="U2")))["bindings"]
        self.assertEqual([1, 1], [r["need"] for r in rows])
        self.assertNotIn("study", rows[0])

    def test_repeated_value_needs_unique_literal_window(self):
        line = "sparkle: Dawn 14%; Dusk 14%."
        state = state_for(line)
        native, sent = self.prepare(state)
        value = reply(simple(clause="Dawn 14%"), simple(clause="Dusk 14%", arm="Dusk"))
        rows = validate(state, native, sent, value)["bindings"]
        self.assertEqual([line.index("14%"), line.rindex("14%")], [r["at"][0] for r in rows])
        for bad in ("", "14%", line, "Dawn 14%; Dusk", "Dawn 14% "):
            self.rejected(state, reply(simple(clause=bad)))
        self.rejected(state_for("Dawn sparkle 14% or 14%."),
                      reply(simple(clause="Dawn sparkle 14% or 14%")))
        self.rejected(state_for("sparkle: Dawn 14%; Dawn 14%."), reply(simple(clause="Dawn 14%")))
        self.rejected(state, reply(simple(clause="14%.", kind="single", arm="")))
        self.rejected(state_for("sparkle: Dawn 14%; Dawn 14%."), reply(simple(clause="Dawn 14%.")))
        self.rejected(state, reply(*([value["observations"][0]] * 2)))

    def test_whole_numbers_and_literal_bounds(self):
        for printed, wrong in (("14%", "4%"), ("14%", "14"), ("14.2", "14"), ("−14", "14"),
                               ("-14", "14"), ("<14", "14"), ("14/30", "14"), ("2e-4", "4"),
                               ("1,400", "400"), ("14%", "31%"), ("14%", "92%"),
                               ("14%", "64%"), ("14%", "2042"), ("14%", "99")):
            with self.subTest(printed=printed, wrong=wrong):
                self.rejected(state_for(f"Dawn sparkle was {printed}."), reply(simple(estimate=wrong)))
        self.rejected(state_for("Dawn sparkle 14.2."), reply(simple(estimate="14", clause="Dawn sparkle 14")))
        self.rejected(state_for("Dawn sparkle 14%."), reply(simple(estimate="14%", arm="awn")))

    def test_population_analysis_time_and_uncertainty_do_not_transfer(self):
        state = state_for(BOTH)
        for change in (dict(time="day 8"), dict(population="mist looms"), dict(arm="Dusk"),
                       dict(analysis="raw analysis"), dict(uncertainty="CI 6–9%"),
                       dict(estimate="7%"), dict(time="day 99"), dict(population="all looms"),
                       dict(analysis="imaginary"), dict(time=""), dict(clause=BOTH, time="day 8")):
            with self.subTest(change=change):
                self.rejected(state, reply(observation(**change)))

    def test_verbatim_qualitative_single(self):
        state = state_for("Overall sparkle remained steady.")
        native, sent = self.prepare(state)
        row = simple(arm="", kind="single", estimate="remained steady")
        audit = validate(state, native, sent, reply(row))
        self.assertEqual("single", audit["bindings"][0]["kind"])
        self.assertIn("uncertainty", audit["missing"]["fields"][1])
        self.rejected(state, reply(dict(row, estimate="rose")))

    def test_closed_schema_need_table_and_bad_types(self):
        state = state_for(BOTH)
        for value in (
            None, [], {}, dict(reply(observation()), independent=True),
            reply(dict(observation(), bias="low")), reply(dict(observation(), checked=True)),
            reply({k: v for k, v in observation().items() if k != "analysis"}),
            reply(observation(need=True)), reply(observation(need=1.0)), reply(observation(need=0)),
            reply(observation(need=2)), reply(observation(need=9)), reply(observation(clause="a"*281)),
            reply(observation(result="S0")), reply(observation(estimate="")),
            reply(observation(context=None)), reply(observation(), needs=[]),
            reply(observation(), needs=[dict(NEED, endpoint="invented")]),
            reply(observation(), needs=[dict(NEED, conditions=["invented"])]),
            reply(observation(), needs=[NEED, NEED]), reply(*([observation()] * 17)),
        ):
            with self.subTest(value=value):
                self.rejected(state, value)

    def test_exact_request_tampering_and_revalidation(self):
        state = typed_state()
        native, sent = self.prepare(state)
        value = reply(observation(result=aliases(native)["loom#a0"]))
        audit = validate(state, native, sent, value)
        audit["bindings"][0]["estimate"] = "fake"
        self.assertNotIn(b"fake", render(state, native, sent, value).wire)
        self.rejected(state, audit)
        changed = offer(state, native)
        changed.data["cards"][0]["text"] = "fake"
        self.assertEqual(sent, offer(state, native).wire)
        for raw in (changed.wire, sent + b" ", bytearray(sent), None):
            self.assertFalse(validate(state, native, raw, value)["bindings"])
            self.assertEqual(baseline(native), render(state, native, raw, value).wire)
        state.events.clear()
        self.assertFalse(validate(state, native, sent, value)["bindings"])
        self.assertEqual(baseline(native), render(state, native, sent, value).wire)
        for change in ("path", "alias", "order", "excluded"):
            stale = deepcopy(native)
            if change == "path":
                stale[0]["cards"][0]["source_ids"].reverse()
            if change == "alias":
                stale[1]["S1"] = "non-native"
            if change == "order":
                stale[1]["S1"] = stale[1].pop("S1")
            if change == "excluded":
                stale[2].append(2)
            self.assertIsNone(offer(state, stale))
            self.assertFalse(validate(state, stale, sent, value)["bindings"])
            self.assertIsNone(render(state, stale, sent, value))

    def test_no_op_and_pre_writer_boundary(self):
        state = state_for(BOTH)
        native, sent = self.prepare(state)
        for value in (reply(), reply(needs=[])):
            audit = validate(state, native, sent, value)
            self.assertEqual("abstain", audit["reason"])
            self.assertFalse(audit["invalid"])
            self.assertEqual(baseline(native), render(state, native, sent, value).wire)
        self.assertEqual(baseline(native), render(state, native).wire)
        state.events.append(dict(stage="full_writer_write"))
        self.assertIsNone(offer(state, native))
        self.assertIsNone(render(state, native, sent, reply(observation())))
        state = state_for(BOTH)
        state.answer[0]["spans"] = ["loom#t"]
        native = full_writer.project(state)
        self.assertIsNone(offer(state, native))
        self.assertEqual(baseline(native), render(state, native).wire)
        state.answer.clear()
        native = full_writer.project(state)
        self.assertIsNone(offer(state, native))
        self.assertIsNone(render(state, native))

    def test_wire_contract_and_budget_on_ten_cards(self):
        state = state_for(BOTH)
        for i in range(9):
            add_report(state, f"ribbon{i}", BOTH)
        native, sent = self.prepare(state)
        request = offer(state, native)
        self.assertEqual(sent, wc.wire("local", *request))
        obj = json.loads(sent)
        self.assertEqual((wc.GPT, 0, 0, 3072),
                         tuple(obj[k] for k in ("model", "temperature", "seed", "max_tokens")))
        value = reply(*(observation(card=c["id"], result=c["source_ids"][0]) for c in native[0]["cards"]))
        w1 = render(state, native, sent, value)
        self.assertEqual(len(w1.data["proposals"]), 10)
        for wire in (sent, w1.wire):
            self.assertLessEqual(len(wire) + json.loads(wire)["max_tokens"] + 1024, 32768)
        # Approach the local budget from below. The unmodified W1 still fits,
        # but adding all ten proposals would exceed its own cap.
        state.question += "x" * (32768 - 3072 - 1024 - len(sent))
        large, raw = self.prepare(state)
        self.assertEqual(len(raw) + wc.CAP["local"] + 1024, 32768)
        self.assertLessEqual(len(baseline(large)) + wc.CAP["write"] + 1024, 32768)
        self.assertEqual(validate(state, large, raw, value)["reason"], "writer_budget")
        self.assertEqual(render(state, large, raw, value).wire, baseline(large))
        state.question += "x"
        self.assertIsNone(offer(state, full_writer.project(state)))
        state.question = QUESTION
        add_report(state, "extra", BOTH)
        native = full_writer.project(state)
        self.assertIsNone(offer(state, native))
        self.assertEqual(baseline(native), render(state, native, sent, value).wire)
        state = state_for(BOTH, question=QUESTION + "λ" * 16000)
        self.assertIsNone(offer(state, full_writer.project(state)))


if __name__ == "__main__":
    unittest.main()
