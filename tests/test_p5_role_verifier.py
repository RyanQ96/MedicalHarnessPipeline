"""P5.V CPU-only contract tests and a permissive-client stress probe, never a model eval."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from medharness import report_reader
from medharness.p5_role_verifier import MODES, precheck, verify
from scripts.p5_role_probe import main, run


EXAMPLES = Path(__file__).resolve().parents[1] / "docs/results/p5_role_probe/examples.json"
ITEMS = json.loads(EXAMPLES.read_text(encoding="utf-8"))
BY_ID = {item["id"]: item for item in ITEMS}
POSITIVE = {"a01", "a03", "a05", "a08", "a12", "b01", "b04"}


def case(claim, result, context=()):
    return dict(id="hidden_id", claim=claim, result=[result], context=list(context), report_year=2021)


def client(out, **usage):
    c = Mock()
    c.chat.return_value = out, dict({"finish": "stop"}, **usage)
    return c


def yes(*links, refs=("R1",)):
    return dict(status="supported", refs=list(refs), links=list(links), binding="same", reason="")


class Permissive:
    """Always votes yes, citing every line. Script just the numeric roles, not entailment."""
    def chat(self, messages, schema, max_tokens):
        data = json.loads(messages[1]["content"])
        if "supported" in schema["properties"]:
            out = dict(supported=True, reason="")
        else:
            out = dict(status="supported", reason="", refs=[k for k in data if k not in ("claim", "numbers")])
            if "numbers" in data:
                out["binding"] = "same"
                # Deliberately try to cite R1 for an event even when R1 has no such number.
                roles = {"<=40%": "condition:C1", "500 μg/kg/day": "condition:C1", "5 mg": "condition:C1",
                         "200 mg": "condition:R1", "100 mg": "condition:R1"}
                out["links"] = ["publication:Y" if refs == ["Y"] else roles.get(q, "outcome:R1")
                                for q, refs in data["numbers"]]
                if data["claim"].startswith("In patients receiving 40% oxygen"):
                    out["links"][0] = "condition:C1"
        return out, dict(finish="stop")


class Gate(unittest.TestCase):
    def test_structure(self):
        for mode in MODES:
            for changes in (dict(result=[]), dict(context=[" "]), dict(result="x"), dict(result=[1]),
                            dict(claim=""), dict(id=None), dict(report_year=True), dict(report_year=0),
                            dict(label=True), dict(context=BY_ID["a01"]["result"])):
                c = Mock()
                row = verify(dict(BY_ID["a01"], **changes), c, mode)
                self.assertEqual(row["reason"], "invalid_input")
                self.assertFalse(row["accepted"])
                c.chat.assert_not_called()
        with self.assertRaises(ValueError):
            precheck(None, "typo")

    def test_threshold_is_not_a_rate(self):
        x = BY_ID["a01"]
        self.assertEqual(precheck(x, "legacy")["flags"], ["rate_outside_result"])
        self.assertEqual(precheck(x)["numbers"], [["<=40%", ["C1"]], ["8%", ["R1"]]])
        self.assertEqual(precheck(BY_ID["a02"])["flags"], ["bound_mismatch"])
        self.assertFalse(verify(x)["accepted"])
        self.assertEqual(verify(x)["status"], "not_run")
        for role in ("outcome:C1", "outcome:R1"):
            row = verify(BY_ID["a07"], client(yes(role, refs=["C1", "R1"])))
            self.assertEqual(row["error"], "invalid_link")

    def test_exact_equivalents(self):
        for a, b in [("10 μg/kg/day", "0.01 mg per kilogram per day"), ("1 mg/dL", "10 mg/L"),
                     ("10 mcg", "0.01 mg"), ("2 weeks", "14 days"), ("1.50 mg", "1·5-mg"),
                     ("1 g daily", "1000 mg/day"), ("adults 65 or older", "age ≥65 years"),
                     ("at most 25%", "25% or lower"), ("no less than 4%", "≥4%")]:
            self.assertTrue(precheck(case(a, b))["ok"], (a, b))

    def test_no_invalid_conversions(self):
        for a, b in [("≤40%", "<40%"), ("40% or higher", "40% or lower"), ("-0.5 mg", "500 μg"),
                     ("40%", "40 participants"), ("40%", "0.4"), ("5 mg", "5 mg/kg"),
                     ("5 mg/kg/day", "5 mg/kg"), ("1 mg/L", "1 mg/dL"), ("1 mL", "1 mg"),
                     ("5 mg", "TRIAL-5"), ("TRIAL-5", "TRIAL-6"), ("1 month", "30 days")]:
            self.assertFalse(precheck(case(a, b))["ok"], (a, b))

    def test_interval_must_be_together_on_a_cited_result(self):
        ci = "95% CI, 0.5 to 0.8"
        self.assertFalse(precheck(case(ci, "95% CI, 0.5 to 0.9; 95% CI, 0.6 to 0.8"))["ok"])
        x = case(ci, "95% CI, 0.5 to 0.9; 95% CI, 0.6 to 0.8")
        x["result"].append(ci)
        self.assertEqual(verify(x, client(yes(*(["outcome:R1"] * 3))))["error"], "uncited_interval")

    def test_occurrences_not_values(self):
        x = BY_ID["a08"]
        self.assertEqual(len(precheck(x)["numbers"]), 2)
        self.assertTrue(verify(x, client(yes("condition:C1", "outcome:R1", refs=["R1", "C1"])))["accepted"])
        self.assertEqual(verify(x, client(yes("outcome:R1")))["error"], "missing_links")

    def test_year_is_not_a_pool_of_digits(self):
        self.assertEqual(verify(BY_ID["a11"])["status"], "unsupported")
        for claim in ("Enrolled in 2021", "In the 2021 trial", "In 2021 patients", "After 2021 days",
                      "Published in 2021 and conducted in 2021"):
            self.assertFalse(precheck(case(claim, "Mortality fell."))["ok"], claim)
        self.assertTrue(precheck(case("Enrolled in 2021", "Patients enrolled in 2021."))["ok"])
        x = BY_ID["a05"]
        self.assertTrue(verify(x, client(yes("publication:Y", "outcome:R1", refs=["R1", "Y"])))["accepted"])
        for links in [("condition:Y", "outcome:R1"), ("publication:Y", "publication:Y")]:
            self.assertFalse(verify(x, client(yes(*links, refs=["R1", "Y"])))["accepted"])
        c = client(dict(status="unknown", binding="unclear", reason="No site evidence", refs=[], links=[]))
        row = verify(BY_ID["a10"], c)
        self.assertEqual((row["status"], row["error"]), ("unknown", None))
        self.assertNotIn("Y", json.loads(c.chat.call_args.args[0][1]["content"]))


class Call(unittest.TestCase):
    def test_legacy_exact_wire_and_gate(self):
        c = client(dict(supported=True, reason=""))
        verify(BY_ID["a01"], c, "legacy")
        c.chat.assert_not_called()
        x = BY_ID["b01"]
        self.assertTrue(verify(x, c, "legacy")["accepted"])
        messages, schema = c.chat.call_args.args
        self.assertEqual(messages[0]["content"], report_reader._CHECK)
        self.assertEqual(schema, report_reader._CHECK_SCHEMA)
        self.assertEqual(json.loads(messages[1]["content"]),
                         dict(sentence=x["claim"], result=x["result"], context=x["context"]))

    def test_no_expansion_edit_or_id_leak(self):
        x = deepcopy(BY_ID["a03"])
        for mode in ("direct", "hybrid"):
            out = yes("condition:C1", "outcome:R1", refs=["C1", "R1"])
            if mode == "direct":
                del out["links"], out["binding"]
            c = client(out)
            self.assertTrue(verify(x, c, mode)["accepted"])
            c.chat.assert_called_once()
            data = json.loads(c.chat.call_args.args[0][1]["content"])
            self.assertEqual(data.pop("R1"), x["result"][0])
            self.assertEqual(data.pop("C1"), x["context"][0])
            self.assertEqual(data.pop("claim"), x["claim"])
            self.assertEqual(set(data), {"numbers"} if mode == "hybrid" else set())
        self.assertEqual(x, BY_ID["a03"])

    def test_reject_invalid_or_dangling(self):
        x = BY_ID["a01"]
        valid = yes("condition:C1", "outcome:R1", refs=["C1", "R1"])
        for change in (dict(status="maybe"), dict(reason="uncertain"), dict(extra=1), dict(refs=[]),
                       dict(refs=[True]), dict(refs=["R1"]), dict(refs=["C1"]), dict(refs=["R1", "R1", "C1"]),
                       dict(refs=["C1", "R1", "R2"]), dict(links=[{}, 1]), dict(links=["condition:R1", "outcome:R1"]),
                       dict(links=["condition:C1", "outcome:R0"])):
            row = verify(x, client(dict(valid, **change)))
            self.assertEqual(row["status"], "unknown", change)
            self.assertTrue(row["error"], change)
        self.assertFalse(verify(BY_ID["a12"], client(dict(supported=1, reason="")), "legacy")["accepted"])
        self.assertFalse(verify(x, client(dict(status="supported", reason="", refs=["C1"])), "direct")["accepted"])

    def test_binding_must_be_explicit(self):
        for binding in ("unclear", "conflict", None):
            out = yes("condition:C1", "outcome:R1", refs=["C1", "R1"])
            out["binding"] = binding
            row = verify(BY_ID["a09"], client(out))
            self.assertEqual(row["error"], "unverified_binding")
            self.assertFalse(row["accepted"])

    def test_semantic_no_and_unknown_separate(self):
        for k, status, reason in [("a09", "unknown", "Cohort link absent"), ("b02", "unsupported", "Arms swapped")]:
            self.assertTrue(precheck(BY_ID[k])["ok"])
            binding = "unclear" if k == "a09" else "conflict"
            row = verify(BY_ID[k], client(dict(status=status, reason=reason, refs=["R1"], links=[], binding=binding)))
            self.assertEqual((row["status"], row["reason"], row["error"]), (status, reason, None))
            self.assertFalse(row["accepted"])

    def test_fail_closed_all_modes(self):
        for mode in MODES:
            good = {"legacy": dict(supported=True, reason=""), "direct": dict(status="supported", reason="", refs=["R1"]),
                    "hybrid": yes()}[mode]
            for response in [(None, {"finish": "stop"}), (good, None), (good, {}), (good, {"finish": "length"}),
                             (good, {"finish": "content_filter"}), (good, {"finish": "stop", "error": "invalid_json"})]:
                c = Mock()
                c.chat.return_value = response
                row = verify(BY_ID["a12"], c, mode)
                self.assertTrue(row["called"] and row["error"])
                self.assertFalse(row["accepted"])
            c = Mock()
            c.chat.side_effect = RuntimeError("private endpoint")
            self.assertEqual(verify(BY_ID["a12"], c, mode)["error"], "call_failed")
            c.chat.assert_called_once()


class Runner(unittest.TestCase):
    def test_counts_and_cost(self):
        c = client(None, finish="length", raw="discard", prompt=11, completion=4, seconds=0.25)
        result = run([BY_ID["a01"], BY_ID["a12"]], c, "legacy")
        s = result["summary"]["legacy"]
        self.assertEqual(s["pre"]["blocked"], 1)
        self.assertEqual(s["post"], dict(status={"unknown": 1}, errors={"incomplete_response": 1}))
        self.assertEqual(s["final"], dict(unknown=2))
        self.assertEqual([s["cost"][k] for k in ("calls", "prompt", "completion", "seconds")], [1, 11, 4, 0.25])
        self.assertNotIn("discard", json.dumps(result))

    def test_cli_offline_and_explicit_live_mock_only(self):
        args = ["--input", str(EXAMPLES), "--mode", "hybrid"]
        with patch("medharness.llm.LLM") as ctor, redirect_stdout(StringIO()) as buf:
            main(args)
            ctor.assert_not_called()
            self.assertEqual(json.loads(buf.getvalue())["summary"]["hybrid"]["cost"]["calls"], 0)
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                main(args + ["--model", "unused"])
            chat = ctor.return_value.chat
            chat.return_value = None, dict(finish="length")
            with redirect_stdout(StringIO()) as live:
                main(args + ["--live", "--model", "mock", "--base-url", "mock://unused"])
            self.assertEqual(json.loads(live.getvalue())["summary"]["hybrid"]["accepted"], 0)
            self.assertEqual(chat.call_count, 11)
            self.assertEqual(chat.call_args.kwargs["retries"], 1)

    def test_duplicate_or_invalid_input(self):
        for invalid in ({}, [None], [ITEMS[0]] * 2):
            with self.assertRaises(ValueError):
                run(invalid)

    def test_permissive_stress_not_model_accuracy(self):
        out = run(ITEMS, Permissive())
        for mode, calls, false_pass, false_block in [
                ("legacy", 7, {"a09", "a10", "a11", "b02"}, {"a01", "a03", "a05", "b04"}),
                ("direct", 16, set(BY_ID) - POSITIVE - {"a11"}, set()),
                ("hybrid", 11, {"a09", "a10", "b02"}, set())]:
            accepted = {r["id"] for r in out["rows"] if r["mode"] == mode and r["accepted"]}
            self.assertEqual(out["summary"][mode]["cost"]["calls"], calls)
            self.assertEqual(accepted - POSITIVE, false_pass)
            self.assertEqual(POSITIVE - accepted, false_block)


if __name__ == "__main__":
    unittest.main()
