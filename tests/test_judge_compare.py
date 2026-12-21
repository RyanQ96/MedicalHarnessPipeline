"""Small invented count packets only; no external files or benchmark content."""
from copy import deepcopy
import json
import unittest

from scripts.judge_compare import analyze


def reading(hit=True, **changes):
    labels = ["tile"] if hit else []
    return dict(claims=1, matched=int(hit), covered=labels, semantic=labels, unsupported=0,
                conflicts=[], false_events=0, strict_excerpt={}) | changes


def packet(values=None):
    values = values or [reading(), reading(False)]
    rows, full, excerpt = [], {}, {}
    for i, value in enumerate(values):
        q = f"r{i}"
        rows.append(dict(qid=q, family="tiles", variant=f"shape{i}", truth=dict(value, reason="invented"),
                         targets=["tile"], events=["crack"]))
        full[q] = deepcopy(value)
        excerpt[q] = dict(value | value["strict_excerpt"], strict_excerpt={})
    return dict(rows=rows, pairs=[["r0", "r1"]],
                readings={k: [deepcopy(v), deepcopy(v)] for k, v in (("J0", excerpt), ("J1", full), ("J2", full))})


def setup(p, name="J1"):
    return analyze(p)["full_submission"]["setups"][name]


class CompareTest(unittest.TestCase):
    def test_same_inputs_different_channels_no_promotion(self):
        p = packet([reading(strict_excerpt=dict(matched=0, covered=[], unsupported=1)), reading(False), reading()])
        before = deepcopy(p)
        report = analyze(p)
        self.assertEqual(p, before)
        json.dumps(report, allow_nan=False)
        full = report["full_submission"]
        self.assertEqual(full["candidates"], ["J1", "J2"])
        self.assertEqual(full["pre_cost_order"], [["J1", "J2"]])
        self.assertNotIn("candidates", report["strict_excerpt"])
        self.assertTrue(full["setups"]["J2"]["requires_manual_review"])
        self.assertTrue(report["manual_gates"])
        self.assertEqual(full["oracle"]["counts"]["covered"], 2)
        for name in ("J0", "J1", "J2"):
            strict = report["strict_excerpt"]["setups"][name]["repetitions"][0]
            self.assertEqual(strict["grounded"]["fn"], 0)
            self.assertEqual(strict["task"]["counts"]["covered"], 1)
        j0 = full["setups"]["J0"]["repetitions"][0]
        self.assertEqual(j0["grounded"]["fn"], 1)
        self.assertEqual(j0["semantic"]["fn"], 0)
        self.assertEqual(j0["errors"]["unsupported"]["signed_sum"], 1)
        self.assertEqual(j0["errors"]["gnf1"]["p90_abs"], 1)
        self.assertAlmostEqual(j0["errors"]["gnf1"]["signed_mean"], -1/3)

    def test_thresholds_are_inclusive_no_mixing_repetitions(self):
        p = packet([reading(), reading(claims=2)] + [reading() for _ in range(18)])
        p["readings"]["J1"][1]["r19"] = reading(False)
        p["readings"]["J2"][0]["r18"] = reading(False)
        p["readings"]["J2"][1]["r19"] = reading(False)
        result = analyze(p)["full_submission"]
        j1, j2 = result["setups"]["J1"], result["setups"]["J2"]
        self.assertEqual(j1["repetitions"][1]["grounded"]["recall"], .95)
        self.assertEqual(j1["repeat"]["grounded"]["agreement"], .95)
        self.assertEqual(j1["repeat"]["errors"]["gnf1"]["mae"], .05)
        self.assertTrue(j1["numeric_candidate"])
        self.assertTrue(j2["gates"]["repeat_1"] and j2["gates"]["repeat_2"])
        self.assertFalse(j2["gates"]["target_repeat_agreement"])
        self.assertFalse(j2["gates"]["repeat_gnf1_mae"])
        self.assertFalse(j2["numeric_candidate"])
        self.assertEqual(j2["repeat"]["flips"]["r18"]["covered"]["added"], ["tile"])
        self.assertEqual(j2["repeat"]["flips"]["r19"]["covered"]["lost"], ["tile"])
        self.assertEqual(result["pre_cost_order"], [["J0"], ["J1"]])
        # Two of twenty are below both single-reader thresholds.
        p["readings"]["J1"][1]["r18"] = reading(False)
        gates = setup(p)["repetitions"][1]["gates"]
        self.assertFalse(gates["grounded_recall"] or gates["gnf1_mae"])

    def test_target_cells_not_exact_sets_or_score_agreement(self):
        p = packet()
        p["rows"][0]["targets"] += ["coin", "stamp"]
        p["readings"]["J1"][1]["r0"] = reading(covered=["coin"], semantic=["coin"])
        j = setup(p)
        r = j["repeat"]
        self.assertEqual(r["grounded"]["cells"], 4)
        self.assertEqual(r["grounded"]["agree"], 2)
        self.assertEqual(r["grounded"]["exact_sets"], 1)
        self.assertEqual(r["errors"]["gnf1"]["mae"], 0)
        self.assertFalse(j["numeric_candidate"])
        self.assertEqual(j["repetitions"][1]["review"]["r0"]["covered"], ["coin"])

    def test_conservative_false_positive_even_when_precision_passes(self):
        p = packet([reading(), reading(False)] + [reading() for _ in range(19)])
        for repeats in p["readings"].values():
            repeats[0]["r1"] = reading()
        result = analyze(p)["full_submission"]
        self.assertEqual(result["pre_cost_order"], [])
        for j in result["setups"].values():
            rep = j["repetitions"][0]
            self.assertGreater(rep["grounded"]["precision"], .95)
            self.assertFalse(rep["gates"]["zero_grounded_fp_screen"])
            self.assertEqual(rep["pairs"]["tie"], 1)
            self.assertTrue(rep["gates"]["no_pair_reversal"])

    def test_rank_prespecified_gap_and_signed_diagnostics(self):
        p = packet([reading(), reading(False), reading()])
        p["readings"]["J1"][1].update(r0=reading(False), r1=reading())
        j = setup(p)
        r = j["repetitions"][1]
        self.assertAlmostEqual(r["rank"], -.5)
        self.assertAlmostEqual(r["families"]["tiles"]["rank"], -.5)
        self.assertEqual(r["errors"]["gnf1"]["signed_sum"], 0)
        self.assertAlmostEqual(r["errors"]["gnf1"]["mae"], 2/3)
        self.assertEqual(r["pairs"]["reversal"], 1)
        self.assertEqual(j["repeat"]["pair_changes"][0]["gap_delta"], -2)
        self.assertFalse(r["gates"]["no_pair_reversal"])

    def test_macro_pooled_and_events_have_separate_denominators(self):
        p = packet([reading(claims=3, matched=2, conflicts=["crack"]), reading(False, false_events=1)])
        p["rows"][1]["family"] = "other"
        p["readings"]["J1"][1]["r0"]["conflicts"] = []
        p["readings"]["J1"][1]["r1"].update(conflicts=["crack"], false_events=3)
        r = setup(p)["repetitions"][1]
        self.assertEqual(r["conflict_ids"]["fp"], 1)
        self.assertEqual(r["conflict_ids"]["fn"], 1)
        self.assertEqual(r["task"]["events"]["fp"], 3)
        self.assertEqual(r["errors"]["false_events"]["signed_sum"], 2)
        self.assertAlmostEqual(r["task"]["macro"]["gnp"], 1/3)
        self.assertEqual(r["task"]["pooled"]["gnp"], .5)
        self.assertEqual(r["task"]["counts"]["claims"], 4)
        self.assertIsNone(r["families"]["other"]["rank"])

    def test_undefined_is_not_a_perfect_score(self):
        p = packet([reading(False, claims=0), reading(False)])
        p["pairs"] = []
        j = setup(p)
        rep = j["repetitions"][0]
        self.assertIsNone(rep["grounded"]["precision"])
        self.assertIsNone(rep["grounded"]["recall"])
        self.assertIsNone(rep["rank"])
        self.assertFalse(rep["gates"]["no_pair_reversal"])
        self.assertFalse(j["numeric_candidate"])

    def test_malformed_inputs_fail_entire_panel(self):
        for mutate in (lambda p: p["rows"].append(p["rows"][0]), lambda p: p["rows"][0].update(targets=[]),
                       lambda p: p["rows"][0].update(events=["a", "a"]), lambda p: p["readings"].pop("J1"),
                       lambda p: p["readings"]["J0"].pop(), lambda p: p["readings"]["J1"][1].pop("r1"),
                       lambda p: p["readings"]["J1"][1].update(foreign=reading()),
                       lambda p: p["pairs"].append(["r1", "r0"]), lambda p: p.update(pairs=[["r0", "r0"]]),
                       lambda p: p.update(pairs=[["missing", "r0"]]),
                       lambda p: p["readings"]["J0"][0]["r0"].update(strict_excerpt={"unsupported": 1})):
            p = packet()
            mutate(p)
            with self.assertRaises(ValueError):
                analyze(p)
        for change in (dict(claims=True), dict(unsupported=-1), dict(claims=0), dict(matched=2), dict(matched=0),
                       dict(covered=["tile", "tile"]), dict(covered=["missing"]), dict(semantic=[]),
                       dict(conflicts=["wrong"]), dict(unsupported=1), dict(strict_excerpt=dict(semantic=[])),
                       dict(strict_excerpt=dict(claims=2)), dict(strict_excerpt=dict(covered=[])),
                       dict(strict_excerpt=dict(matched=1))):
            p = packet()
            p["readings"]["J2"][1]["r0"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                analyze(p)
