"""Neutral, scripted rechecks only. Run directly under python3 -IBS."""
import copy
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

# No index or third-party dependencies. Neither retrieval nor a real client is used.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.modules["tantivy"] = ModuleType("tantivy")

from medharness import reconsider as rc, result_direction as rd, result_selection as rs
from medharness.pipeline import State


def sentence(first="Copper", second="Silver", endpoint="output", value="0.82"):
    return f"The {endpoint} ratio for {first} versus {second} was {value}."


def fixture(claim=None, results=None, context=None, reason="Arm order reversed. PRIVATE"):
    results = results or [sentence()]
    context = context or ["The devices were tested indoors."]
    s = State("toy", "Report the output ratio. What was the setting?")
    s.docs["paper"] = dict(title="Device measurements")
    for n, value in enumerate(results + context + [s.docs["paper"]["title"]]):
        view = "title" if n == len(results + context) else "abstract"
        sid = f"line{n}"
        s.spans[sid] = dict(id=sid, key="paper", view=view, text=value)
    ids = list(s.spans)
    s.answer = [dict(text=context[0], spans=[ids[len(results)]])]
    s.evidence = list(s.answer[0]["spans"])
    row = dict(text=claim or sentence(), spans=ids[:-1])
    s.events = [
        dict(stage="study_map", key="paper", sources=ids),
        dict(stage="study_check", key="paper", candidate=copy.deepcopy(row), accepted=True,
             result_ids=ids[:len(results)], response=dict(supported=True, reason="OLD ANSWER")),
        dict(stage="scope_pool", eligible=["pick"], candidates={"pick": row}),
        dict(stage="scope_revision", response=dict(violations=[dict(id="pick", reason=reason)])),
        dict(stage="scope_appeal", response=dict(violations=[dict(id="pick", reason="Wrong subset")])),
        dict(stage="scope_merge"),
    ]
    cfg = dict(reconsider=dict(mode="check", confirm=True, result_direction=True), verifier={},
               study_binding=dict(question_conditioned=True), focus=dict(max_sentences=3))
    return cfg, s, dict(row, spans=ids)


def witness(quote=None, line=1, first="Copper", second="Silver"):
    fields = dict(endpoint="output", measure="ratio", estimate="0.82", numerator=first,
                  reference=second, basis="ordered", single_result=True)
    return dict(source=dict(fields, line=line, quote=quote or f"{first} versus {second}"),
                candidate=dict(fields, quote=f"{first} versus {second}"),
                same_observation=True, orientation="match", supported=True, reason="")


VALUES = "For output, the rates were 10 in Group Y and 14 in Group X"
REPORT = VALUES + "; the rate was higher in Group X than in Group Y (rate ratio, 1.4; interval 1.1 to 1.7)."


def reference_case(ref):
    claim = VALUES + f" (rate ratio, 1.4; interval 1.1 to 1.7; {ref} as reference)."
    common = dict(endpoint="output", measure="rate ratio", estimate="1.4", single_result=True)
    out = dict(source=dict(common, line=1, quote="higher in Group X than in Group Y", basis="directional",
                           numerator="Group X", reference="Group Y"),
               candidate=dict(common, quote=f"{ref} as reference", numerator="", reference=ref, basis="reference"),
               same_observation=True,
               orientation="match", supported=True, reason="")
    return fixture(claim, [REPORT]), out


TALLY = "10 in Group Y, 14 in Group X"
COMPARISON = "higher in Group X than in Group Y"
RICH = ("The recorded outcome was output. At dusk, the counters logged " + TALLY +
        "; the probability was 40% " + COMPARISON + " (rate ratio, 1.4; interval, 1.1 to 1.7).")


def rich_case(ref):
    claim = (f"The counters logged {TALLY}; rate ratio 1.4 (interval, 1.1 to 1.7) "
             f"for output, with {ref} as reference.")
    _, out = reference_case(ref)
    return fixture(claim, [RICH]), out


def request(f):
    cfg, s, row = f
    return rc.source_request(cfg, s, row, check_id="pick")


def verdict(f, out):
    return rd.validate(request(f)[1], out)


def replay(f, out, *, line=1, decision="add", compatible=True, finish="stop"):
    cfg, s, _ = f
    calls = []
    replies = iter([out, dict(reason="", request=1, line=line), dict(decision=decision, reason=""),
                    dict(compatible=compatible, reason="")])

    def chat(messages, schema, max_tokens):
        calls.append((messages, schema, max_tokens))
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply, dict(finish=finish if len(calls) == 1 else "stop")

    stub = SimpleNamespace(chat=chat)
    with patch.object(rc, "LLM", return_value=stub):
        rc.run(SimpleNamespace(cfg=cfg, llm=stub), s)
    return calls


