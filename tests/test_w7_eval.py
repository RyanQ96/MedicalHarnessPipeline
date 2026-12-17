"""Exercise the W7 report on synthetic runs and mocked local reviewers."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from medharness import evaluate, export
from scripts import w7_eval as w7


def trace_for(g):
    return SimpleNamespace(
        qid=g["qid"], question=g["question"], cost=dict(prompt_tokens=10, completion_tokens=5),
        docs={"A": dict(pmid="10", abstract="Finding A. Finding B. Hidden material."),
              "B": dict(pmid="20", abstract="Finding C.")},
        spans={"a": dict(key="A", text="Finding A."), "b": dict(key="A", text="Finding B."),
               "c": dict(key="B", text="Finding C.")},
        answer=[dict(text="First finding.", spans=["a", "c"]), dict(text="Second finding.", spans=["b"])])


def fixture(path):
    (path / "traces").mkdir()
    (path / "judge_v2").mkdir()
    rows, scores = [], []
    for g in evaluate.read_jsonl(w7.GOLD):
        t = trace_for(g)
        row = export.render(t, "team", "submission")
        rows.append(row)
        claims = []
        for sentence, refs, nuggets in [(1, ["1"], ["n1", "n2"]), (2, [], [])]:
            gaps = {n["id"]: [] if n["id"] in nuggets else ["e1"] for n in g["nuggets"]}
            claims.append(dict(sentence=sentence, text=t.answer[sentence - 1]["text"], nuggets=nuggets,
                               support_refs=refs, supported=bool(refs), missing=gaps))
        counts = dict(output=2, matched=1, covered=2, reference=len(g["nuggets"]),
                      tp=0, fp=0, fn=len(g.get("conflicts", [])))
        scores.append(dict(q=t.qid, **counts, **t.cost))
        judgment = dict(judge=w7.MODEL, protocol=w7.V2, answer_hash=w7.digest(row), gold_hash=w7.digest(g),
                        claims=claims, counts=counts, key=w7.digest([row, g, w7.MODEL, w7.V2]))
        (path / "traces" / f"{t.qid}.json").write_text(json.dumps(vars(t)))
        (path / "judge_v2" / f"{t.qid}.json").write_text(json.dumps(judgment))
    (path / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    score = dict(judge=w7.MODEL, judge_version=2, protocol=w7.V2, n=6,
                 gold_sha256=w7.GOLD_SHA, per_question=scores, **evaluate.summarize(scores))
    (path / "score_v2.json").write_text(json.dumps(score))


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        fixture(self.path)

    def test_partition_and_all_claim_counts_without_inference(self):
        with patch("medharness.llm.LLM.chat", side_effect=AssertionError):
            result = w7.report(self.path)
        totals = result["totals"]
        self.assertIsNone(totals["quality"])
        self.assertFalse(result["protocol"]["calibrated"])
        self.assertEqual(result["protocol"]["verified_ids"],
                         "1.1 1.3 1.4 1.6 2.1 2.2 2.3 2.4 2.5 2.6 3.1 3.3 3.4 3.5 4.1 "
                         "5.3 5.4 5.6 5.7 5.8 5.9 6.1 6.2 6.3 6.4 6.5 6.6".split())
        for name, n, covered in [("all", 40, 12), ("verified", 27, 7), ("provisional", 13, 5)]:
            self.assertEqual(totals["coverage"][name]["reference"], n)
            self.assertEqual(totals["coverage"][name]["covered"], covered)
        self.assertEqual(result["questions"][0]["coverage"]["provisional"]["hits"], ["1.2"])
        self.assertEqual(totals["audit"]["generation_tokens"], 90)
        self.assertEqual(totals["audit"]["unsupported_claims"], 6)
        self.assertEqual(totals["audit"]["unselected_links"], 12)
        self.assertEqual(result["questions"][0]["unsupported"][0]["sentence"], 2)
        self.assertEqual(w7.repeats(["One finding", " ONE  finding ", "two"]), 1)

    def test_rejects_partition_drift_duplicate_or_missing_answers(self):
        with patch.object(w7, "BASIS_SHA", "changed"):
            with self.assertRaises(ValueError):
                w7.report(self.path)
        file = self.path / "answers.jsonl"
        rows = file.read_text().splitlines()
        for invalid in (rows[:-1], rows[:-1] + [rows[0]]):
            file.write_text("\n".join(invalid))
            with self.assertRaises(ValueError):
                w7.report(self.path)

    def test_rejects_stale_or_incomplete_review_inputs_before_inference(self):
        for name, edit in [
            ("traces/PMT2_1.json", lambda r: r["answer"][0].update(text="Changed.")),
            ("traces/PMT2_1.json", lambda r: r["docs"]["A"].update(abstract="Changed.")),
            ("judge_v2/PMT2_1.json", lambda r: r.update(gold_hash="changed")),
            ("judge_v2/PMT2_1.json", lambda r: r["claims"].pop()),
            ("judge_v2/PMT2_1.json", lambda r: r["claims"][0].update(support_refs=["3"])),
            ("score_v2.json", lambda r: r["per_question"][0].update(covered=0)),
            ("score_v2.json", lambda r: r.update(protocol="changed")),
        ]:
            with self.subTest(name=name):
                file = self.path / name
                original = file.read_text()
                obj = json.loads(original)
                edit(obj)
                file.write_text(json.dumps(obj))
                with patch("medharness.llm.LLM.chat", side_effect=AssertionError):
                    with self.assertRaises(ValueError):
                        w7.report(self.path, w7.ROOT / "configs/judge_v2.toml")
                file.write_text(original)


ANSWER = dict(directness="partial", synthesis="list", specificity="mixed", scope="partial",
              uncertainty="absent", s1_on_target=True, s1_adds_information=True,
              s2_on_target=False, s2_adds_information=False, reason="List of findings.")
FIRST = dict(r1_contributes=True, r2_contributes=False, support="full", overreach=False, reason="A supports.")
SECOND = dict(r1_contributes=False, support="none", overreach=True, reason="Mismatch.")
COST = dict(finish="stop", prompt=7, completion=3)


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.trace = trace_for(dict(qid="hidden", question="Question?"))

    def test_separates_answers_and_own_excerpts_even_for_shared_papers(self):
        llm = Mock()
        llm.chat.side_effect = [(out, COST) for out in (ANSWER, FIRST, SECOND)]
        review = w7.review(llm, self.trace)
        answer, first, second = [json.loads(c.args[0][-1]["content"]) for c in llm.chat.call_args_list]
        self.assertEqual(answer, dict(question="Question?", sentences=dict(s1="First finding.", s2="Second finding.")))
        self.assertEqual(first, dict(sentence="First finding.", excerpts=dict(r1=["Finding A."], r2=["Finding C."])))
        self.assertEqual(second, dict(sentence="Second finding.", excerpts=dict(r1=["Finding B."])))
        self.assertEqual(review["counts"]["noncontributing_links"], 2)
        self.assertEqual(review["counts"]["no_new_content"], 1)
        self.assertEqual(review["counts"]["on_target"], 1)
        self.assertEqual(review["counts"]["full"], 1)
        self.assertEqual(review["counts"]["none"], 1)

    def test_malformed_truncated_and_unanchored_reviews_fail(self):
        for outputs in [[(None, COST)], [(ANSWER, dict(COST, finish="length"))],
                        [(dict(ANSWER, s2_on_target=1), COST)], [(dict(ANSWER, scope="other"), COST)],
                        [(ANSWER, COST), (dict(FIRST, r1_contributes=False), COST)]]:
            llm = Mock()
            llm.chat.side_effect = outputs
            with self.assertRaises(ValueError):
                w7.review(llm, self.trace)

    def test_quality_is_opt_in_and_kept_separate_from_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            fixture(run)
            baseline = w7.report(run)
            with patch("medharness.llm.LLM.chat") as chat:
                chat.side_effect = [(out, COST) for out in (ANSWER, FIRST, SECOND)] * 6
                result = w7.report(run, w7.ROOT / "configs/judge_v2.toml", workers=1)
            self.assertEqual(result["totals"]["coverage"], baseline["totals"]["coverage"])
            self.assertEqual(result["totals"]["quality"]["dimensions"]["directness"], {"partial": 6})
            self.assertEqual(result["totals"]["quality"]["counts"]["review_tokens"], 180)
            with self.assertRaises(ValueError):
                w7.report(run, w7.ROOT / "configs/judge.toml")
