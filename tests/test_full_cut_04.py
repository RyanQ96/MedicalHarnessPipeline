"""No files, model or index. Synthetic warehouse addresses and local wire builders only."""

from dataclasses import replace
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from scripts import full_cut_04 as m


def inventory(binding=False):
    st = m.State("inventory", "Which depots received boxes?")
    for key in ["red", "blue", "green"]:
        sid = key + "#a0"
        code = "STORE-" + key.upper()
        anchor = key + "#a1"
        text = key + " received boxes."
        st.docs[key] = dict(key=key, pmid=key, title=key, year=2025, pub_types=[])
        for s, t in [(sid, text), (anchor, code)]:
            st.spans[s] = dict(id=s, key=key, view="abstract", section="rack", text=t)
        st.answer.append(dict(text=text, spans=[sid]))
        st.evidence.append(sid)
        st.events.append(
            dict(
                stage="study_map",
                key=key,
                registrations={code: [anchor]},
                sources=[sid, anchor],
                findings=[dict(result=[sid])],
                edges={},
            )
        )
    if binding:
        st.answer.insert(0, dict(text="All depots received boxes.", spans=["red#a0"]))
    st.events.append(dict(stage="scope_pool"))
    return st


def build_fixture(binding=False):
    st = inventory(binding)
    payload, aliases, _ = m.fw.project(st)
    draft = dict(sentences=[dict(uses=[card["id"]], text=card["text"]) for card in payload["cards"]])
    if binding:
        # A unique copied summary, not two interchangeable copied positions.
        draft["sentences"][1]["text"] = "The red depot received boxes."
    uses = [x["uses"] for x in draft["sentences"]]
    rows = m.fw.expand(payload, draft)
    plan = m.rel.offer(st, payload, aliases, uses, rows)
    assert binding == (plan is not None)
    wires = dict(write=m.p.wire("write", m.p.WRITE, payload, m.p.schema(payload, "B")))
    if binding:
        decision = dict(decision="keep", witnesses=[])
        wires["complete"] = m.p.wire("write", *m.rel.request(payload, rows, plan))
        new = wires["complete"]
    else:
        decision = {f"sentence{i}": r["text"] for i, r in enumerate(rows, 1)}
        args = (st.question, payload["sources"], rows)
        wires["complete"] = m.p.wire("write", *m.cmp.request(*args, explicit=True))
        new = m.p.wire("write", *m.cmp.request(*args, explicit=True, comparison_fidelity=True))
    charges = [
        dict(
            tag=k,
            request_sha256=m.digest(v),
            valid=True,
            usage=dict(model=m.p.QWEN, prompt=99, completion=20, seconds=1.2),
        )
        for k, v in wires.items()
    ]
    return st, draft, decision, wires, charges, new


OPTION = dict(
    enabled=True,
    order="uses_first",
    revision="preserve_explicit",
    outcome_map="off",
    relation_completion=True,
    comparison_fidelity=True,
)


