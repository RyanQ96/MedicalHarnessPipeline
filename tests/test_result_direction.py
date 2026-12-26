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

from medharness import reconsider as rc, result_direction as rd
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
                  reference=second, explicit=True)
    return dict(source=dict(fields, line=line, quote=quote or sentence(first, second)),
                candidate=fields, orientation="match", supported=True, reason="")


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
        self.assertEqual(schema["required"], ["source", "candidate", "orientation", "supported", "reason"])
        self.assertEqual(rc.report_reader._CHECK_SCHEMA["required"], ["supported", "reason"])
        self.assertEqual(set(schema["properties"]["source"]["required"]), set(witness()["source"]))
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
        self.assertEqual(verdict(f, witness(claim)), "match")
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
            out["candidate"].update(numerator=b, reference=a)
            self.assertEqual(verdict(f, out), "contradiction")
            self.assertEqual(len(replay(f, out)), 2)
            self.assertEqual((f[1].answer, f[1].evidence), old)
            self.assertFalse(f[1].events[-1]["accept"])

    def test_reference_first(self):
        for ref, num, expected in [("Silver", "Copper", "match"), ("Copper", "Silver", "contradiction")]:
            quote = f"With {ref} as the reference, the output ratio for {num} was 0.82."
            out = witness(quote)
            out["source"].update(numerator=num, reference=ref)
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
                     "The output risk ratio for Copper versus Silver was 0.82."]:
            self.assertEqual(verdict(fixture(results=[text]), witness(text)), "unresolved")
            self.assertEqual(verdict(fixture(text), witness()), "unresolved")
        self.assertEqual(verdict(fixture(results=["It is false that " + sentence()]), witness()),
                         "unresolved")
        self.assertEqual(verdict(fixture(results=[sentence(value="0.821")]),
                                 witness(sentence()[:-1])), "unresolved")
        multiple = sentence(endpoint="delay")[:-1] + "; " + sentence()
        self.assertEqual(verdict(fixture(results=[multiple]), witness()), "match")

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
                             ("estimate", "82"), ("numerator", "Cop"), ("explicit", 1)]:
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


if __name__ == "__main__":
    unittest.main()
