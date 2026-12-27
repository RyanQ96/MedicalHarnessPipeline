"""Protocol tests with explicit stub decisions, not a measurement of model quality."""

import json
import unittest
from copy import deepcopy

from spark2.guarded import AXES, _accept, guard
from spark2.pipeline import to_submission


class WholeProtocol(unittest.TestCase):
    def test_each_axis_is_required(self):
        ok = dict.fromkeys(AXES, "pass")
        self.assertTrue(_accept(ok))
        for key in AXES:
            for value in [None, False, True, "fail", "unclear", "PASS"]:
                self.assertFalse(_accept({**ok, key: value}))
            self.assertFalse(_accept({k: v for k, v in ok.items() if k != key}))

    def test_no_shortcuts(self):
        for x in [
            dict(accept=True, reason=""),
            None,
            {},
            dict(error="timeout"),
            {**dict.fromkeys(AXES, "pass"), "redundant": True},
        ]:
            self.assertFalse(_accept(x))


class Votes:
    def __init__(self, local=True, whole=True, ids=None, fail=None):
        self.local, self.whole, self.fail = local, whole, fail
        self.ids = ["1:S1"] if ids is None else ids
        self.calls = []

    async def chat(self, messages, *, tag, **options):
        self.calls.append((tag, json.loads(messages[1]["content"])))
        if tag == self.fail:
            raise TimeoutError
        if tag == "guard_local":
            return dict(supported=self.local, witnesses=self.ids, reason="fixture")
        assert tag == "guard_whole"
        return dict.fromkeys(options["schema"]["required"], "pass" if self.whole else "fail")


def example():
    sentence = "In RIVER, recovery was 63% with treatment versus 48% with placebo."
    original = dict(text=sentence, cards=["P1.F1", "P1.F2"], verify_action="drop")
    prior = dict(
        text="In RIVER, recovery was 63% with treatment.",
        cards=["P1.F1"],
        revised_from=sentence,
        verify_action="card_fallback",
    )
    pk = dict(
        key="123",
        pmid="123",
        pmcid=None,
        title="RIVER results",
        journal="J",
        year=2026,
        authors=["Example JD"],
        units=[dict(id="S1", text=sentence), dict(id="S2", text="Other time point: 75%.")],
    )
    cards = [
        dict(id=cid, paper_key="123", study={}, evidence=["S1"], context=[]) for cid in original["cards"]
    ]
    return dict(
        qid="synthetic",
        question="Compare RIVER and LAKE.",
        draft=[original],
        plan={"entity_expansions": []},
        cards=cards,
        packets=[pk],
        final=[prior],
        verify=[dict(verdict="unsupported", problems="LAKE missing.", revised="")],
    )


class TestGuard(unittest.IsolatedAsyncioTestCase):
    async def test_recovered_only_after_two_checks_and_export(self):
        t, llm = example(), Votes()
        original = deepcopy(t)
        await guard(t, llm)
        self.assertEqual([x[0] for x in llm.calls], ["guard_local", "guard_whole"])
        self.assertNotIn("LAKE", str(llm.calls[0]))
        self.assertNotIn("75%", str(llm.calls))
        self.assertEqual(t["guarded"]["before"], original["final"])
        self.assertEqual(t["draft"], original["draft"])
        self.assertEqual(t["final"][0]["cards"], original["draft"][0]["cards"])
        row = to_submission(t)
        self.assertIn("48%", row["response_str"])
        self.assertIn("48%", row["references"][0]["ref_excerpt"])
        self.assertNotIn("75%", row["references"][0]["ref_excerpt"])
        with self.assertRaises(ValueError):
            await guard(t, llm)

    async def test_no_numeric_loss_no_new_request(self):
        t, llm = example(), Votes()
        t["final"][0]["text"] += " Placebo: 48%."
        before = deepcopy(t["final"])
        await guard(t, llm)
        self.assertEqual((llm.calls, t["final"]), ([], before))

    async def test_rollback_on_bad_votes_or_faults(self):
        for llm in [
            Votes(local=False),
            Votes(whole=False),
            Votes(ids=[]),
            Votes(ids=["1:S2"]),
            Votes(ids=["9:S1"]),
            Votes(ids=["1:S1", "fake"]),
            Votes(local="true"),
            Votes(fail="guard_local"),
            Votes(fail="guard_whole"),
        ]:
            t = example()
            before = to_submission(deepcopy(t))
            await guard(t, llm)
            self.assertEqual(to_submission(t), before)
            self.assertFalse(t["guarded"]["accepted"])

    async def test_no_unlinked_source_repair(self):
        for ids in ([], ["S9"], ["S2"]):
            t, llm = example(), Votes()
            for card in t["cards"]:
                card["evidence"] = ids
            await guard(t, llm)
            self.assertFalse(llm.calls)
            self.assertFalse(t["guarded"]["accepted"])

    async def test_witness_must_include_all_result_numbers(self):
        t, llm = example(), Votes()
        t["cards"][1]["evidence"] = ["S2"]
        t["packets"][0]["units"][0]["text"] = "Recovery was 63% with treatment."
        t["packets"][0]["units"][1]["text"] = "Recovery was 48% with placebo."
        await guard(t, llm)
        self.assertEqual(t["guarded"]["events"][0]["skip"], "incomplete numeric witness")
        self.assertFalse(t["guarded"]["accepted"])

    async def test_multi_paper_requires_each_source(self):
        t = example()
        t["packets"].append(dict(t["packets"][0], key="456", pmid="456"))
        t["cards"][1]["paper_key"] = "456"
        await guard(t, Votes(ids=["1:S1"]))
        self.assertFalse(t["guarded"]["accepted"])

    async def test_no_bypass_for_duplicate_or_num_drop(self):
        for duplicate in (True, False):
            t, llm = example(), Votes()
            if duplicate:
                t["draft"] *= 2
                t["verify"] *= 2
            else:
                t["draft"][0]["verify_action"] = "number_drop"
            await guard(t, llm)
            self.assertFalse(llm.calls)
            self.assertFalse(t["guarded"]["accepted"])

    async def test_error_keep_must_be_rechecked_or_quarantined(self):
        for ok in (True, False):
            t = example()
            t["verify"][0]["verdict"] = "error"
            t["final"] = [dict(t["draft"][0], verify_action="keep")]
            if ok:
                await guard(t, Votes())
                self.assertEqual(t["final"][0]["verify_action"], "guard_rechecked")
            else:
                with self.assertRaisesRegex(ValueError, "quarantined"):
                    await guard(t, Votes(whole=False))

    async def test_bad_study_name_cannot_pass(self):
        t, llm = example(), Votes()
        t["plan"]["entity_expansions"] = [dict(entity="RIVER", named_study=True)]
        t["packets"][0]["title"] = "LAKE results"
        t["packets"][0]["units"][0]["text"] = t["draft"][0]["text"].replace("RIVER", "LAKE")
        await guard(t, llm)
        self.assertFalse(llm.calls)
        self.assertFalse(t["guarded"]["accepted"])

    async def test_empty_fallback_cannot_bypass(self):
        t = example()
        t["empty_fallback"] = True
        with self.assertRaisesRegex(ValueError, "regular v2"):
            await guard(t, Votes())
