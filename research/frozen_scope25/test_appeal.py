"""Synthetic devices only. Run with python3 -IBS from the checkout root."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
# Installs the socket audit hook and tantivy stub before importing the harness.
from research.frozen_scope25.test_suffix import Device, Stop, native_wire, payload

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import unittest

from medharness import export, full_writer, llm, scope_synthesis as scope, study_binding
from medharness.pipeline import Harness, State
from research.frozen_scope25.appeal import FrozenAppeal
from research.frozen_scope25.suffix import FrozenScope


A, B = "90000000001", "90000000002"


def digest(raw):
    return sha256(raw).hexdigest()


def event(result, stage):
    found, = [e for e in result["state"].events if e["stage"] == stage]
    return found


class AppealTest(Device):
    def make_case(self, cfg):
        cfg["scope_synthesis"].update(facet_appeal=True, guard_challenged_fills=True)
        s = State("toy", "How did the paper feeders compare on jams and noise?")
        for key, title, text in [
            (A, "Feeder α", "Both devices used paper. Jam risk ratio for Amber versus Indigo was 1.3. "
             "Feeds used identical paper. Methods: We used matched settings."),
            (B, "Acoustics", "Indigo ran quietly.")]:
            doc = s.docs[key] = dict(key=key, pmid=key, year=2000, title=title, abstract=text)
            s.spans.update({sp["id"]: sp for sp in Harness.spans_of(None, doc)})
        node = study_binding.graph(Harness.spans_of(None, s.docs[A]), dict(conditions=5))
        old = dict(text="Jam risk ratio was 1.3 with Amber as the reference.", spans=node["sources"][1:4])
        new = dict(old, text=old["text"].replace("Amber", "Indigo"))
        s.answer = [dict(text="Indigo ran quietly.", spans=[B + "#a0"])]
        s.evidence = [B + "#a0"]
        s.events = [dict(stage="report_read", key=A, sources=node["sources"]),
                    dict(stage="study_map", **node),
                    dict(stage="study_check", key=A, accepted=True, candidate=old,
                         result_ids=old["spans"][:2], error=None, flags=[]),
                    dict(stage="study_merge", answer=[old]), dict(stage="study_merge", answer=s.answer)]
        base, pool = native_wire(cfg, s, [A])
        self.veto = False
        return self.freeze(FrozenScope(cfg, s, [A], pool, old, new, digest(base)))

    def freeze(self, case, direct=("C1", "C2"), challenged=("C2",)):
        # Obtain pins independently from the native control. Stop at its fourth request.
        cfg = deepcopy(case.cfg)
        del cfg["scope_synthesis"]["facet_appeal"]
        facets = [dict(part="jams", ids=["C2"]), dict(part="noise", ids=["C1"])]
        wires = {}

        def capture(stage, raw):
            wires[stage] = raw
            if stage == "scope_appeal":
                raise Stop()
            value = dict(scope_review=dict(facets=facets), scope_pick=dict(ids=list(direct)),
                         scope_revision=dict(violations=[dict(id=i, reason="OLD_ONLY") for i in challenged]))[stage]
            return dict(prompt=12, completion=8, finish="stop", value=value)

        with self.assertRaises(Stop):
            self.execute(replace(case, cfg=cfg), capture)
        self.assertEqual(list(wires), ["scope_review", "scope_pick", "scope_revision", "scope_appeal"])
        self.control = wires
        selected = list(payload(wires["scope_revision"])["proposals"])
        ids = list(payload(wires["scope_appeal"])["proposals"])
        return FrozenAppeal(case, facets, selected, ids, list(direct), list(map(digest, wires.values())))

    def scripted(self, stage, raw):
        if stage == "scope_appeal":
            value = dict(violations=[dict(id="C2", reason="FRESH_ONLY")] if self.veto else [])
        elif stage == "contrast":
            value = dict(left="C1", right="C2", kind="scope",
                         text="One report measured noise while the other assessed jams.")
        elif stage == "contrast_check":
            value = dict(supported=True, reason="")
        else:
            return super().scripted(stage, raw)
        self.calls.append((stage, raw))
        return dict(prompt=20, completion=10, finish="stop", value=value)

    def test_native_request_pins(self):
        # Post-edit control with pick, revision and appeal checked against 105d398.
        self.assertEqual(self.case.expected_sha256, [
            "af08b339468dd8c6720a55bacc5008f700e48d08db76dc3ee6d276461371a032",
            "ad95bdc440e4db02feb1c53c02aae27a675b55884d9f845c89a01dff9a4f05ba",
            "fb8ee049d4d0516deb9abb4c368893a476750087d7fea9119e357fb365738c54",
            "39d615836639d6863788072e8a3e1602372dac7c3313b70643a5debdd30d19ab"])
        # Captured at the transport boundary of 9a7e3d0 finish on this device.
        self.assertEqual(digest(self.case.first_wire()),
                         "95968454f568c4c19af52f25e7889bd5de0a32e3c77b7b8c640efd9e42216ea5")
        for flag in (False, 1, "true"):
            base = deepcopy(self.case.case)
            base.cfg["scope_synthesis"]["facet_appeal"] = flag
            self.calls.clear()
            self.execute(base)
            self.assertEqual(self.calls[:4], list(self.control.items()))

    def test_first_wire_and_citations(self):
        before = deepcopy(self.case)
        raw = self.case.first_wire()
        self.assertFalse(self.calls)
        self.assertEqual(json.loads(raw)["seed"], 88)
        self.assertNotIn(b"OLD_ONLY", raw)
        card = before.case.replacement
        s = before.case.state
        report = dict(pmid=A, indexed_report_year=2000, title=s.docs[A]["title"],
                      evidence={sid: s.spans[sid]["text"] for sid in card["spans"]},
                      report_context={A + "#a3": s.spans[A + "#a3"]["text"]})
        self.assertEqual(payload(raw), dict(question=s.question, proposals={
            "C2": dict(text=card["text"], reports=[report])}))
        out = self.execute()
        self.assertEqual(self.case, before)
        self.assertEqual(self.calls[0], ("scope_appeal", raw))
        self.assertEqual([tag for tag, _ in self.calls],
                         ["scope_appeal", "contrast", "contrast_check", "write", "complete", "local", "whole"])
        self.assertFalse(set(self.control.values()).intersection(w for _, w in self.calls))
        self.assertEqual(out["checkpoint"]["consumed_sha256"], {k: digest(v) for k, v in self.control.items()})
        self.assertEqual(out["checkpoint"]["challenged"], ["C2"])
        state, n = out["state"], out["historical_events"]
        self.assertEqual(state.events[:n-1], s.events)
        self.assertEqual(state.events[n-1]["stage"], "scope_pool")
        self.assertNotIn("response", state.events[n-1])
        self.assertEqual(state.events[n]["stage"], "scope_appeal")
        self.assertFalse({"scope_review", "scope_pick", "scope_revision"} & {e["stage"] for e in state.events})
        self.assertEqual(event(out, "scope_merge")["selected"], ["C1", "C2"])
        self.assertTrue(event(out, "scope_merge")["relation"])
        self.assertFalse(event(out, "full_writer")["fallback"])
        self.assertEqual(state.answer[1], card)
        self.assertEqual(state.evidence, s.evidence + card["spans"])
        self.assertEqual(out["export"]["references"][1]["ref_excerpt"],
                         " ... ".join(report["evidence"].values()))
        self.assertEqual(export.verbatim_issues(state), [])

    def test_native_parity(self):
        for self.veto in (False, True):
            self.calls.clear()
            native = self.execute(self.case.case)
            self.assertEqual(self.calls[:3], list(self.control.items())[:3])
            expected = self.calls[3:]
            self.calls.clear()
            frozen = self.execute()
            self.assertEqual(self.calls, expected)
            for field in ("answer", "evidence"):
                self.assertEqual(getattr(native["state"], field), getattr(frozen["state"], field))
            self.assertEqual(native["export"], frozen["export"])

    def test_challenged_fill(self):
        fill = self.freeze(self.case.case, direct=("C1",))
        self.assertEqual(fill.first_wire(), self.case.first_wire())
        out = self.execute(fill)
        self.assertEqual(out["checkpoint"]["direct_picked"], ["C1"])
        self.assertEqual(event(out, "scope_merge")["withheld_fills"], ["C2"])
        self.assertEqual(event(out, "reconsider_action")["action"], "STOP")
        self.assertEqual(out["state"].answer, fill.case.state.answer)

    def test_double_rejection_and_confirmation(self):
        self.veto = True
        out = self.execute()
        self.assertEqual([tag for tag, _ in self.calls], [
            "scope_appeal", "recheck_source", "recheck_scope", "recheck_novel", "recheck_limits",
            "write", "complete", "local", "whole"])
        self.assertEqual(event(out, "scope_merge")["selected"], ["C1"])
        self.assertEqual(event(out, "scope_appeal")["response"]["violations"][0]["reason"], "FRESH_ONLY")
        self.assertFalse(any(b"FRESH_ONLY" in raw for _, raw in self.calls))
        self.assertTrue(event(out, "reconsider_verdict")["accept"])
        self.assertEqual(out["state"].answer[1]["spans"], self.case.case.replacement["spans"] + [A + "#t"])

        def deny(stage, raw):
            reply = self.scripted(stage, raw)
            if stage == "recheck_limits":
                reply["value"]["compatible"] = False
            return reply

        deleted = self.execute(transport=deny)
        self.assertEqual(deleted["state"].answer, self.case.case.state.answer)
        self.assertEqual(deleted["state"].evidence, [B + "#a0"])
        self.assertEqual(len(deleted["export"]["references"]), 1)

    def reject(self, case):
        with self.assertRaises(ValueError):
            case.first_wire()
        with self.assertRaises(ValueError):
            self.execute(case)
        self.assertFalse(self.calls)

    def test_no_challenge_and_invalid_projection(self):
        c = self.case
        for bad in [replace(c, challenged=[]), replace(c, challenged=["C3"]),
                    replace(c, challenged=["C2", "C2"]), replace(c, direct_picked=None),
                    replace(c, direct_picked=["C2"]), replace(c, selected=["C2", "C1"]),
                    replace(c, facets=[dict(part=" ", ids=["C2"])]),
                    replace(c, facets=[dict(part="jams", ids=["C2", "C2"])]),
                    replace(c, case=replace(c.case, expected_sha256="0" * 64))]:
            self.reject(bad)
        both = self.freeze(c.case, direct=("C2", "C1"), challenged=("C1", "C2"))
        self.assertEqual(list(payload(both.first_wire())["proposals"]), ["C2", "C1"])
        self.reject(replace(both, challenged=["C1", "C2"]))
        for flag in (False, 1, "true"):
            bad = deepcopy(c)
            bad.case.cfg["scope_synthesis"]["facet_appeal"] = flag
            self.reject(bad)
        for changes in (dict(mode="rule"), dict(confirm=False)):
            bad = deepcopy(c)
            bad.case.cfg["reconsider"].update(changes)
            self.reject(bad)

        def clear(stage, raw):
            reply = self.scripted(stage, raw)
            if stage == "scope_revision":
                reply["value"] = dict(violations=[])
            return reply

        self.execute(c.case, clear)
        self.assertNotIn("scope_appeal", dict(self.calls))

    def test_all_four_pins(self):
        pins = self.case.expected_sha256
        for i in range(4):
            self.reject(replace(self.case, expected_sha256=pins[:i] + ["0" * 64] + pins[i+1:]))
        self.reject(replace(self.case, expected_sha256=pins[:3]))
        self.reject(replace(self.case, expected_sha256=pins[::-1]))

    def test_bad_binding_even_with_matching_pins(self):
        for mutate in (lambda s: s.events.append(s.events[1]), lambda s: s.events.append(s.events[2]),
                       lambda s: s.events[2].update(result_ids=[A + "#a1"]),
                       lambda s: s.docs[A].update(abstract="Wrong offset. " + s.docs[A]["abstract"])):
            bad = deepcopy(self.case)
            mutate(bad.case.state)
            self.reject(bad)
        for text in ("Different source.", "x" * 3200 + "."):
            case = deepcopy(self.case.case)
            case.state.spans[B + "#a0"]["text"] = text
            if len(text) > 3000:
                case.state.docs[B]["abstract"] = text
            self.reject(self.freeze(case, challenged=("C1",)))
        case = deepcopy(self.case.case)
        node = dict(stage="study_map", key=B, sources=[B + "#a0"])
        case.state.events.extend([node, deepcopy(node)])
        self.reject(self.freeze(case, challenged=("C1",)))

    def test_fulltext_ownership(self):
        case = deepcopy(self.case.case)
        doc = case.state.docs[B]
        pmcid = "PMC" + B
        doc.update(pmcid=pmcid, passages={pmcid + ":7": dict(section="Noise", text=doc["abstract"])})
        line = Harness.spans_of(None, doc)[-1]
        case.state.spans[line["id"]] = line
        case.state.evidence = case.state.answer[0]["spans"] = [line["id"]]
        case.candidates["C1"] = deepcopy(case.state.answer[0])
        frozen = self.freeze(case, challenged=("C1",))
        report, = payload(frozen.first_wire())["proposals"]["C1"]["reports"]
        self.assertEqual(report["evidence"], {line["id"]: line["text"]})
        case.state.docs[A]["pmcid"] = pmcid
        self.reject(frozen)

    def test_duplicate_and_transport_interrupts(self):
        self.veto = True
        self.execute()
        wires = dict(self.calls)
        original = llm.urllib, full_writer.HTTPConnection, scope._call
        for tag in ("scope_appeal", "recheck_limits", "write", "whole"):
            for stop in (Stop(), RuntimeError("duplicate")):
                self.calls.clear()

                def guarded(stage, raw):
                    if raw == wires[tag]:
                        raise stop
                    return self.scripted(stage, raw)

                with self.assertRaises(type(stop)) as caught:
                    self.execute(transport=guarded)
                self.assertIs(caught.exception, stop)
                self.assertEqual(self.calls, list(wires.items())[:list(wires).index(tag)])
                self.assertEqual((llm.urllib, full_writer.HTTPConnection, scope._call), original)


if __name__ == "__main__":
    unittest.main()
