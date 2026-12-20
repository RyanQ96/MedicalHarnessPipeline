"""Synthetic, network-free contract tests. No archived decisions or challenge files."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from medharness import p5_role_verifier as p5
from medharness.vreal_verifier import ARMS, PROTOCOL, V2_SYSTEM, replay, verify


V0_HASH = "a9d43103d6d125e923806479914dd9e2ba24e63cc55467c3a2831cddcef6c3f6"
V2_HASH = "89e285d4aaa3915e16887c1156b27a408cf2a74594b110fec0a90acbb8edaa1f"


def item(key="private-id", **changes):
    x = dict(id=key, report_year=2021,
             claim="  Among adults with score > 40%, response at 24 h was 12% vs 9%.\n",
             result=["In these arms, response at 1 day was 12% vs 9% (95% CI, 1 to 5).",
                     "The rates at 48 hrs were 15% vs 14%."],
             context=["Adults with score > 40% were eligible.", "  Arms: 500 µg vs 0.1 mg."])
    x.update(changes)
    return x


def reply(status="supported", refs=("R1", "C1"), reason="", **usage):
    return (dict(status=status, refs=list(refs), reason=reason),
            {"finish": "stop", "prompt": 300, "completion": 25, "seconds": 0.1, **usage})


class Script:
    def __init__(self, *answers):
        self.calls = []
        self.answers = iter(answers)

    def chat(self, messages, schema, *, max_tokens):
        self.calls.append(deepcopy((messages, schema, max_tokens)))
        ans = next(self.answers)  # Extra calls fail the test, never touch a model.
        if isinstance(ans, Exception):
            raise ans
        return deepcopy(ans)


class Wire(unittest.TestCase):
    def test_frozen_prompts_and_protocol(self):
        protocol = Path(__file__).resolve().parents[1] / "docs/results/vreal/PROTOCOL.md"
        self.assertEqual(V2_SYSTEM, protocol.read_text(encoding="utf-8").split("```text\n")[1].split("\n```")[0])
        self.assertEqual((PROTOCOL, ARMS), ("vreal/1.0", ("V0", "V2")))
        self.assertEqual(sha256(p5._DIRECT.encode()).hexdigest(), V0_HASH)
        self.assertEqual(sha256(V2_SYSTEM.encode()).hexdigest(), V2_HASH)

    def test_exact_p5_baseline_and_only_system_change(self):
        x = item()
        before = deepcopy(x)
        old = Script(reply())
        expected = p5.verify(x, old, mode="direct")
        mock = Script(reply(), reply())
        v0 = verify(x, mock, "V0")
        v2 = verify(x, mock)
        self.assertEqual(v0, expected)
        self.assertEqual(mock.calls[0], old.calls[0])
        msgs, schema, cap = deepcopy(old.calls[0])
        msgs[0]["content"] = V2_SYSTEM
        self.assertEqual(mock.calls[1], (msgs, schema, cap))
        self.assertEqual(cap, 1536)
        self.assertEqual(set(schema["properties"]), {"status", "refs", "reason"})
        data = json.loads(msgs[1]["content"])
        self.assertEqual(data, dict(claim=x["claim"], R1=x["result"][0], R2=x["result"][1],
                                    C1=x["context"][0], C2=x["context"][1]))
        self.assertEqual(v2, dict(v0, mode="vreal-v2", prompt_chars=sum(len(m["content"]) for m in msgs)))
        self.assertEqual(x, before)
        self.assertEqual(len(mock.calls), 2)
        self.assertTrue(v2["accepted"])

    def test_year_permission_and_rejection_are_inherited(self):
        for arm in ARMS:
            for claim, refs, expose, passed in [
                ("The 2021 report found a response.", ["R1", "Y"], True, True),
                ("The 2021 report found a response.", ["R1"], True, False),
                ("The 2022 report found a response.", ["R1", "Y"], True, False),
                ("Patients enrolled in 2021 responded.", ["R1", "Y"], False, False),
                ("The 2021 trial was in Boston.", ["R1", "Y"], False, False)]:
                c = Script(reply(refs=refs))
                row = verify(item(claim=claim), c, arm)
                msgs, schema, _ = c.calls[0]
                data = json.loads(msgs[1]["content"])
                self.assertEqual(data.get("Y"), 2021 if expose else None)
                self.assertEqual("Y" in schema["properties"]["refs"]["items"]["enum"], expose)
                self.assertEqual(row["accepted"], passed, (arm, claim))

    def test_no_count_gate_or_hidden_veto(self):
        # Deliberately use a permissive mock on an incorrect cutoff. The prompt,
        # not Python, must make this distinction; no quality inference follows.
        x = item(claim="For score ≥ 40%, rates were 9% and 12% at 24 h.",
                 result=["Rates: " + ", ".join(f"{i}%" for i in range(100))])
        c = Script(reply(), reply())
        pair = replay([x], c)["pairs"][0]
        self.assertTrue(all(pair[a]["accepted"] for a in ARMS))
        self.assertEqual(len(c.calls), 2)
        for msgs, _, _ in c.calls:
            self.assertEqual(json.loads(msgs[1]["content"])["R1"], x["result"][0])


class Verdict(unittest.TestCase):
    def test_illegal_inputs_are_not_repaired(self):
        bad = [dict(result=[]), dict(context=["  "]), dict(claim=""), dict(report_year=False),
               dict(report_year=0), dict(result=[42]), dict(result=["line"], context=["line"]),
               dict(extra="not sent"), dict(context="not an array")]
        batch = [item(str(i), **changes) for i, changes in enumerate(bad)]
        del batch[-1]["result"]
        client = Script()
        out = replay(batch, client)
        self.assertEqual(client.calls, [])
        self.assertEqual(len(out["pairs"]), len(batch))
        for pair in out["pairs"]:
            for arm in ARMS:
                row = pair[arm]
                self.assertEqual((row["pre"]["ok"], row["called"], row["accepted"]), (False, False, False))
                self.assertEqual((row["status"], row["reason"]), ("unknown", "invalid_input"))

    def test_invalid_certificates_and_transport_fail_closed(self):
        for ans in [reply(refs=[]), reply(refs=["C1"]), reply(refs=["R0"]), reply(refs=["R1", "R1"]),
                    reply(refs=[True]), reply(refs=["R3"]), reply(reason="unsure"), reply(status="maybe"),
                    reply(finish="length"), reply(finish=None), reply(error="invalid_json", raw="sensitive"),
                    (None, {"finish": "stop"}), (dict(reply()[0], repair="edit"), {"finish": "stop"}),
                    (reply()[0], None), RuntimeError("sensitive")]:
            for arm in ARMS:
                c = Script(ans)
                row = verify(item(), c, arm)
                self.assertEqual((row["status"], row["accepted"], len(c.calls)), ("unknown", False, 1))
                self.assertTrue(row["error"])
                self.assertNotIn("sensitive", json.dumps(row))
                self.assertEqual(row["prompt_chars"], sum(len(m["content"]) for m in c.calls[0][0]))

    def test_negative_and_unknown_are_not_errors(self):
        for arm in ARMS:
            for status, issue in [("unsupported", "Boundary changed"), ("unknown", "Unclear arm linkage")]:
                row = verify(item(), Script(reply(status, ["C1"], issue)), arm)
                self.assertEqual((row["status"], row["reason"], row["accepted"], row["error"]),
                                 (status, issue, False, None))


class FixedReplay(unittest.TestCase):
    def test_full_denominator_no_selection_or_vote_leak(self):
        items = [item("z"), item("b", result=[]), item("a"), item("x")]
        before = deepcopy(items)
        c = Script(reply(), reply("unsupported", ["C1"], "wrong cutoff"),
                   reply("unknown", [], "V0-only marker"), reply(), RuntimeError("A"), reply())
        out = replay(items, c)
        self.assertEqual(items, before)
        self.assertEqual(out["protocol"], PROTOCOL)
        self.assertEqual(out["prompt_sha256"], {"V0": V0_HASH, "V2": V2_HASH})
        self.assertEqual(len(c.calls), 6)
        self.assertNotIn("V0-only marker", json.dumps(c.calls))
        self.assertEqual([p["id"] for p in out["pairs"]], ["z", "b", "a", "x"])
        self.assertEqual([(p["V0"]["accepted"], p["V2"]["accepted"]) for p in out["pairs"]],
                         [(True, False), (False, False), (False, True), (False, True)])
        self.assertEqual(json.loads(json.dumps(out)), out)

    def test_preflight_and_single_arm_fingerprints(self):
        items = [item("a"), item("b")]
        dry = replay(items)
        self.assertTrue(all(not p[a]["called"] and p[a]["status"] == "not_run" for p in dry["pairs"] for a in ARMS))
        c = Script(reply(), reply())
        new = replay(items, c, arms=("V2",))
        self.assertEqual(len(c.calls), 2)
        self.assertEqual(new["items_sha256"], dry["items_sha256"])
        self.assertNotEqual(new["items_sha256"], replay(items[::-1])["items_sha256"])
        self.assertEqual(new["prompt_sha256"], {"V2": V2_HASH})
        for pair, x in zip(new["pairs"], items, strict=True):
            self.assertNotIn("V0", pair)
            raw = json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            self.assertEqual(pair["item_sha256"], sha256(raw.encode()).hexdigest())
        self.assertNotEqual(new["items_sha256"], replay([item("a", claim="changed"), item("b")])["items_sha256"])

    def test_batch_identity_errors_fail_before_first_call(self):
        c = Script()
        for bad in [None, {}, [item(), item()], [item(), item(" ")], [item(), None]]:
            with self.assertRaises(ValueError):
                replay(bad, c)
        for arms in [[], "V2", ("V1",), ("V0", "V0"), ("V2", "other")]:
            with self.assertRaises(ValueError):
                replay([item()], c, arms=arms)
        with self.assertRaises(ValueError):
            verify(item(), c, "V1")
        self.assertFalse(c.calls)


if __name__ == "__main__":
    unittest.main()
