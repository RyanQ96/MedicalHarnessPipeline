from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from medharness import hybrid_attachment as check


class TestActorAttachment(TestCase):
    def setUp(self):
        self.previous = dict(text="The earlier report described a change.", spans=["a"])
        self.path = dict(answer=[self.previous], spans={k: dict(key=k) for k in "ab"})
        self.addition = dict(text="The investigators observed a difference.", spans=["b"])

    def test_cross_report_or_no_antecedent(self):
        for prior in ([], [self.previous], [dict(self.previous, spans=["a", "b"])]):
            case = dict(self.path, answer=prior)
            self.assertEqual(check.apply(case, prior + [self.addition]), (prior, True))

    def test_mixed_or_wrong_source_with_generic_subject(self):
        for lead in ("The study authors", "These researchers", "The trial team", "Those investigators"):
            row = dict(self.addition, text=lead + " reported improved outcomes.")
            self.assertTrue(check.apply(self.path, [self.previous, row])[1])

    def test_unique_local_predecessor_does_not_trigger_this_veto(self):
        # Single-paper adjacency alone gives no affirmative claim of support.
        same = [self.previous, dict(self.addition, spans=["a"])]
        self.assertEqual(check.apply(self.path, same), (same, False))

    def test_explicit_name_and_original_answers(self):
        for lead in ("Lee et al.", "The investigators of the ALPHA trial", "The authors from OMEGA",
                     "The sample included the investigators"):
            rows = [self.previous, dict(self.addition, text=lead + " reported a change.")]
            self.assertEqual(check.apply(self.path, rows), (rows, False))
        self.assertEqual(check.apply(self.path, [self.previous]), ([self.previous], False))

    def test_no_prefix_edits(self):
        for rows in ([], [self.addition], [self.previous, self.addition, self.addition]):
            with self.assertRaises(ValueError):
                check.apply(self.path, rows)

    def test_no_reselection(self):
        snapshot = deepcopy(self.path)
        old = dict(accepted=True, cid="R3")
        with patch.object(check.hybrid_preserve, "run",
                          return_value=([self.previous, self.addition], old, [])) as policy:
            answer, decision, _ = check.run(None, self.path)
        policy.assert_called_once()
        self.assertEqual(answer, [self.previous])
        self.assertEqual(decision["stage"], "unresolved_actor")
        self.assertFalse(decision["accepted"])
        self.assertTrue(old["accepted"])
        self.assertEqual(self.path, snapshot)
