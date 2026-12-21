"""Offline exercises for shared drafting and independent admission, using invented documents."""

from copy import deepcopy
from hashlib import sha256
from itertools import permutations
import json
import unittest
from unittest.mock import patch

from medharness import _writer_contract as contract, export
from scripts.preserve_arms import ARMS, evaluate, writings
from tests.test_report_contract import sample


DRAFT = "North mortality HR 0.76."
EDIT = "North mortality HR was 0.76 in adults."


class Backend:
    """Count physical attempts separately from reads of immutable generation receipts."""

    def __init__(self, changes=None):
        self.changes = changes or {}
        self.physical = {}
        self.reads = []

    def send(self, label, raw):
        if label in self.physical:
            raise AssertionError("Duplicate physical attempt")
        _, arm, tag = label.split(".")
        body = json.loads(raw)
        if tag == "write":
            value = dict(sentences=[dict(uses=["U1"], text=DRAFT)])
        elif tag == "complete":
            value = dict(sentence1=EDIT)
        elif tag == "local":
            cases = json.loads(body["messages"][1]["content"])["cases"]
            value = dict(sentences=[dict(index=x["index"], supported=True, defect="") for x in cases])
        elif tag == "whole":
            value = dict(reject=[], residual_safe=True, defect="")
        else:
            raise AssertionError(tag)
        change = self.changes.get((arm, tag), {})
        if isinstance(change, Exception):
            raise change
        result = dict(dict(value=value, prompt=10, completion=5, finish="stop"), **change)
        self.physical[label] = (raw, deepcopy(result))
        return result

    def read(self, label, raw):
        original, value = self.physical[label]
        if raw != original:
            raise ValueError("Receipt mismatch")
        self.reads.append(label)
        return deepcopy(value)

    def admit(self, label, raw):
        if label.endswith((".write", ".complete")):
            return self.read(label, raw)
        return self.send(label, raw)


def run(s, backend, index=1, arms=ARMS, citation_field="record_id"):
    original = export.render(s, "test", "dry", citation_field)
    hashes = writings(index, s, arms, backend.send)
    result = evaluate(index, s, original, arms, backend.admit, citation_field=citation_field)
    return hashes, result


