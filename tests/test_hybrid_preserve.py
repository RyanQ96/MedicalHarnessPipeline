from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from medharness import hybrid_preserve as p


class TestPreservation(TestCase):
    def setUp(self):
        self.h = SimpleNamespace(llm=None)
        row = dict(text="The observed rate at 12 months was 32%.", spans=["1#a3"])
        self.r = dict(qid="no-leak", arm="secret", question="What was the observed rate at 12 months?",
                      candidates={"C1": row}, eligible=[], checked=["C1"], selected=[], blocked=[],
                      prior_reviewed=[], max_sentences=10,
                      facets=[dict(part="unanswered endpoint", ids=[])],
                      docs={"1": dict(key="1", pmid="1", title="A first report", year=2021)},
                      spans={"1#a3": dict(id="1#a3", key="1", view="abstract", text=row["text"])},
                      answer=[])
        self.pick = dict(choice="C1", request="observed rate", missing="Rate not supplied.")

    def test_unknown_ids_and_reviewed_or_banned_never_selected(self):
        for key, value in (("checked", []), ("blocked", ["C1"]), ("selected", ["C1"]),
                           ("prior_reviewed", ["C1"]), ("max_sentences", 0)):
            with self.subTest(key=key):
                self.assertFalse(p.inspect(dict(self.r, **{key:value}))[0])

    def test_prevents_reference_transfer(self):
        for lead in ("In the same trial", "In this group", "They", "The treatments were"):
            self.r["candidates"]["C1"]["text"] = lead + " assessed at 12 months."
            self.assertFalse(p.inspect(self.r)[0])

    def test_preserves_empty_hints_and_hides_decisions(self):
        obs = p.menu(self.r, p.inspect(self.r)[0])
        self.assertEqual(obs["possibly_missing"], ["unanswered endpoint"])
        for key in ("qid", "arm", "eligible", "selected", "checked"):
            self.assertNotIn(key, obs)
        self.assertEqual(obs, p.menu(dict(self.r, eligible=["C1"]), self.r["candidates"]))

    def test_no_support_or_scope_no_change(self):
        with patch.object(p.scope_synthesis, "_call", return_value=self.pick), patch.object(
                p.reconsider, "confirm") as confirm:
            for field in ("scope", "support", "novel"):
                outcome = dict(accept=False, support=True, scope=True, novel=True)
                outcome[field] = False
                with patch.object(p.reconsider, "verify", return_value=outcome):
                    rows, log, _ = p.run(self.h, self.r)
                    self.assertFalse(rows)
                    self.assertEqual(log["stage"], field)
            confirm.assert_not_called()

    def test_restricted_one_row_and_no_mutation(self):
        self.r["answer"] = [dict(text="Earlier finding is protected.", spans=["1#a3"])]
        before = deepcopy(self.r)
        with patch.object(p.scope_synthesis, "_call", return_value=self.pick), patch.object(
                p.reconsider, "verify", return_value=dict(accept=True)), patch.object(
                    p.reconsider, "confirm", side_effect=[False, True]):
            self.assertEqual(p.run(self.h, self.r)[0], before["answer"])
            rows, log, _ = p.run(self.h, self.r)
        self.assertEqual(rows, before["answer"] + [before["candidates"]["C1"]])
        self.assertEqual(log["source"], "not_admitted")
        self.assertEqual(before, self.r)

    def test_stop_or_unrequested_item_never_checked(self):
        with patch.object(p.reconsider, "verify") as verify:
            for pick in (dict(choice="STOP"), dict(choice="C2"), dict(self.pick, request="24 months")):
                with patch.object(p.scope_synthesis, "_call", return_value=pick):
                    self.assertEqual(p.run(self.h, self.r)[0], [])
            verify.assert_not_called()
