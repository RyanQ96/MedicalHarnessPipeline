"""The fake judge exercises control flow, never measures clinical correctness."""
import unittest
from copy import deepcopy

from scripts import p6_writer as w


def row(text, *ids):
    return dict(text=text, source_ids=list(ids))


def material():
    statements = [row("In trial Alpha, adults received treatment.", "S1"),
                  row("Risk fell at week 12.", "S2")]
    sources = {f"S{i}": dict(record_id="PMID: 1", title="Trial", year=2020, view="abstract",
                              text=s["text"], section="Abstract") for i, s in enumerate(statements, 1)}
    p = dict(question="Which population and when?", findings=[
        dict(id=f"F{i}", **s) for i, s in enumerate(statements, 1)], selected=["F1", "F2"], sources=sources)
    aliases = {"S1": "1#a0", "S2": "1#a1"}
    ctl = dict(aliases=aliases, row=dict(question=p["question"], qid="fake",
               docs={"1": dict(pmid="1", key="1", title="Trial", year=2020)},
               spans={n: dict(id=n, key="1", section="Abstract", view="abstract", text=sources[k]["text"]) for k, n in aliases.items()}))
    return p, ctl


class Fake:
    def __init__(self):
        self.log = []
        self.reply = {}
        self.checks = 0

    def __call__(self, req):
        self.log.append(req)
        system, data = req["system"], req["payload"]
        finish = "stop"
        if system == w.planning.PLAN:
            value = dict(rows=[dict(id=f["id"], action="keep", context=[], unknown=[], conflict=[],
                         result=dict(source=f["source_ids"][0], quote=f["text"])) for f in data["findings"]])
        elif system == w.WRITE:
            value = dict(sentences=[row("Risk fell at week 12.", "S2", "S2")])
        elif system == w.CHECK:
            value = dict(statuses=[dict(id="F1", state="missing"), dict(id="F2", state="present")],
                         action="insert", target="F1", position=1, evidence=["S1"], issue="Lost population")
        elif system == w.PATCH:
            value = row("In trial Alpha, adults received treatment.", "S1")
        elif system == w.RECHECK:
            value = dict(statuses=[dict(id=i, state="present") for i in data["selected"]],
                         fixed=True, preserved=True, safe=True)
        elif "cases" in data:
            self.checks += 1
            value = dict(sentences=[dict(index=c["index"], defect="", supported=True) for c in data["cases"]])
            system = f"local{self.checks}"
        else:
            value = dict(reject=[], residual_safe=True, defect="")
            system = f"whole{self.checks}"
        if system in self.reply:
            mod = self.reply[system]
            if mod == "length":
                finish, value = "length", None
            elif callable(mod):
                value = mod(value)
            else:
                value = mod
        return dict(finish=finish, value=value, prompt=50, completion=10)


