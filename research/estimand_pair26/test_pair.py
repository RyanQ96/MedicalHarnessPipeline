"""Fictional upstream records and isolated contract tests. No adjudicator or simulated reply."""
from copy import deepcopy
import json
from unittest import TestCase

# These fixture builders supply the import-only native index stub.
from research.estimand_proof26.test_proof import REG, event, example
from research.context_witness26.test_context import A, B, article, fixture, project
from research.estimand_pair26 import prepare, review, validate


EVENT = "remote relay outage"
SOURCE = f"A first {EVENT} occurred (risk ratio, 0.83; 90% CI, 0.71 to 0.94)."
CARD = f"The first {EVENT} had a risk ratio of 0.83 (90% CI 0.71–0.94)."
DRAFT = f"For the {EVENT}, the risk ratio was 0.83 (90% CI 0.71 to 0.94)."
OLD = f"The risk ratio for the {EVENT} endpoint was 0.83 (90% confidence interval, 0.71 to 0.94)."


def pair(kind="P", source=SOURCE, card=CARD, draft=DRAFT, claim=OLD, **kwargs):
    s, w = example(kind, source=source, card=card, claim=claim, **kwargs)
    w["first_draft"] = [dict(w["candidate"][0], text=draft)]
    return s, w


def together(other="The relay settings were fixed.", *, mixed=False):
    second = "The total local switch faults had RR 1.18 (95% CI 1.01 to 1.25)."
    s, w = fixture(origin=article(A, "FOG", [CARD], 1, 2, [], title="The FOG study"),
                   design=article(B, "RAIN", [second], 1, 2, [], title="The RAIN study"))
    rows = [dict(text=other, uses=["U2"]), dict(text=OLD, uses=["U1", "U2"] if mixed else ["U1"])]
    w = project(s, w["original"], rows)
    w["first_draft"] = deepcopy(w["candidate"])
    w["first_draft"][1]["text"] = DRAFT
    return s, w


