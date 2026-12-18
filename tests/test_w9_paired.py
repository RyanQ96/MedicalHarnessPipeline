import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from medharness.pipeline import State
from medharness.primary import promote, _signals
from scripts.w9_run import arms, paired, questions


class PairedTest(unittest.TestCase):
    def test_versioned_clues(self):
        doc = dict(abstract="ALPHA 2 ClinicalTrials.gov number, NCT12345678.")
        self.assertEqual(_signals(doc, "Compare ALPHA 2 and DELTA."), {"ALPHA 2"})
        self.assertFalse(_signals(doc, "Compare ALPHA 1 and DELTA."))
        self.assertFalse(_signals(doc, "Compare ALPHA and DELTA."))

    def test_budget_and_eligibility(self):
        s = State("test", "Test ALPHA 2 for renal disease treatment in adults")
        chosen = list("abcdefgh")
        s.docs = {k: dict(pmid=k, title="Cell biology", abstract="Results in cells.") for k in chosen}
        trial = dict(pmid="x", title="Renal disease treatment in adults",
                     abstract="Results in adults. ALPHA 2 ClinicalTrials.gov number, NCT12345678.")
        s.docs.update(x=trial, y=dict(trial, pmid="y", pub_types=["Review"]),
                      z=dict(trial, pmid="z", pub_types=["Retracted Publication"]))
        promoted = promote(s, chosen)
        self.assertEqual(promoted, list("abcdxefg"))
        self.assertEqual(chosen, list("abcdefgh"))
        self.assertEqual(promote(s, ["a"]), ["a"])

    def test_block_extra_fields_and_duplicates(self):
        with TemporaryDirectory() as folder:
            p = Path(folder) / "in.jsonl"
            row = dict(info_need_id="q1", info_need="Text")
            for rows in ([row, row], [dict(row, references=[])], [dict(row, info_need_id="../bad")]):
                p.write_text("\n".join(map(json.dumps, rows)))
                with self.assertRaises(ValueError):
                    questions(p)
            p.write_text(json.dumps(row))
            self.assertEqual(questions(p), [("q1", "Text")])

    def test_bypass(self):
        models = {k: Mock() for k in arms()}
        h = models["A"]
        h.initial.return_value = (State("a", "b"), False)
        results = paired(models, "a", "b")
        self.assertEqual(len(results), 5)
        self.assertTrue(all(x is h.finalize.return_value for x in results.values()))
        h.finalize.assert_called_once()