class DirectionTest(unittest.TestCase):
    def test_reference_only_counterfactual(self):
        good, yes = reference_case("Group Y")
        inverse, no = reference_case("Group X")
        self.assertEqual(request(good)[1]["evidence"], request(inverse)[1]["evidence"])
        self.assertEqual(verdict(good, yes), "match")
        self.assertEqual(verdict(inverse, no), "contradiction")
        self.assertEqual(verdict(inverse, yes), "unresolved")  # label occurs, but only in the listing
        self.assertEqual(len(replay(good, yes)), 4)
        self.assertEqual(good[1].answer[-1], good[2])
        old = copy.deepcopy((inverse[1].answer, inverse[1].evidence))
        self.assertEqual(len(replay(inverse, no)), 2)
        self.assertEqual((inverse[1].answer, inverse[1].evidence), old)

    def test_tallied_endpoint_pair_and_competing_events(self):
        source = ('Among 30 in the Cedar group and 34 in the Maple group, '
                  '12 events of interruption or loss occurred; the rate was 20% higher '
                  'in the Cedar group than in the Maple group (rate ratio, 1.2; interval 1.1 to 1.3).')
        fields = dict(endpoint='interruption or loss', measure='rate ratio', estimate='1.2', single_result=True)
        for arm, expected in [('Maple group', 'match'), ('Cedar group', 'contradiction')]:
            claim = ('The Cedar group and the Maple group had a rate ratio of 1.2 '
                     f'(interval, 1.1 to 1.3) for interruption or loss with the {arm} as the reference.')
            response = dict(source=dict(fields, basis='directional', line=1,
                                        quote='higher in the Cedar group than in the Maple group',
                                        numerator='Cedar group', reference='Maple group'),
                            candidate=dict(fields, basis='reference', numerator='', reference=arm,
                                           quote=arm+' as the reference'),
                            supported=True, reason='', same_observation=True, orientation='match')
            for term in ('occurred', 'were observed', 'were recorded', 'were reported'):
                self.assertEqual(verdict(fixture(claim, [source.replace('occurred', term)]), response), expected)
            for term in ('occurred in a subset', 'occurred; failures increased', 'did not occur',
                         'occurred; the other endpoint', 'occurred among night shifts'):
                self.assertEqual(verdict(fixture(claim, [source.replace('occurred', term)]), response), 'unresolved')
            self.assertEqual(verdict(fixture(claim, [source.replace('events of', 'counts for')]), response), 'unresolved')
            f = fixture(claim, [source]); self.assertEqual(len(replay(f, response)), 4 if expected == 'match' else 2)

    def test_rich_reference_pair_native(self):
        for ref, expected in [("Group Y", "match"), ("Group X", "contradiction")]:
            f, out = rich_case(ref)
            self.assertTrue(out["supported"])
            self.assertEqual(out["orientation"], "match")
            old = copy.deepcopy((f[1].answer, f[1].evidence))
            calls = replay(f, out)
            self.assertEqual(calls[0][2], 1536)
            self.assertEqual(json.loads(calls[0][0][1]["content"]), request(f)[1])
            event, = [e for e in f[1].events if e["stage"] == "reconsider_verdict"]
            self.assertEqual(event["orientation"], expected)
            if expected == "match":
                self.assertEqual(len(calls), 4)
                self.assertEqual(event["orientation_span"], "line0")
                self.assertEqual(f[1].answer[-1], f[2])
            else:
                self.assertEqual(len(calls), 2)
                self.assertEqual((f[1].answer, f[1].evidence), old)

    def test_duplicate_mentions_do_not_prove_roles(self):
        for side, edits in [
                ("source", dict(quote=TALLY)),
                ("source", dict(numerator="Group Y", reference="Group X")),
                ("candidate", dict(quote="10 in Group Y", reference="Group Y")),
                ("candidate", dict(quote=TALLY, reference="Group Y")),
                ("candidate", dict(quote="Group Y as reference", reference="Group Y"))]:
            f, out = rich_case("Group X")
            out[side].update(edits)
            self.assertEqual(len(replay(f, out)), 2)
            self.assertEqual(f[1].events[-1]["orientation"], "unresolved")
            self.assertFalse(f[1].events[-1]["accept"])
        f, out = rich_case("Group Y")
        wrong = copy.deepcopy(out)
        wrong["candidate"]["quote"] = "Group Y, reference"
        claim = "The output rate ratio was 1.4, with Group Y, reference: Group X."
        self.assertEqual(verdict(fixture(claim, [RICH]), wrong), "unresolved")
        for value in [None, 1, False]:
            self.assertEqual(verdict(f, dict(out, same_observation=value)), "unresolved")
        del out["same_observation"]
        self.assertEqual(verdict(f, out), "unresolved")

    def test_observation_link_and_local_estimate(self):
        good, out = rich_case("Group Y")
        for text in [RICH.replace("40%", "not 40%"), RICH.replace("probability", "delay"),
                     RICH.replace("probability", "probability of delay"),
                     RICH.replace("At dusk", "For delay, at dusk"),
                     RICH.replace("1.4;", "1.5;"), RICH.replace("1.4;", "1.5; secondary value 1.4;"),
                     RICH + " The delay ratio was 1.4.", RICH.replace(COMPARISON, TALLY)]:
            self.assertEqual(verdict(fixture(good[2]["text"], [text]), out), "unresolved", text)
        for claim in [good[2]["text"].replace("for output", "for delay, unrelated to output"),
                      good[2]["text"].replace("with Group", "not with Group"),
                      good[2]["text"].replace("Group X", "Group Z")]:
            self.assertEqual(verdict(fixture(claim, [RICH]), out), "unresolved", claim)
        for claim in ["The output rate ratio for Group Z was 1.4, with Group Y as reference.",
                      "The output rate ratio was 1.4; for delay, with Group Y as reference.",
                      "The output rate ratio was 1.4 for Group Y, with Group Y as reference."]:
            self.assertEqual(verdict(fixture(claim, [RICH]), out), "unresolved", claim)

    def test_same_number_different_endpoint(self):
        good, out = rich_case("Group Y")
        other = RICH.replace("output", "delay")
        f = fixture(good[2]["text"], [other, RICH])
        self.assertEqual(verdict(f, out), "unresolved")
        out["source"]["endpoint"] = "delay"
        self.assertEqual(verdict(f, out), "unresolved")
        out["source"].update(line=2, endpoint="output")
        self.assertEqual(verdict(f, out), "match")
        self.assertEqual(len(replay(copy.deepcopy(f), out, line=1)), 2)
        self.assertEqual(len(replay(f, out, line=2)), 4)
        self.assertEqual(f[1].events[-2]["orientation_span"], "line1")

    def test_explicit_aliases_only(self):
        context = ["The two finishes were Copper (C) and Silver (S)."]
        for a, b, expected in [("C", "S", "match"), ("S", "C", "contradiction")]:
            out = witness()
            out["candidate"] = witness(first=a, second=b)["candidate"]
            claim = sentence(a, b)
            self.assertEqual(verdict(fixture(claim, context=context), out), expected)
            self.assertEqual(verdict(fixture(claim), out), "unresolved")
            conflict = context + ["A third finish was Carbon (C)."]
            self.assertEqual(verdict(fixture(claim, context=conflict), out), "unresolved")

    def test_values_order_is_irrelevant(self):
        for listing in ["For output, 14 in Group X and 10 in Group Y", "The endpoint was output"]:
            good, out = reference_case("Group Y")
            report = REPORT.replace(VALUES, listing)
            self.assertEqual(verdict(fixture(good[2]["text"], [report]), out), "match")

    def test_reference_without_repeating_other_arm(self):
        _, out = reference_case("Group Y")
        for claim in ["The output rate ratio was 1.4 with Group Y as the reference.",
                      "The output rate ratio 1.4 (reference: Group Y).",
                      VALUES + "; rate ratio 1.4, using Group Y as reference."]:
            out["candidate"]["quote"] = ("reference: Group Y" if "reference:" in claim else
                                         claim[claim.rindex("Group Y"):].rstrip("."))
            self.assertEqual(verdict(fixture(claim, [REPORT]), out), "match", claim)

    def test_forged_fields_on_repeated_mentions(self):
        for side, edits in [
                ("source", dict(numerator="Group Y", reference="Group X")),
                ("source", dict(quote=REPORT.split(";", 1)[0])),
                ("source", dict(estimate="1.7")),
                ("source", dict(basis="ordered")),
                ("source", dict(single_result=False)),
                ("candidate", dict(numerator="Group X")),
                ("candidate", dict(single_result=False)),
                ("candidate", dict(reference="Group X")),
                ("candidate", dict(basis="ordered"))]:
            f, out = reference_case("Group Y")
            out[side].update(edits)
            self.assertEqual(verdict(f, out), "unresolved", edits)
        f, out = reference_case("Group Y")
        out["source"].update(numerator="X", reference="Y")
        out["candidate"].update(reference="Y")
        self.assertEqual(verdict(f, out), "unresolved")
        f, out = reference_case("Group Y")
        out["source"].update(numerator="Group Y", reference="Group X")
        out["candidate"].update(reference="Group X")
        self.assertEqual(verdict(f, out), "unresolved")

    def test_negation_and_distinct_observations(self):
        for report in [REPORT.replace("was higher", "was not higher"),
                       REPORT.replace("the rate was", "the delay was"),
                       REPORT.replace("the rate was", "for delay the rate was"),
                       REPORT.replace("Group X than", "Group X extended than"),
                       REPORT.replace("Group Y (rate", "Group Y alone (rate"),
                       REPORT.replace("the rate was", "the delay fell; the rate was"),
                       REPORT.replace("the rate was", "the rate was lower in Group Y than Group X; the rate was"),
                       REPORT.replace(" (rate ratio", "; delay (rate ratio")]:
            good, out = reference_case("Group Y")
            f = fixture(good[2]["text"], [report])
            self.assertEqual(verdict(f, out), "unresolved")
            out["source"]["quote"] = report[report.rindex("higher"):report.index(" (rate ratio")]
            self.assertEqual(verdict(f, out), "unresolved", report)
        good, out = reference_case("Group Y")
        for claim in [good[2]["text"].replace("Group Y as", "Group Y extended as"),
                      good[2]["text"].replace("Group Y as", "not Group Y as"),
                      good[2]["text"].replace(" (rate ratio", "; delay (rate ratio"),
                      good[2]["text"].replace("Group X", "Group Z")]:
            self.assertEqual(verdict(fixture(claim, [REPORT]), out), "unresolved", claim)

    def test_conflicting_alias_definitions(self):
        f = fixture(sentence("C", "S"), [sentence("C", "S")],
                    ["Copper (C) and Silver (S) were tested.", "Carbon (C) was also measured."])
        self.assertEqual(verdict(f, witness(first="C", second="S")), "unresolved")

    def test_ordered_and_directional_routing(self):
        for claim in [REPORT, "The output ratio for Copper vs. Silver was 0.82.",
                      "The output ratio was 0.82 for Silver relative to Copper.",
                      "The output ratio was 0.82 (reference: Silver)."]:
            self.assertIn("result_lines", request(fixture(claim))[1])
        f, out = reference_case("Group Y")
        out["candidate"] = {k: v for k, v in out["source"].items() if k != "line"}
        self.assertEqual(verdict(fixture(REPORT, [REPORT]), out), "match")

    def test_neutral_listing_uses_original_call(self):
        for claim in [VALUES + " (rate ratio, 1.4; interval 1.1 to 1.7).",
                      f"{TALLY}; rate ratio 1.4 (interval, 1.1 to 1.7) for output.",
                      "Output was 14 vs 10 in Group X vs Group Y (rate ratio 1.4).",
                      "Output was 14 in Group X compared with 10 in Group Y (rate ratio 1.4).",
                      "Group X versus Group Y: output rate ratio 1.4.",
                      "The output rate ratio was 1.4."]:
            f = fixture(claim, [REPORT])
            off = copy.deepcopy(f)
            off[0]["reconsider"]["result_direction"] = False
            self.assertEqual(request(f), request(off))
            self.assertEqual(replay(f, dict(supported=True, reason="")),
                             replay(off, dict(supported=True, reason="")))

    def test_payload_and_schema(self):
        f = fixture()
        before = copy.deepcopy(f)
        system, data, schema, limit = request(f)
        self.assertEqual(before, f)
        self.assertEqual(list(data), ["evidence", "result_lines", "claim"])
        self.assertEqual(data["result_lines"], [1])
        self.assertEqual(data["evidence"], rc.cited(f[1], f[2]))
        self.assertTrue(system.startswith(rc.study_binding._VERIFY))
        self.assertEqual(limit, 1536)
        self.assertEqual(schema["required"], ["source", "candidate", "same_observation",
                                              "orientation", "supported", "reason"])
        self.assertEqual(rc.report_reader._CHECK_SCHEMA["required"], ["supported", "reason"])
        for side in ("source", "candidate"):
            self.assertEqual(set(schema["properties"][side]["required"]), set(witness()[side]))
        for private in ("PRIVATE", "Wrong subset", "OLD ANSWER", f[1].question):
            self.assertNotIn(private, json.dumps(request(f)))
        self.assertEqual(request(f), request(fixture(reason="Reference arm not reversed")))
        self.assertEqual(rc.with_title(f[1], f[1].events[2]["candidates"]["pick"]), f[2])

    def test_reader_limits_and_serialization(self):
        # Actual reader limits: 620 characters per proposal, four results and four
        # context IDs, 1600 per span and 7200 for the report including title.
        claim = "x" * (619 - len(sentence())) + " " + sentence()
        lines = [claim.ljust(1600)] + [("extra " + str(n)).ljust(1600) for n in range(3)]
        f = fixture(claim, lines, ["setting".ljust(800 - len("Device measurements"))])
        _, data, schema, _ = request(f)
        self.assertEqual(sum(map(len, data["evidence"])), 7200)
        self.assertEqual(data["result_lines"], [1, 2, 3, 4])
        self.assertEqual(json.loads(json.dumps(schema)), schema)
        self.assertEqual(verdict(f, witness()), "match")
        item = dict(text=claim, result=data["result_lines"], context=[5])
        spans = list(f[1].spans.values())
        self.assertIsNotNone(rc.report_reader.proposal(spans, item))
        self.assertIsNone(rc.report_reader.proposal(spans, dict(item, text=claim + "!")))
        self.assertIsNone(rc.report_reader.proposal(spans, dict(item, result=[1, 2, 3, 4, 5])))

    def test_valid_recovery_both_orders_and_double_negative(self):
        for a, b in [("Copper", "Silver"), ("Silver", "Copper")]:
            claim = sentence(a, b)
            f = fixture(claim, [claim], reason="It is not true that the ratio was not reversed")
            expected = request(f)
            calls = replay(f, witness(first=a, second=b))
            self.assertEqual(len(calls), 4)
            self.assertEqual(calls[0][0][0]["content"], expected[0])
            self.assertEqual(json.loads(calls[0][0][1]["content"]), expected[1])
            self.assertEqual(calls[0][1:], expected[2:])
            self.assertEqual(f[1].answer[-1], f[2])
            self.assertEqual(f[1].events[-2]["orientation_span"], "line0")
            self.assertEqual(f[1].events[-1]["stage"], "recheck_limits")

    def test_reversal_despite_match_and_generic_yes(self):
        for a, b in [("Copper", "Silver"), ("Silver", "Copper")]:
            f = fixture(sentence(b, a), [sentence(a, b)])
            old = copy.deepcopy((f[1].answer, f[1].evidence))
            out = witness(first=a, second=b)
            self.assertEqual(verdict(f, out), "unresolved")  # fabricated candidate roles
            out["candidate"].update(numerator=b, reference=a, quote=f"{b} versus {a}")
            self.assertEqual(verdict(f, out), "contradiction")
            self.assertEqual(len(replay(f, out)), 2)
            self.assertEqual((f[1].answer, f[1].evidence), old)
            self.assertFalse(f[1].events[-1]["accept"])

    def test_reference_first(self):
        for ref, num, expected in [("Silver", "Copper", "match"), ("Copper", "Silver", "contradiction")]:
            quote = f"With {ref} as the reference, the output ratio for {num} was 0.82."
            out = witness(quote)
            out["source"].update(numerator=num, reference=ref, basis="reference")
            self.assertEqual(verdict(fixture(results=[quote]), out), expected)
        for quote, expected in [
                ("The ratio for output was 0.82 for Copper relative to Silver.", "match"),
                ("The ratio for output was 0.82 for Copper relative to Silver plus Tin.", "unresolved"),
                ("With Silver as reference, the output ratio was 0.82 for Copper versus Tin.", "unresolved")]:
            self.assertEqual(verdict(fixture(results=[quote]), witness(quote)), expected)

    def test_roles_not_inferred(self):
        for q in ["Copper and Silver had medians of 7 and 8. The output ratio was 0.82.",
                  "Copper versus Silver: output ratio 0.82.",
                  "Copper was preferred to Silver. The output ratio was significant at 0.82.",
                  "The output ratio was 0.82.", "The output ratio for Copper was 0.82."]:
            f = fixture(results=[q], context=[sentence()])
            self.assertEqual(verdict(f, witness(q)), "unresolved")
            self.assertEqual(verdict(f, witness(line=2)), "unresolved")
            self.assertEqual(verdict(fixture(q), witness()), "unresolved")

    def test_multi_result_provenance(self):
        other = sentence("Silver", "Copper", "delay")
        f = fixture(results=[other, sentence()])
        wrong = witness(other)
        wrong["source"].update(endpoint="delay", numerator="Silver", reference="Copper")
        self.assertEqual(verdict(f, wrong), "unresolved")
        self.assertEqual(verdict(f, witness()), "unresolved")
        self.assertEqual(verdict(f, witness(line=2)), "match")
        self.assertEqual(len(replay(copy.deepcopy(f), witness(line=2), line=1)), 2)
        self.assertEqual(len(replay(f, witness(line=2), line=2)), 4)
        self.assertEqual(f[1].events[-2]["orientation_span"], "line1")
        self.assertEqual(verdict(fixture(sentence() + " " + other), witness()), "unresolved")

    def test_no_cropped_or_transferred_effect(self):
        for text in ["The output fell; the delay ratio for Copper versus Silver was 0.82.",
                     "The output fell but the delay ratio for Copper versus Silver was 0.82.",
                     "The output ratio for Copper versus Silver was 0.821.",
                     "The output ratio for Copper versus Silver was unknown. Delay was 0.82.",
                     "The output ratio for Copper versus Silver was missing, delay was 0.82.",
                     "The output risk ratio for Copper versus Silver was 0.82."]:
            self.assertEqual(verdict(fixture(results=[text]), witness(text)), "unresolved")
            self.assertEqual(verdict(fixture(text), witness()), "unresolved")
        self.assertEqual(verdict(fixture(results=["It is false that " + sentence()]), witness()),
                         "unresolved")
        self.assertEqual(verdict(fixture(results=[sentence(value="0.821")]),
                                 witness(sentence()[:-1])), "unresolved")
        multiple = sentence(endpoint="delay")[:-1] + "; " + sentence()
        self.assertEqual(verdict(fixture(results=[multiple]), witness()), "unresolved")
        self.assertEqual(verdict(fixture(results=[multiple]), witness(multiple)), "unresolved")

    def test_another_challenge_cannot_supply_the_cue(self):
        f = fixture(reason="Different setting")
        for e in f[1].events[3:5]:
            e["response"]["violations"].append(dict(id="other", reason="Reference arm reversed"))
        self.assertNotIn("result_lines", request(f)[1])
        for bad in [dict(error="incomplete"), dict(response={"violations": []})]:
            f = fixture()
            f[1].events[3].update(bad)
            self.assertNotIn("result_lines", request(f)[1])

    def test_alias_and_discrepancies(self):
        for name, value, claim in [("reference", "Gray", sentence(second="Gray")),
                                   ("endpoint", "delay", sentence(endpoint="delay")),
                                   ("estimate", "1.22", sentence(value="1.22")),
                                   ("measure", "risk ratio", sentence().replace("ratio", "risk ratio"))]:
            out = witness()
            out["candidate"][name] = value
            out["candidate"]["quote"] = claim
            self.assertEqual(verdict(fixture(claim), out), "unresolved")
        f = fixture(sentence("C", "S"), [sentence("C", "S")], ["Copper (C) and Silver (S) were tested."])
        self.assertEqual(verdict(f, witness(first="C", second="S")), "match")

    def test_result_split_and_history(self):
        f = fixture()
        events = f[1].events
        events[0]["stage"] = "report_read"
        events[1].update(stage="report_check", context_ids=["line1"])
        self.assertEqual(verdict(f, witness()), "match")
        events.insert(2, dict(events[1], result_ids=["line0", "line1"], context_ids=[]))
        self.assertEqual(verdict(f, witness()), "unresolved")
        for field, value in [("result_ids", []), ("result_ids", ["line1"]), ("accepted", False),
                             ("error", "failed"), ("flags", ["issue"]), ("key", "other")]:
            f = fixture()
            f[1].events[1][field] = value
            self.assertEqual(verdict(f, witness()), "unresolved")
        f = fixture()
        del f[1].events[0]
        self.assertEqual(verdict(f, witness()), "unresolved")
        f = fixture()
        f[1].spans["line0"]["view"] = "title"
        self.assertEqual(verdict(f, witness()), "unresolved")

    def test_malformed_truncated_and_failed_source(self):
        for field, value in [("line", True), ("line", 0), ("line", 3), ("line", -1),
                             ("quote", "invented"), ("quote", "   "), ("endpoint", ""),
                             ("estimate", "82"), ("numerator", "Cop"), ("single_result", 1)]:
            out = witness()
            out["source"][field] = value
            self.assertEqual(verdict(fixture(), out), "unresolved")
        for out in [None, {}, dict(supported=True, reason=""), dict(witness(), candidate=[]),
                    dict(witness(), orientation="unknown"), dict(witness(), supported=1),
                    dict(witness(), extra=True), RuntimeError("offline")]:
            self.assertEqual(len(replay(fixture(), out)), 2)
        self.assertEqual(len(replay(fixture(), witness(), finish="length")), 2)

    def test_other_gates(self):
        for out, options, count in [(dict(witness(), supported=False), {}, 2),
                                    (dict(witness(), orientation="contradiction"), {}, 2),
                                    (dict(witness(), orientation="unresolved"), {}, 2),
                                    (witness(), dict(line=0), 2),
                                    (witness(), dict(decision="duplicate"), 3),
                                    (witness(), dict(compatible=False), 4)]:
            f = fixture()
            old = copy.deepcopy((f[1].answer, f[1].evidence))
            self.assertEqual(len(replay(f, out, **options)), count)
            self.assertEqual((f[1].answer, f[1].evidence), old)
        with patch.object(rc.report_reader, "guard", return_value=["issue"]):
            self.assertEqual(len(replay(fixture(), witness())), 2)

    def test_off_path_exact_requests(self):
        def original(f):
            _, s, row = f
            return (rc.study_binding._VERIFY, dict(claim=row["text"], evidence=rc.cited(s, row)),
                    rc.report_reader._CHECK_SCHEMA, 1536)

        f = fixture()
        self.assertEqual(rc.source_request(*f), original(f))  # WRITE and other verify callers
        for flag in [False, "true", 1, None]:
            f = fixture()
            f[0]["reconsider"]["result_direction"] = flag
            self.assertEqual(request(f), original(f))
            self.assertEqual(json.dumps(request(f), ensure_ascii=False).encode(),
                             json.dumps(original(f), ensure_ascii=False).encode())
        f = fixture()
        f[0]["study_binding"]["question_conditioned"] = False
        self.assertEqual(request(f), original(f))
        for f in [fixture(reason="Wrong time"), fixture("The machine was painted green.")]:
            self.assertEqual(request(f), original(f))
        f = fixture()
        f[1].events[4]["response"]["violations"][0]["id"] = "other"
        self.assertEqual(request(f), original(f))
        f[1].events.append(dict(f[1].events[2]))
        self.assertEqual(request(f), original(f))

    def test_call_equivalence(self):
        for reason in ["Wrong time", "Reversed arms"]:
            baseline = fixture(reason=reason)
            variant = copy.deepcopy(baseline)
            del baseline[0]["reconsider"]["result_direction"]
            if reason == "Reversed arms":
                variant[0]["reconsider"]["result_direction"] = False
            generic = dict(supported=True, reason="")
            self.assertEqual(replay(baseline, generic), replay(variant, generic))
            self.assertEqual(baseline[1].answer, variant[1].answer)
            self.assertEqual(baseline[1].evidence, variant[1].evidence)
            self.assertNotIn("orientation", variant[1].events[-2])
        baseline, variant = fixture(), fixture()
        del baseline[0]["reconsider"]["result_direction"]
        old_calls = replay(baseline, generic)
        new_calls = replay(variant, witness())
        self.assertEqual(old_calls[1:], new_calls[1:])
        self.assertEqual(baseline[1].answer, variant[1].answer)
        self.assertEqual(baseline[1].evidence, variant[1].evidence)

    def test_rewrite_unchanged(self):
        def run_write(enabled):
            cfg, s, _ = fixture()
            del s.events[4]
            cfg["reconsider"].update(mode="rule", result_direction=enabled)
            calls = []
            outputs = iter([dict(ids=["pick"]), dict(text=sentence()), dict(supported=True, reason=""),
                            dict(request=1, line=1, reason=""), dict(decision="add", reason=""),
                            dict(compatible=True, reason="")])

            def chat(messages, schema, max_tokens):
                calls.append((messages, schema, max_tokens))
                return next(outputs), dict(finish="stop")

            stub = SimpleNamespace(chat=chat)
            with patch.object(rc, "LLM", return_value=stub):
                rc.run(SimpleNamespace(cfg=cfg, llm=stub), s)
            self.assertEqual(len(calls), 6)
            self.assertEqual(calls[2][1], rc.report_reader._CHECK_SCHEMA)
            return calls, s.answer, s.evidence

        self.assertEqual(run_write(False), run_write(True))


