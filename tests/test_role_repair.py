"""Synthetic device checks only. No client, external report, or model is needed."""
from copy import deepcopy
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

from test_result_direction import RICH, TALLY
from test_study_direction import EVENTS, LATE, REVERSE, YES, case, chat, sb, sd, vote


def setup(claim=REVERSE, source=EVENTS, num="Cedar group", ref="Maple group", *, extra=(), context=None):
    cfg, s, node, row = case(claim, source, extra=extra, context=context)
    cfg["study_binding"]["role_repair"] = True
    node["findings"] = [row]
    first = vote(claim, source, num, ref, num, len(row["result"]))
    first["reason"] = "PRIVATE prior check"
    previous = sb.check(chat([first], []), node, row, s.spans, "P1R1", cfg=cfg)
    assert previous.get("orientation") == "contradiction", previous
    edited = ref.join(claim.rsplit(num, 1))
    draft = dict(source_reference=first["source_reference"])
    final = dict(vote(edited, source, num, ref, ref, len(row["result"])),
                 attribution_supported=True, qualifiers_supported=True)
    return (cfg, node, row, s.spans, previous), draft, final


def retry(args, draft, final, finish="stop"):
    cfg, *rest = args
    calls = []
    h = SimpleNamespace(llm=chat([draft], calls, finish), cfg=cfg)
    events = sb.correction(h, chat([final], calls), *rest)
    return events, calls


def sanitized(previous):
    return dict({k: previous[k] for k in ("accepted", "error", "repair", "candidate_id", "flags",
                "candidate", "result_ids", "key", "orientation", "orientation_span")}, response={})


