"""Qualification gate tests. No real submissions or study results."""

from unittest import TestCase
from unittest.mock import patch
from scripts import d1_qualification as q, d1_transfer as t


def row(flag=True):
    fact = dict(
        facts=["Wet plate lost 2 g."],
        events=[],
        units=[dict(sentence=1, focus="lost 2 g", dup=0, p=True, s=flag, label=False)],
        sentences=[dict(text="Wet plate lost 2 g.")],
        recall=[[[1]]],
        conflicts=[],
    )
    obs = dict(
        units=dict(claims=[dict(sentence=1, quote="Wet plate lost 2 g", duplicate_of=0)]),
        views=dict(
            precision=dict(claims=[dict(claim=1, groups=[[1]])]),
            support=dict(claims=[dict(claim=1, supported=flag)]),
        ),
        result=dict(
            label_dependent=[],
            full=dict(
                metrics=dict(gnp=float(flag), gnr=float(flag), gnf1=float(flag)),
                counts=dict(tp=0, fp=0, fn=0),
                covered_by={"n1": [[1]]} if flag else {},
                conflicts_by={},
                precision_credit=[dict(claim=1)] if flag else [],
            ),
        ),
    )
    return fact, obs


class Qualification(TestCase):
    def test_good(self):
        ex = {k: q.compare(*row(k == "a")) for k in ("a", "b")}
        m = q.summarize(ex, [("a", "b")])
        self.assertTrue(m["numeric"])
        self.assertFalse(m["review"])
        self.assertEqual(m["ordering"], {"better": 1})

    def test_directional_loss_is_not_hidden_by_identical_zero_f1(self):
        a, b = row(False)
        b["views"]["precision"]["claims"][0]["groups"] = []
        c = q.compare(a, b)
        self.assertEqual(c["delta"], 0)
        self.assertEqual(c["reverse"]["fn"], 1)
        self.assertEqual(c["credit"]["fn"], 0)

    def test_unearned_support_blocks(self):
        x = q.compare(row(False)[0], row(True)[1])
        v = q.summarize({"bad": x}, [])
        self.assertFalse(v["numeric"])
        self.assertEqual(v["metrics"]["grounded"]["fp"], 1)
        self.assertEqual(v["metrics"]["credit"]["fp"], 1)

    def test_incompatible_units_require_review(self):
        a, b = row()
        b["units"]["claims"][0]["quote"] = "plate"
        m = q.summarize({"case": q.compare(a, b)}, [])
        self.assertTrue(m["numeric"])
        self.assertIn("units", m["review"]["case"])

    def test_transfer_does_not_run_from_failed_panel(self):
        with (
            patch.object(t.admin, "lock", return_value=dict(sha256="p", may_transfer=False)),
            patch.object(t, "census") as check,
        ):
            with self.assertRaisesRegex(ValueError, "D1-Q failed"):
                t.stage("p")
            check.assert_not_called()

    def test_reused_reader(self):
        with (
            patch.object(q.admin, "lock", return_value=dict(sha256="x")),
            patch.object(q.admin, "replay", return_value=["same-reader"]),
        ):
            with self.assertRaisesRegex(ValueError, "reused"):
                q.bind(q.Path("/unused"), "x", [("a", "b"), ("c", "d")])
