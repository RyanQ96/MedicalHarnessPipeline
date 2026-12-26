"""Synthetic spool inventory only. No backend, model, evaluator or stored replies."""

from copy import deepcopy
import unittest

from medharness import _writer_contract as wc

if __package__:
    from . import local_isolation as isolated
else:  # Standalone test run avoids the research package's other imports.
    import local_isolation as isolated


def inventory():
    def spool(color, length):
        return dict(record_id=color, title="Cord inventory", year=2026, view="fulltext",
                    section="Rack A", text=f"The {color} spool held {length} m of cord.")

    src = {"S7": spool("red", 8), "S2": spool("gold", 5), "S9": spool("blue", 3)}
    rows = [
        dict(text=src["S7"]["text"], source_ids=["S7"]),
        dict(text="The red spool held 50 m of cord.", source_ids=["S7"]),
        dict(text="The red spool held 8 m and the gold spool held 5 m.", source_ids=["S7", "S2"]),
        dict(text=src["S9"]["text"], source_ids=["S9"]),
    ]
    return src, rows, "How much cord was on each spool?"


def vote(index, supported=True):
    return dict(index=index, supported=supported, defect="" if supported else "length")


def whole(reject=(), safe=True):
    return dict(reject=list(reject), residual_safe=safe, defect="")


class Oracle:
    """Give the same decision for an index alone or in a batch."""

    def __init__(self, drop=(), audit=None):
        self.calls = []
        self.drop = drop
        self.audit = audit

    def __call__(self, tag, system, payload, schema):
        self.calls.append((tag, system, payload, schema))
        if tag == "local":
            return dict(sentences=[vote(c["index"], c["index"] not in self.drop)
                                   for c in payload["cases"]])
        if tag == "whole":
            return self.audit
        raise AssertionError(tag)