def selected(f):
    f[0]["reconsider"]["result_selection"] = True
    return f


def pick(source_id="S1", claim_id="C1", **changes):
    return dict(dict(source_id=source_id, claim_id=claim_id, same_observation=True,
                     orientation="match", supported=True, reason=""), **changes)


EVENTS = ("Among 30 in the Cedar group and 34 in the Maple group, "
          "12 events of interruption or loss occurred; the rate was 20% higher "
          "in the Cedar group than in the Maple group (rate ratio, 1.2; 95% CI, 1.1–1.3).")
LATE = ("The Cedar group and the Maple group had a rate ratio of 1.2 "
        "(95% CI, 1.1–1.3) for interruption or loss with the Maple group as the reference.")


class SelectionTest(unittest.TestCase):
    def test_reference_only_with_local_interval_and_following_summary(self):
        source = EVENTS.replace('Among', 'RESULTS: Among').replace('interruption or loss', 'power interruption or loss').replace('1.1–1.3).', '1.1 to 1.3; P<0.01); median runtime was 20 and 30 days.')
        for label, expected in [('Maple', 'match'), ('Cedar', 'contradiction')]:
            text = LATE.replace('Cedar group and the Maple group', 'Cedar arm and the Maple arm').replace('with the Maple', 'with the '+label)
            data = request(selected(fixture(text, [source])))[1]
            self.assertEqual(data['source_options']['S1']['endpoint_context'][2], 'power interruption or loss')
            self.assertEqual(data['claim_options']['C1']['endpoint_context'][2], 'interruption or loss')
            for vote in [pick(), pick(endpoint_equivalent=False), pick(endpoint_equivalent=1),
                         pick(endpoint_equivalent=True, same_observation=False)]:
                self.assertEqual(rs.validate(data, vote), 'unresolved')
            self.assertEqual(rs.validate(data, pick(endpoint_equivalent=True)), expected)
            for different in ['severe interruption or loss', 'interruption or delay', 'interruption and loss', 'interruption']:
                changed = source.replace('power interruption or loss', different)
                modified = request(selected(fixture(text, [changed])))[1]
                self.assertEqual(rs.validate(modified, pick(endpoint_equivalent=True)), 'unresolved')
            for bad in [source.replace('P<0.01', 'for delays'), source.replace('20 and 30 days', 'a rate ratio of 1.2'),
                        source.replace('Maple group,', 'Elm group,'), source.replace('occurred;', 'occurred; losses were high;')]:
                d = request(selected(fixture(text, [bad])))[1]
                self.assertEqual(rs.validate(d, pick(endpoint_equivalent=True)), 'unresolved')

    def test_independent_windows_and_schema(self):
        f = selected(fixture(LATE, [EVENTS]))
        before = copy.deepcopy(f)
        system, data, schema, cap = request(f)
        self.assertEqual(f, before)
        self.assertEqual(cap, 1536)
        self.assertTrue(system.startswith(rc.study_binding._VERIFY))
        self.assertEqual(data["evidence"], rc.cited(f[1], f[2]))
        self.assertEqual(data["claim"], LATE)
        self.assertEqual(schema["required"], list(pick()))
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(schema["properties"]["source_id"]["enum"], ["S1", "none"])
        self.assertEqual(schema["properties"]["claim_id"]["enum"], ["C1", "none"])
        for private in ("OLD ANSWER", "PRIVATE", "Wrong subset", f[1].question):
            self.assertNotIn(private, json.dumps(request(f)))
        for text, option, phrase in [
                (EVENTS, data["source_options"]["S1"], "higher in the Cedar group than in the Maple group"),
                (LATE, data["claim_options"]["C1"], "the Maple group as the reference")]:
            self.assertEqual(option["role"][2], phrase)
            self.assertEqual(option["endpoint_context"][2], "interruption or loss")
            self.assertEqual(option["estimate"][2], "1.2")
            self.assertEqual(option["measure"][2], "rate ratio")
            for field in ("role", "endpoint_context", "measure", "estimate"):
                start, end, fragment = option[field]
                self.assertEqual(text[start:end], fragment)
        for change in [LATE.replace("with the Maple", "with the Cedar"), sentence()]:
            other = request(selected(fixture(change, [EVENTS])))[1]
            self.assertEqual(data["source_options"], other["source_options"])
        other = request(selected(fixture(LATE, [REPORT])))[1]
        self.assertEqual(data["claim_options"], other["claim_options"])
        self.assertEqual(request(f), request(selected(fixture(LATE, [EVENTS], reason="Not reversed"))))

    def test_native_pairs(self):
        for good, inverse in [
                (fixture(LATE, [EVENTS]), fixture(LATE.replace("with the Maple", "with the Cedar"), [EVENTS])),
                (reference_case("Group Y")[0], reference_case("Group X")[0]),
                (rich_case("Group Y")[0], rich_case("Group X")[0]),
                (fixture(), fixture(sentence("Silver", "Copper")))]:
            for f, expected in [(good, "match"), (inverse, "contradiction")]:
                selected(f)
                args = request(f)
                old = copy.deepcopy((f[1].answer, f[1].evidence))
                calls = replay(f, pick())
                self.assertEqual(calls[0][0][0]["content"], args[0])
                self.assertEqual(json.loads(calls[0][0][1]["content"]), args[1])
                self.assertEqual(calls[0][1:], args[2:])
                event, = [e for e in f[1].events if e["stage"] == "reconsider_verdict"]
                self.assertEqual(event["orientation"], expected)
                if expected == "match":
                    self.assertEqual(len(calls), 4)
                    self.assertEqual(event["orientation_span"], "line0")
                    self.assertEqual(f[1].answer[-1], f[2])
                else:
                    self.assertEqual(len(calls), 2)
                    self.assertEqual((f[1].answer, f[1].evidence), old)

    def test_local_roles_ignore_listing_order(self):
        for predicate in ("occurred", "were reported", "were recorded", "were observed"):
            source = EVENTS.replace("occurred", predicate).replace("events of", "events of the")
            source = source.replace("30 in the Cedar group and 34 in the Maple group",
                                    "34 in the Maple group and 30 in the Cedar group")
            for claim in [LATE, LATE.replace("the ", ""), LATE.replace("as the", "as")]:
                f = selected(fixture(claim, [source]))
                self.assertEqual(rs.validate(request(f)[1], pick()), "match")
        claim = "The output rate ratio was 1.4 with Group Y as the reference."
        self.assertEqual(rs.validate(request(selected(fixture(claim, [REPORT])))[1], pick()), "match")
        source = ("Among 60 units in Arm N and 40 units in Arm M, 7 episodes of downtime were observed; "
                  "the incidence was 10% lower for Arm M than for Arm N (risk ratio, 0.90).")
        for arm, expected in [("N", "match"), ("M", "contradiction")]:
            claim = f"The downtime risk ratio was 0.90, using Arm {arm} as reference."
            self.assertEqual(rs.validate(request(selected(fixture(claim, [source])))[1], pick()), expected)

    def test_unsafe_bindings_stay_on_selection(self):
        sources = [EVENTS.replace(a, b) for a, b in [
            ("occurred", "did not occur"), ("occurred", "occurred in a subset"),
            ("occurred", "occurred; the other endpoint"),
            ("the rate", "the rate of delay"), ("the rate", "the delay"),
            ("the rate", "the rate of risk"), ("the rate", "the rate in 3"),
            ("the rate", "the rate was 20%. It"),
            ("the rate", "the rate was lower in the Maple group than in the Cedar group; the rate"),
            ("the Maple group (", "the Maple group alone ("),
            ("Cedar group than", "Cedar group extended than"),
            ("interruption or loss", "loss"), ("1.2;", "1.25;"),
            ("rate ratio", "risk ratio"), ("30 in the Cedar", "30 in the Oak")]]
        sources += [EVENTS + " " + EVENTS, "The rate ratio was 1.2.",
                    "The Cedar group was preferred to the Maple group. The rate ratio was 1.2.",
                    "The medians were 30 and 34 in the Cedar group and Maple group (rate ratio 1.2)."]
        claims = [LATE.replace(a, b) for a, b in [
            ("with the Maple", "with the Pine"), ("with the Maple group", "with Maple"),
            ("with the Maple", "not with the Maple"), ("The Cedar", "The Pine"),
            ("Maple group as", "Maple group alone as"), ("with the Maple group", "with the group"),
            ("with the Maple group", "with"), ("as the reference", "as the reference or Cedar group"),
            ("for interruption or loss", "for loss"), ("for interruption", "for delay, for interruption"),
            ("for interruption", "for interruption or loss; for interruption"),
            ("1.2 ", "1.1 "), ("with the Maple", "with Cedar group as reference and the Maple")]]
        for source, claim in [(s, LATE) for s in sources] + [(EVENTS, c) for c in claims]:
            with self.subTest(source=source, claim=claim):
                f = selected(fixture(claim, [source]))
                payload = request(f)[1]
                self.assertIn("source_options", payload)
                self.assertEqual(rs.validate(payload, pick()), "unresolved")
                self.assertEqual(len(replay(f, pick())), 2)
                self.assertFalse(f[1].events[-1]["accept"])

    def test_no_implicit_or_incomplete_names(self):
        for arm in ["unknown", "the other", "Copper group", "Silver", "Group", "Copper or Tin"]:
            claim = "The output ratio was 0.82 with Silver as reference."
            f = selected(fixture(claim, [sentence(first=arm)]))
            self.assertEqual(rs.validate(request(f)[1], pick()), "unresolved", arm)
        context = ["Copper (C) and Silver (S) were tested.", "Carbon (C) was also measured."]
        f = selected(fixture(sentence("C", "S"), [sentence("C", "S")], context))
        self.assertEqual(rs.validate(request(f)[1], pick()), "unresolved")

    def test_result_only_and_scope_link(self):
        other = EVENTS.replace("interruption or loss", "delay")
        f = selected(fixture(LATE, [other, EVENTS], [EVENTS]))
        payload = request(f)[1]
        self.assertEqual(list(payload["source_options"]), ["S1", "S2"])
        for bad in ("S1", "S3", "S4", "C1", "none"):
            self.assertEqual(rs.validate(payload, pick(bad)), "unresolved")
        self.assertEqual(rs.validate(payload, pick("S2")), "match")
        self.assertEqual(len(replay(copy.deepcopy(f), pick("S2"), line=1)), 2)
        self.assertEqual(len(replay(f, pick("S2"), line=2)), 4)
        self.assertEqual(f[1].events[-2]["orientation_span"], "line1")
        duplicate = selected(fixture(LATE, [EVENTS, EVENTS]))
        self.assertEqual(rs.validate(request(duplicate)[1], pick()), "unresolved")
        for change in [dict(result_ids=[]), dict(result_ids=["line1"]), dict(accepted=False)]:
            f = selected(fixture(LATE, [EVENTS], [EVENTS]))
            f[1].events[1].update(change)
            self.assertEqual(request(f)[1]["source_options"], {})
            self.assertEqual(len(replay(f, dict(supported=True, reason=""))), 2)

    def test_tampering(self):
        f = selected(fixture(LATE, [EVENTS]))
        for field, value in [("line", 2), ("line", True), ("role", [0, 5, EVENTS[:5]]),
                             ("estimate", [0, 1, "1.2"]), ("measure", None)]:
            payload = request(f)[1]
            payload["source_options"]["S1"][field] = value
            self.assertEqual(rs.validate(payload, pick()), "unresolved")
        payload = request(f)[1]
        start = LATE.index("Maple group")
        payload["claim_options"]["C1"]["role"] = [start, start + 11, "Maple group"]
        self.assertEqual(rs.validate(payload, pick()), "unresolved")
        for value in [None, [], [True], [0], [2], [1, 1]]:
            self.assertEqual(rs.validate(dict(request(f)[1], result_lines=value), pick()), "unresolved")

    def test_explicit_semantics_and_other_gates(self):
        for out in [None, {}, witness(), pick(True), pick(1), pick([]), pick("S0"), pick("S1", "S1"),
                    pick(claim_id="none"), pick(reason=None), pick(quote=EVENTS), pick(supported=1),
                    pick(same_observation=1), pick(same_observation=False), pick(orientation="yes"),
                    pick(orientation="unresolved"), pick(orientation="contradiction"), pick(supported=False),
                    RuntimeError("offline")] + [{k: v for k, v in pick().items() if k != field} for field in pick()]:
            self.assertEqual(len(replay(selected(fixture()), out)), 2, out)
        for options, count in [(dict(finish="length"), 2), (dict(line=0), 2),
                               (dict(decision="duplicate"), 3), (dict(compatible=False), 4)]:
            f = selected(fixture())
            old = copy.deepcopy((f[1].answer, f[1].evidence))
            self.assertEqual(len(replay(f, pick(), **options)), count)
            self.assertEqual((f[1].answer, f[1].evidence), old)
        with patch.object(rc.report_reader, "guard", return_value=["issue"]):
            self.assertEqual(len(replay(selected(fixture()), pick())), 2)

    def test_size_and_off_path(self):
        lines = [sentence(endpoint="output" + str(i)).ljust(1600) for i in range(4)]
        f = selected(fixture(lines[0][:620], lines, ["setting".ljust(800 - len("Device measurements"))]))
        _, data, schema, cap = request(f)
        self.assertEqual(sum(map(len, data["evidence"])), 7200)
        self.assertEqual(len(data["claim"]), 620)
        self.assertEqual(len(data["source_options"]), 4)
        self.assertEqual(len(data["claim_options"]), 1)
        self.assertEqual(cap, 1536)
        self.assertEqual(json.loads(json.dumps(schema)), schema)
        padded = sentence().replace(" versus ", " " * 250 + "versus ")
        self.assertEqual(request(selected(fixture(results=[padded])))[1]["source_options"], {})
        for flag in (False, None, "true", 1):
            f = fixture()
            f[0]["reconsider"]["result_selection"] = flag
            self.assertEqual(request(f), request(fixture()))
            self.assertEqual(replay(f, witness()), replay(fixture(), witness()))
        plain = fixture()
        plain[0]["reconsider"]["result_direction"] = False
        off = fixture()
        off[0]["study_binding"]["question_conditioned"] = False
        for f in (plain, off, fixture(reason="Wrong time"), fixture("The output ratio was 0.82.")):
            variant = selected(copy.deepcopy(f))
            self.assertEqual(request(f), request(variant))
            self.assertEqual(replay(f, pick()), replay(variant, pick()))
        self.assertEqual(rc.source_request(*selected(fixture())), rc.source_request(*fixture()))
        self.assertEqual(replay(selected(fixture()), pick())[1:], replay(fixture(), witness())[1:])


if __name__ == "__main__":
    unittest.main()
