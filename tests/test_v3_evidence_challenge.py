"""V3 CPU contract tests: invented statements, scripted replies, no external data."""
from copy import deepcopy
import json
import unittest

from medharness import p5_role_verifier as p5
from medharness.v3_evidence_challenge import ARMS, PROTOCOL, replay, verify


def sample(key="private-key", **changes):
    x = dict(id=key, claim="Among those with score ≥ 40%, 0.5 g gave 9% response at 24 h.",
             context=["Entry required a score > 40%.", "Participants received 500 mg."],
             result=["At 1 day, 9% responded (interval 4 to 14%)."], report_year=2021)
    return dict(x, **changes)


def answer(fragment="score ≥ 40%", refs=("C1",), fact="Entry excluded 40%; the claim includes it.",
           relation="conflict", status="unsupported"):
    return dict(challenge=dict(fragment=fragment, refs=list(refs), fact=fact, relation=relation), status=status)


DIRECT = dict(status="supported", refs=["R1"], reason="")
GAP = answer()
YES = answer("0.5 g", ["C2", "R1"], "500 mg is 0.5 g; 9% responded at one day.", "backed", "supported")


class MockChat:
    def __init__(self, *outputs):
        self.outputs, self.calls = iter(outputs), []

    def chat(self, messages, schema, *, max_tokens):
        self.calls.append(deepcopy((messages, schema, max_tokens)))
        out = next(self.outputs)  # extra calls fail tests
        if isinstance(out, Exception):
            raise out
        if isinstance(out, tuple):
            return out
        return deepcopy(out), dict(finish="stop", prompt=312, completion=45, seconds=0.2)


class Paired(unittest.TestCase):
    def test_direct_is_unchanged_control_is_matched(self):
        x = sample()
        orig = MockChat(DIRECT)
        raw = p5.verify(x, orig, mode="direct")
        c = MockChat(DIRECT, GAP, GAP)
        out = replay([x], c, arms=("V0", "V3", "V3C"))
        self.assertEqual(PROTOCOL, "v3-evidence/1.0")
        pair = out["pairs"][0]
        self.assertEqual(pair["V0"], raw)
        self.assertEqual(c.calls[0], orig.calls[0])
        self.assertEqual(len(c.calls), 3)
        wire = pair["wire"]
        self.assertEqual(len({w["user_sha256"] for w in wire.values()}), 1)
        self.assertEqual(len({w["system_sha256"] for w in wire.values()}), 3)
        self.assertEqual(wire["V3"]["schema_sha256"], wire["V3C"]["schema_sha256"])
        self.assertNotEqual(wire["V3"]["schema_sha256"], wire["V0"]["schema_sha256"])
        self.assertEqual(c.calls[1][1:], c.calls[2][1:])
        for arm, (msgs, schema, cap) in zip(wire, c.calls, strict=True):
            self.assertEqual(msgs[1], c.calls[0][0][1])
            self.assertNotIn(x["id"], msgs[1]["content"])
            self.assertEqual(cap, 1536)
            self.assertEqual(pair[arm]["prompt_chars"], sum(len(m["content"]) for m in msgs))
            self.assertEqual(wire[arm]["schema_chars"], len(json.dumps(schema, separators=(",", ":"))))
            self.assertEqual(pair[arm]["usage"]["completion"], 45)
        self.assertEqual(list(c.calls[1][1]["properties"]), ["challenge", "status"])
        self.assertEqual(pair["V3"]["challenge"], GAP["challenge"])
        self.assertEqual(pair["V3"]["status"], "unsupported")
        self.assertIsNone(pair["V3"]["error"])

    def test_no_vote_filter_no_input_changes(self):
        inputs = [sample("z"), sample("b", result=[]), sample("a"), sample("d", extra=True)]
        before = deepcopy(inputs)
        c = MockChat(RuntimeError("never sent"), GAP, dict(status="unknown", refs=[], reason="prior vote"), GAP)
        out = replay(inputs, c)
        self.assertEqual(ARMS, ("V0", "V3"))
        self.assertEqual(inputs, before)
        self.assertEqual([p["id"] for p in out["pairs"]], ["z", "b", "a", "d"])
        self.assertEqual(len(c.calls), 4)
        self.assertNotIn("prior vote", json.dumps(c.calls))
        self.assertEqual(out["items_sha256"], replay(inputs)["items_sha256"])
        self.assertNotEqual(out["items_sha256"], replay(inputs[::-1])["items_sha256"])
        for p in out["pairs"]:
            self.assertEqual(p["V0"]["pre"], p["V3"]["pre"])
            if p["id"] in ("b", "d"):
                self.assertEqual(p["wire"], {"V0": None, "V3": None})
                self.assertFalse(p["V3"]["called"] or p["V3"]["accepted"])
            else:
                self.assertTrue(p["V3"]["called"])
        self.assertEqual(json.loads(json.dumps(out)), out)

    def test_preflight_and_single_arm(self):
        self.assertEqual(verify(sample())["status"], "not_run")
        c = MockChat(GAP)
        for arms in [("V1",), ("V2",), (), ("V3", "V3")]:
            with self.assertRaises(ValueError):
                replay([sample()], c, arms=arms)
        with self.assertRaises(ValueError):
            replay([sample(), sample()], c)
        self.assertFalse(c.calls)
        p = replay([sample()], c, arms=("V3",))["pairs"][0]
        self.assertNotIn("V0", p)
        self.assertEqual(len(c.calls), 1)