class Flow(unittest.TestCase):
    def setUp(self):
        self.model = Fake()
        self.p, self.ctl = material()

    def go(self):
        original = deepcopy((self.p, self.ctl))
        out = w.execute(self.p, self.ctl, self.model)
        self.assertEqual(original, (self.p, self.ctl))
        return out

    def test_only_plan_differs_and_budget(self):
        out = self.go()
        calls = [deepcopy(x) for x in self.model.log if x["system"] == w.WRITE]
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[1]["payload"].pop("plan"))
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(calls[0]["payload"], self.p)
        self.assertEqual(out["arms"]["B"]["repeated_ids"], 1)
        self.assertEqual(len(out["events"]), 14)
        self.assertEqual(sum(r["cap"] for r in out["events"]), 35840)
        self.assertEqual(out["correction"]["state"], "delivered")
        self.assertEqual(len(out["correction"]["delivered"]), 2)
        self.assertEqual(out["correction"]["raw_origin"], "patch")
        self.assertNotIn("statuses", self.model.log[-1]["payload"]["gap"])

    def test_no_trigger_and_both_empty(self):
        self.model.reply[w.CHECK] = lambda x: dict(x, action="keep", position=0, evidence=[], target=None)
        result = self.go()
        self.assertFalse(result["correction"]["triggered"])
        self.assertEqual(result["correction"]["state"], "keep")
        self.model = Fake()
        self.model.reply[w.planning.PLAN] = "length"
        result = self.go()
        self.assertEqual(result["arms"]["B"]["post"], [])
        self.assertEqual(result["correction"]["state"], "empty_B")
        self.assertEqual(result["correction"]["delivered"], [])
        self.assertEqual([x["name"] for x in result["events"] if x["name"].startswith("B.")], ["B.plan"])

    def test_old_result_requires_same_anchored_evidence(self):
        self.model.reply[w.CHECK] = lambda x: dict(x, evidence=["S2"])
        self.assertEqual(self.go()["correction"]["state"], "invalid_nomination")
        self.model = Fake()
        self.model.reply[w.PATCH] = row("In adults.", "S2")
        c = self.go()["correction"]
        self.assertTrue(c["triggered"])
        self.assertFalse(c["changed"])
        self.assertFalse(c["fallback"])
        self.assertEqual(c["state"], "required_link_missing")

    def test_b_post_not_pre_is_reviewed(self):
        self.model.reply[w.WRITE] = dict(sentences=[row("Trial Alpha enrolled adults.", "S1"),
                                                     row("In that population, risk fell at week 12.", "S2")])
        self.model.reply["whole3"] = dict(reject=[1], residual_safe=True, defect="mock deletion")
        out = self.go()
        self.assertEqual(len(out["arms"]["B"]["raw"]), 2)
        seen = next(x["payload"]["delivered"] for x in self.model.log if x["system"] == w.CHECK)
        self.assertEqual(seen, out["arms"]["B"]["post"])
        self.assertEqual(len(seen), 1)
        self.assertEqual(out["correction"]["state"], "delivered")

    def test_guard_deletion_or_contradiction_reverts(self):
        for name, change in [
            ("whole4", dict(reject=[1], residual_safe=True, defect="incorrect time")),
            ("whole4", dict(reject=[], residual_safe=False, defect="lost antecedent")),
            (w.RECHECK, "length"),
            (w.RECHECK, lambda x: dict(x, safe=False)),
            (w.RECHECK, lambda x: dict(x, statuses=[dict(id="F1", state="present"),
                                                   dict(id="F2", state="missing")]))]:
            with self.subTest(case=name):
                self.model = Fake()
                self.model.reply[name] = change
                out = self.go()
                c = out["correction"]
                self.assertTrue(c["fallback"] and c["changed"])
                self.assertEqual(c["delivered"], out["arms"]["B"]["post"])
                self.assertEqual(c["export"], out["arms"]["B"]["post_export"])

    def test_truncation_and_unknown_id(self):
        self.model.reply[w.PATCH] = "length"
        c = self.go()["correction"]
        self.assertEqual((c["triggered"], c["changed"], c["raw_origin"]), (True, False, "B_post"))
        self.model = Fake()
        self.model.reply[w.WRITE] = dict(sentences=[row("Claim.", "S1", "S29")])
        out = self.go()
        self.assertFalse(out["arms"]["A"]["raw"])
        self.assertFalse(out["arms"]["B"]["raw"])
        self.assertTrue(any(e.get("error") == "schema" for e in out["events"]))

    def test_retry_rejected(self):
        ledger = w.Ledger(self.model)
        request = ("A", "write", w.WRITE, self.p, w.io.prose(self.p), 2048)
        ledger.ask(*request)
        with self.assertRaises(ValueError):
            ledger.ask(*request)
        self.assertEqual(len(self.model.log), 1)

    def test_empty_after_cannot_resurrect(self):
        self.model.reply["whole3"] = dict(reject=[1], residual_safe=True, defect="wrong assignment")
        out = self.go()
        self.assertEqual(out["correction"]["state"], "empty_B_post")
        self.assertFalse(out["correction"]["delivered"])
        self.assertFalse(any(e["name"].startswith("C.") for e in out["events"]))

    def test_crossed_alias_and_foreign_paper_before_calls(self):
        for what in ("order", "paper", "text", "year"):
            p, ctl = material()
            if what == "order":
                ctl["aliases"] = dict(S1="1#a1", S2="1#a0")
            elif what == "paper":
                ctl["row"]["docs"]["1"]["pmid"] = "2"
            elif what == "text":
                ctl["row"]["spans"]["1#a1"]["text"] = "Risk rose."
            else:
                p["sources"]["S2"]["year"] = 2019
            with self.assertRaises(ValueError):
                w.execute(p, ctl, self.model)
        self.assertFalse(self.model.log)

    def test_reject_float_index(self):
        self.model.reply[w.CHECK] = lambda x: dict(x, position=1.0)
        self.assertEqual(self.go()["correction"]["state"], "invalid_nomination")

    def test_method_not_outcome_and_can_supply_population(self):
        p, ctl = material()
        src = p["sources"]["S1"]
        for x in ("METHODS: We planned to compare the incidence at 12 months.",
                  "Methods In adults we assessed mortality.", "OBJECTIVE: To test response.",
                  "Study design: parallel groups.", "We planned to measure recovery."):
            self.assertFalse(w.planning._result_source(dict(src, text=x)), x)
        self.assertTrue(w.planning._result_source(dict(src, text="Methods and results: Adults improved.")))
        self.assertTrue(w.planning._result_source(dict(src, text="The outcome was survival.")))
        src["text"] = "METHODS: Adults were included."
        plan = dict(rows=[dict(id="F1", action="keep", result=dict(source="S1", quote="Adults"),
                              unknown=[], conflict=[], context=[]),
                          dict(id="F2", action="keep", result=dict(source="S2", quote="Risk fell"),
                              context=[dict(role="population", source="S1", quote="Adults")],
                              unknown=[], conflict=[])])
        a, b = w.planning.validate(p, plan)["rows"]
        self.assertEqual(a["action"], "unknown")
        self.assertEqual(b["context"][0]["quote"], "Adults")
        review = dict(statuses=[dict(id="F1", state="missing"),dict(id="F2",state="present")],
                      action="insert",target="F1",position=1,evidence=["S1"],issue="Population")
        with self.assertRaises(ValueError):
            w.nominate(p, review, [])

    def test_two_sided_comparison_and_unchanged_semantics_not_proven(self):
        self.model.reply[w.CHECK] = lambda r: dict(r, evidence=["S1", "S2"])
        self.assertEqual(self.go()["correction"]["state"], "required_link_missing")
        for text in ("Adults received placebo instead of treatment.", "Adults were evaluated at week 24."):
            self.model = Fake()
            self.model.reply[w.PATCH] = row(text, "S1")
            self.model.reply["local4"] = lambda r: dict(sentences=[
                dict(x, supported=x["index"] != 1) for x in r["sentences"]])
            self.assertEqual(self.go()["correction"]["state"], "patch_removed")
