"""Synthetic regression cases for unused outcome strings on negative rows."""

from copy import deepcopy
from unittest import TestCase

from medharness import _writer_contract as wc

from . import comparison_local as local, comparison_matrix as matrix
from .test_comparison_matrix import TOPICS, answers, draft, workshops


class LocalDisposition(TestCase):
    def setUp(self):
        self.p, self.r = workshops(2, 2)
        self.base = answers(self.p, self.r, M1=TOPICS[0])

    def test_exact_read_and_clean_writer(self):
        self.assertIs(local.review, matrix.review)
        expected, log = matrix.prepare(self.p, self.r, self.base)
        self.assertEqual(local.prepare(self.p, self.r, self.base),
                         (expected, dict(log, unused_negative_outcomes=[])))

    def test_no_interference(self):
        p, r = self.p, self.r
        for label in ("skip", "uncertain", "non_comparable"):
            clean = deepcopy(self.base)
            clean["M2"]["comparison"] = label
            dirty = dict(clean, M2=dict(comparison=label, outcome="untrusted note"))
            before = deepcopy(dirty)
            self.assertIsNone(matrix.prepare(p, r, dirty)[0])
            req, log = local.prepare(p, r, dirty)
            self.assertEqual(req, matrix.prepare(p, r, clean)[0])
            self.assertNotIn("untrusted note", wc.line([req, log]))
            self.assertEqual(log["matrix"]["M2"]["negative"], label)
            self.assertEqual(log["unused_negative_outcomes"], ["M2"])
            self.assertEqual(log["accepted"], 1)
            expanded, audit = local.expand(p, r, dirty, draft("P1"))
            self.assertEqual(expanded, draft("U1", "U2"))
            self.assertEqual(audit, dict(log, selected=[dict(position=1, unit="P1")]))
            self.assertEqual(dirty, before)
            with self.assertRaises(ValueError):
                local.expand(p, r, dirty, draft("P2"))

    def test_all_negative(self):
        value = {k: dict(comparison="uncertain", outcome=TOPICS[0]) for k in self.base}
        req, log = local.prepare(self.p, self.r, value)
        self.assertIsNone(req)
        self.assertEqual(log["status"], "abstained")
        self.assertEqual(log["skipped"], 4)
        self.assertCountEqual(log["unused_negative_outcomes"], value)

    def test_protocol_not_relaxed(self):
        p, r = self.p, self.r
        for bad in [dict(comparison="skip", outcome=x) for x in (42, None, "x" * 81, "\ud800")]+[
            dict(comparison="skip", outcome="a", extra=True), dict(comparison="unknown", outcome="a")
        ]:
            value = dict(self.base, M2=bad)
            req, log = local.prepare(p, r, value)
            self.assertIsNone(req)
            self.assertEqual((log["invalid"], log["unused_negative_outcomes"]), (1, []))

    def test_no_positive_repair(self):
        v = answers(self.p, self.r, M1="invented", M4=TOPICS[1])
        v["M3"]["outcome"] = TOPICS[1]
        req, audit = local.prepare(self.p, self.r, v)
        self.assertEqual(audit["matrix"]["M1"]["rejected"], "not_in_question")
        self.assertEqual(audit["matrix"]["M4"]["unit"], "P1")
        self.assertEqual(req[1]["comparison_units"]["P1"]["outcome"], TOPICS[1])

    def test_duplicate_positive_not_rescued(self):
        v = answers(self.p, self.r, M1=TOPICS[2], M4=TOPICS[2])
        v["M2"]["outcome"] = TOPICS[0]
        req, audit = local.prepare(self.p, self.r, v)
        self.assertIsNone(req)
        self.assertEqual((audit["rejected"], audit["skipped"]), (2, 2))
        for k in ("M1", "M4"):
            self.assertEqual(audit["matrix"][k]["rejected"], "duplicate_target")