class Arms(unittest.TestCase):
    def test_one_write_strict_completion_pair_independent_checks_and_replay(self):
        s, capture = sample(), Backend()
        before = deepcopy(s)
        hashes, out = run(s, capture)
        self.assertEqual(s, before)
        self.assertEqual(list(hashes), ["1.shared.write", "1.B2.complete", "1.P.complete"])
        self.assertEqual(list(hashes), capture.reads)
        for key, digest in hashes.items():
            self.assertEqual(digest, sha256(capture.physical[key][0]).hexdigest())
        self.assertEqual(len(capture.physical), 9)
        self.assertEqual(sum(json.loads(raw)["max_tokens"] for raw, _ in capture.physical.values()), 24576)
        b2, p = [json.loads(capture.physical[f"1.{a}.complete"][0]) for a in ("B2", "P")]
        self.assertNotEqual(b2["messages"][0]["content"], p["messages"][0]["content"])
        b2["messages"][0]["content"] = p["messages"][0]["content"]
        self.assertEqual(b2, p)
        for tag in ("local", "whole"):
            self.assertEqual(capture.physical[f"1.B2.{tag}"][0], capture.physical[f"1.P.{tag}"][0])
        self.assertEqual(out["original"], export.render(s, "test", "dry"))
        self.assertEqual(out["bindings"], s.answer)
        for arm, answer in out["candidates"].items():
            n = 3 if arm == "B0" else 4
            self.assertEqual(
                answer["outcome"]["logical_cost"],
                dict(attempts=n, prompt_tokens=10 * n, completion_tokens=5 * n, missing_usage=0),
            )
            self.assertEqual(answer["bindings"][0]["text"], DRAFT if n == 3 else EDIT)
            self.assertEqual(answer["bindings"][0]["spans"], s.answer[0]["spans"])
            self.assertFalse(answer["outcome"]["fallback"])
            self.assertNotIn("elapsed", answer["outcome"])
            for event in answer["events"]:
                self.assertNotIn("seconds", event)
                self.assertNotIn("seconds", event["usage"])
        self.assertEqual(writings(1, s, ARMS, capture.read), hashes)
        self.assertEqual(evaluate(1, s, out["original"], ARMS, capture.read), out)

    def test_six_ordinal_balance(self):
        orders = []
        for i in range(1, 7):
            b = Backend()
            digests, _ = run(sample(), b, i)
            arms = [x.split(".")[1] for x in digests if x.endswith(".complete")]
            self.assertEqual(arms, ["B2", "P"] if i % 2 else ["P", "B2"])
            orders.append(tuple(x.split(".")[1] for x in b.physical if x.endswith(".local")))
        self.assertEqual(set(orders), set(permutations(ARMS)))

    def test_p_only_matches_full_and_preserves_citation_field(self):
        one, all_arms = Backend(), Backend()
        _, single = run(sample(), one, 9, ("P",), "custom")
        _, full = run(sample(), all_arms, 9, ARMS, "custom")
        self.assertEqual(list(one.physical), ["9.shared.write", "9.P.complete", "9.P.local", "9.P.whole"])
        self.assertEqual(set(single["candidates"]), {"P"})
        self.assertEqual(single["candidates"]["P"], full["candidates"]["P"])
        self.assertIn("custom", single["candidates"]["P"]["delivered"]["references"][0])

    def test_independent_admission_can_diverge_on_identical_text(self):
        b = Backend(
            {("P", "local"): dict(value=dict(sentences=[dict(index=1, supported=False, defect="scope")]))}
        )
        _, out = run(sample(), b)
        self.assertNotIn("1.P.whole", b.physical)
        self.assertIn("1.B2.whole", b.physical)
        self.assertEqual(out["candidates"]["P"]["delivered"], out["original"])
        self.assertTrue(out["candidates"]["P"]["outcome"]["fallback"])
        self.assertFalse(out["candidates"]["B2"]["outcome"]["fallback"])

    def test_incomplete_revision_does_not_change_siblings(self):
        b = Backend({("B2", "complete"): dict(finish="length", value=None)})
        _, out = run(sample(), b)
        self.assertNotIn("1.B2.local", b.physical)
        self.assertEqual(out["candidates"]["B2"]["outcome"]["reason"], "complete_failure")
        self.assertEqual(out["candidates"]["B2"]["delivered"], out["original"])
        self.assertEqual(out["candidates"]["B2"]["outcome"]["first_draft"][0]["text"], DRAFT)
        self.assertFalse(out["candidates"]["P"]["outcome"]["fallback"])

    def test_shared_failure_including_unbound_source_stops_all_calls(self):
        for change in [
            dict(value=None, prompt=None),
            dict(finish="length"),
            dict(value=dict(sentences=[dict(uses=["U99"], text=DRAFT)])),
        ]:
            b = Backend({("shared", "write"): change})
            _, out = run(sample(), b)
            self.assertEqual(list(b.physical), ["1.shared.write"])
            for arm in out["candidates"].values():
                self.assertEqual(arm["delivered"], out["original"])
                self.assertTrue(arm["outcome"]["fallback"])
                self.assertEqual(arm["outcome"]["logical_cost"]["missing_usage"], int("prompt" in change))

    def test_missing_upstream_and_empty_projections_remain_in_denominator(self):
        empty = export.empty_row("missing", "Invented query", "test", "dry")
        self.assertEqual(writings(1, None, ARMS, self.fail), {})
        out = evaluate(1, None, empty, ARMS, self.fail)
        self.assertEqual(list(out["candidates"]), list(ARMS))
        for arm in out["candidates"].values():
            self.assertEqual(arm["delivered"], empty)
            self.assertEqual(arm["outcome"]["reason"], "upstream_failed")
        for mode in ("empty", "multi", "duplicate"):
            s = sample()
            if mode == "empty":
                s.answer = []
            elif mode == "multi":
                s.answer = [dict(text="Both enrolled adults.", spans=[r["spans"][-1] for r in s.answer])]
            else:
                s.answer[0]["spans"] *= 2
            b = Backend()
            _, out = run(s, b)
            self.assertFalse(b.physical)
            for arm in out["candidates"].values():
                self.assertEqual(arm["delivered"], out["original"])
                self.assertTrue(arm["outcome"]["fallback"])

    def test_reject_incompatible_checkpoint_or_control(self):
        s = sample()
        other = export.render(s, "test", "dry")
        other["response_str"] = "altered"
        with self.assertRaises(ValueError):
            evaluate(1, s, other, ARMS, self.fail)
        for malformed in [("P", "B2"), ("B0",), ("P", "P")]:
            with self.assertRaises(ValueError):
                writings(1, s, malformed, self.fail)
        s.events.append(dict(stage="full_writer_write"))
        with self.assertRaises(ValueError):
            writings(1, s, ARMS, self.fail)

    def test_ledger_errors_escape_deliver(self):
        for key in [("shared", "write"), ("B2", "complete"), ("P", "local"), ("B0", "whole")]:
            with self.assertRaisesRegex(ValueError, "bad archive"):
                run(sample(), Backend({key: ValueError("bad archive")}))

    def test_reject_other_completion_change_before_sending_either(self):
        original = contract.wire
        b = Backend()

        def mutate(tag, system, payload, schema):
            raw = original(tag, system, payload, schema)
            if tag == "write" and "positions" in payload and system != self.first:
                if self.first is None:
                    self.first = system
                else:
                    return raw.replace(b'"seed":0', b'"seed":2')
            return raw

        self.first = None
        with patch.object(contract, "wire", side_effect=mutate), self.assertRaises(ValueError):
            writings(1, sample(), ARMS, b.send)
        self.assertEqual(list(b.physical), ["1.shared.write"])

    def test_different_first_request_aborts_before_shared_callback(self):
        original = contract.wire
        n = 0

        def mutate(tag, system, payload, schema):
            nonlocal n
            n += 1
            raw = original(tag, system, payload, schema)
            return raw if n < 3 else raw + b" "

        with patch.object(contract, "wire", side_effect=mutate), self.assertRaises(ValueError):
            writings(1, sample(), ARMS, self.fail)

    def test_tampered_generation_receipt_must_fail_before_admission(self):
        s, b = sample(), Backend()
        writings(1, s, ARMS, b.send)
        old, value = b.physical["1.P.complete"]
        b.physical["1.P.complete"] = (old + b" ", value)
        with self.assertRaisesRegex(ValueError, "Receipt mismatch"):
            evaluate(1, s, export.render(s, "test", "dry"), ARMS, b.admit)
        self.assertEqual(len(b.physical), 3)

    def test_no_model_veto_when_all_revised_candidates_fail_format(self):
        b = Backend({("P", "complete"): dict(value=dict(sentence1="North mortality was 17."))})
        _, result = run(sample(), b)
        self.assertNotIn("1.P.local", b.physical)
        candidate = result["candidates"]["P"]
        self.assertEqual(candidate["delivered"], result["original"])
        self.assertEqual(candidate["outcome"]["flags"], [["unlocated_number"]])
        self.assertEqual(candidate["outcome"]["logical_cost"]["attempts"], 2)
