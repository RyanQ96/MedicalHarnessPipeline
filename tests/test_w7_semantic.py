"""Post-evaluation semantic diagnostic tests without a model or local runs."""
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import w7_semantic as semantic

SENTENCES = [{f"sentence{i}": dict(text=text, supported_citations=refs)}
             for i, (text, refs) in enumerate([("Partial.", ["1"]), ("Backed.", ["1", "2"]),
                                               ("Extrapolated.", ["2"]), ("Also backed.", ["3"])], 1)]
QUALITY = dict(sentences=[
    dict(sentence=1, support="partial", contributes={"r1": True}, overreach=False),
    dict(sentence=2, support="full", contributes={"r1": False, "r2": True}, overreach=False),
    dict(sentence=3, support="full", contributes={"r2": True}, overreach=True),
    dict(sentence=4, support="full", contributes={"r3": True}, overreach=False)],
    counts=dict(sentences=4, full=3, partial=1, none=0, contradiction=0, overreach=1,
                citation_links=5, noncontributing_links=1))


def positive(task):
    return dict(key=semantic.digest(task), supported=True, ids=[1, 2], reason="Combined evidence.")


class SemanticTests(unittest.TestCase):
    def test_eligible_only_and_original_sentence_and_citation_numbers(self):
        sentences = semantic.eligible(SENTENCES, QUALITY)
        ask = Mock(side_effect=positive)
        result = semantic.match(ask, "1.3", sentences, "Target.")
        ask.assert_called_once_with(dict(passages={"1": "Backed.", "2": "Also backed."}, target="Target."))
        self.assertEqual(result["sentences"], [2, 4])
        self.assertEqual(result["evidence"][0]["citations"], ["2"])
        self.assertTrue(result["hit"])

    def test_rejects_missing_wrong_or_unanchored_review(self):
        for key, value in (("sentence", True), ("support", "unclear"), ("overreach", 0),
                           ("contributes", {"r1": False}), ("contributes", {"r2": True})):
            quality = deepcopy(QUALITY)
            quality["sentences"][0][key] = value
            with self.assertRaises(ValueError):
                semantic.eligible(SENTENCES, quality)
        with self.assertRaises(ValueError):
            semantic.eligible(SENTENCES[:-1], QUALITY)
        with self.assertRaises(ValueError):
            semantic.eligible(SENTENCES, dict(QUALITY, counts=dict(QUALITY["counts"], full=4)))

    def test_no_credit_for_empty_evidence_and_invalid_cached_decisions_fail(self):
        ask = Mock(return_value=dict(key="k", supported=False, reason="No sources.", ids=[]))
        self.assertFalse(semantic.match(ask, "1.1", [], "Target.")["hit"])
        for ids in ([], [True], [0], [2]):
            ask.return_value = dict(key="k", supported=True, reason="Invalid.", ids=ids)
            with self.assertRaises(ValueError):
                semantic.decide(ask, ["Text."], "Target.")

    def test_stale_quality_reports_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            row = dict(metadata=dict(info_need_id="q"), sentences=SENTENCES)
            (run / "answers.jsonl").write_text(json.dumps(row))
            q = dict(qid="q", hashes=dict(answer=semantic.digest(row), trace="t", judgment="j"))
            expected = dict(protocol=dict(quality=None, score_hash="s"), questions=[q])
            report = dict(protocol=dict(quality=semantic.QUALITY, score_hash="s"), questions=[dict(q, quality=QUALITY)])
            path = run / "quality.json"
            with patch.object(semantic.w7, "report", return_value=expected):
                path.write_text(json.dumps(report))
                self.assertEqual(len(semantic.inputs(run, path)["questions"]["q"]), 2)
                for key in ("trace", "judgment", "answer"):
                    stale = deepcopy(report)
                    stale["questions"][0]["hashes"][key] = "changed"
                    path.write_text(json.dumps(stale))
                    with self.assertRaises(ValueError):
                        semantic.inputs(run, path)
                for key in ("score_hash", "quality"):
                    path.write_text(json.dumps(dict(report, protocol=dict(report["protocol"], **{key: "changed"}))))
                    with self.assertRaises(ValueError):
                        semantic.inputs(run, path)

    def test_fixed_denominators_and_transfer_labels_excluded_from_requests(self):
        gold, verified = semantic.w7.frozen_targets()
        source = dict(questions={g["qid"]: semantic.eligible(SENTENCES, QUALITY) for g in gold},
                      report_hash="report", protocol={"quality": semantic.QUALITY})
        with ThreadPoolExecutor(2) as pool:
            result = semantic.assess(source, gold, verified, positive, pool)
            def negative(task):
                self.assertEqual(set(task), {"passages", "target"})
                return dict(key=semantic.digest(task), supported=False, reason="Insufficient.", ids=[])
            controls = semantic.controls(negative, pool)
        for name, n in (("all", 40), ("verified", 27), ("provisional", 13)):
            self.assertEqual(result["coverage"][name]["covered"], n)
            self.assertEqual(result["coverage"][name]["reference"], n)
        self.assertEqual(set(result["coverage"]["verified"]["hits"]), verified)
        self.assertEqual(result["questions"][0]["eligible"], [2, 4])
        self.assertEqual([controls[k] for k in ("tp", "fp", "tn", "fn")], [0, 0, 20, 20])
