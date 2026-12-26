"""Neutral device reports and in-memory chat doubles only. Run with python3 -IBS."""
import copy
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    sys.path[:0] = [str(here.parent), str(here)]
    sys.modules["tantivy"] = ModuleType("tantivy")

from test_result_direction import EVENTS, LATE, fixture, pick
from medharness import result_selection as rs, study_binding as sb, study_direction as sd


MID = "The rate ratio for interruption or loss was 1.2 with the Maple group as the reference."
CI = MID.replace("was 1.2", "of 1.2 (95% CI, 1.1 to 1.3)")
REVERSE = LATE.replace("with the Maple", "with the Cedar")
YES = dict(supported=True, reason="")


def case(claim=LATE, source=EVENTS, *, extra=(), context=None):
    cfg, s, _ = fixture(claim, [*extra, source], context)
    cfg["study_binding"].update(direction_selection=True, workers=1, checks=1, retries=1)
    ids = list(s.spans)
    node = sb.graph(list(s.spans.values()), {})
    row = dict(text=claim, result=ids[:len(extra)+1], context=ids[len(extra)+1:-1])
    s.events = [dict(stage="report_read", key="paper", sources=ids)]
    return cfg, s, node, row


def args(f):
    cfg, s, node, row = f
    result, context, flags = sb.witness(node, row, s.spans)
    assert not flags, flags
    return row["text"], result, context


def vote(claim=LATE, source=EVENTS, num="Cedar group", ref="Maple group", asserted="Maple group", line=1):
    # Choose the exact occurrences in the device fixture, not the first listed names.
    sid = f"S{line}"
    return dict(YES, source_id=sid, source_numerator=f"{sid}@{source.rindex(num)}",
                source_reference=f"{sid}@{source.rindex(ref)}", claim_id="C1",
                claim_reference=f"C1@{claim.rindex(asserted)}", same_observation=True)


def chat(replies, calls, finish="stop"):
    queue = iter(replies)

    def send(messages, schema, max_tokens):
        calls.append((messages, schema, max_tokens))
        response = next(queue)
        if isinstance(response, Exception):
            raise response
        return response, dict(finish=finish)
    return SimpleNamespace(chat=send)


def check(f, reply, finish="stop"):
    cfg, s, node, row = f
    calls = []
    event = sb.check(chat([reply], calls, finish), node, row, s.spans, "unit", cfg=cfg)
    (messages, schema, limit), = calls
    system, payload, expected, cap = sb.check_request(cfg, *args(f))
    assert messages == [dict(role="system", content=system),
                        dict(role="user", content=json.dumps(payload, ensure_ascii=False))]
    assert schema == expected and limit == cap == 1536
    return event


