"""Synthetic scientific writing controls. No endpoint or I/O."""

import copy
import json
import sys
import types
import unittest

try:
    import tantivy
except ModuleNotFoundError:
    sys.modules["tantivy"] = types.ModuleType("tantivy")
from medharness import full_writer
from research.relation_slots26 import observations as obs
from research.relation_slots26.test_adapter import studies, native


def fixture(n=3, summary="The experiments agreed on lower glow with lamp than with sham."):
    state = studies(n)
    for j, e in enumerate(state.events):
        reg = f"NCT{j+1:08d}"
        sid = e["sources"][-1]
        e["registrations"] = {reg: [sid]}
        state.spans[sid]["text"] = reg + " is registered."
    state.answer.append(dict(text="Shared lower glow in these experiments.", spans=["1#a1"]))
    draft = [
        (f'The {state.events[i]["name"]} study reported lower glow.', [2 * i + 1]) for i in range(n)
    ]
    draft.append((summary, [2 * n + 1]))
    state, pl, al, uses, rows = native(state, draft)
    return state, full_writer.project(state), uses, rows


def vote(a):
    r = obs.offer(*a)
    return dict(
        position=f"P{len(a[-1])}",
        relation="shared_lower",
        independent=True,
        comparable=True,
        scope_complete=True,
        sides=[
            dict(
                result=x,
                context=[],
                fits=True,
                direction="lower",
                significance="unreported",
                assertion="direction_only",
            )
            for x in r.data["observations"]
        ],
    )


def apply(a, v):
    return obs.validate(*a, obs.offer(*a).wire, v)


class TestObservation(unittest.TestCase):
    def test_binding_only(self):
        for n in (2, 3, 5):
            a = fixture(n)
            before = copy.deepcopy(a)
            r = obs.offer(*a)
            v = vote(a)
            self.assertNotIn("registered.", r.wire.decode())
            self.assertNotIn("PRIVATE MAP", r.wire.decode())
            self.assertEqual(json.loads(r.wire)["seed"], 0)
            out = apply(a, v)
            self.assertEqual(out["status"], "proposed")
            self.assertEqual(out["rows"][:-1], a[-1][:-1])
            self.assertEqual(out["rows"][-1]["text"], a[-1][-1]["text"])
            self.assertEqual(
                [a[1][1][x] for x in out["rows"][-1]["source_ids"]],
                [str(i) + "#a1" for i in range(1, n + 1)],
            )
            self.assertEqual(out["requires"], ["static", "local", "whole"])
            v["sides"].reverse()
            self.assertEqual(apply(a, v), out)
            self.assertEqual(a, before)

    def test_negative_and_uncertainty(self):
        a = fixture()
        v = vote(a)
        for k in ("independent", "comparable", "scope_complete"):
            self.assertEqual(apply(a, dict(v, **{k: False}))["status"], "no_op")
        for z in (
            dict(direction="higher"),
            dict(significance="unknown"),
            dict(assertion="significant"),
            dict(fits=False),
            dict(context=["unknown"]),
        ):
            bad = copy.deepcopy(v)
            bad["sides"][0].update(z)
            self.assertEqual(apply(a, bad)["status"], "no_op")
        for bad in (v["sides"][:2], v["sides"][:2] + v["sides"][:1], [], v["sides"] * 2):
            self.assertEqual(apply(a, dict(v, sides=bad))["status"], "no_op")
        self.assertEqual(
            apply(
                a,
                dict(
                    position="none",
                    relation="abstain",
                    independent=False,
                    scope_complete=False,
                    comparable=False,
                    sides=[],
                ),
            )["reason"],
            "abstain",
        )

    def test_checked_roles(self):
        a = fixture()
        _, aliases, _ = a[1]
        rev = {s: k for k, s in aliases.items()}
        v = vote(a)
        self.assertEqual(apply(a, dict(v, position="none"))["status"], "no_op")
        v["sides"][0]["context"] = [rev["2#a1"]]
        self.assertEqual(apply(a, v)["status"], "no_op")

    def test_reversed_effect_and_significance(self):
        a = fixture(2)
        v = vote(a)
        v["sides"][0]["direction"] = "higher"
        self.assertEqual(apply(a, v)["status"], "no_op")
        v["relation"] = "opposing_directions"
        self.assertEqual(apply(a, v)["status"], "proposed")
        v["relation"] = "significance_contrast"
        self.assertEqual(apply(a, v)["status"], "no_op")
        for side, label in zip(v["sides"], ["significant", "nonsignificant"]):
            side.update(significance=label, assertion=label)
        self.assertEqual(apply(a, v)["status"], "proposed")

    def test_drift(self):
        a = fixture()
        v = vote(a)
        raw = obs.offer(*a).wire
        a[-1][0]["text"] = "Other wording."
        self.assertEqual(obs.validate(*a, raw, v)["status"], "no_op")
        a[-1][-1]["source_ids"] = []
        self.assertIsNone(obs.offer(*a))
        self.assertIsNone(obs.offer(*fixture(3, "A value of 8903 was described.")))

    def test_no_shared_anchor(self):
        a = fixture()
        a[2][-1] = ["U2"]
        a[-1][-1]["source_ids"] = a[1][0]["cards"][1]["source_ids"]
        self.assertIsNone(obs.offer(*a))

    def test_unverified_dual_role(self):
        a = fixture()
        a[0].events[0]["findings"][1]["context"].append("1#a1")
        self.assertIsNone(obs.offer(*a))

    def test_multiline_results_not_silently_split(self):
        for i in (0, 1):
            a = fixture()
            a[0].events[i]["findings"][0]["result"].append(f"{i+1}#a2")
            self.assertIsNone(obs.offer(*a))

    def test_registration_and_overlap(self):
        for k in ("lost", "excluded", "same_registration", "same_name", "other_registration"):
            a = fixture()
            e = a[0].events[1]
            sid = e["sources"][-1]
            if k == "lost":
                e["registrations"] = {}
            if k == "excluded":
                a[0].docs["2"]["pub_types"] = ["Review"]
            if k == "same_name":
                e["name"] = "Amber"
            if k == "same_registration":
                e["registrations"] = {"NCT00000001": [sid]}
                a[0].spans[sid]["text"] = "NCT00000001"
            if k == "other_registration":
                e["registrations"]["NCT00000003"] = [sid]
            self.assertIsNone(obs.offer(*a), k)

    def test_abstain_cannot_patch(self):
        a = fixture()
        v = vote(a)
        v["relation"] = "abstain"
        self.assertEqual(apply(a, v)["status"], "no_op")
        self.assertEqual(obs.validate(*a, None, v)["status"], "no_op")

    def test_single_observation_not_a_repeated_summary(self):
        self.assertIsNone(obs.offer(*fixture(1)))