class RoleRepairTest(unittest.TestCase):
    def test_sanitized_exact_requests_and_single_splice(self):
        args, draft, final = setup()
        clean = (*args[:-1], sanitized(args[-1]))
        before = deepcopy(clean)
        plan = sb.role_plan(*clean)
        self.assertEqual(plan, sb.role_plan(*args))
        with patch.object(sb, "check", wraps=sb.check) as native:
            events, calls = retry(clean, draft, final)
        native.assert_called_once()
        self.assertEqual(clean, before)
        self.assertTrue(events[0]["submitted"])
        self.assertTrue(events[1]["accepted"])
        self.assertEqual(events[1]["candidate"], dict(args[-1]["candidate"], text=LATE))
        self.assertEqual(events[1]["response"], {})
        self.assertEqual([c[2] for c in calls], [620, 1536])
        for call, request in zip(calls, (plan.draft, plan.recheck)):
            system, payload, schema, limit = request
            self.assertEqual(call, ([dict(role="system", content=system),
                                     dict(role="user", content=json.dumps(payload, ensure_ascii=False))],
                                    schema, limit))
            self.assertEqual(payload["evidence"], [EVENTS, "The devices were tested indoors."])
            self.assertFalse(schema["additionalProperties"])
            self.assertFalse({"orientation", "issue", "response", "key", "expected", "reason"} & payload.keys())
            self.assertNotIn("PRIVATE", json.dumps(call))
        self.assertEqual(plan.draft[1]["claim"], REVERSE)
        self.assertEqual(plan.recheck[1]["claim"], LATE)
        self.assertNotIn(REVERSE, json.dumps(calls[1]))
        self.assertEqual(plan.draft[2]["required"], ["source_reference"])
        self.assertEqual(set(plan.recheck[2]["required"]), set(final))
        for term in ("omissions", "population", "timing", "therapy", "title", "attribution_supported"):
            self.assertIn(term, plan.recheck[0])

    def test_order_and_arbitrary_names(self):
        for num, ref in [("Zircon", "Ash"), ("Ash", "Zircon"), ("Peak-7", "Vela")]:
            source = f"The rate ratio for drag or slip was 1.2 for {num} versus {ref}."
            claim = f"The rate ratio for drag or slip was 1.2 with {num} as reference."
            args, draft, final = setup(claim, source, num, ref, extra=["The meters were calibrated."])
            plan = sb.role_plan(*args)
            menu = plan.draft[2]["properties"]["source_reference"]["enum"]
            self.assertEqual(menu, [f"S2@{source.index(n)}" for n in sorted([num, ref])] + ["unknown"])
            checked = retry(args, draft, final)[0][-1]
            self.assertTrue(checked["accepted"])
            self.assertEqual(checked["orientation_span"], "line1")
            self.assertEqual(checked["result_ids"], ["line0", "line1"])
            self.assertEqual(checked["candidate"]["text"], claim.replace(num, ref))
        swapped = EVENTS.replace("30 in the Cedar group and 34 in the Maple group",
                                 "34 in the Maple group and 30 in the Cedar group")
        self.assertTrue(retry(*setup(source=swapped))[0][-1]["accepted"])

    def test_draft_closed_no_free_text_or_earlier_tally(self):
        args, draft, final = setup()
        for reply in [None, {}, RuntimeError("offline"), dict(source_reference=[]),
                      dict(draft, text=LATE), dict(draft, result=[1]), dict(draft, context=[]),
                      dict(text="The rate ratio was 1.2.", result=[1], context=[]),
                      *[dict(source_reference=k) for k in ("unknown", "S1@999", final["source_numerator"],
                        final["claim_reference"], f'S1@{EVENTS.index("Maple group")}')]]:
            events, calls = retry(args, reply, final)
            self.assertEqual(len(calls), 1, reply)
            self.assertFalse(events[0]["submitted"])
        self.assertEqual(len(retry(args, draft, final, "length")[1]), 1)

    def test_support_limits_and_native_proof_are_independent_vetoes(self):
        args, draft, final = setup()
        bad = [YES, vote(), dict(final, unexpected=True), RuntimeError("offline"),
               dict(final, source_reference=f'S1@{EVENTS.index("Maple group")}'),
               dict(final, claim_reference=f'C1@{LATE.index("Maple group")}')]
        for key in ("attribution_supported", "qualifiers_supported", "same_observation", "supported"):
            bad.append({k: v for k, v in final.items() if k != key})
            bad.extend(dict(final, **{key: v}) for v in (1, False, "true"))
        for reply in bad:
            events, calls = retry(args, draft, reply)
            self.assertEqual(len(calls), 2)
            self.assertFalse(events[-1]["accepted"], reply)
        # A correct reference cannot repair a false or missing time restriction.
        claim = "At noon, the counters logged " + TALLY + "; rate ratio 1.4 for output, with Group X as reference."
        args, draft, final = setup(claim, RICH, "Group X", "Group Y")
        checked = retry(args, draft, dict(final, qualifiers_supported=False))[0][-1]
        self.assertEqual(checked["orientation"], "match")
        self.assertIn("At noon,", checked["candidate"]["text"])
        self.assertFalse(checked["accepted"])

    def test_wrong_graph_event_and_stale_witness(self):
        args, draft, final = setup(context=["The devices were tested indoors.", "At dusk."])
        prev = args[-1]
        for field, value in [("accepted", True), ("error", "failed"), ("repair", True), ("repair", 0),
                             ("flags", ["guard"]), ("key", "elsewhere"), ("candidate_id", "P1R2"),
                             ("stage", "report_check"), ("orientation", "unresolved"),
                             ("result_ids", ["line1"]), ("orientation_span", "line1"),
                             ("candidate", dict(prev["candidate"], spans=["line0", "line2", "line1"]))]:
            changed = (*args[:-1], dict(prev, **{field: value}))
            self.assertEqual(retry(changed, draft, final), ([], []), field)
        for change in ("context", "source", "condition", "claim", "field", "link", "earlier_marker"):
            cfg, node, row, spans, old = changed = deepcopy(args)
            if change == "context":
                row["context"].reverse()
            elif change == "source":
                spans["line0"]["text"] = EVENTS.replace("Cedar group than in the Maple", "Maple group than in the Cedar")
                old.pop("role_witness")  # only fresh local comparison can catch this
            elif change == "condition":
                spans["line1"]["text"] = "The devices were tested outside."
            elif change == "claim":
                row["text"] = REVERSE.replace("1.3", "1.9")
            elif change == "field":
                row["bindings"] = {"identity": ["line2"]}
            elif change == "link":
                del spans["line2"]
            else:
                row["text"] = old["candidate"]["text"] = "Maple as reference; " + REVERSE
                old.pop("role_witness")
            self.assertEqual(retry(changed, draft, final), ([], []), change)

    def test_mid_call_replay_and_generic_route_loss(self):
        for phase in ("draft", "check"):
            args, draft, final = setup()
            calls = []

            def send(messages, schema, max_tokens):
                calls.append(max_tokens)
                if (phase == "draft") == (max_tokens == 620):
                    args[3]["line1"]["text"] = "A different setting."
                return (draft if max_tokens == 620 else final), dict(finish="stop", raw="DO NOT RETAIN")

            stub = SimpleNamespace(chat=send)
            events = sb.correction(SimpleNamespace(cfg=args[0], llm=stub), stub, *args[1:])
            self.assertEqual(calls, [620] if phase == "draft" else [620, 1536])
            self.assertFalse(any(e.get("accepted") for e in events))
            self.assertNotIn("DO NOT RETAIN", json.dumps(events))
        args, draft, final = setup()
        with patch.object(sd, "prepare", return_value=(None, "no_source")):
            self.assertEqual(retry(args, draft, YES), ([], []))

    def test_prior_repair_and_late_route_failure(self):
        args, draft, final = setup()
        events, _ = retry(args, draft, final)
        self.assertEqual(retry((*args[:-1], events[-1]), draft, final), ([], []))
        # Lose the selector only at the live check, after both local preflights.
        request = sb.check_request
        def live(cfg, claim, result, context):
            if live.inside:
                return request(None, claim, result, context)
            return request(cfg, claim, result, context)
        live.inside = False
        native = sb.check
        def run(*pos, **kw):
            live.inside = True
            return native(*pos, **kw)
        with patch.object(sb, "check_request", live), patch.object(sb, "check", run):
            events, calls = retry(args, draft, YES)
        self.assertEqual([c[2] for c in calls], [620])
        self.assertFalse(events[-1]["accepted"])
        self.assertIn("missing_role_proof", events[-1]["flags"])

    def test_ambiguity_endpoint_and_citation_veto(self):
        args, draft, final = setup()
        # Rebuild even with the event stamp and original reply removed.
        cfg, node, row, spans, old = args
        for changed in (EVENTS.replace("Maple", "Cedar"), EVENTS + " Rate ratio 1.2.",
                        EVENTS.replace("30 in the Cedar", "30 in the Spruce"),
                        EVENTS.replace("95%", "90%")):
            evidence = dict(spans, line0=dict(spans["line0"], text=changed))
            self.assertEqual(retry((cfg, node, row, evidence, sanitized(old)), draft, final), ([], []))
        source = EVENTS.replace("interruption", "power interruption")
        spans["line0"]["text"] = source
        draft = dict(source_reference=f'S1@{source.rindex("Maple group")}')
        final = dict(vote(LATE, source), attribution_supported=True, qualifiers_supported=True)
        initial = dict(vote(REVERSE, source, asserted="Cedar group"), endpoint_equivalent=True)
        fresh = sb.check(chat([initial], []), node, row, spans, "P1R1", cfg=cfg)
        clean = (*args[:-1], sanitized(fresh))
        self.assertFalse(retry(clean, draft, final)[0][-1]["accepted"])
        self.assertTrue(retry(clean, draft, dict(final, endpoint_equivalent=True))[0][-1]["accepted"])

    def test_native_graph_identity_over_four_and_no_second_attempt(self):
        claim = f"At NOVA, the counters logged {TALLY}; rate ratio 1.4 (interval, 1.1 to 1.7) for output, with Group X as reference."
        cfg, s, _, _ = case(claim, RICH, context=["Indoor work.", "At dusk.", "Meters.", "All devices."])
        cfg["study_binding"]["role_repair"] = True
        s.spans["line5"]["text"] = "The NOVA device study"
        finding = dict(text=claim, result=[1], context=[4, 2, 5, 3])
        graph = dict(name="NOVA", identity=6, conditions=3, findings=[finding])
        first = vote(claim, RICH, "Group X", "Group Y", "Group X")
        new = claim.replace("with Group X", "with Group Y")
        final = dict(vote(new, RICH, "Group X", "Group Y", "Group Y"),
                     attribution_supported=True, qualifiers_supported=True)
        calls = []
        stub = chat([graph, dict(ids=["P1R1"]), first, dict(source_reference=first["source_reference"]),
                     final, dict(ids=["F2"])], calls)
        h = SimpleNamespace(llm=stub, cfg=cfg)
        original = deepcopy(s.answer)
        with patch.object(sb, "LLM", return_value=stub):
            sb.bind(h, s)
            before = deepcopy(s.events)
            sb.correct(h, s)
            sb.correct(h, s)
        self.assertEqual(s.events[:len(before)], before)
        self.assertEqual([c[2] for c in calls], [2000, 360, 1536, 620, 1536, 400])
        path = [f"line{n}" for n in [0, 3, 1, 4, 2, 5]]
        for messages, _, _ in calls[3:5]:
            data = json.loads(messages[1]["content"])
            self.assertEqual(data["evidence"], [s.spans[i]["text"] for i in path])
            self.assertEqual(data["evidence_views"][-1], "title")
        self.assertEqual(s.answer, [dict(text=new, spans=path)])
        self.assertNotEqual(s.answer, original)

    def test_local_splice_sends_only_the_same_fresh_audit(self):
        for num, ref in [("Zircon", "Ash"), ("Ash", "Zircon")]:
            source = f"The rate ratio for drag or slip was 1.2 for {num} versus {ref}."
            claim = f"The rate ratio for drag or slip was 1.2 with {num} as reference."
            args, draft, final = setup(claim, source, num, ref)
            original, calls = retry(args, draft, final)
            args[0]["study_binding"]["proof_splice"] = True
            args[-1]["response"] = {}
            before = deepcopy(args)
            events, fresh = retry(args, RuntimeError("no selector"), final)
            self.assertEqual(args, before)
            self.assertEqual(fresh, calls[1:])
            self.assertEqual(len(fresh), 1)
            self.assertIsNone(events[0]["usage"])
            self.assertEqual(events[0]["method"], "proof_splice")
            self.assertTrue(events[1]["accepted"])
            self.assertEqual(events[1]["candidate"], original[1]["candidate"])
            self.assertEqual(events[1]["candidate"]["text"], claim.replace(num, ref))
            for flag in (False, "true", 1, None):
                args[0]["study_binding"]["proof_splice"] = flag
                self.assertEqual(retry(args, draft, final)[1], calls)

    def test_local_splice_no_unstamped_replay_or_second_repair(self):
        args, draft, final = setup()
        args[0]["study_binding"]["proof_splice"] = True
        prev = args[-1]
        for new in (sanitized(prev), dict(prev, stage=None), dict(prev, repair=True),
                    dict(prev, role_witness="stale"), dict(prev, orientation="unresolved"),
                    dict(prev, orientation_span="elsewhere")):
            self.assertEqual(retry((*args[:-1], new), draft, final), ([], []))
        args[3]["line1"]["text"] = "The devices were tested outside."
        self.assertEqual(retry(args, draft, final), ([], []))

    def test_local_splice_vetoes_survive(self):
        args, _, final = setup()
        args[0]["study_binding"]["proof_splice"] = True
        for change in (dict(qualifiers_supported=False), dict(attribution_supported=False),
                       dict(supported=False), dict(same_observation=False), dict(source_reference="unknown"),
                       dict(claim_reference="unknown"), dict(source_numerator=final["source_reference"])):
            events, calls = retry(args, None, dict(final, **change))
            self.assertEqual([c[2] for c in calls], [1536])
            self.assertFalse(events[-1]["accepted"])
            self.assertEqual(events[-1]["response"], {})
        self.assertFalse(retry(args, None, RuntimeError("offline"))[0][-1]["accepted"])

    def test_local_splice_full_graph(self):
        cfg, s, _, _ = case(REVERSE, EVENTS)
        cfg["study_binding"].update(role_repair=True, proof_splice=True)
        graph = dict(name="", identity=0, conditions=0,
                     findings=[dict(text=REVERSE, result=[1], context=[2])])
        _, _, final = setup()
        calls = []
        stub = chat([graph, dict(ids=["P1R1"]), vote(REVERSE, EVENTS, asserted="Cedar group"),
                     final, dict(ids=["F2"])], calls)
        h = SimpleNamespace(llm=stub, cfg=cfg)
        with patch.object(sb, "LLM", return_value=stub):
            sb.bind(h, s)
            sb.correct(h, s)
            sb.correct(h, s)
        self.assertEqual([c[2] for c in calls], [2000, 360, 1536, 1536, 400])
        self.assertEqual(s.answer, [dict(text=LATE, spans=["line0", "line1"])])

    def test_off_path_and_ordinary_correction_bytes(self):
        args, _, _ = setup()
        revision = dict(text=LATE, result=[1], context=[2])

        def ordinary(cfg, prev):
            events, calls = retry((cfg, *args[1:-1], prev), revision, vote())
            self.assertTrue(events[-1]["accepted"])
            self.assertEqual(calls[0][0][0]["content"], sb._FIX)
            return json.dumps(calls, ensure_ascii=False).encode()

        cfg = deepcopy(args[0])
        del cfg["study_binding"]["role_repair"]
        prior = args[-1]
        expected = ordinary(cfg, prior)
        for off in (False, 1, "true", None):
            cfg["study_binding"]["role_repair"] = off
            self.assertEqual(ordinary(cfg, prior), expected)
        for name in ("question_conditioned", "direction_selection"):
            disabled = deepcopy(args[0])
            disabled["study_binding"][name] = 1
            self.assertIsNone(sb.role_plan(disabled, *args[1:]))
        for orientation in (None, "unresolved", "match"):
            prev = dict(sanitized(prior), orientation=orientation, response=dict(supported=False, reason="unsupported"))
            self.assertIsNone(sb.role_plan(*args[:-1], prev))
            self.assertEqual(ordinary(cfg, prev), ordinary(args[0], prev))


if __name__ == "__main__":
    unittest.main()
