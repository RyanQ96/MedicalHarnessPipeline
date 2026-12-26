"""Run as a standalone, isolated process from the checkout root."""
import sys


def deny_sockets(event, args):
    if event.startswith("socket."):
        raise BaseException("socket blocked")


sys.addaudithook(deny_sockets)

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from sysconfig import get_path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.modules["tantivy"] = ModuleType("tantivy")
# -S excludes the system packages. This host provides jsonschema 3.2.
sys.path.extend([get_path("purelib"), get_path("platlib"),
                 "/usr/lib/python3.9/site-packages", "/usr/lib64/python3.9/site-packages"])
import jsonschema

from medharness import _writer_contract as protocol, export, full_writer, llm, scope_synthesis as scope
from medharness.pipeline import State
from research.frozen_scope25.suffix import FrozenScope


def compatible(schema):
    """Test-only adapter. These writer schemas use the same vocabulary in both drafts."""
    def check(node):
        if node.keys() - {"type", "properties", "additionalProperties", "required", "items",
                          "minItems", "maxItems", "minLength", "enum"}:
            raise AssertionError("unexpected schema keyword")
        for child in node.get("properties", {}).values():
            check(child)
        if "items" in node:
            check(node["items"])

    check(schema)
    return jsonschema.Draft7Validator(schema)


def native_wire(cfg, state, papers):
    """Obtain the pin separately with the actual prepare() and LLM.chat()."""
    wires = []

    def respond(req, timeout):
        wires.append(req.data)
        choice = dict(message=dict(content='{"facets":[]}'), finish_reason="stop")
        return BytesIO(json.dumps(dict(choices=[choice], usage=dict(prompt_tokens=1, completion_tokens=1))).encode())

    http = SimpleNamespace(Request=llm.urllib.request.Request, urlopen=respond)
    h = SimpleNamespace(cfg=cfg, llm=llm.LLM(**cfg["llm"]))
    s = deepcopy(state)
    with patch.object(scope.scope_selection, "select", return_value=papers), \
            patch.object(llm, "urllib", SimpleNamespace(request=http, error=llm.urllib.error)):
        scope.prepare(h, s)
    wire, = wires
    return wire, s.events[-1]["candidates"]


def payload(raw):
    return json.loads(json.loads(raw)["messages"][1]["content"])


class Stop(BaseException):
    pass


class Device(unittest.TestCase):
    def setUp(self):
        if not hasattr(jsonschema, "Draft202012Validator"):
            adapter = patch.object(jsonschema, "Draft202012Validator", compatible, create=True)
            adapter.start()
            self.addCleanup(adapter.stop)
        cfg = dict(llm=dict(base_url="http://invalid.invalid", model=protocol.QWEN, seed=77),
                   verifier=dict(base_url="http://invalid.invalid", model=protocol.GPT,
                                 seed=88, reasoning_effort="low"),
                   focus=dict(max_sentences=4), scope_synthesis=dict(view="G"),
                   reconsider=dict(mode="check", confirm=True),
                   full_writer=dict(enabled=True, order="uses_first", revision="preserve_explicit",
                                    relation_completion=True))
        self.calls = []
        self.case = self.make_case(cfg)

    def make_case(self, cfg):
        s = State("toy", "How did the paper feeders compare on jams and noise?")
        for key, title, lines in [
                ("a", "Feeder α", ["Both devices used paper.", "Jam risk ratio for Amber versus Indigo was 1.3.",
                                    "Feeds used identical paper."]),
                ("b", "Acoustics", ["Indigo ran quietly."])]:
            s.docs[key] = dict(key=key, pmid=key, year=2000, title=title, abstract=" ".join(lines))
            for j, text in enumerate([title, *lines]):
                sid = f"{key}#{j}"
                view = "abstract" if j else "title"
                s.spans[sid] = dict(key=key, id=sid, text=text, view=view, section=view)
        old = dict(text="Jam risk ratio was 1.3 with Amber as the reference.", spans=["a#1", "a#2", "a#3"])
        new = dict(old, text=old["text"].replace("Amber", "Indigo"))
        s.answer = [dict(text="Indigo ran quietly.", spans=["b#1"])]
        s.evidence = ["b#1"]
        window = dict(key="a", sources=["a#0", *old["spans"]])
        s.events = [dict(stage="report_read", **window),
                    dict(stage="study_map", name="Feeder", edges={"conditions": ["a#3"]},
                         registrations={"z": [], "a": []}, findings=[], **window),
                    dict(stage="study_check", key="a", accepted=True, candidate=old,
                         result_ids=old["spans"][:2], error=None, flags=[]),
                    dict(stage="study_merge", answer=[old]), dict(stage="study_merge", answer=s.answer)]
        self.base, pool = native_wire(cfg, s, ["a"])
        return FrozenScope(cfg, s, ["a"], pool, old, new, sha256(self.base).hexdigest())

    def scripted(self, stage, raw):
        self.calls.append((stage, raw))
        data = payload(raw)
        if stage == "write":
            value = dict(sentences=[dict(uses=[r["id"]], text=r["text"]) for r in data["cards"]])
        elif stage == "complete":
            value = {p["position"]: p["draft"] for p in data["positions"]}
        elif stage == "local":
            value = dict(sentences=[dict(index=c["index"], supported=True, defect="") for c in data["cases"]])
        else:
            veto = dict(violations=[dict(id="C2", reason="unrequested")])
            value = dict(scope_review=dict(facets=[dict(part="jams", ids=["C2", "C2", "absent"]),
                                                   dict(part="noise", ids=["C1"])]),
                         scope_pick=dict(ids=["C1", "C2"]), scope_revision=veto, scope_appeal=veto,
                         recheck_source=dict(supported=True, reason=""), recheck_scope=dict(request=1, line=2, reason=""),
                         recheck_novel=dict(decision="add", reason=""), recheck_limits=dict(compatible=True, reason=""),
                         whole=dict(reject=[], residual_safe=True, defect=""))[stage]
        return dict(prompt=20, completion=10, finish="stop", value=value)

    def execute(self, case=None, transport=None):
        return (case or self.case).run(transport or self.scripted, team_id="lab", submission_id="unit")