class Challenge(unittest.TestCase):
    def test_unit_equivalence_and_optional_context(self):
        x = sample(claim="With 0.5 g, 9% responded at 24 h.")
        self.assertTrue(verify(x, MockChat(YES))["accepted"])
        x = sample(claim="At one day, 9% responded.")
        vote = answer("one day", ["R1"], "The line says 1 day.", "backed", "supported")
        row = verify(x, MockChat(vote))
        self.assertTrue(row["accepted"])
        self.assertEqual(row["refs"], ["R1"])

    def test_specific_missing_evidence_not_token_absence(self):
        for focus, issue in [("Study A", "No excerpt links this result to a named study."),
                             ("group B", "The reported estimate is pooled, not group-specific."),
                             ("95% confidence", "The interval limits are given without a level."),
                             ("40% responded", "40% is the entry cutoff, not a response rate.")]:
            out = answer(focus, [], issue, "missing", "unsupported")
            row = verify(sample(claim=f"{focus}: reported outcome."), MockChat(out))
            self.assertEqual((row["status"], row["reason"], row["error"]), ("unsupported", issue, None))
        out = answer("0.5 g", ["C2"], "The arm linkage is ambiguous.", "unclear", "unknown")
        row = verify(sample(), MockChat(out))
        self.assertEqual((row["accepted"], row["error"], row["status"]), (False, None, "unknown"))

    def test_no_hidden_lexical_or_quantity_veto(self):
        x = sample(result=["Rates: " + ", ".join(f"{i}%" for i in range(100))])
        c = MockChat(YES)  # Deliberately wrong: legal coordinates do not prove semantic correctness.
        self.assertTrue(verify(x, c)["accepted"])
        self.assertEqual(json.loads(c.calls[0][0][1]["content"])["R1"], x["result"][0])

    def test_publication_permissions(self):
        for claim, present, passed in [("The 2021 report found improvement.", True, True),
                                       ("The 2020 report found improvement.", True, False),
                                       ("The 2021 trial found improvement.", False, False)]:
            c = MockChat(answer(claim[:8], ["Y", "R1"], "The record dates the report.", "backed", "supported"))
            row = verify(sample(claim=claim), c)
            self.assertEqual("Y" in json.loads(c.calls[0][0][1]["content"]), present)
            self.assertEqual(row["accepted"], passed)

    def test_malformed_never_becomes_confirmed_negative_or_positive(self):
        vote_first = dict(status="unsupported", challenge=GAP["challenge"])
        relation_first = dict(challenge={"relation": "conflict", **GAP["challenge"]}, status="unsupported")
        for bad in [None, DIRECT, vote_first, relation_first, dict(GAP, status="supported"),
                    answer(fragment="fabricated quotation"), answer(fact=""), answer(refs=[]),
                    answer(refs=["R0"]), answer(refs=["C3"]), answer(refs=[True]), answer(refs=["R1", "R1"]),
                    answer(relation="backed", status="supported"), dict(GAP, rewrite="not allowed"),
                    (YES, dict(finish="length")), (YES, None), (YES, dict(finish="stop", error="invalid_json")),
                    RuntimeError("private endpoint")]:
            c = MockChat(bad)
            row = verify(sample(), c)
            self.assertEqual((row["status"], row["accepted"], row["challenge"]), ("unknown", False, None), bad)
            self.assertTrue(row["error"])
            self.assertEqual(len(c.calls), 1)


if __name__ == "__main__":
    unittest.main()
