"""Pilot metric tests (from SPARK_Pilot/test_pilot.py) against the vendored module."""
import unittest
from pathlib import Path

from medharness.pilot import audit, gains, load, metrics, score


def read(name):
    return load(Path(__file__).parent / "fixtures" / f"{name}.jsonl")


class PilotTests(unittest.TestCase):
    def test_demo(self):
        rows = read("demo")
        c = audit(rows)["counts"]
        for k in ("citation", "record_id", "missing_or_placeholder_excerpts", "uncited_entries"):
            self.assertEqual(c[k], 1)
        rows[0]["sentences"][0]["sentence1"]["supported_citations"] = [10]
        self.assertEqual(audit(rows)["counts"]["dangling_links"], 1)

    def test_score(self):
        result = score(read("counts"), 1, [0, 1])
        m = result["macro"]
        self.assertAlmostEqual(m["proxy_t2qs"]["1"], (2 / 3 + .5) / 2)
        self.assertAlmostEqual(m["proxy_t2qs"]["0"], (2 / 3 + 1) / 2)
        self.assertAlmostEqual(result["pooled"]["gnf1"], 8 / 13)

    def test_empty(self):
        self.assertEqual(metrics(read("counts")[1], 0)["cca"], 0)
        self.assertEqual(metrics(dict(read("counts")[1], output=0, matched=0, covered=0), 1)["gnf1"], 0)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            metrics(dict(read("counts")[0], matched=10), 0)
        with self.assertRaises(ValueError):
            gains(read("branches")[1:], 0, [.5], .01)
        rows = read("branches")
        rows[-1]["reference"] += 1
        with self.assertRaises(ValueError):
            gains(rows, 0, [.5], .01)

    def test_pair(self):
        a, b = gains(read("branches"), 0, [.5], .01)["pairs"]
        self.assertAlmostEqual(a["net_gain"]["0.5"], 2 / 3 - .02)
        self.assertAlmostEqual(b["net_gain"]["0.5"], -.04)


if __name__ == "__main__":
    unittest.main()
