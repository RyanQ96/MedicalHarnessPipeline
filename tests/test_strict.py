"""Network-free checks for strict matching, support, proxy metrics and regression isolation."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from medharness import cli, evaluate, strict


ROOT = Path(__file__).resolve().parents[1]
CONFIG = cli.load_config(ROOT / "configs/judge_v2.toml")
GOLD = dict(qid="q", question="What happened?", nuggets=[
    dict(id="n1", text="Trial Z enrolled 10 adults.", key_elements=["Trial Z", "10 adults enrolled"])])
ROW = dict(metadata=dict(info_need_id="q"), sentences=[{
    "sentence1": dict(text="Trial Z enrolled ten adults.", supported_citations=["2"])}],
    references=[dict(reference_id=1, ref_excerpt="not cited"),
                dict(reference_id=2, ref_excerpt="Ten adults enrolled in Trial Z.")])
CLAIMS = dict(findings=["Trial Z enrolled ten adults."])
YES = dict(e1=True, e2=True, entails=True)


def reply(*outputs):
    return Mock(side_effect=[(out, {"finish": "stop"}) for out in outputs])


class StrictTests(unittest.TestCase):
    def test_every_element_and_whole_relation_required(self):
        fact = strict.rubric(GOLD)["n1"]
        for key in YES:
            ask = reply(dict(YES, **{key: False}))
            gaps, _ = strict.match(ask, "Trial Z enrolled adults.", "Q", fact)
            self.assertEqual(gaps, [key])
            ask.assert_called_once()
        gaps, _ = strict.match(reply(YES, {"missing": "trial name"}), "Ten adults enrolled.", "Q", fact)
        self.assertEqual(gaps, ["recheck: trial name"])
        with self.assertRaises(ValueError):
            strict.match(reply({"e1": True, "entails": True}), "Trial Z", "Q", fact)
        with self.assertRaises(ValueError):
            strict.rubric(dict(qid="q", nuggets=[dict(id="n1", text="no rubric")]))

    def test_no_mixing_claim_evidence_and_reference(self):
        j = evaluate.Judge(CONFIG)
        j.ask = reply(CLAIMS, YES, dict(missing=""), dict(supported=True, sources=[1]), dict(events=[], extra=0))
        result = j.judge(ROW, GOLD)
        self.assertEqual(result["counts"]["covered"], 1)
        self.assertEqual(result["claims"][0]["support_refs"], ["2"])
        match_prompt = j.ask.call_args_list[1].args[0]
        support_prompt = j.ask.call_args_list[3].args[0]
        self.assertNotIn("Ten adults enrolled in Trial Z.", match_prompt)
        self.assertNotIn("not cited", support_prompt)
        self.assertNotIn("Trial Z enrolled 10 adults.", support_prompt)
        self.assertIn("Ten adults enrolled in Trial Z.", support_prompt)

    def test_invalid_or_missing_source_cannot_supply_coverage(self):
        for sources in [[], [0], [2], [True]]:
            j = evaluate.Judge(CONFIG)
            j.ask = reply(CLAIMS, YES, dict(missing=""), dict(supported=True, sources=sources), dict(events=[], extra=0))
            result = j.judge(ROW, GOLD)
            self.assertEqual(result["counts"]["covered"], 0)
            self.assertEqual(result["counts"]["matched"], 0)
        ask = Mock()
        for excerpts in [{}, {"1": ""}]:
            self.assertEqual(strict.support(ask, "text", excerpts), ([], None))
        ask.assert_not_called()

    def test_invalid_json_or_incomplete_split_is_an_error(self):
        j = evaluate.Judge(CONFIG)
        j.llm.chat = Mock(return_value=(None, dict(finish="length")))
        with self.assertRaises(ValueError):
            j.judge(ROW, GOLD)
        j.ask = reply(dict(claims=[]))
        with self.assertRaises(ValueError):
            j.judge(ROW, GOLD)
        self.assertEqual(j.judge(dict(sentences=[], references=[]), GOLD)["counts"]["reference"], 1)

    def test_regression_does_not_pass_labels_or_rationale(self):
        j = evaluate.Judge(CONFIG)
        gold = {g["qid"]: g for g in evaluate.read_jsonl(ROOT / CONFIG["gold"])}
        cases = evaluate.read_jsonl(ROOT / "eval/judge_v2_cases.jsonl")
        self.assertEqual(len({c["case_id"] for c in cases}), 24)
        self.assertEqual(sum(c["expected_match"] for c in cases), 6)

        def no(prompt, schema, **kwargs):
            for key in ("expected_match", "rationale_zh", "prior_match", "case_id", "prior_support"):
                self.assertNotIn(key, prompt)
            return {k: False for k in schema["required"]}, {}

        j.ask = no
        self.assertFalse(any(r["actual"] for r in strict.regression(j, gold, cases)))
        with self.assertRaises(ValueError):
            strict.regression(j, gold, [dict(cases[0], nugget="stale")])

    def test_independent_cache_and_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "answers.jsonl").write_text(json.dumps(ROW))
            gold = d / "gold.jsonl"
            gold.write_text(json.dumps(GOLD))
            (d / "score.json").write_text("original")
            result = dict(counts=dict(output=1, matched=1, covered=1, reference=1, tp=0, fp=0, fn=0))
            with patch.object(evaluate.Judge, "judge", return_value=result) as judge:
                for _ in range(2):
                    evaluate.score_run(d, CONFIG, gold)
                judge.assert_called_once()
                changed = dict(CONFIG, llm=dict(CONFIG["llm"], seed=42))
                evaluate.score_run(d, changed, gold)
                self.assertEqual(judge.call_count, 2)
            self.assertEqual((d / "score.json").read_text(), "original")
            self.assertTrue((d / "judge_v2/q.json").exists())
            self.assertFalse((d / "judge").exists())
            self.assertIn("1 shared questions", evaluate.compare([d], v2=True))
            other = d / "other"
            other.mkdir()
            (other / "score_v2.json").write_text(json.dumps(dict(protocol="other", gold_sha256="old")))
            with self.assertRaises(ValueError):
                evaluate.compare([d, other], v2=True)

    def test_split_preserves_original_single_finding_and_citation_scope(self):
        ask = reply({"findings": ["Paraphrase"]}, {"findings": ["A", "B", "A"]})
        claims, _ = strict.split(ask, [{"text": "Exact."}, {"text": "A and B."}])
        self.assertEqual([(c["sentence"], c["text"]) for c in claims], [(1, "Exact."), (2, "A"), (2, "B")])

    def test_positive_control_pairs_each_fact_with_its_own_source(self):
        with self.assertRaises(ValueError):
            strict.positive_control(GOLD)
        for g in evaluate.read_jsonl(ROOT / "eval/dev_pilot_gold.jsonl"):
            control = strict.positive_control(g)
            for i, n in enumerate(g["nuggets"], 1):
                entry = control["sentences"][i-1][f"sentence{i}"]
                ref = control["references"][i-1]
                self.assertEqual(entry["supported_citations"], [ref["reference_id"]])
                self.assertEqual(entry["text"], n["text"])
                self.assertEqual(ref["ref_excerpt"], n["source_span"])

    def test_unreported_v1_label_is_unknown_in_paired_mode(self):
        j = evaluate.Judge(cli.load_config(ROOT / "configs/judge.toml"))
        sents = [ROW["sentences"][0]["sentence1"]]
        for paired, expected in [(True, (None, None)), (False, ([], False))]:
            j.ask = reply(dict(matches=[]), dict(results=[]))
            out, _ = j.assess_v1([dict(text="Original", sentence=1)], sents, {}, GOLD, paired=paired)
            self.assertEqual((out[0]["nuggets"], out[0]["supported"]), expected)

    def test_shared_judgments_are_exact_and_verify_the_key(self):
        judge = evaluate.Judge(CONFIG)
        judge.judge = Mock(side_effect=[dict(result=i) for i in range(3)])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shared = root / "shared"

            def score(arm, gold=GOLD, row=ROW):
                return evaluate.judge_rows([row], {"q": gold}, judge, root / arm, shared=shared)["q"]

            original = score("a")
            self.assertEqual(score("b"), original)
            judge.judge.assert_called_once()
            self.assertNotEqual(score("c", dict(GOLD, question="Another question?"))["key"], original["key"])
            self.assertNotEqual(score("d", row=dict(ROW, sentences=[]))["key"], original["key"])
            self.assertEqual(judge.judge.call_count, 3)
            (shared / (original["key"] + ".json")).write_text('{"key":"wrong"}')
            with self.assertRaisesRegex(ValueError, "key mismatch"):
                score("a")
