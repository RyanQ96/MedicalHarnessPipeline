"""Fictional moving displays. Run with system python3 -IBS, without a model."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
# Installs the socket audit hook, import stub and test-only schema adapter.
from research.frozen_scope25.test_suffix import Device, Stop, payload

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import export, full_writer, llm, reconsider, scope_appeal, scope_synthesis as scope, study_binding
from medharness.pipeline import Harness, State
from research.frozen_scope25.appeal import FrozenAppeal
from research.frozen_scope25.suffix import FrozenScope, UneditedScope


PREFIX = ("scope_review", "scope_pick", "scope_revision", "scope_appeal")
WRITER = ["write", "complete", "local", "whole"]
FACETS = [dict(part=name, ids=[cid]) for name, cid in [
    ("chimes", "C3"), ("glow", "C1"), ("speed", "C2")]]


def digest(raw):
    return sha256(raw).hexdigest()


def event(s, stage):
    row, = [e for e in s.events if e["stage"] == stage]
    return row


def display(name):
    s = State(name, f"How did the {name} display change in glow, speed and chimes?")
    cards = []
    for i, (topic, result) in enumerate([
        ("glow", f"The {name} lanterns glowed brighter."),
        ("speed", f"The {name} wheels turned more slowly."),
        ("chimes", f"The {name} bells sounded twice.")]):
        key = f"9900000000{i}"
        doc = s.docs[key] = dict(key=key, pmid=key, title=f"{name} display — {topic}", year=2003,
                                 abstract=f"Methods: We rotated the {name} display. {result} We used brass parts.")
        lines = Harness.spans_of(None, doc)
        s.spans.update({a["id"]: a for a in lines})
        node = study_binding.graph(lines, dict(conditions=2))
        s.events.append(dict(stage="report_read", key=key, sources=node["sources"]))
        cards.append(dict(text=result, spans=[key + "#a1", key + "#a2"]))
    # Native eligibility walks the answer, reversed merge history, then accepted checks.
    s.answer = cards[:1]
    s.evidence = cards[1]["spans"] + cards[0]["spans"]
    s.events.extend([
        dict(stage="report_merge", papers=list(s.docs), answer=cards[1:2]),
        dict(stage="study_map", **node),
        dict(stage="study_check", key=key, candidate=cards[2], result_ids=cards[2]["spans"][:1],
             accepted=True, repair=False, flags=[], error=None, response=dict(supported=True)),
        dict(stage="study_merge", answer=s.answer)])
    return s


class UneditedTest(Device):
    def make_case(self, cfg):
        cfg["scope_synthesis"].update(facet_appeal=True, guard_challenged_fills=True)
        self.cfg = cfg
        self.veto = []
        case, self.wires = self.freeze(display("Oriole"))
        return case

    def scripted(self, stage, raw):
        if stage == "scope_appeal":
            value = dict(violations=[dict(id=i, reason="FRESH_VERDICT") for i in self.veto])
        elif stage == "contrast":
            a, b = list(payload(raw)["records"])[:2]
            value = dict(left=a, right=b, kind="scope",
                         text="The two displays were tested for different mechanical and sensory effects.")
        elif stage == "contrast_check":
            value = dict(supported=True, reason="")
        else:
            return super().scripted(stage, raw)
        self.calls.append((stage, raw))
        return dict(prompt=31, completion=9, finish="stop", value=value)

    def native(self, initial, picked, disputed, *, evidence):
        """Run native G independently. Intercept only serialized HTTP and writer I/O."""
        cfg, s = deepcopy(self.cfg), deepcopy(initial)
        cfg["scope_synthesis"]["facet_appeal"] = evidence
        h = SimpleNamespace(cfg=cfg, llm=llm.LLM(**cfg["llm"]))
        wires = {}
        stages = {scope._RELATE: "contrast", scope._AUDIT: "contrast_check",
                  study_binding._VERIFY: "recheck_source", reconsider._SCOPE: "recheck_scope",
                  reconsider._NOVEL: "recheck_novel", reconsider._CHECK_LIMITS: "recheck_limits"}

        def respond(req, timeout):
            raw = req.data
            body = json.loads(raw)
            if len(wires) < 4:
                stage = PREFIX[len(wires)]
                wires[stage] = raw
                if stage == "scope_appeal" and not evidence:
                    raise Stop()
            else:
                stage = stages[body["messages"][0]["content"]]
            if stage == "scope_review":
                value = dict(facets=FACETS)
            elif stage == "scope_pick":
                value = dict(ids=picked)
            elif stage == "scope_revision":
                value = dict(violations=[dict(id=i, reason="PRIVATE_OBJECTION") for i in disputed])
            else:
                value = self.scripted(stage, raw)["value"]
            choice = dict(message=dict(content=json.dumps(value)), finish_reason="stop")
            return BytesIO(json.dumps(dict(model=body["model"], choices=[choice],
                                           usage=dict(prompt_tokens=20, completion_tokens=10))).encode())

        http = SimpleNamespace(Request=llm.urllib.request.Request, urlopen=respond)
        with patch.object(llm, "urllib", SimpleNamespace(request=http, error=llm.urllib.error)):
            shared = scope.prepare(h, s)
            if not evidence:
                with self.assertRaises(Stop):
                    scope.finish(h, s, shared, "G")
                return s, wires
            scope.finish(h, s, shared, "G")
            reconsider.run(h, s)
            full_writer.deliver(h, s, backend=self.scripted)
        return s, export.render(s, "lab", "unit")

    def freeze(self, initial, picked=("C2", "C1"), disputed=("C3", "C2")):
        s, wires = self.native(initial, list(picked), disputed, evidence=False)
        pool = event(s, "scope_pool")
        s.events = s.events[:s.events.index(event(s, "scope_review"))]
        case = UneditedScope(deepcopy(self.cfg), s, pool["new_reports"], deepcopy(pool["candidates"]),
                             digest(wires["scope_review"]))
        selected = list(payload(wires["scope_revision"])["proposals"])
        challenged = list(payload(wires["scope_appeal"])["proposals"])
        direct = [i for i in selected if i in picked]
        return FrozenAppeal(case, pool["facets"], selected, challenged, direct,
                            list(map(digest, wires.values()))), wires

    def test_original_bytes_and_checkpoint(self):
        c = self.case
        self.assertNotIsInstance(c.case, FrozenScope)
        for attr in ("old", "replacement", "first_wire", "run"):
            self.assertFalse(hasattr(c.case, attr))
        before = deepcopy(c)
        first = c.first_wire()
        self.assertEqual(first, c.first_wire())
        self.assertFalse(self.calls)
        self.assertEqual(list(self.wires), list(PREFIX))
        self.assertEqual(list(c.case.candidates), ["C1", "C2", "C3"])
        self.assertEqual(c.selected, ["C2", "C1", "C3"])
        self.assertEqual(c.challenged, ["C2", "C3"])
        self.assertEqual(list(payload(first)["proposals"]), c.challenged)
        self.assertEqual(set(payload(first)), {"question", "proposals"})
        for cid, item in payload(first)["proposals"].items():
            row = c.case.candidates[cid]
            report, = item["reports"]
            self.assertEqual(item["text"], row["text"])
            self.assertEqual(list(report["evidence"].items()),
                             [(sid, c.case.state.spans[sid]["text"]) for sid in row["spans"]])
        self.assertEqual(list(report["report_context"]), [report["pmid"] + "#a0"])
        self.assertNotIn(b"PRIVATE_OBJECTION", first)
        self.assertNotIn("supported", json.loads(first)["messages"][1]["content"])
        out = self.execute()
        self.assertEqual(self.calls[0], ("scope_appeal", first))
        self.assertFalse(set(self.wires.values()).intersection(w for _, w in self.calls))
        self.assertEqual(c, before)
        s, n, checkpoint = out["state"], out["historical_events"], out["checkpoint"]
        self.assertEqual(s.events[:n-1], before.case.state.events)
        self.assertEqual(s.events[n-1]["stage"], "scope_pool")
        self.assertEqual(s.events[n-1]["candidates"], c.case.candidates)
        self.assertEqual(s.events[n]["stage"], "scope_appeal")
        self.assertNotIn("PRIVATE_OBJECTION", str(s.events))
        self.assertFalse(set(PREFIX[:3]) & {e["stage"] for e in s.events})
        self.assertEqual(checkpoint["mode"], "unedited")
        self.assertNotIn("pre_edit_sha256", checkpoint)
        self.assertEqual(checkpoint["consumed_sha256"], {k: digest(w) for k, w in self.wires.items()})
        self.assertEqual(checkpoint["original_review_sha256"], checkpoint["consumed_sha256"]["scope_review"])
        self.assertEqual(checkpoint["first_wire_sha256"], digest(first))
        self.assertEqual(checkpoint["candidates_sha256"],
                         digest(json.dumps(c.case.candidates, ensure_ascii=False).encode()))
        for key in ("facets", "direct_picked", "selected", "challenged"):
            self.assertEqual(checkpoint[key], getattr(c, key))

    def test_merge_only_candidates_need_no_study_check_or_edit(self):
        s = display("Lark")
        merge = event(s, "report_merge")
        extra = event(s, "study_check")["candidate"]
        merge["answer"].append(extra)
        s.evidence.extend(extra["spans"])
        s.events = [e for e in s.events if e["stage"] not in ("study_map", "study_check")]
        case, _ = self.freeze(s, picked=("C3", "C2", "C1"))
        result = self.execute(case)
        self.assertEqual(result["state"].answer, [case.case.candidates[i] for i in case.selected])
        self.assertEqual([tag for tag, _ in self.calls],
                         ["scope_appeal", "contrast", "contrast_check", *WRITER])

    def test_shared_report_lines_stay_with_each_challenged_card(self):
        s = display("Wren")
        a, b, _ = s.docs
        row, = s.answer
        row.update(text="The Wren lanterns glowed brighter and the wheels turned more slowly.",
                   spans=[a + "#a2", b + "#a1", a + "#a1"])
        case, _ = self.freeze(s, disputed=("C1", "C2"))
        proposals = payload(case.first_wire())["proposals"]
        self.assertEqual(list(proposals), ["C2", "C1"])
        self.assertEqual([r["pmid"] for r in proposals["C1"]["reports"]], [a, b])
        self.assertEqual([list(r["evidence"]) for r in proposals["C1"]["reports"]],
                         [[a + "#a2", a + "#a1"], [b + "#a1"]])
        self.assertEqual(list(proposals["C2"]["reports"][0]["evidence"]), [b + "#a1", b + "#a2"])
        self.assertFalse(self.calls)

    def test_independent_cases_and_native_suffix_parity(self):
        for name, picked, veto, expected in [
                ("Oriole", ["C2", "C1"], [], ["contrast", "contrast_check"]),
                ("Lyre", ["C3", "C1"], [], ["contrast", "contrast_check"]),
                ("Kite", ["C2", "C1"], ["C2"], ["recheck_source", "recheck_scope",
                                               "recheck_novel", "recheck_limits"])]:
            with self.subTest(name=name):
                initial = display(name)
                disputed = ["C3", "C2"]
                self.veto = veto
                case, consumed = self.freeze(initial, picked, disputed)
                self.assertEqual(case.selected, picked + [next(i for i in disputed if i not in picked)])
                self.calls.clear()
                native, row = self.native(initial, picked, disputed, evidence=True)
                wires = self.calls[:]
                self.calls.clear()
                self.assertEqual(case.first_wire(), wires[0][1])
                result = self.execute(case)
                self.assertEqual(self.calls, wires)
                self.assertEqual([stage for stage, raw in wires], ["scope_appeal", *expected, *WRITER])
                self.assertTrue(all(b"PRIVATE_OBJECTION" not in raw and raw not in consumed.values()
                                    for _, raw in self.calls))
                self.assertEqual(native.answer, result["state"].answer)
                self.assertEqual(native.evidence, result["state"].evidence)
                self.assertEqual(result["export"], row)
                self.assertEqual(export.verbatim_issues(result["state"]), [])
                self.assertFalse(event(result["state"], "full_writer")["fallback"])
                self.assertIn(name, row["response_str"])
                self.assertEqual(len(row["references"]), 2)

    def test_guard_and_fills_are_independent_of_pins(self):
        direct, _ = self.freeze(display("Oriole"), picked=("C2", "C1", "C3"))
        self.assertEqual(direct.expected_sha256, self.case.expected_sha256)
        self.assertEqual(direct.first_wire(), self.case.first_wire())
        unguarded = deepcopy(self.case)
        unguarded.case.cfg["scope_synthesis"]["guard_challenged_fills"] = False
        for case, keep in [(self.case, ["C2", "C1"]), (direct, direct.selected), (unguarded, direct.selected)]:
            result = self.execute(case)
            merge = event(result["state"], "scope_merge")
            self.assertEqual(merge["selected"], keep)
            self.assertEqual(merge.get("withheld_fills", []), ["C3"] if case is self.case else [])
            self.assertEqual(result["checkpoint"]["guard_challenged_fills"], case is not unguarded)
            self.assertEqual(event(result["state"], "reconsider_action")["action"], "STOP")
            self.assertEqual([r["text"] for r in result["state"].answer],
                             [case.case.candidates[i]["text"] for i in keep])

    def test_all_challenged_fills_never_restored_by_fallback(self):
        case, _ = self.freeze(display("Gull"), picked=(), disputed=("C1", "C2", "C3"))
        result = self.execute(case)
        s = result["state"]
        self.assertEqual([stage for stage, raw in self.calls], ["scope_appeal"])
        self.assertEqual(event(s, "scope_merge")["withheld_fills"], case.selected)
        self.assertEqual(event(s, "reconsider_action")["action"], "STOP")
        self.assertEqual(event(s, "full_writer")["reason"], "no_single_report")
        self.assertEqual(s.answer, [])
        self.assertEqual(result["export"]["references"], [])

    def reject(self, case):
        with self.assertRaises(ValueError):
            case.first_wire()
        with self.assertRaises(ValueError):
            self.execute(case)
        self.assertFalse(self.calls)

    def test_wrong_projection_and_pins(self):
        c, base = self.case, self.case.case
        for bad in [replace(c, case=object()), replace(c, direct_picked=None),
                    replace(c, selected=c.selected[::-1]), replace(c, challenged=[]),
                    replace(c, challenged=c.challenged[::-1]), replace(c, challenged=["C3", "C3"]),
                    replace(c, direct_picked=["C1", "C2"]), replace(c, direct_picked=["C9"]),
                    replace(c, facets=[dict(f, reason="PRIVATE") for f in c.facets]),
                    replace(c, expected_sha256=c.expected_sha256[:-1]),
                    replace(c, expected_sha256=c.expected_sha256[::-1]),
                    replace(c, case=replace(base, expected_sha256=c.expected_sha256[1]))]:
            self.reject(bad)
        for i in range(4):
            pins = c.expected_sha256[:]
            pins[i] = "0" * 64
            self.reject(replace(c, expected_sha256=pins))
        for group, changes in [("scope_synthesis", dict(view="T")), ("scope_synthesis", dict(facet_appeal=1)),
                               ("reconsider", dict(mode="rule")), ("reconsider", dict(confirm=False)),
                               ("full_writer", dict(enabled=False)), ("full_writer", dict(outcome_map="direct"))]:
            bad = deepcopy(c)
            bad.case.cfg[group].update(changes)
            self.reject(bad)

    def test_ordered_pool_and_prefix_misuse(self):
        c, base = self.case, self.case.case
        pool = base.candidates
        for bad in [replace(base, candidates=dict(reversed(pool.items()))),
                    replace(base, candidates=dict(pool, C1=dict(reversed(pool["C1"].items())))),
                    replace(base, candidates=dict(pool, C2=dict(pool["C2"], text="A different wheel."))),
                    replace(base, candidates=dict(pool, C3=dict(pool["C3"], spans=pool["C3"]["spans"][::-1]))),
                    replace(base, papers=base.papers * 2), replace(base, papers=base.papers[::-1]),
                    replace(base, papers=["missing"])]:
            self.reject(replace(c, case=bad))
        for change in [
                lambda s: s.events.append(dict(stage="scope_review")),
                lambda s: s.events.append(dict(stage="scope_revision", response={})),
                lambda s: s.events.append(dict(stage="scope_pool")),
                lambda s: s.events.append(dict(stage="full_writer")),
                lambda s: s.events.append({}),
                lambda s: s.events.append(dict(stage="study_pick", selected=[dict(reason="PRIVATE")])),
                lambda s: s.events[0].update(response=dict(supported=True)),
                lambda s: s.events[0].update(usage=dict(raw="PRIVATE")),
                lambda s: event(s, "study_check").update(response=dict(supported=1)),
                lambda s: event(s, "study_check").update(response=dict(supported=False)),
                lambda s: event(s, "study_check").update(response=dict(supported=True, reason="PRIVATE")),
                lambda s: event(s, "study_map").update(reason="PRIVATE"),
                lambda s: event(s, "study_map")["findings"].append(dict(reason="PRIVATE")),
                lambda s: event(s, "study_check").update(accepted=1),
                lambda s: event(s, "study_check").update(result_ids=["bad"]),
                lambda s: event(s, "study_merge").update(answer=[]),
                lambda s: s.evidence.clear(),
                lambda s: s.events.append(deepcopy(event(s, "study_map"))),
                lambda s: s.spans[pool["C1"]["spans"][0]].update(text="Other display."),
                lambda s: s.spans[pool["C2"]["spans"][0]].update(id="wrong"),
                lambda s: s.spans.pop(pool["C3"]["spans"][1])]:
            bad = deepcopy(c)
            change(bad.case.state)
            with self.subTest(line=change.__code__.co_firstlineno):
                self.reject(bad)

    def test_incomplete_evidence_rejected_even_with_original_pins(self):
        initial = display("Finch")
        key = event(initial, "study_map")["key"]
        doc = initial.docs[key]
        doc["abstract"] = doc["abstract"].replace("We used brass parts.", "x" * 3100 + ".")
        initial.spans.update({a["id"]: a for a in Harness.spans_of(None, doc)})
        case, _ = self.freeze(initial)
        self.reject(case)
        initial = display("Heron")
        event(initial, "study_check")["candidate"]["spans"] *= 2
        case, _ = self.freeze(initial)
        self.reject(case)

    def test_no_prefix_or_duplicate_transport(self):
        # Try both a forbidden stage and the exact consumed bytes under a permitted writer tag.
        for tag in PREFIX[:3]:
            def forbidden(h, s, *args, **kwargs):
                scope._call(s, h.llm, tag, "unexpected", {}, {}, 1)

            with patch.object(scope, "appeal_and_merge", forbidden), self.assertRaisesRegex(ValueError, "consumed"):
                self.execute()
            self.assertFalse(self.calls)
        for raw in self.wires.values():
            self.calls.clear()
            with patch.object(full_writer.protocol, "wire", return_value=raw), self.assertRaisesRegex(
                    ValueError, "consumed"):
                self.execute()
            self.assertEqual([tag for tag, _ in self.calls], ["scope_appeal", "contrast", "contrast_check"])

    def test_first_wire_drift_and_unexpected_route(self):
        view = scope_appeal.view
        builds = 0

        def drift(*args):
            nonlocal builds
            builds += 1
            proposals = view(*args)
            if builds == 2:
                proposals["C2"]["text"] += " Changed."
            return proposals

        with patch.object(scope_appeal, "view", drift), self.assertRaisesRegex(ValueError, "first wire drift"):
            self.execute()
        self.assertFalse(self.calls)

        def unexpected(h, s, *args, **kwargs):
            scope._call(s, h.llm, "unrecognized", "", {}, {}, 1)

        with patch.object(scope, "compare", unexpected), self.assertRaisesRegex(ValueError, "unexpected route"):
            self.execute()
        self.assertEqual([stage for stage, raw in self.calls], ["scope_appeal"])

    def test_external_duplicate_interrupt_and_offline_restoration(self):
        self.veto = ["C2"]
        self.execute()
        wires = self.calls[:]
        original = llm.urllib, full_writer.HTTPConnection, scope._call
        for pos, (_, wire) in enumerate(wires):
            for stop in (RuntimeError("duplicate"), Stop()):
                self.calls.clear()

                def guarded(stage, raw):
                    if raw == wire:
                        raise stop
                    return self.scripted(stage, raw)

                with self.assertRaises(type(stop)) as caught:
                    self.execute(transport=guarded)
                self.assertIs(caught.exception, stop)
                self.assertEqual(self.calls, wires[:pos])
                self.assertEqual((llm.urllib, full_writer.HTTPConnection, scope._call), original)

    def test_prefix_isolation_and_native_failure(self):
        before = deepcopy(self.case)

        def guarded(stage, raw):
            with self.assertRaisesRegex(ValueError, "nested suffix"):
                self.case.first_wire()
            answer = self.scripted(stage, raw)
            if stage == "scope_appeal":
                answer.update(finish="length", value=None)
            if stage == "whole":
                answer["value"]["unexpected"] = True
            return answer

        result = self.execute(transport=guarded)
        s = result["state"]
        self.assertEqual(event(s, "scope_appeal")["error"], "incomplete")
        self.assertEqual(event(s, "scope_merge")["withheld_fills"], ["C3"])
        self.assertEqual(event(s, "full_writer")["reason"], "whole_failure")
        self.assertEqual(s.answer, event(s, "full_writer")["original"])
        self.assertEqual(self.case, before)
        s.events.clear()
        s.answer.clear()
        self.assertEqual(self.case, before)


if __name__ == "__main__":
    unittest.main()
