import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

from medharness import evaluate
from scripts.oracle_controls import control
from scripts.oracle_experiment import branch, cost, inject, matched_context, validate, window, window_hash
from scripts.oracle_score import PairedJudge


class OracleExperimentTest(unittest.TestCase):
    def setUp(self):
        self.docs = {"1": dict(title="Paper", year=2020, pmid="1", abstract="one two three"),
                     "3": dict(title="Other", year=2001, pmid="3", abstract="else")}
        self.lines = [dict(id=f"1#a{i}", key="1", view="abstract", text=x)
                      for i, x in enumerate(("one", "two", "three"))]
        self.a, self.b, self.c = self.lines
        self.short = self.state([self.a, self.c])

    def state(self, lines):
        return window("q", "Question?", {}, self.docs, lines)

    def test_hash_follows_evidence_and_heading(self):
        s = copy.deepcopy(self.short)
        s.spans = dict(reversed(s.spans.items()))
        key = window_hash("clinical", s)
        self.assertEqual(key, window_hash("clinical", self.short))
        s.evidence.reverse()
        self.assertNotEqual(key, window_hash("clinical", s))
        s.evidence.reverse()
        s.docs["1"]["title"] = "Another"
        self.assertNotEqual(key, window_hash("clinical", s))

    def test_held_context_excludes_unrelated_papers_and_orders_lines(self):
        extra = dict(id="3#a3", key="3", text="else", view="abstract")
        s = matched_context(self.short, self.state([extra, self.c, self.b, self.a]))
        self.assertEqual(s.evidence, [x["id"] for x in self.lines])
        self.assertEqual(list(s.docs), ["1"])
        with self.assertRaisesRegex(ValueError, "preserve"):
            matched_context(self.short, self.state([self.c, self.b]))

    def test_injection_reserves_required_lines_under_cap(self):
        h = SimpleNamespace(spans_of=lambda d: self.lines if d["pmid"] == "1" else [])
        got = inject(h, self.short, [self.b])
        self.assertEqual(got, [self.a, self.b])
        self.assertLessEqual(cost(got), cost([self.a, self.c]))
        with self.assertRaisesRegex(ValueError, "exceeds"):
            inject(h, self.short, self.lines)

    def test_rejects_stale_evidence_and_failed_checks(self):
        s = self.short
        s.answer = [dict(text="one", spans=["1#a1"])]
        cfg = {"focus": {"max_sentences": 2}}
        with self.assertRaisesRegex(ValueError, "Failed checks"):
            validate(s, cfg)
        s.answer[0]["spans"] = ["1#a0"]
        s.events.append(dict(stage="repair_check", verdict={"status": "unavailable"}))
        with self.assertRaisesRegex(ValueError, "Failed checks"):
            validate(s, cfg)

    def test_branches_share_one_draft_and_exclude_old_citations(self):
        h = Mock(cfg={"focus": {"max_sentences": 2}})
        rows = [dict(text=x["text"], spans=[x["id"]]) for x in (self.a, self.c)]

        def reconcile(h, s, old, **kwargs):
            self.assertFalse(old)
            s.answer = s.answer[:1]
            s.events.append(dict(stage="compose", verifier_unavailable=False))

        def repair(h, s, draft, visible):
            self.assertEqual(visible, self.short.evidence)
            s.answer.append(draft[-1])
            return s

        with (patch("scripts.oracle_experiment.focus.compose", return_value=rows) as write,
              patch("scripts.oracle_experiment.adaptive.reconcile", side_effect=reconcile),
              patch("scripts.oracle_experiment.repair_dropped", side_effect=repair)):
            final, raw, fixed = branch(h, self.short, "clinical", True)
        write.assert_called_once()
        self.assertEqual([len(x.answer) for x in (final, raw, fixed)], [1, 2, 2])
        self.assertEqual(raw.answer, rows)

    def test_concurrent_identical_requests_do_not_reroll(self):
        judge = PairedJudge(dict(version=2, llm=dict(model="local", base_url="unused")))
        with patch.object(evaluate.Judge, "ask", return_value=({"id": 1}, {})) as send:
            with ThreadPoolExecutor(4) as pool:
                results = list(pool.map(lambda _: judge.ask("same", {}), range(8)))
            results[0][0]["id"] = 2
            self.assertEqual(results[-1][0]["id"], 1)
            send.assert_called_once()
            judge.ask("same", {}, 64)
            self.assertEqual(send.call_count, 2)

    def test_control_distinguishes_split_losses(self):
        def match(ask, text, *args):
            return ([] if text == "both" else ["e2"]), []

        with (patch("scripts.oracle_controls.strict.match", side_effect=match),
              patch("scripts.oracle_controls.strict.support", return_value=(["1"], {})),
              patch("scripts.oracle_controls.strict.split", return_value=([dict(text="a"), dict(text="b")], []))):
            result = control(None, "question", dict(fact="both"), {"1": "source"})
        self.assertTrue(result["exact_match"] and result["exact_support"])
        self.assertFalse(result["split_match"] or result["split_supported_match"])


if __name__ == "__main__":
    unittest.main()