class DeviceTest(Device):
    def test_native_suffix(self):
        before = deepcopy(self.case)
        body, user = json.loads(self.base), payload(self.base)
        self.assertEqual(user["options"]["C2"]["finding"], self.case.old["text"])
        user["options"]["C2"]["finding"] = self.case.replacement["text"]
        body["messages"][1]["content"] = json.dumps(user, ensure_ascii=False)
        first = self.case.first_wire()
        self.assertEqual(first, json.dumps(body).encode())
        outcome = self.execute()
        self.assertEqual(self.case, before)
        self.assertEqual(self.calls[0], ("scope_review", first))
        self.assertEqual([tag for tag, _ in self.calls], [
            "scope_review", "scope_pick", "scope_revision", "scope_appeal", "recheck_source",
            "recheck_scope", "recheck_novel", "recheck_limits", "write", "complete", "local", "whole"])
        requests = [json.loads(raw) for _, raw in self.calls]
        self.assertEqual([r["max_tokens"] for r in requests],
                         [1050, 380, 540, 1600, 1536, 540, 1280, 1536, 2048, 2048, 3072, 3072])
        self.assertEqual([r["seed"] for r in requests], [77, 77, 77, 88, 88, 77, 88, 88, 0, 0, 0, 0])
        pick = payload(self.calls[1][1])
        self.assertFalse(pick["candidates"]["C2"]["earlier"])
        self.assertIn(["C2", "conditions", "a#3"], pick["edges"])
        s, row = outcome["state"], outcome["export"]
        n = outcome["historical_events"]
        self.assertEqual(s.events[:n], before.state.events)
        pool = s.events[n + 1]
        self.assertEqual(pool["eligible"], ["C1", "C2"])
        self.assertEqual(pool["new_reports"], ["a"])
        self.assertEqual(pool["facets"][0]["ids"], ["C2"])
        self.assertEqual(pool["candidates"]["C2"], self.case.replacement)
        self.assertFalse(s.events[-1]["fallback"])
        self.assertEqual(s.events[-1]["status"], "global_checked")
        projection = full_writer.project(s)[0]
        self.assertEqual(self.calls[8][1], protocol.wire("write", protocol.WRITE, projection,
                                                       protocol.schema(projection, "B")))
        self.assertEqual(s.evidence, ["b#1", "a#1", "a#2", "a#3", "a#0"])
        self.assertEqual(row["metadata"], dict(team_id="lab", submission_id="unit", info_need_id=s.qid,
                                               info_need=s.question))
        self.assertEqual(row["sentences"][1]["sentence2"]["text"], self.case.replacement["text"])
        self.assertEqual(row["references"][1]["ref_excerpt"], " ... ".join(s.spans[i]["text"] for i in s.evidence[1:]))
        self.assertEqual(export.verbatim_issues(s), [])

    def test_reject_before_transport(self):
        c = self.case
        for bad in [replace(c, expected_sha256="0" * 64), replace(c, old=c.state.answer[0]),
                    replace(c, old=dict(c.old, text="Unknown card.")),
                    replace(c, replacement=dict(c.replacement, text=c.replacement["text"] + "!")),
                    replace(c, replacement=dict(c.replacement, spans=c.old["spans"][::-1])),
                    replace(c, candidates=dict(reversed(c.candidates.items())))]:
            with self.assertRaises(ValueError):
                self.execute(bad)
        for mutate in [lambda s: s.events.append(s.events[2]), lambda s: s.events.append(dict(stage="scope_pool")),
                       lambda s: s.events[2].update(result_ids=["a#2"]), lambda s: s.spans["a#2"].update(id="a#3"),
                       lambda s: s.events[2].update(orientation_span="a#1"), lambda s: s.events[2].update(accepted=False),
                       lambda s: s.events[2].update(context_ids=[]), lambda s: s.events[1].update(sources=["a#2"]),
                       lambda s: s.spans["a#2"].update(text="No comparison."),
                       lambda s: s.docs["a"].update(title="different")]:
            bad = deepcopy(c)
            mutate(bad.state)
            with self.assertRaises(ValueError):
                self.execute(bad)
        self.assertEqual(self.calls, [])

    def test_collision_and_retained_even_if_pinned(self):
        for card in [self.case.old, dict(self.case.replacement, text=self.case.replacement["text"].upper())]:
            c = deepcopy(self.case)
            c.state.answer.append(card)
            wire, candidates = native_wire(c.cfg, c.state, c.papers)
            with self.assertRaises(ValueError):
                self.execute(replace(c, candidates=candidates, expected_sha256=sha256(wire).hexdigest()))
        self.assertEqual(self.calls, [])

    def test_only_historical_support_boolean_preserved_for_registration_carry(self):
        self.case.state.events[2]["response"] = {"supported": True}
        result = self.execute()
        self.assertEqual(result["state"].events[2]["response"], {"supported": True})
        self.assertEqual(result["state"].events[2]["candidate"], self.case.old)
        self.assertFalse(result["state"].events[-1]["fallback"])
        for fake in ({"supported": 1}, {"supported": True, "reason": "private"}, {"supported": False}):
            self.case.state.events[2]["response"] = fake
            with self.assertRaises(ValueError):
                self.case.first_wire()
        self.case.state.events[2]["response"] = {"supported": True}
        self.case.state.events[0]["response"] = {"supported": True}
        with self.assertRaises(ValueError):
            self.case.first_wire()

    def test_duplicate_interrupt(self):
        self.execute()
        wires = dict(self.calls)
        for tag in ["scope_review", "recheck_limits", "write", "whole"]:
            stop = Stop()
            denied = sha256(wires[tag]).digest()

            def guarded(stage, raw):
                if sha256(raw).digest() == denied:
                    raise stop
                return self.scripted(stage, raw)

            with self.assertRaises(Stop) as caught:
                self.execute(transport=guarded)
            self.assertIs(caught.exception, stop)

    def test_transport_failure_and_unexpected_route(self):
        for tag in ["scope_review", "local"]:
            error = RuntimeError("transport failed")

            def failing(stage, raw):
                if stage == tag:
                    raise error
                return self.scripted(stage, raw)

            with self.assertRaises(RuntimeError) as caught:
                self.execute(transport=failing)
            self.assertIs(caught.exception, error)
        self.calls.clear()
        with patch.object(scope, "finish", side_effect=lambda h, s, *a, **kw:
                          scope._call(s, h.llm, "unexpected", "", {}, {}, 1)):
            with self.assertRaisesRegex(ValueError, "unexpected route"):
                self.execute()
        self.assertEqual([stage for stage, _ in self.calls], ["scope_review"])

    def test_confirmation_restores_evidence(self):
        def veto(stage, raw):
            reply = self.scripted(stage, raw)
            if stage == "recheck_limits":
                reply["value"]["compatible"] = False
            return reply

        outcome = self.execute(transport=veto)
        self.assertEqual(outcome["state"].evidence, ["b#1"])
        self.assertEqual(outcome["state"].answer, self.case.state.answer)
        self.assertEqual(len(outcome["export"]["references"]), 1)

    def test_writer_schema_rejection(self):
        def extra_field(stage, raw):
            reply = self.scripted(stage, raw)
            if stage == "write":
                reply["value"]["extra"] = True
            return reply

        s = self.execute(transport=extra_field)["state"]
        self.assertEqual(s.events[-1]["reason"], "write_failure")
        self.assertEqual(s.answer, s.events[-1]["original"])
        self.assertEqual(self.calls[-1][0], "write")

    def test_native_fallback_without_injection(self):
        def incomplete(stage, raw):
            reply = self.scripted(stage, raw)
            return dict(reply, finish="length")
        result = self.execute(transport=incomplete)
        self.assertEqual([tag for tag, _ in self.calls], ["scope_review", "write"])
        self.assertEqual(result["state"].answer, self.case.state.answer)
        self.assertTrue(result["state"].events[-1]["fallback"])
        self.assertNotIn(self.case.replacement["text"], result["export"]["response_str"])


if __name__ == "__main__":
    unittest.main()