class LocalIsolationTests(unittest.TestCase):
    def setUp(self):
        self.src, self.rows, self.question = self.inputs = inventory()

    def compare(self, drop=(), audit=None):
        native, split = Oracle(drop, audit), Oracle(drop, audit)
        expected = wc.admit(*self.inputs, native)
        actual = isolated.admit(*self.inputs, split)
        self.assertEqual(actual, expected)
        return actual, native.calls, split.calls

    def test_native_order_metadata_and_wire(self):
        result, native, split = self.compare(audit=whole())
        self.assertEqual(result, dict(flags=[[], ["unlocated_number"], [], []],
                                      kept=[1, 3, 4], final_indices=[1, 3, 4],
                                      status="global_checked"))
        local, audit = native
        cases = local[2]["cases"]
        self.assertEqual([c["index"] for c in cases], [4, 3, 1])
        self.assertEqual(cases[1]["excerpts"], {s: self.src[s] for s in ("S7", "S2")})
        payloads = [{"cases": [c]} for c in cases]
        self.assertEqual(isolated.local_inputs(*self.inputs), payloads)
        expected = [("local", wc.ATOM, p, wc.LOCAL) for p in payloads] + [audit]
        self.assertEqual(split, expected)
        self.assertEqual([wc.wire(*c) for c in split], [wc.wire(*c) for c in expected])

    def test_changing_unrelated_neighbor_only_changes_its_local_wire(self):
        def requests():
            oracle = Oracle(audit=whole())
            isolated.admit(*self.inputs, oracle)
            return [wc.wire(*c) for c in oracle.calls if c[0] == "local"]

        before = requests()
        self.src["S9"]["text"] = "The violet spool was empty."
        self.rows[3]["text"] = "No cord remained on the violet spool."
        after = requests()
        self.assertEqual(len(after), 3)
        self.assertIn(b"violet", after[0])
        self.assertNotEqual(before[0], after[0])
        self.assertEqual(before[1:], after[1:])
        self.assertNotIn(b"violet", b"".join(after[1:]))

    def test_one_valid_case_keeps_native_calls_and_nonunit_index(self):
        self.rows[:] = self.rows[1:3]
        result, native, split = self.compare(audit=whole())
        self.assertEqual(result["final_indices"], [2])
        self.assertEqual(split, native)
        self.assertEqual(isolated.local_inputs(*self.inputs), [native[0][2]])

    def test_no_ask_for_empty_invalid_or_oversize_answer(self):
        invalid = [dict(text="", source_ids=[]), dict(text="Lost.", source_ids=["S8"]),
                   dict(text="Repeated.", source_ids=["S7", "S7"])]
        for rows in ([], invalid, [self.rows[0]] * 11):
            with self.subTest(count=len(rows)):
                self.rows[:] = rows
                result, native, split = self.compare()
                self.assertEqual(result["status"], "no_valid_input")
                self.assertEqual(native, [])
                self.assertEqual(split, [])
                self.assertEqual(isolated.local_inputs(*self.inputs), [])

    def test_malformed_row_keeps_native_exception(self):
        del self.rows[0]["source_ids"]
        with self.assertRaises(KeyError):
            isolated.admit(*self.inputs, self.fail)
        with self.assertRaises(KeyError):
            isolated.local_inputs(*self.inputs)

    def test_duplicate_rows_get_independent_calls(self):
        self.rows[:] = [self.rows[0]] * 2
        result, _, split = self.compare(drop=[2], audit=whole())
        self.assertEqual([c[2]["cases"][0]["index"] for c in split[:-1]], [2, 1])
        self.assertEqual(result["final_indices"], [1])

    def test_partial_rejection_whole_sees_only_actual_remainder(self):
        result, native, split = self.compare(drop=[3], audit=whole([1]))
        self.assertEqual(result["kept"], [1, 4])
        self.assertEqual(result["final_indices"], [4])
        self.assertEqual([c[0] for c in split], ["local"] * 3 + ["whole"])
        last, _, first = native[0][2]["cases"]
        expected = dict(question=self.question, answer=[first, last])
        self.assertEqual(split[-1], ("whole", wc.WHOLE, expected, wc.GLOBAL))
        self.assertEqual(wc.wire(*split[-1]), wc.wire(*native[-1]))

    def test_all_rejected_is_checked_without_whole(self):
        result, _, split = self.compare(drop=[1, 3, 4])
        self.assertEqual([c[0] for c in split], ["local"] * 3)
        self.assertEqual(result["status"], "local_checked")
        self.assertEqual(result["kept"], [])
        self.assertEqual(result["final_indices"], [])

    def test_original_whole_safety(self):
        for audit, status in (
            (None, "residual_unresolved"),
            (whole(safe=False), "residual_unresolved"),
            (whole([3]), "bad_indices"),
            (whole([1, 1]), "bad_indices"),
        ):
            with self.subTest(audit=audit):
                result, native, split = self.compare(drop=[3], audit=audit)
                self.assertEqual(split[-1], native[-1])
                self.assertEqual(result["kept"], [1, 4])
                self.assertEqual(result["final_indices"], [])
                self.assertEqual(result["status"], status)

    def assert_unresolved(self, replies, order=(4, 3, 1)):
        calls = []

        def ask(tag, system, payload, schema):
            self.assertEqual(tag, "local")
            case, = payload["cases"]
            index = case["index"]
            calls.append(index)
            return replies.get(index, dict(sentences=[vote(index)]))

        result = isolated.admit(*self.inputs, ask)
        self.assertEqual(calls, list(order))
        self.assertEqual(result["status"], "local_unresolved")
        self.assertEqual(result["kept"], [])
        self.assertEqual(result["final_indices"], [])

    def test_bad_first_reply_never_short_circuits_or_partially_admits(self):
        for reply in (None, [], "bad", {}, dict(sentences=None), dict(sentences=[]),
                      dict(sentences=[vote(4)], extra=True), dict(sentences=[vote(4), vote(4)]),
                      dict(sentences=[None]), dict(sentences=[{}]), dict(sentences=[vote(99)]),
                      dict(sentences=[dict(index=4, supported=True)]),
                      dict(sentences=[dict(vote(4), extra=True)]),
                      dict(sentences=[dict(vote(4), supported=1)]),
                      dict(sentences=[dict(vote(4), defect=None)])):
            with self.subTest(reply=reply):
                self.assert_unresolved({4: reply})

    def test_swapped_or_repeated_indices_cannot_pass_as_a_batch(self):
        self.assert_unresolved({4: dict(sentences=[vote(3)]), 3: dict(sentences=[vote(4)])})
        self.assert_unresolved({3: dict(sentences=[vote(4)])})

    def test_singleton_rejects_non_integer_indices_even_if_equal_to_one(self):
        self.rows[:] = self.rows[:1]
        for index in (True, 1.0, "1", []):
            with self.subTest(index=index):
                self.assert_unresolved({1: dict(sentences=[vote(index)])}, order=[1])

    def test_callback_errors_and_interrupts_propagate_without_retry(self):
        for error, stop in ((ValueError("duplicate key"), 1), (KeyboardInterrupt(), 2),
                            (RuntimeError("abort"), 4)):
            with self.subTest(error=error):
                oracle = Oracle(audit=whole())

                def ask(*args):
                    reply = oracle(*args)
                    if len(oracle.calls) == stop:
                        raise error
                    return reply

                with self.assertRaises(type(error)) as raised:
                    isolated.admit(*self.inputs, ask)
                self.assertIs(raised.exception, error)
                self.assertEqual([c[0] for c in oracle.calls], (["local"] * 3 + ["whole"])[:stop])

    def test_repeated_admission_uses_fresh_local_and_whole_replies(self):
        oracle = Oracle(audit=whole())
        first = isolated.admit(*self.inputs, oracle)
        oracle.drop = [3]
        oracle.audit = whole([4])
        second = isolated.admit(*self.inputs, oracle)
        self.assertEqual(first["final_indices"], [1, 3, 4])
        self.assertEqual(second["kept"], [1, 4])
        self.assertEqual(second["final_indices"], [1])
        self.assertEqual([c[0] for c in oracle.calls], (["local"] * 3 + ["whole"]) * 2)

    def test_each_verdict_is_captured_before_callback_reuses_its_buffer(self):
        buffer = {}

        def ask(tag, system, payload, schema):
            if tag == "whole":
                return whole()
            case, = payload["cases"]
            buffer.update(vote(case["index"], case["index"] != 3))
            return dict(sentences=[buffer])

        self.assertEqual(isolated.admit(*self.inputs, ask)["final_indices"], [1, 4])

    def test_no_input_mutation_or_shared_excerpt_leaks(self):
        original = deepcopy(self.inputs)
        payloads = isolated.local_inputs(*self.inputs)
        payloads[1]["cases"][0]["excerpts"]["S7"].clear()
        self.assertEqual(payloads[2]["cases"][0]["excerpts"]["S7"], original[0]["S7"])

        def ask(tag, system, payload, schema):
            cases = payload["cases" if tag == "local" else "answer"]
            for case in cases:
                for alias, excerpt in case["excerpts"].items():
                    self.assertEqual(excerpt, original[0][alias])
            for excerpt in cases[0]["excerpts"].values():
                excerpt.clear()
            return dict(sentences=[vote(cases[0]["index"])]) if tag == "local" else whole()

        self.assertEqual(isolated.admit(*self.inputs, ask)["final_indices"], [1, 3, 4])
        self.assertEqual(self.inputs, original)


if __name__ == "__main__":
    unittest.main()
