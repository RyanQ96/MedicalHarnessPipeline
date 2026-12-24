"""Synthetic warehouse reports only. All model behavior is scripted, including mistakes."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import cli, export, full_writer, reconsider, scope_complement as add, scope_synthesis as scope
from medharness.pipeline import Harness, State
from medharness.llm import LLM


ROOT = Path(__file__).resolve().parents[1]
BASE = cli.load_config(ROOT / "configs/full_quality_1224.toml")
ACTIVE = cli.load_config(ROOT / "configs/full_complement_1224.toml")
RISK = "At North, scanning reduced late orders by 50% relative to manual sorting."
ARMS = "At North, 5% of scanned and 10% of manually sorted orders were late."
OTHER = "At East, 5% of scanned and 10% of manually sorted orders were late."
TIME = "At North, scanning cut mean sorting time by 2 minutes."
CONTROL = dict(candidate="C2", anchor="C1", result="101#a0", kind="estimate", reason="Arm-specific rates")
NONE = dict(candidate="none", anchor="none", result="none", kind="none", reason="Already covered")


def stock():
    s = State("warehouse", "Compare late order rates, their relative change and mean sorting time at North.")
    for k, title, text in [
        ("101", "North inventory", "North late order rates were 5% with scanning and 10% with manual sorting, "
         "a 50% reduction. Mean sorting time fell by 2 minutes. The April audit compared scanning and manual sorting."),
        ("202", "East inventory", OTHER),
    ]:
        s.docs[k] = dict(key=k, pmid=k, title=title, year=2026, abstract=text)
        lines = Harness.spans_of(None, s.docs[k])
        s.spans.update({x["id"]: x for x in lines})
        s.events.append(dict(stage="report_read", key=k, sources=[x["id"] for x in lines]))
    pool = dict(C1=dict(text=RISK, spans=["101#a0", "101#a2"]),
                C2=dict(text=ARMS, spans=["101#a0", "101#a2"]),
                C3=dict(text=TIME, spans=["101#a1", "101#a2"]),
                C4=dict(text=OTHER, spans=["202#a0"]))
    for r in pool.values():
        path = r["spans"]
        s.events.append(dict(stage="report_check", candidate=deepcopy(r), key=s.spans[path[0]]["key"],
                             result_ids=path[:1], context_ids=path[1:], accepted=True, flags=[],
                             response=dict(supported=True, reason="old-vote")))
    return s, pool


def violations(ids):
    return dict(violations=[dict(id=i, reason="wrong period") for i in ids])


class Chat:
    def __init__(self, picked, choice, objection, upheld, finish):
        self.calls = []
        self.finish = finish
        self.script = {scope._SELECT: dict(ids=list(picked)), add._SELECT: choice,
                       scope._PRUNE: violations(objection) if objection is not None else {},
                       scope._REVIEW: violations(upheld),
                       scope._RELATE: dict(left="", right="", kind="none", text=""),
                       reconsider.study_binding._VERIFY: dict(supported=False, reason="unsupported"),
                       reconsider._SCOPE: dict(reason="insufficient", request=0, line=0)}

    def chat(self, messages, schema, max_tokens, **options):
        prompt = messages[0]["content"]
        self.calls.append((messages, schema, max_tokens, options))
        return self.script[prompt], dict(prompt=500, completion=40, seconds=0,
                                         finish=self.finish if prompt == add._SELECT else "stop")

    def calls_for(self, system):
        return [c for c in self.calls if c[0][0]["content"] == system]


def review(*, enabled=True, picked=("C1", "C4"), choice=CONTROL, objection=(), upheld=(),
           finish="stop", limit=10, setup=None, facets=None, recheck=False):
    s, pool = stock()
    if setup:
        setup(s, pool)
    facets = facets or [dict(part="Late orders", ids=list(pool))]
    s.events.extend([dict(stage="scope_review", response=dict(facets=facets)),
                     dict(stage="scope_pool", candidates=pool, eligible=list(pool), facets=facets)])
    cfg = deepcopy(ACTIVE if enabled else BASE)
    cfg["focus"]["max_sentences"] = limit
    chat = Chat(picked, choice, objection, upheld, finish)
    h = SimpleNamespace(cfg=cfg, llm=chat)
    with patch.object(scope, "LLM", return_value=chat), patch.object(reconsider, "LLM", return_value=chat):
        scope.finish(h, s, (pool, {}, facets), "G")
        if recheck:
            reconsider.run(h, s)
    merge = next(e for e in s.events if e["stage"] == "scope_merge")
    return h, s, merge


def write(h, s, *, use=True, local=True, safe=True):
    def backend(tag, raw):
        data = json.loads(json.loads(raw)["messages"][1]["content"])
        if tag == "write":
            cards = data["cards"] if use else data["cards"][:1]
            value = dict(sentences=[dict(uses=[x["id"]], text=x["text"]) for x in cards])
        elif tag == "complete":
            value = {x["position"]: x["draft"] for x in data["positions"]}
        elif tag == "local":
            value = dict(sentences=[dict(index=x["index"], supported=local or x["text"] != ARMS,
                                         defect="") for x in data["cases"]])
        else:
            assert tag == "whole"
            value = dict(reject=[], residual_safe=safe, defect="")
        return dict(prompt=400, completion=50, finish="stop", value=value)
    full_writer.deliver(h, s, backend=backend)
    return export.render(s, h.cfg["team_id"], h.cfg["submission_id"])


def prefix():
    s, pool = stock()
    facets, picked = [dict(part="Stock", ids=list(pool))], ["C1", "C4"]
    s.events.extend([dict(stage="scope_pool", candidates=pool, eligible=list(pool), facets=facets),
                     dict(stage="scope_pick", response=dict(ids=picked))])
    h = SimpleNamespace(cfg=deepcopy(ACTIVE))
    limit = h.cfg["focus"]["max_sentences"]
    return h, s, (pool, {}, facets), picked, scope.preserve(picked, facets, pool, limit), limit


class ComplementTests(unittest.TestCase):
    def test_prefix_is_pure_and_matches_production_input(self):
        args = prefix()
        before = deepcopy(args)
        audit, inputs = add.prepare(*args)
        self.assertEqual(args, before)
        self.assertEqual(audit["status"], "ready")
        self.assertEqual(audit["input_sha256"],
                         sha256(json.dumps([*inputs, 320], ensure_ascii=False).encode()).hexdigest())
        self.assertEqual(inputs, review()[0].llm.calls[1][:2])
        args[1].events.append(dict(stage="scope_revision"))
        self.assertIsNone(add.prepare(*args)[1])

    def test_native_single_attempt_success_and_transport_failure(self):
        for fail in [False, True]:
            h, s, shared, picked, selected, limit = prefix()
            h.llm = LLM("http://invalid.invalid", "inventory")
            with patch("medharness.llm.urllib.request.urlopen") as fake, patch(
                    "medharness.llm.time.sleep", side_effect=AssertionError("retry")):
                if fail:
                    fake.side_effect = TimeoutError("unavailable")
                    with self.assertRaises(RuntimeError):
                        add.choose(h, s, shared, picked, selected, limit)
                    self.assertEqual(s.events[-1]["error"], "RuntimeError")
                else:
                    reply = dict(choices=[dict(message=dict(content=json.dumps(CONTROL)),
                                               finish_reason="stop")],
                                 usage=dict(prompt_tokens=700, completion_tokens=36))
                    fake.return_value.__enter__.return_value.read.return_value = json.dumps(reply).encode()
                    result = add.choose(h, s, shared, picked, selected, limit)
                    self.assertEqual(result["candidate"], "C2")
                self.assertEqual(fake.call_count, 1)
                request = json.loads(fake.call_args.args[0].data)
                self.assertEqual(request["max_tokens"], 320)
                self.assertEqual(request["messages"][0]["content"], add._SELECT)

    def test_empty_and_large_inputs(self):
        args = prefix()
        args[1].question = "Inventory " * 4000
        audit, inputs = add.prepare(*args)
        self.assertEqual(audit["status"], "oversize")
        self.assertIsNone(inputs)
        args = prefix()
        args[0].cfg["scope_synthesis"]["guard_challenged_fills"] = False
        self.assertIsNone(add.prepare(*args)[1])

    def test_fixed_config_and_original_pick(self):
        cfg = deepcopy(ACTIVE)
        cfg["scope_synthesis"].pop("offer_complement")
        cfg["name"] = BASE["name"]
        self.assertEqual(cfg, BASE)
        old, s0, before = review(enabled=False)
        h, s, after = review()
        self.assertEqual(old.llm.calls[0], h.llm.calls[0])
        self.assertEqual(len(h.llm.calls_for(add._SELECT)), 1)
        self.assertEqual(h.llm.calls[1][2:], (320, {"retries": 1}))
        self.assertEqual(before["selected"], ["C1", "C4"])
        self.assertEqual(after["selected"], before["selected"] + ["C2"])
        self.assertEqual(s.answer[:-1], s0.answer)
        self.assertEqual(s.answer[-1]["spans"], s.answer[0]["spans"])  # same lines, different measures
        data = json.loads(h.llm.calls[1][0][1]["content"])
        self.assertEqual(data["options"]["C2"]["anchors"], ["C1"])
        self.assertNotIn("old-vote", json.dumps(data))
        self.assertEqual(data["retained"]["C4"]["reports"], ["202"])
        self.assertEqual(list(json.loads(h.llm.calls[2][0][1]["content"])["proposals"]), after["selected"])

    def test_parallel_endpoint_distinct_facet(self):
        choice = dict(CONTROL, kind="endpoint", candidate="C3", result="101#a1")
        _, s, m = review(choice=choice, facets=[dict(part="North rate", ids=["C1", "C2"]),
                                                dict(part="Sorting time", ids=["C4", "C3"])])
        self.assertEqual(m["selected"], ["C1", "C4", "C3"])
        self.assertEqual(s.answer[-1]["text"], TIME)
        self.assertEqual(s.answer[-1]["spans"], ["101#a1", "101#a2"])

    def test_no_room_no_pair_no_selection_no_call(self):
        for opts in [dict(limit=3), dict(picked=("C4",)), dict(picked=()), dict(picked=("C1", "C2", "C3"))]:
            with self.subTest(opts=opts):
                old, s0, _ = review(enabled=False, **opts)
                h, s, _ = review(**opts)
                self.assertEqual(old.llm.calls, h.llm.calls)
                self.assertEqual(s0.answer, s.answer)

    def test_conflicting_checks_stale_source_and_unverified_card(self):
        def dispute(s, pool):
            s.events.append(dict(s.events[3], accepted=False))
        def stale(s, pool):
            s.docs["101"]["abstract"] = "Different inventory."
        def unverified(s, pool):
            pool["C2"]["text"] += " Wrong."
        def conflict(s, pool):
            s.events.append(dict(s.events[3], result_ids=pool["C2"]["spans"], context_ids=[]))
        for setup, reason in [(dispute, "disputed_check"), (stale, "stale_source"),
                              (unverified, "no_atomic_check"), (conflict, "role_conflict")]:
            with self.subTest(reason=reason):
                _, s, m = review(setup=setup)
                self.assertEqual(m["complement"]["excluded"]["C2"], reason)
                self.assertNotIn("C2", m["selected"])

    def test_wrong_report_context_wrong_result_already_selected(self):
        for changes in [dict(anchor="C4"), dict(result="202#a0"), dict(result="101#a2"),
                        dict(candidate="C1"), dict(kind="more_precision"), dict(reason="")]:
            _, _, m = review(choice=dict(CONTROL, **changes))
            self.assertEqual(m["selected"], ["C1", "C4"])
            self.assertEqual(m["complement"]["status"], "invalid_route")

    def test_abstain_truncate_missing_review(self):
        old, _, _ = review(enabled=False)
        h, _, m = review(choice=NONE)
        self.assertEqual(m["complement"]["status"], "abstained")
        self.assertEqual(h.llm.calls[:1] + h.llm.calls[2:], old.llm.calls)
        for opts in [dict(finish="length"), dict(objection=None), dict(choice={})]:
            _, _, m = review(**opts)
            self.assertEqual(m["selected"], ["C1", "C4"])

    def test_new_challenge_cannot_use_recheck_or_bump_old_veto(self):
        for upheld in [("C4",), ("C4", "C2")]:
            h, s, m = review(objection=("C4", "C2"), upheld=upheld, recheck=True)
            self.assertEqual(m["selected"], ["C1"])
            self.assertEqual(m["complement"]["status"], "challenged")
            self.assertEqual([e["cid"] for e in s.events if e["stage"] == "reconsider_verdict"], ["C4"])
            self.assertEqual([r["text"] for r in s.answer], [RISK])

    def test_rejected_anchor_and_originating_recheck(self):
        _, _, m = review(objection=("C1",), upheld=())
        self.assertEqual(m["selected"], ["C1", "C4"])
        self.assertEqual(m["complement"]["status"], "anchor_challenged")
        _, s, m = review(objection=("C4",), upheld=("C4",), recheck=True)
        self.assertEqual(m["selected"], ["C1", "C2"])
        self.assertEqual([e["cid"] for e in s.events if e["stage"] == "reconsider_verdict"], ["C4"])

    def test_parent_control_and_rejected_card_wire_parity(self):
        # Captured using these synthetic fixtures with the 6d9774e scope and reconsider sources.
        for options, fingerprint in [
            ({}, "d92f7b26b545930513b9c81996c84cd589a55dfc2e225525cb0c47c2048d04b9"),
            (dict(objection=["C4"], upheld=["C4"], recheck=True),
             "acc66f620d5c97837e891cdf5c1784259a33e45971502866511b34f33abaab74")
        ]:
            h, _, _ = review(enabled=False, **options)
            self.assertEqual(sha256(json.dumps(h.llm.calls, ensure_ascii=False).encode()).hexdigest(), fingerprint)

    def test_semantic_errors_are_not_structural_claims(self):
        def alter(text):
            def setup(s, pool):
                pool["C2"]["text"] = text
                s.events[3]["candidate"] = deepcopy(pool["C2"])
            return setup
        for text in ["At North, the relative reduction in late orders was 50%.",
                     "The North extension reported a reduction of 50% in a separate group."]:
            _, _, m = review(setup=alter(text), choice=NONE)
            self.assertNotIn("C2", m["selected"])
            # A bad initial check and wrong subsequent decisions can still admit it.
            _, _, wrong = review(setup=alter(text))
            self.assertIn("C2", wrong["selected"])

    def test_preserve_fill_is_never_replaced_or_promoted_to_pick(self):
        facets = [dict(part="Rates", ids=["C1", "C2"]), dict(part="Time", ids=["C3"])]
        _, _, m = review(picked=("C1",), facets=facets)
        self.assertEqual(m["selected"], ["C1", "C3", "C2"])
        _, _, m = review(picked=("C1",), facets=facets, objection=["C3"])
        self.assertEqual(m["withheld_fills"], ["C3"])
        self.assertEqual(m["selected"], ["C1", "C2"])

    def test_unchanged_writer_gates_and_actual_article_rendering(self):
        for kwargs, status in [({}, "bound"), (dict(local=False), "removed"),
                               (dict(safe=False), "writer_fallback"), (dict(use=False), "unused")]:
            with self.subTest(status=status):
                h, s, _ = review()
                result = write(h, s, **kwargs)
                audit = add.terminal(s)
                self.assertEqual(audit["status"], status)
                self.assertEqual(audit["uid"], "U3")
                self.assertEqual(s.events[-1]["attempts"], 4)
                self.assertFalse(export.verbatim_issues(s))
                if status == "bound":
                    self.assertEqual(audit["final_positions"], [3])
                    self.assertEqual(result["sentences"][2]["sentence3"]["supported_citations"], ["1"])
                    self.assertEqual(len(result["references"]), 2)
                if status == "writer_fallback":
                    self.assertTrue(audit["raw_card_present"])