class StudyDirectionTest(unittest.TestCase):
    def test_after_and_between(self):
        for claim in (LATE, MID, CI):
            f = case(claim)
            before = copy.deepcopy(f)
            _, data, schema, _ = sb.check_request(f[0], *args(f))
            self.assertEqual(before, f)
            self.assertNotIn("orientation", schema["properties"])
            self.assertEqual(set(schema["required"]), set(vote()))
            self.assertFalse(schema["additionalProperties"])
            self.assertEqual(data["claim_options"]["C1"]["endpoint_context"][2], "interruption or loss")
            self.assertEqual(data["evidence"], [EVENTS, "The devices were tested indoors."])
            for side, text in [("source", EVENTS), ("claim", claim)]:
                for start, end, name in data[side + "_mentions"].values():
                    self.assertEqual(text[start:end], name)
            self.assertTrue(check(f, vote(claim))["accepted"])
            wrong = claim.replace("with the Maple", "with the Cedar")
            event = check(case(wrong), vote(wrong, asserted="Cedar group"))
            self.assertEqual(event["orientation"], "contradiction")
            self.assertFalse(event["accepted"])
            self.assertEqual(event["candidate"], dict(text=wrong, spans=["line0", "line1"]))
            if claim != LATE:  # frozen Reconsider parser never opted in
                self.assertEqual(rs.prepare(dict(claim=claim, result_lines=[1], evidence=[EVENTS]))["claim_options"], {})

    def test_arbitrary_labels_and_result_position(self):
        source = "The rate ratio for drag or slip was 1.2 for Zephyr-7 versus Ash."
        claim = "The rate ratio for drag or slip was 1.2 with Ash as reference."
        f = case(claim, source, extra=["The devices were inspected."], context=[EVENTS, "Room temperature."])
        out = vote(claim, source, "Zephyr-7", "Ash", "Ash", 2)
        event = check(f, out)
        self.assertTrue(event["accepted"])
        self.assertEqual(event["orientation_span"], "line1")
        self.assertEqual(event["result_ids"], ["line0", "line1"])
        self.assertEqual(event["candidate"]["spans"], list(f[1].spans)[:-1])
        for other in ("S1", "S3", "C1", "unknown"):
            self.assertFalse(check(f, dict(out, source_id=other))["accepted"])
        ordered = "The output ratio for Group X versus Group Y was 1.2."
        text = "The output ratio was 1.2 with Group Y as reference."
        self.assertTrue(check(case(text, ordered), vote(text, ordered, "Group X", "Group Y", "Group Y"))["accepted"])

    def test_native_bytes_and_abstention(self):
        cases = [(case(MID), "disabled") for _ in range(8)]
        for (f, _), (name, value) in zip(cases, [(k, v) for k in ("direction_selection", "question_conditioned")
                                                for v in (None, 1, "true", False)]):
            f[0]["study_binding"][name] = value
        plain = case(); del plain[0]["study_binding"]["direction_selection"]
        cases += [(plain, "disabled"), (case(EVENTS), "no_reference_ratio"),
                  (case("The rate was less than 1.2.", "The rate was less than 1.2."), "no_reference_ratio"),
                  (case(MID.replace("Maple group", "unknown")), "unsupported_reference"),
                  (case(MID.replace("1.2", "1.2 for drag")), "unsupported_reference"),
                  (case(extra=[EVENTS]), "multiple_sources"),
                  (case(MID, "Cedar and Maple had a rate ratio of 1.2.", context=[EVENTS]), "no_source"),
                  (case(MID, EVENTS.replace("higher", "not higher")), "no_source"),
                  (case(MID, EVENTS.replace("30 in the Cedar", "30 in the Elm")), "ambiguous_source"),
                  (case(MID, EVENTS.replace("occurred;", "occurred; drag increased;")), "no_source"),
                  (case(MID, EVENTS.replace("rate ratio", "risk ratio")), "different_ratio")]
        for f, reason in cases:
            with self.subTest(reason=reason, text=f[3]["text"]):
                claim, result, context = args(f)
                self.assertEqual(sd.prepare(f[0], claim, result, context), (None, reason))
                native = (sb._VERIFY, dict(claim=claim, evidence=[s["text"] for s in context + result]),
                          sb.reader._CHECK_SCHEMA, 1536)
                self.assertEqual(json.dumps(sb.check_request(f[0], *args(f)), ensure_ascii=False).encode(),
                                 json.dumps(native, ensure_ascii=False).encode())
                self.assertNotIn("orientation", check(f, YES))

    def test_spoofed_roles_and_other_gates(self):
        v = vote()
        bad = [YES, pick(), dict(v, orientation="match"), dict(v, orientation="contradiction"),
               dict(v, source_reference=v["source_numerator"], source_numerator=v["source_reference"]),
               dict(v, source_reference=v["source_numerator"]), dict(v, claim_reference=v["source_reference"]),
               dict(v, source_reference=f'S1@{EVENTS.index("Maple group")}'),
               dict(v, claim_reference=f'C1@{LATE.index("Maple group")}'), dict(v, claim_id="S1"),
               dict(v, same_observation=False), dict(v, same_observation=1), dict(v, supported=1),
               dict(v, reason=None), dict(v, claim_reference=[]), RuntimeError("offline"), None]
        for key in v:
            bad.append({k: x for k, x in v.items() if k != key})
            if key != "reason":
                bad.append(dict(v, **{key: "unknown"}))
        for out in bad:
            self.assertFalse(check(case(), out)["accepted"], out)
        self.assertFalse(check(case(), v, "length")["accepted"])
        event = check(case(), dict(v, supported=False))
        self.assertEqual(event["orientation"], "match")
        self.assertFalse(event["accepted"])

    def test_context_and_menu_drift(self):
        f = case()
        native = args(f)
        for field, value in [("result_lines", [True]), ("claim", REVERSE), ("claim_mentions", {})]:
            payload = sb.check_request(f[0], *native)[1]
            self.assertEqual(sd.validate(dict(payload, **{field: value}), vote(), *native), "unresolved")
        payload = sb.check_request(f[0], *native)[1]
        payload["source_options"]["S1"]["line"] = True
        self.assertEqual(sd.validate(payload, vote(), *native), "unresolved")
        payload = sb.check_request(f[0], *native)[1]
        native[2][0]["text"] = "The devices were tested outside."
        self.assertEqual(sd.validate(payload, vote(), *native), "unresolved")

    def test_guards_and_live_context_links(self):
        cfg, s, node, row = case(MID.replace("1.2", "9.7"))
        event = sb.check(chat([], []), node, row, s.spans, "blocked", cfg=cfg)
        self.assertTrue(event["flags"])
        self.assertFalse(event["accepted"])
        cfg, s, node, row = case()

        def replace(*args, **kwargs):
            s.spans["line1"] = dict(s.spans["line1"], text="Outside.")
            return vote(), dict(finish="stop")

        event = sb.check(SimpleNamespace(chat=replace), node, row, s.spans, "changed", cfg=cfg)
        self.assertEqual(event["orientation"], "unresolved")
        self.assertFalse(event["accepted"])

    def test_only_attestable_occurrences_without_giving_role_order(self):
        for numerator, reference in [('Cedar', 'Maple'), ('Zephyr', 'Ash')]:
            src = EVENTS.replace('Cedar', numerator).replace('Maple', reference)
            for ref in (numerator, reference):
                claim = LATE.replace('Cedar', numerator).replace('Maple', reference)
                claim = claim.replace('with the ' + reference, 'with the ' + ref)
                f = case(claim, src)
                _, p, sch, _ = sb.check_request(f[0], *args(f))
                self.assertEqual(p['evidence'][0], src)
                self.assertEqual(p['claim'], claim)
                choices = ['S1@' + str(src.rindex(n + ' group')) for n in sorted([numerator, reference])]
                self.assertEqual(list(p['source_mentions']), choices)
                self.assertEqual(list(p['claim_mentions']), ['C1@' + str(claim.rindex(ref + ' group'))])
                for role in ('source_numerator', 'source_reference'):
                    self.assertEqual(sch['properties'][role]['enum'], choices + ['unknown'])
                self.assertIn('unknown', sch['properties']['claim_reference']['enum'])
                out = vote(claim, src, numerator + ' group', reference + ' group', ref + ' group')
                self.assertEqual(check(f, out)['orientation'], 'match' if ref == reference else 'contradiction')
                stale = dict(out, source_numerator='S1@' + str(src.index(numerator + ' group')))
                self.assertEqual(check(f, stale)['orientation'], 'unresolved')

    def test_listing_order_is_not_role_order(self):
        source = EVENTS.replace("30 in the Cedar group and 34 in the Maple group",
                                "34 in the Maple group and 30 in the Cedar group")
        self.assertTrue(check(case(LATE, source), vote(LATE, source))["accepted"])
        inverse = check(case(REVERSE, source), vote(REVERSE, source, asserted="Cedar group"))
        self.assertEqual(inverse["orientation"], "contradiction")
        self.assertFalse(inverse["accepted"])

    def test_paired_descriptive_values_are_not_endpoints(self):
        for a, b in [('Cedar', 'Maple'), ('Maple', 'Cedar')]:
            intro = f'The values were 30 units for the {a} arm and 34.0 units for the {b} arm, and '
            claim = intro + MID.lower().replace('maple', 'Maple')
            f = case(claim, EVENTS.replace('34 in', '34.0 in'))
            src = args(f)[1][0]['text']
            self.assertTrue(check(f, vote(claim, src))['accepted'])
            wrong = claim.replace('with the Maple', 'with the Cedar')
            self.assertFalse(check(case(wrong, src), vote(wrong, src, asserted='Cedar group'))['accepted'])
            for changed in ['For drag, ' + claim, claim.replace('and the rate', 'and for delay, the rate'),
                            claim.replace('for the ' + b, 'for the Oak'), claim.replace('arm, and', 'arm only, and')]:
                if 'Oak' not in changed:
                    self.assertEqual(sd.prepare(f[0], changed, *args(f)[1:])[1], 'unsupported_reference')
                self.assertEqual(sd.validate(sb.check_request(f[0], changed, *args(f)[1:])[1],
                                             vote(changed, src), changed, *args(f)[1:]), 'unresolved')

    def test_endpoint_gates(self):
        for endpoint in ("drag", "interruption", "interruption and loss", "loss or interruption"):
            claim = CI.replace("interruption or loss", endpoint)
            self.assertFalse(check(case(claim), dict(vote(claim), endpoint_equivalent=True))["accepted"])
        for prefix in ("power", "severe"):
            source = EVENTS.replace("interruption", prefix + " interruption")
            f = case(CI, source)
            v = vote(CI, source)
            for flag in (False, 1, None, True):
                event = check(f, dict(v, endpoint_equivalent=flag))
                self.assertEqual(event["accepted"], prefix == "power" and flag is True)

    def test_untargeted_graph_and_repair_bytes(self):
        def run(enabled):
            cfg, s, _, _ = case()
            if not enabled:
                del cfg["study_binding"]["direction_selection"]
            finding = dict(text="The rate ratio was 1.2.", result=[1], context=[2])
            revision = dict(finding, text="The rate ratio for interruption or loss was 1.2.")
            calls = []
            stub = chat([dict(findings=[finding]), dict(ids=["P1R1"]), dict(supported=False, reason="Incomplete"),
                         revision, YES, dict(ids=["F2"])], calls)
            h = SimpleNamespace(cfg=cfg, llm=stub)
            with patch.object(sb, "LLM", return_value=stub):
                sb.bind(h, s)
                sb.correct(h, s)
            self.assertEqual(len(calls), 6)
            return json.dumps(calls, ensure_ascii=False).encode(), s.answer, s.evidence
        self.assertEqual(run(False), run(True))

    def test_graph_then_normal_repair(self):
        for revision, out, accepted in [(MID, vote(MID), True), (MID, YES, False),
                                        (CI, dict(vote(CI), supported=False), False)]:
            cfg, s, _, _ = case()
            finding = dict(text=REVERSE, result=[1], context=[2])
            replies = [dict(findings=[finding]), dict(ids=["P1R1"]), vote(REVERSE, asserted="Cedar group"),
                       dict(finding, text=revision), out, dict(ids=["F2"])]
            calls = []
            stub = chat(replies, calls)
            h = SimpleNamespace(cfg=cfg, llm=stub)
            with patch.object(sb, "LLM", return_value=stub):
                sb.bind(h, s)
                sb.correct(h, s)
            first, second = [e for e in s.events if e["stage"] == "study_check"]
            self.assertEqual(first["orientation"], "contradiction")
            self.assertFalse(first["accepted"])
            self.assertTrue(second["repair"])
            self.assertEqual(second["accepted"], accepted)
            self.assertEqual(second["candidate"]["text"], revision)
            self.assertEqual([c[2] for c in calls], [2000, 360, 1536, 620, 1536] + ([400] if accepted else []))
            self.assertEqual(["source_reference" in c[1]["properties"] for c in calls[:5]],
                             [False, False, True, False, True])
            self.assertEqual(second["candidate"] in s.answer, accepted)
            self.assertNotIn(first["candidate"], s.answer)


if __name__ == "__main__":
    unittest.main()