class Pair(TestCase):
    def request(self, s, w):
        out = prepare(s, w)
        self.assertEqual(out["status"], "ready", out)
        self.assertEqual(set(out["request"]), {"system", "data", "schema"})
        self.assertNotIn("proposal", out)
        return out["request"]

    def closed(self, s, w):
        self.assertEqual(prepare(s, w), dict(status="abstain", request=None))

    def test_direct_provenance_and_detachment(self):
        for kind in ("P", "U", "report"):
            s, w = pair(kind)
            saved = deepcopy((s, w))
            sent = self.request(s, w)
            self.assertEqual(saved, (s, w))
            self.assertEqual(json.loads(json.dumps(sent)), sent)
            data = sent["data"]
            path = data["report"]["result"] + data["report"]["context"]
            self.assertEqual([x["id"] for x in path], w["original"][0]["spans"])
            self.assertEqual([x["text"] for x in path], [s.spans[x["id"]]["text"] for x in path])
            self.assertEqual(data["card"], dict(id="U1", position=1, **w["original"][0]))
            self.assertEqual(data["options"][data["current"]], w["candidate"])
            self.assertEqual({x[0]["text"] for x in data["options"].values()},
                             {OLD, OLD.replace(EVENT, "first " + EVENT)})
            data["options"]["A"][0]["spans"].reverse()
            data["report"]["result"].clear()
            self.assertEqual(saved, (s, w))

    def test_complete_context_and_reversible_unapproved_option(self):
        s, w = together()
        sent = self.request(s, w)
        data = sent["data"]
        self.assertEqual(data["position"], 2)
        self.assertEqual(data["card"]["position"], 2)  # cross-report original excluded
        for k in ("first_draft", "uses"):
            self.assertEqual(data[k], w[k])
        self.assertEqual(data["options"][data["current"]], w["candidate"])
        _, patch = review._bound(s, w, sent)
        i = OLD.index(EVENT)
        self.assertEqual(patch, dict(position=2, start=i, insert="first ", uses=("U1",),
                                     spans=tuple(w["candidate"][1]["spans"])))
        text = OLD[:i] + patch["insert"] + OLD[i:]
        edited = deepcopy(w["candidate"])
        edited[1]["text"] = text
        self.assertIn(edited, data["options"].values())
        self.assertEqual(text[:i] + text[i + len(patch["insert"]):], OLD)
        with self.assertRaises(TypeError):
            patch["insert"] = "changed "
        with self.assertRaises(TypeError):
            patch["spans"][0] = "wrong"
        # An absent adjudication cannot release the internally tested option.
        self.assertEqual(validate(s, w, sent, None),
                         dict(status="abstain", proposal=None, admission="not_run"))

    def test_order_and_other_counting_rules(self):
        letters = set()
        for rule in ("first", "recurrent", "total"):
            text = f"The {rule} blue panel faults had RR 1.41."
            old = text.replace(rule + " ", "")
            data = self.request(*pair(source=text, card=text, draft=old, claim=old))["data"]
            self.assertEqual({x[0]["text"] for x in data["options"].values()}, {old, text})
            letters.add(data["current"])
        self.assertEqual(letters, {"A", "B"})

    def test_no_prior_votes_or_delivered_answer(self):
        s, w = pair()
        sent = self.request(s, w)
        s.answer = s.question = object()
        w.update(admitted=object(), prior_evidence=object(), verdicts=object(), reviews=object())
        event(s, "study_check")["response"]["reason"] = "NEVER_SEND_THIS"
        s.events.append(dict(stage="full_writer_local", response=object()))
        self.assertEqual(sent, self.request(s, w))
        self.assertNotIn("NEVER_SEND_THIS", str(sent))

    def test_named_direct_clean_and_both_stages_required(self):
        self.closed(*pair(name="", registration=REG))
        self.closed(*together(mixed=True))
        for mutate in (
            lambda s, w: w.pop("first_draft"),
            lambda s, w: w["first_draft"][0].update(spans=["main#a0"]),
            lambda s, w: w["flags"].append([]),
            lambda s, w: w["flags"][0].append("drift"),
            lambda s, w: event(s, "study_check").update(accepted=1),
            lambda s, w: event(s, "study_check").update(result_ids=["main#a0"]),
            lambda s, w: event(s, "study_check").update(candidate_id="P2R1"),
            lambda s, w: event(s, "study_check").update(repair=True),
            lambda s, w: event(s, "study_check")["response"].update(supported=False),
        ):
            s, w = pair()
            mutate(s, w)
            self.closed(s, w)

    def test_single_target_and_complete_budget(self):
        self.closed(*together(OLD))
        self.closed(*together(OLD[:-1] + " and RR 1.02."))
        s, w = together("The local switch faults had RR 1.18 (95% CI 1.01 to 1.25).")
        self.closed(s, w)
        w["first_draft"][1]["text"] = CARD
        self.assertEqual(self.request(s, w)["data"]["position"], 1)
        self.closed(*together("語" * 4096))
        self.closed(*pair(method="A second estimate was RR 1.12."))

    def test_literal_and_adjacent_in_both_witnesses(self):
        for key, text in (("source", SOURCE), ("card", CARD)):
            for change in ("", "recurrent ", "first-line ", "first first ", "not first "):
                with self.subTest(key=key, change=change):
                    self.closed(*pair(**{key: text.replace("first ", change)}))
        for bad in ("line relay therapy", "treatment line failure", "relay outage or local fault",
                    "relay outage and reset", "relay outage / reset", "relay outage plus reset"):
            self.closed(*pair(source=SOURCE.replace(EVENT, bad), card=CARD.replace(EVENT, bad),
                              draft=DRAFT.replace(EVENT, bad), claim=OLD.replace(EVENT, bad)))

    def test_even_shared_ambiguous_frames_are_unsafe(self):
        for lead in ("With no change, ", "For " + EVENT + ", ", "For " + EVENT.upper() + ", ",
                     "The local fault, "):
            with self.subTest(lead=lead):
                self.closed(*pair(source=lead + SOURCE, card=lead + CARD,
                                  draft=lead + DRAFT, claim=lead + OLD))

    def test_writer_drift_in_either_stage(self):
        for key, text in (("draft", DRAFT), ("claim", OLD)):
            for change in ("initial " + EVENT, "first " + EVENT, "recurrent " + EVENT,
                           "total " + EVENT, "not " + EVENT, EVENT + " or reboot",
                           EVENT + " with reset", "remote relay outage duration",
                           "remote relay failure", EVENT + " and " + EVENT):
                with self.subTest(key=key, change=change):
                    self.closed(*pair(**{key: text.replace(EVENT, change)}))
            for bad in (text.replace("risk", "hazard"), text.replace("0.83", "0.830"),
                        text.replace("90%", "80%"), text.replace("0.94", "0.95"),
                        text[:-1] + " and RR 1.03.", text[:-1] + " in 5 units."):
                self.closed(*pair(**{key: bad}))

    def test_arm_order_and_negation(self):
        lead = "For amber versus slate, "
        args = dict(source=lead + SOURCE, card=lead + CARD, draft=lead + DRAFT, claim=lead + OLD)
        self.request(*pair(**args))
        for key in args:
            for changed in ("For slate versus amber, ", "For mint versus slate, ", "Not for amber, "):
                self.closed(*pair(**dict(args, **{key: args[key].replace(lead, changed)})))

    def test_role_domains(self):
        sent = self.request(*pair())
        schema = sent["schema"]
        self.assertFalse(schema["additionalProperties"])
        props = schema["properties"]
        self.assertEqual(schema["required"], list(props))
        self.assertTrue(all(p["type"] == "string" and p["enum"] for p in props.values()))
        for k in ("counting_result", "estimate_result"):
            self.assertEqual(props[k]["enum"], ["main#a1", "unknown"])
            for wrong in ("main#a0", "U1", "S1", True, None):
                with self.assertRaises(ValueError):
                    review._check_field(props[k], wrong)
        self.assertEqual(props["counting_card"]["enum"], ["U1", "unknown"])
        self.assertEqual(props["case"]["enum"], [sent["data"]["case"]])
        with self.assertRaises(ValueError):
            review._check_field(props["case"], "stale")

    def test_nonaffirmative_conditions_are_vetoes(self):
        # Unit-test individual predicates, never create a model response.
        checks = ["yes"] * len(review._CHECKS)
        gap = "under_specified"
        for reading in ("already_equivalent", "explicit", "uncertain", "contradictory"):
            for a, b in ((reading, gap), (gap, reading)):
                with self.assertRaises(ValueError):
                    review._support(a, b, "explicit", checks)
        for i, field in enumerate(review._CHECKS):
            for veto in ("no", "uncertain", True):
                with self.subTest(field=field, veto=veto), self.assertRaises(ValueError):
                    review._support(gap, gap, "explicit", checks[:i] + [veto] + checks[i+1:])
        with self.assertRaises(ValueError):
            review._support(gap, gap, "uncertain", checks)
        for current, other in ("AB", "BA"):
            for better, vote in ((current, other), (other, current), ("tie", other),
                                 ("uncertain", other), (other, "abstain"), (other, "keep")):
                self.assertEqual(review._selection(current, better, vote), "abstain")
            self.assertEqual(review._selection(current, "tie", "keep"), "keep")

    def test_guard_binds_identity_without_sending_uncited_material(self):
        s, w = pair()
        sent = self.request(s, w)
        changed = s.docs["main"]["title"] + " extension"
        s.docs["main"]["title"] = s.spans["main#t"]["text"] = changed
        fresh = self.request(s, w)
        self.assertNotIn(changed, str(fresh))
        self.assertNotEqual(fresh["data"]["case"], sent["data"]["case"])
        with self.assertRaises(ValueError):
            review._bound(s, w, sent)

    def test_guard_binds_request_and_context(self):
        s, w = together()
        sent = self.request(s, w)
        for mutate in (
            lambda r: r.update(system="changed"),
            lambda r: r["data"]["options"]["A"][1].update(text="changed"),
            lambda r: r["data"].update(position=2.0),
            lambda r: r["data"]["report"]["result"][0].update(id="wrong"),
            lambda r: r["schema"]["properties"]["estimate_result"]["enum"].append("wrong"),
        ):
            bad = deepcopy(sent)
            mutate(bad)
            with self.assertRaises(ValueError):
                review._bound(s, w, bad)
        w["first_draft"][0]["text"] = "Only initial occurrences were counted."
        self.assertNotEqual(self.request(s, w)["data"]["case"], sent["data"]["case"])
        with self.assertRaises(ValueError):
            review._bound(s, w, sent)