class TestLogicalBoundary(unittest.TestCase):
    def test_new_stops_at_complete_without_a_reply(self):
        st, draft, _, wires, charges, new = build_fixture()
        saved = m.compact(st.to_json())
        with patch.object(m.fw, "_local", side_effect=AssertionError):
            captured = m.capture(m.fw, m.cmp, st, OPTION, charges[:1], draft, None, "complete")
        self.assertEqual(list(captured), ["write", "complete"])
        self.assertEqual(captured["write"], wires["write"])
        self.assertEqual(captured["complete"], new)
        self.assertEqual(m.compact(st.to_json()), saved)
        m.system_only(wires["complete"], new)

    def test_no_fabricated_admission(self):
        for binding in (False, True):
            st, draft, decision, wires, charges, new = build_fixture(binding)
            ctrl = m.capture(
                m.fw, m.cmp, st, dict(OPTION, comparison_fidelity=False), charges, draft, decision, "local"
            )
            self.assertEqual(list(ctrl), ["write", "complete", "local"])
            self.assertEqual(ctrl["complete"], wires["complete"])
            if binding:
                self.assertEqual(
                    ctrl, m.capture(m.fw, m.cmp, st, OPTION, charges, draft, decision, "local")
                )
            else:
                self.assertNotEqual(ctrl["complete"], new)
                with self.assertRaisesRegex(ValueError, "no cut"):
                    m.capture(m.fw, m.cmp, st, OPTION, charges, draft, decision, "local")

    def test_wrong_write_hash_usage_or_validity_does_not_advance(self):
        st, draft, _, _, charges, _ = build_fixture()
        u = charges[0]["usage"]
        for change in (
            dict(request_sha256="0" * 64),
            dict(valid=False),
            dict(usage=dict(u, model="bad")),
            dict(usage=dict(u, completion=0)),
            dict(usage=dict(u, prompt=32768)),
        ):
            with self.assertRaises(ValueError):
                m.capture(m.fw, m.cmp, st, OPTION, [dict(charges[0], **change)], draft, None, "complete")

    def test_no_non_system_drift(self):
        _, _, _, wires, _, new = build_fixture()
        for key in ["seed", "max_tokens", "model", "response_format", "chat_template_kwargs", "messages"]:
            body = json.loads(new)
            if key == "messages":
                body[key][1]["content"] += " "
            else:
                body[key] = None
            with self.assertRaises(ValueError):
                m.system_only(wires["complete"], m.compact(body))
        with self.assertRaises(ValueError):
            m.system_only(wires["complete"], new + b" ")

    def test_strict_component_and_external_seal(self):
        st, draft, _, wires, charges, new = build_fixture()
        raw = m.compact(st.to_json())
        with patch.object(m, "SOURCES", ((st.qid, "a" * 64, None, None, None),)):
            receipt = m.receipt_for(1, st, raw, wires, draft, charges, new)
        obj = m.Boundary(
            1,
            raw,
            wires["write"],
            m.compact(draft),
            m.compact(charges[0]["usage"]),
            wires["complete"],
            new,
            receipt,
        )
        with patch.object(m, "SEALS", {1: receipt["seal"]}):
            m.verify_cut(obj)
            for k in ("before_writer", "draft", "write", "write_usage", "control", "treatment"):
                with self.assertRaises(ValueError):
                    m.verify_cut(replace(obj, **{k: getattr(obj, k) + b" "}))
            for k in (
                "charges",
                "valid",
                "uses_sha256",
                "field_order_sha256",
                "aliases_sha256",
                "first_draft_sha256",
                "trace_sha256",
                "suffix_sha256",
                "upstream",
                "preserved",
            ):
                bad = deepcopy(receipt)
                del bad["seal"]
                bad[k] = "different"
                bad["seal"] = m.pin(bad)
                with self.assertRaises(ValueError):
                    m.verify_cut(replace(obj, receipt=bad))
            with self.assertRaises(ValueError):
                m.verify_cut(replace(obj, slot=2))

    def test_recover_only_field_order_proven(self):
        w = dict(
            field_order=[["text", "uses"]], uses=[["U3"]], first_draft=[dict(text="boxes", spans=["a"])]
        )
        self.assertEqual(m.compact(m.draft_value(w)), b'{"sentences":[{"text":"boxes","uses":["U3"]}]}')
        for bad in ([], [["uses", "uses"]], [["text", "uses", "other"]]):
            with self.assertRaises(ValueError):
                m.draft_value(dict(w, field_order=bad))

    def test_guard(self):
        for ev, args in [
            ("open", ("/unlisted", "r", 0)),
            ("open", (str(m.CFG), "w", 1)),
            ("socket.connect", ()),
            ("subprocess.Popen", ()),
            ("os.listdir", ()),
            ("fcntl.flock", ()),
        ]:
            with self.assertRaises(PermissionError):
                m.guard(ev, args)
