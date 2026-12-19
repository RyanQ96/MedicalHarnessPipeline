from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from medharness.expansion import update_window
from medharness.pipeline import State
from medharness.retention import protect
from scripts.ef2_run import variants


class RetentionTest(TestCase):
    def setUp(self):
        self.s = State("q", "Blood pressure after treatment versus control",
                       plan=dict(facets=["blood pressure", "recruitment eligibility"]))
        texts = ["Study title", "Treatment versus control for blood pressure.",
                 "Blood pressure after treatment.", "Methods: recruitment eligibility.",
                 "Blood pressure after treatment.", "Other outcomes."]
        for j, text in enumerate(texts):
            sid = f"1#a{j}"
            self.s.spans[sid] = dict(id=sid, view="abstract" if j else "title", text=text, key="1")
            self.s.evidence.append(sid)
        self.s.docs["1"] = dict(key="1")

    def test_chosen_from_same_budget_without_answers(self):
        before = deepcopy(self.s)
        w, d = [protect(self.s, name, 2) for name in ("relevance", "requirements")]
        self.assertEqual(self.s, before)
        self.assertTrue(all(len(p["choices"]) == 2 for p in [w, d]))
        self.assertNotIn("1#a3", [r["sid"] for r in w["choices"]])
        self.assertIn("1#a3", [r["sid"] for r in d["choices"]])
        self.assertEqual(d["unlinked"], [])
        self.assertIsNone(w["unlinked"])
        self.assertTrue(all("text" not in r and "supported" not in r for r in d["choices"]))

    def test_rejects_prose_and_skips_duplicate_text_and_titles(self):
        plan = protect(self.s, "requirements", 9)
        self.assertEqual(len(plan["choices"]), 4)
        self.s.answer = [{"text": "An earlier sentence", "spans": ["1#a1"]}]
        with self.assertRaises(ValueError):
            protect(self.s, "relevance", 3)

    def test_unknown_requirements_and_empty_window(self):
        self.s.evidence = []
        self.assertEqual(protect(self.s, "requirements", 6)["unlinked"], [0, 1])
        self.s.evidence = ["1#a5"]
        self.assertEqual(protect(self.s, "requirements", 6)["unlinked"], [0, 1])

    def test_window_budget_and_variants(self):
        cfg = {"expansion": {"spans": 2}}
        setups = variants(cfg)
        self.assertEqual(cfg, {"expansion": {"spans": 2}})
        self.assertEqual(setups["C"], dict(cfg, draft_ablation="C"))
        for a in ("W", "D"):
            s = deepcopy(self.s)
            with patch("medharness.expansion._rank_new", return_value=([], [])):
                row = update_window(self, s, setups[a]["expansion"])
            self.assertEqual(len(row["retained"]), 2)
            self.assertEqual(set(row["spans"]), set(row["retained"]))
            self.assertEqual(s.answer, [])

    def spans_of(self, doc):
        return self.s.spans.values()
