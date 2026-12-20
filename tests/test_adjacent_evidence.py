from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from medharness import adjacent_evidence as task
from scripts import p2_run


class TestAdjacentEvidence(TestCase):
    def setUp(self):
        x = "Recovery was observed in the treatment group."
        y = "Recovery occurred on day 3 after treatment."
        def span(sid, t, paper="1", kind="abstract"):
            return dict(id=sid, key=paper, text=t, view=kind)

        first = dict(text=x, spans=["a", "b", "t"])
        other = dict(text="Monitoring continued for two weeks.", spans=["c"])
        last = dict(text="The second cohort had no response.", spans=["d"])
        self.p = dict(qid="hidden", question="What was observed? On what day did recovery occur?",
                      candidates=dict(C1=first, C2=other, C3=last), answer=[first, last],
                      checked=["C1", "C2", "C3"], selected=["C1", "C3"], eligible=["C1", "C3"],
                      blocked=[], prior_reviewed=[], anchor_ids=["C1", None], max_sentences=3,
                      docs={k: dict(key=k, title="Treatment study", year=2020) for k in ("1", "2")},
                      spans=dict(a=span("a", x), b=span("b", y), c=span("c", other["text"]),
                                 d=span("d", last["text"], "2"), t=span("t", "Treatment study", kind="title")))
        self.models = {k: SimpleNamespace(model=k) for k in ("llm", "verifier")}
        self.requests = []
        self.review = {k: True for k in task.CHECKS}
        self.anchor = dict(after="S1", request="Q2", missing="Day of recovery")
        self.choice = None

    def ask(self, model, instruction, data, schema, limit):
        self.requests.append((instruction, data))
        if instruction == task.ANCHOR:
            res = self.anchor
        elif instruction == task.CHOOSE:
            res = dict(choice=self.choice or data["allowed"][-1])
        elif instruction == task.VERIFY:
            res = self.review
        else:
            raise AssertionError("Unknown prompt")
        return res, dict(prompt=30, completion=10, seconds=0.1, finish="stop"), None

    def run_pair(self, order=p2_run.POLICIES):
        before = deepcopy(self.p)
        with patch.object(p2_run, "ask", side_effect=self.ask):
            r = p2_run.one(self.models, self.p, order)
        self.assertEqual(before, self.p)
        self.assertEqual(len(self.requests), r["actual"]["calls"])
        return r

    def test_only_original_citations_and_no_displacement(self):
        m = task.menus(self.p)["S1"]
        self.assertEqual(m["original"], ["C2"])
        self.assertEqual(list(m["options"]), ["C2", "L2"])
        self.assertEqual(m["options"]["L2"], dict(text=self.p["spans"]["b"]["text"], spans=["b"]))
        r = self.run_pair(("SOURCE", "CAND"))
        self.assertTrue(r["flags"]["both"])
        self.assertEqual(r["actual"]["calls"], 5)
        a, b = [v for k, v in self.requests if k == task.CHOOSE]
        self.assertEqual(a["allowed"], ["C2", "L2"])
        self.assertEqual(b["allowed"], ["C2"])
        self.assertEqual(dict(a, allowed=[]), dict(b, allowed=[]))
        for k, v in self.requests[1:]:
            self.assertEqual(v["gap"], r["gap"])
            self.assertNotIn("qid", v)
            self.assertEqual(v["answer"]["S2"]["text"], self.p["answer"][1]["text"])
        for name, key in (("CAND", "C2"), ("SOURCE", "L2")):
            out = r["policies"][name]
            self.assertEqual(out["cost"]["calls"], 3)
            self.assertEqual(out["answer"], [self.p["answer"][0], m["options"][key], self.p["answer"][1]])

    def test_no_paper_transfer_or_prior_veto(self):
        self.p["blocked"] = ["C2"]
        r = self.run_pair()
        self.assertFalse(r["flags"]["both"])
        self.assertTrue(r["flags"]["opportunity"])
        self.assertEqual(r["policies"]["CAND"]["decision"]["stage"], "no_option")
        self.assertEqual(r["policies"]["SOURCE"]["decision"]["allowed"], ["L2"])
        self.assertEqual(r["actual"]["calls"], 3)

    def test_cannot_disguise_other_sources_as_checked(self):
        self.p["spans"]["b"]["key"] = "2"
        with self.assertRaises(ValueError):
            task.menus(self.p)

    def test_no_menu_no_call(self):
        self.p["max_sentences"] = 2
        self.assertEqual(self.run_pair()["actual"]["calls"], 0)

    def test_abstention_and_unknown_id(self):
        self.anchor["after"] = "S2"
        r = self.run_pair()
        self.assertFalse(r["flags"]["opportunity"])
        self.assertEqual(r["actual"]["calls"], 1)

    def test_every_check_is_necessary_even_for_a_verbatim_quote(self):
        for k in task.CHECKS:
            self.requests.clear()
            self.review[k] = False
            r = self.run_pair()
            self.assertTrue(all(a["answer"] == self.p["answer"] for a in r["policies"].values()))
            self.review[k] = True

    def test_same_verdict_shared_only_on_identical_request(self):
        self.choice = "C2"
        r = self.run_pair()
        self.assertEqual(r["actual"]["calls"], 4)
        self.assertEqual(r["policies"]["CAND"]["events"][-1], r["policies"]["SOURCE"]["events"][-1])
        self.assertNotEqual(r["policies"]["CAND"]["events"][1]["sha256"],
                            r["policies"]["SOURCE"]["events"][1]["sha256"])

    def test_restricted_choice_cannot_copy_a_visible_unauthorized_line(self):
        self.choice = "L2"
        r = self.run_pair()
        self.assertEqual(r["policies"]["CAND"]["answer"], self.p["answer"])
        self.assertTrue(r["policies"]["SOURCE"]["decision"]["accepted"])

    def test_unresolved_subject_excluded_without_eliminating_control(self):
        self.p["spans"]["b"]["text"] = "They had recovered after three days."
        r = self.run_pair()
        self.assertFalse(r["flags"]["opportunity"])
        self.assertEqual(r["actual"]["calls"], 3)
        self.assertEqual(r["policies"]["CAND"], r["policies"]["SOURCE"])
