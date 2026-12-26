"""Invented reports and trace fixtures only. No client, model, index, or saved data."""
from copy import deepcopy
import json
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

# Import-time dependency of pipeline.index. Never instantiate a search backend.
_stub = ModuleType("tantivy")
sys.modules.setdefault("tantivy", _stub)
try:
    from medharness import _writer_contract as protocol
    from medharness import full_writer, study_binding as sb
    from medharness.pipeline import Harness, State
    from research.context_witness26 import propose, request, validate
finally:
    if sys.modules.get("tantivy") is _stub:
        sys.modules.pop("tantivy")

RESULT = "In the VELVET trial, adults on amber had 14 events and those on slate had 23."
CLAIM = "In the VELVET trial, adults with a baseline index of 47% or less had 14 events on amber and 23 on slate."
METHOD = "Methods: We randomly assigned adults with a baseline index ≤47% to amber or slate."
DECL = "(Funded by Sunlight Foundation; VELVET ClinicalTrials.gov number, NCT98765432.)"
EXTRA = "Results: In the monitored population, amber users returned 31 diaries."
A, B = "71031", "86205"


def article(key, name, body, identity, result, context, *, role=None, kind="study", title=None):
    doc = dict(key=key, pmid=key, pmcid=None, year=2031, pub_types=["Clinical Trial"],
               title=title or "Observations in volunteers", abstract="\n".join(body))
    lines = Harness.spans_of(None, doc)
    assert len(lines) == len(body) + 1
    f = dict(text=lines[result-1]["text"], result=[result], context=context)
    data = dict(name=name, identity=identity, findings=[f])
    if role:
        data[role] = 2
    node = dict(stage="study_map", error=None, **sb.graph(lines, data))
    assert node["name"] == name or sb._MIXED.search(doc["title"])
    path = [lines[j-1]["id"] for j in [result, *context]]
    card = dict(text=f["text"], spans=path)
    check = dict(stage=kind + "_check", key=key, accepted=True, error=None, flags=[],
                 result_ids=path[:1], candidate=deepcopy(card), response=dict(supported=True, reason=""))
    if kind == "report":
        check.update(context_ids=path[1:])
    else:
        check.update(repair=False)
    return doc, lines, node, check, card


def result_article(*, name="VELVET", text=RESULT, declaration=None, kind="study", extra=()):
    body = [text] + ([declaration] if declaration else []) + list(extra)
    return article(A, name, body, 3 if declaration else 2, 2, [3] if declaration else [], kind=kind)


def design_article(*, key=B, name="VELVET", method=METHOD, declaration=DECL,
                   role="population", kind="report", extra=(), title=None):
    return article(key, name, [method, declaration, EXTRA, *extra], 3, 4, [2, 3],
                   role=role, kind=kind, title=title)


def project(state, original, sentences):
    view = SimpleNamespace(docs=state.docs, spans=state.spans, question=None, answer=original)
    payload, aliases, excluded = full_writer.project(view)
    expanded = full_writer.expand(payload, dict(sentences=sentences))
    return dict(original=original, aliases=aliases, excluded_positions=excluded,
                uses=[s["uses"] for s in sentences],
                candidate=[dict(text=s["text"], spans=[aliases[i] for i in s["source_ids"]])
                           for s in expanded],
                flags=[protocol.issues(s, payload["sources"]) for s in expanded])


def fixture(*, origin=None, design=None, more=(), claim=CLAIM):
    state = State("fiction", "NEVER_USE_THIS_QUESTION")
    cards, maps, checks = [], [], []
    for j, (doc, spans, node, check, card) in enumerate(
            [origin or result_article(), design or design_article(), *more], 1):
        key = doc["key"]
        state.docs[key] = doc
        state.spans.update({sp["id"]: sp for sp in spans})
        state.events.append(dict(stage="report_read", key=key, error=None,
                                 sources=[sp["id"] for sp in spans]))
        if check["stage"] == "report_check":
            state.events.append(check)
        else:
            check.update(candidate_id=f"P{j}R1")
            checks.append(check)
        maps.append(node)
        cards.append(card)
    state.events += maps
    if checks:
        state.events.append(dict(stage="study_pick", error=None, selected=[c["candidate_id"] for c in checks]))
    state.events += checks + [dict(stage="scope_pool", new_reports=[])]
    # A cross-report original is not U1. Candidate 2 is absent from the delivered answer.
    excluded = dict(text="A cross-report sentence.", spans=[cards[0]["spans"][0], cards[1]["spans"][0]])
    summary = project(state, [excluded, *cards], [dict(text=EXTRA, uses=["U2"]),
                                                  dict(text=claim, uses=["U1"])])
    state.answer = deepcopy(summary["candidate"][:1])
    state.evidence = list(state.answer[0]["spans"])
    return state, summary


def event(state, key, stage):
    return next(e for e in state.events if e["stage"] == stage and e.get("key") == key)


def offered(state, summary):
    audit = propose(state, summary)
    assert audit["status"] == "pending_semantic_review", audit
    p, = audit["proposals"]
    return p


class BridgeTests(unittest.TestCase):
    def closed(self, state, summary):
        self.assertFalse(propose(state, summary)["proposals"])
        self.assertIsNone(request(state, summary, 2))

    def test_complete_w2_not_delivered_answer(self):
        s, w = fixture()
        self.assertEqual(w["flags"], [[], ["unlocated_number"]])
        self.assertEqual(w["excluded_positions"], [1])
        p = offered(s, w)
        self.assertEqual(p["position"], 2)
        self.assertEqual(p["candidate"], w["candidate"][1])
        self.assertEqual(p["uses"], ["U1"])
        self.assertEqual(p["origin"]["original_position"], 2)
        self.assertEqual(p["donors"][0]["card"], "U2")
        self.assertEqual(p["additions"], [B + "#a1", B + "#a0"])
        self.assertNotIn(B + "#a2", p["aliases"])
        self.assertEqual(p["identity"]["basis"], "one_declaration")
        self.assertEqual(p["condition"]["roles"], ["population"])
        self.assertEqual(p["condition"]["claim"]["text"], "47% or less")
        self.assertEqual(p["condition"]["excerpt"]["text"], "≤47%")
        for k in ("identity_review", "field_review", "population_review"):
            self.assertEqual(p[k], "unknown")
        self.assertIsNone(request(s, w, 1))
        self.assertIsNone(request(s, w, True))

    def test_two_declarations_and_other_check_route(self):
        s, w = fixture(origin=result_article(declaration=DECL, kind="report"),
                       design=design_article(kind="study", role="conditions"))
        p = offered(s, w)
        self.assertEqual(p["identity"]["basis"], "two_declarations")
        self.assertEqual(p["candidate"]["spans"], [A + "#a0", A + "#a1"])
        self.assertEqual(p["donors"][0]["checks"][0]["candidate_id"], "P2R1")

    def test_independent_age_design_no_percent_or_fixed_trial(self):
        name = "SPINDLE-8"
        outcome = "In the SPINDLE-8 study, 39 volunteers returned their diaries after training."
        method = "We enrolled volunteers aged at least 26 years for the training program."
        decl = "(SPINDLE-8 trial ClinicalTrials.gov identifier: NCT12345678.)"
        s, w = fixture(origin=result_article(name=name, text=outcome),
                       design=design_article(name=name, method=method, declaration=decl),
                       claim=outcome.replace("volunteers", "volunteers aged 26 years or older"))
        p = offered(s, w)
        self.assertEqual(p["condition"]["value"], "26")
        self.assertEqual(p["condition"]["claim"]["operator"], ">=")

    def test_cross_study_and_mixed_report(self):
        for kwargs in [
            dict(design=design_article(name="FROST", declaration=DECL.replace("VELVET", "FROST"))),
            dict(design=design_article(name="VELVET II", declaration=DECL.replace("VELVET", "VELVET II"))),
            dict(origin=result_article(declaration=DECL.replace("98765432", "98765433"))),
            dict(origin=result_article(text=RESULT.replace("adults", "a subgroup of adults"))),
            dict(origin=result_article(extra=["The pooled analysis covered two trials."])),
            dict(design=design_article(extra=["The FROST trial also used this design."])),
            dict(design=design_article(extra=["Previously registered as NCT33333333."])),
            dict(design=design_article(declaration="Earlier VELVET trial registered as NCT98765432.")),
            dict(design=design_article(title="A meta-analysis of related findings")),
            dict(claim=CLAIM.replace("VELVET", "FROST")),
            dict(claim=CLAIM.replace("adults", "a subset of adults")),
        ]:
            with self.subTest(kwargs=list(kwargs)):
                self.closed(*fixture(**kwargs))

    def test_no_choice_by_order_or_by_missing_number(self):
        other = design_article(key="55553", method=METHOD.replace("47", "32"),
                               declaration=DECL.replace("98765432", "12344321"))
        for pair in [(other, design_article()), (design_article(), other)]:
            self.closed(*fixture(design=pair[0], more=pair[1:]))
        self.closed(*fixture(more=[design_article(key="55554")]))
        # A distinct name and registration provide no competing identity.
        unrelated = design_article(key="55555", name="FROST",
                                   declaration=DECL.replace("VELVET", "FROST").replace("98765432", "86422468"))
        self.assertEqual(offered(*fixture(more=[unrelated]))["donors"][0]["card"], "U2")

    def test_number_collision_is_insufficient(self):
        for other in ("<47%", "≥47%", "≤47 years", "≤47 mg", "≤47% or more", "47%",
                      "≤47% reduction", "≤47% (CI 30 to 55%)", "≤47% to receive 47 tablets"):
            with self.subTest(other=other):
                self.closed(*fixture(design=design_article(method=METHOD.replace("≤47%", other))))
        for method in ("The response in adults was ≤47% on amber.",
                       "We enrolled adults for a reduction of ≤47% in events.",
                       "We excluded adults with a baseline index ≤47%.",
                       "We randomly assigned adults to a dose of ≤47% of the maximum.",
                       "Methods: We enrolled adults with a confidence interval of ≤47%."):
            with self.subTest(method=method):
                self.closed(*fixture(design=design_article(method=method)))
        for claim in (CLAIM.replace("baseline index", "risk reduction"),
                      CLAIM.replace("baseline index", "dose"), CLAIM.replace("14", "79"),
                      CLAIM.replace("47% or less", "47% or more"),
                      CLAIM.replace("47% or less", "47%")):
            with self.subTest(claim=claim):
                self.closed(*fixture(claim=claim))
        self.closed(*fixture(design=design_article(role="intervention")))

    def test_conflicting_criteria_outside_card_are_vetoes_only(self):
        for criterion in ("We enrolled adults with a baseline index >47%.",
                          "Adults with baseline index ≤47% were excluded.",
                          "Eligibility required a baseline index of at most 53%."):
            with self.subTest(criterion=criterion):
                self.closed(*fixture(design=design_article(extra=[criterion])))
                self.closed(*fixture(origin=result_article(extra=[criterion])))

    def test_only_enrollment_cannot_be_an_observation(self):
        original = result_article(text="In the VELVET trial, we enrolled 14 adults at 23 sites.")
        self.closed(*fixture(origin=original))

    def test_method_as_a_checked_design_fact_and_multiple_w2_candidates(self):
        design = article(B, "VELVET", [METHOD, DECL], 3, 2, [3], role="conditions")
        s, w = fixture(design=design)
        rows = [dict(text=CLAIM, uses=["U1"]), dict(text=METHOD, uses=["U2"]),
                dict(text=CLAIM.replace("47% or less", "no more than 47%"), uses=["U1"])]
        w = project(s, w["original"], rows)
        self.assertEqual([p["position"] for p in propose(s, w)["proposals"]], [1, 3])
        self.assertEqual(request(s, w, 3)[1]["sentence"], rows[2]["text"])

    def test_other_writer_cards_cannot_be_assembled_into_a_donor(self):
        donor = article(B, "VELVET", [METHOD, DECL, EXTRA], 3, 4, [2],
                        role="population", kind="report")
        s, w = fixture(design=donor)
        second = dict(text=EXTRA, spans=[B+"#a2", B+"#a1"])
        check = event(s, B, "report_check")
        s.events.insert(s.events.index(check), dict(check, candidate=second, context_ids=[B+"#a1"]))
        w = project(s, [*w["original"], second], [dict(text=CLAIM, uses=["U1"])])
        self.assertFalse(propose(s, w)["proposals"])

    def test_title_only_and_unlinked_anchors(self):
        original = article(A, "VELVET", ["Adults on amber had 14 events and those on slate had 23."],
                           1, 2, [1], title="The VELVET trial")
        self.closed(*fixture(origin=original))
        original = article(A, "VELVET", ["We conducted the VELVET trial.", "Adults had 14 and 23 events."],
                           2, 3, [])
        self.closed(*fixture(origin=original))
        for context in ([2], [3], []):
            design = article(B, "VELVET", [METHOD, DECL, EXTRA], 3, 4, context,
                             role="population", kind="report")
            self.closed(*fixture(design=design))

    def test_structural_reason_and_non_target_flags(self):
        s, w = fixture(design=design_article(method=METHOD.replace("≤", ">")))
        self.assertEqual(propose(s, w)["abstained"], [dict(position=2, reason="different quantity")])
        w = project(s, w["original"], [dict(uses=["U1"], text=CLAIM + " Extra sentence."),
                                       dict(uses=["U1"], text=RESULT)])
        self.assertEqual(propose(s, w), dict(status="abstain", proposals=[], abstained=[]))
        w["flags"][1] = ["unlocated_number"]
        self.assertEqual(propose(s, w)["status"], "invalid_input")

    def test_scope_pass_checks_resolve_by_exact_map_and_pick(self):
        s, w = fixture()
        check = event(s, A, "study_check")
        pick = next(e for e in s.events if e["stage"] == "study_pick")
        check["candidate_id"] = "U1R1"
        pick["selected"] = ["U1R1"]
        s.events[-1]["new_reports"] = [B, A]
        self.assertEqual(offered(s, w)["origin"]["checks"][0]["candidate_id"], "U1R1")
        s.events[-1]["new_reports"].reverse()
        self.closed(s, w)

    def test_flag_shape_full_binding_and_alias_drift(self):
        for f in (
            lambda w: w.pop("excluded_positions"),
            lambda w: w.update(excluded_positions=[True]),
            lambda w: w["aliases"].update(S1="invented"),
            lambda w: w["candidate"][0]["spans"].reverse(),
            lambda w: w["candidate"][1].update(spans=[B + "#a0"]),
            lambda w: w["uses"].__setitem__(1, ["U2"]),
            lambda w: w["uses"].__setitem__(1, ["U1", "U1"]),
            lambda w: w["original"][1].update(text="Different finding."),
            lambda w: w["flags"].__setitem__(0, ["unlocated_number"]),
            lambda w: w["flags"][1].append("bad"),
            lambda w: w["candidate"].pop(0),
            lambda w: w["candidate"][1].update(text=RESULT),
        ):
            s, w = fixture()
            f(w)
            self.closed(s, w)

    def test_no_invalid_or_borrowed_proof(self):
        for key, stage, changes in [
            (A, "study_map", dict(name="VEL")),
            (B, "study_map", dict(registrations={"NCT11111111": [B+"#a1"]})),
            (B, "study_map", dict(sources=[B+"#a0"])),
            (B, "study_map", dict(error="timeout")),
            (A, "report_read", dict(error="partial")),
            (A, "study_check", dict(accepted=1)),
            (A, "study_check", dict(result_ids=[B+"#a2"])),
            (A, "study_check", dict(candidate_id="P2R1")),
            (A, "study_check", dict(repair=True)),
            (A, "study_check", dict(orientation="contradiction")),
            (B, "report_check", dict(response={"supported": False})),
            (B, "report_check", dict(context_ids=[B+"#a0"])),
            (B, "report_check", dict(accepted=False)),
            (B, "report_check", dict(flags=["unlinked_name"])),
            (B, "report_check", dict(key=A)),
        ]:
            with self.subTest(key=key, stage=stage, changes=changes):
                s, w = fixture()
                event(s, key, stage).update(changes)
                self.closed(s, w)

    def test_stale_and_conflicting_provenance(self):
        for f in (
            lambda s: s.docs[B].update(abstract=s.docs[B]["abstract"].replace("47", "72")),
            lambda s: s.spans[B+"#a0"].update(text=METHOD.replace("index", "score")),
            lambda s: s.spans[A+"#a0"].update(id=B+"#a1"),
            lambda s: s.docs[B].update(pub_types=["Review"]),
            lambda s: s.docs[A].update(pmid=B),
            lambda s: event(s, B, "study_map")["edges"].update(population=[B+"#a2"]),
            lambda s: event(s, B, "study_map")["findings"][0].update(bindings={}),
            lambda s: event(s, A, "study_map")["findings"][0].update(text="Another observation."),
            lambda s: s.events.insert(-1, deepcopy(event(s, B, "study_map"))),
            lambda s: s.events.append(s.events.pop(s.events.index(event(s, A, "study_check")))),
            lambda s: s.events.insert(2, dict(event(s, B, "report_check"), accepted=False)),
        ):
            s, w = fixture()
            f(s)
            self.closed(s, w)


OVERALL = "Results: Overall, " + RESULT.replace("In the", "in the")
GROUPS = "Methods: We examined treatment effects overall and in prespecified subgroups."
ARMS = "Conclusions: Events were fewer among those assigned to amber than among those assigned to slate."


class ScopeTests(unittest.TestCase):
    def abstains(self, **kwargs):
        s, w = fixture(**kwargs)
        self.assertEqual(w["flags"][1], ["unlocated_number"])
        audit = propose(s, w)
        self.assertEqual(audit["status"], "abstain", audit)
        self.assertEqual(audit["abstained"][0]["position"], 2)
        self.assertIsNone(request(s, w, 2))

    def test_separate_analyses_and_comparisons_independently(self):
        for text, context in [
            (OVERALL, GROUPS),
            (OVERALL, "We examined outcomes overall and within subgroups defined by site."),
            (RESULT.replace("In the VELVET trial", "In the overall VELVET trial population"),
             "We examined the overall population and prespecified subgroups."),
            (RESULT.replace("In the", "Overall in the"), "We evaluated outcomes overall and by subgroup."),
            (RESULT.replace("trial,", "trial, overall,"), "We also examined subgroups by age and sex."),
            (RESULT.replace("trial,", "trial, in the overall population,"),
             "We conducted prespecified subgroup analyses."),
            ("Among all randomized participants, 14 and 23 events occurred on amber and slate in the VELVET trial.",
             "Subgroups were examined separately."),
            (OVERALL, "Treatment effects were examined in subgroups defined by baseline risk."),
            (OVERALL, "Results were consistent across subgroups."),
        ]:
            with self.subTest(text=text, context=context):
                s, w = fixture(origin=result_article(text=text, extra=[context]))
                p = offered(s, w)
                self.assertEqual(p["observations"], [A+"#a0"])
                self.assertNotIn(context, json.dumps(request(s, w, 2)))
        for comparison in (ARMS, "The rate was lower among those who received amber.",
                           "Rates were 8% among those in the amber arm and 9% among those in the slate arm.",
                           "Results were similar among those randomized to either arm."):
            with self.subTest(comparison=comparison):
                s, w = fixture(design=design_article(extra=[comparison]))
                self.assertEqual(offered(s, w)["additions"], [B+"#a1", B+"#a0"])
                self.assertNotIn(comparison, json.dumps(request(s, w, 2)))

    def test_attribution_in_context_still_requires_a_distinct_overall_result(self):
        anchor = "In the VELVET trial, we examined outcomes across prespecified subgroups."
        observation = "Overall, adults on amber had 14 events and those on slate had 23."
        origin = article(A, "VELVET", [anchor, observation], 2, 3, [2])
        p = offered(*fixture(origin=origin))
        self.assertEqual(p["identity"]["result_anchor"], A+"#a0")
        self.assertEqual(p["observations"], [A+"#a1"])
        plain = observation.removeprefix("Overall, ")
        self.abstains(origin=article(A, "VELVET", [anchor, plain], 2, 3, [2]))

    def test_different_label_field_and_check_routes(self):
        name = "THREAD-6"
        observation = "In the THREAD-6 study, overall, 32 volunteers returned logs."
        method = "We enrolled volunteers aged at least 28 years for training."
        origin = result_article(name=name, text=observation, kind="report",
                                extra=["Subgroup analyses were performed by region."])
        design = design_article(name=name, method=method, declaration=DECL.replace("VELVET", name),
                                kind="study", role="conditions", extra=[ARMS])
        p = offered(*fixture(origin=origin, design=design,
                             claim=observation.replace("volunteers", "volunteers aged 28 years or older")))
        self.assertEqual(p["identity"]["basis"], "one_declaration")
        self.assertEqual(p["condition"]["excerpt"]["operator"], ">=")
        self.assertEqual(p["population_review"], "unknown")

    def test_overall_cannot_be_supplied_by_another_line_or_paraphrase(self):
        for origin in (
            result_article(extra=[GROUPS, OVERALL]),
            article(A, "VELVET", [GROUPS, RESULT, OVERALL], 3, 3, [2, 4]),
            article(A, "VELVET", [RESULT, GROUPS], 2, 2, [], title="Overall trial results"),
            result_article(text="Overall survival in the VELVET trial was 14 versus 23 months.", extra=[GROUPS]),
            result_article(text="Results: Overall, in the VELVET trial, 14 and 23 adults were randomly assigned.",
                           extra=[GROUPS]),
        ):
            self.abstains(origin=origin, claim="Overall, " + CLAIM)
        origin = result_article(kind="report", extra=[GROUPS])
        origin[3]["candidate"]["text"] = origin[4]["text"] = "Overall, " + RESULT
        self.abstains(origin=origin)

    def test_ambiguous_or_borrowed_observation(self):
        extra = "There were 31 logs."
        origin = article(A, "VELVET", [OVERALL, extra, GROUPS], 2, 2, [3], kind="report")
        self.abstains(origin=origin, claim=CLAIM.replace("23", "31"))
        self.abstains(origin=origin, claim=CLAIM.replace("23", "2031"))  # publication year
        check = origin[3]
        check.update(result_ids=origin[4]["spans"], context_ids=[])
        self.abstains(origin=origin)

    def test_overall_within_subset_or_uncertain(self):
        for change in ("a subgroup of adults", "a subset of adults", "women", "eligible adults",
                       "older adults", "high-risk adults", "adults over 45", "adults attending visits",
                       "adults with complete data", "adults who completed follow-up",
                       "adults from one site", "adults in the upper quartile", "only adults",
                       "per-protocol adults", "possibly adults", "responders", "selected adults"):
            with self.subTest(change=change):
                self.abstains(origin=result_article(text=OVERALL.replace("adults", change), extra=[GROUPS]))
        for context in ("We examined a subgroup.", "We examined subgroups by age in women.",
                        "Subgroup analyses found a benefit.", "We examined subgroups of completers.",
                        "We examined subgroups; these results are for the largest group.",
                        "This analysis was confined to the eastern region.",
                        "Participants with available measurements contributed to this analysis.",
                        "We analyzed a sample of trial participants.",
                        "Participants completing follow-up were analyzed.",
                        "This report concerns the northern region.", "The overall scope was unclear.",
                        "Overall results are for patients with follow-up.",
                        "We analyzed 34 of 120 participants.", "The analysis was limited to returnees.",
                        "The population comprised women.", "We selected participants at two sites."):
            with self.subTest(context=context):
                self.abstains(origin=result_article(text=OVERALL, extra=[GROUPS, context]))
        for title in ("A subgroup analysis", "Outcomes at a single center", "A nested substudy"):
            self.abstains(origin=article(A, "VELVET", [OVERALL, GROUPS], 2, 2, [], title=title))
        for replacement in ("women", "older adults", "adults from a hospital", "adults who responded"):
            self.abstains(origin=result_article(text=OVERALL, extra=[GROUPS]),
                          claim=CLAIM.replace("adults", replacement))

    def test_mixed_populations_and_identity_vetoes_survive_both_exceptions(self):
        for conflict in ("We pooled observations.", "Pooling was prespecified.",
                         "We combined populations.", "The cohorts were merged.", "We used VELVET and FROST.",
                         "A joint analysis was performed.",
                         "In the FROST trial, adults wore labels.", "The VELVET II study was similar.",
                         "A separate trial used this design.", "Previously registered as NCT11111111."):
            with self.subTest(conflict=conflict):
                self.abstains(origin=result_article(text=OVERALL, extra=[GROUPS, conflict]),
                              design=design_article(extra=[ARMS]))
                self.abstains(origin=result_article(text=OVERALL, extra=[GROUPS]),
                              design=design_article(extra=[ARMS, conflict]))
        origin = result_article(text=OVERALL, extra=[GROUPS])
        different = DECL.replace("VELVET", "FROST")
        for other in (design_article(key="55110"),
                      design_article(key="55111", name="FROST", declaration=different),
                      design_article(key="55112", name="FROST", declaration=different.replace("9876", "1234"),
                                     extra=["Registered as NCT98765432."])):
            self.abstains(origin=origin, more=[other])
        self.abstains(origin=origin, claim=CLAIM.replace("adults", "a subgroup of adults"))
        self.abstains(origin=origin, claim=CLAIM.replace("adults", "pooled adults"))

    def test_donor_exception_is_specific_to_separate_arm_comparison(self):
        for text in ("Events were fewer among those with diaries.", "Among those adults, events occurred.",
                     "Events were fewer among those in the older group.",
                     "Events were fewer among those assigned to amber who completed follow-up.",
                     "Events were fewer among those receiving amber with prior training.",
                     "We randomized more among those assigned to amber.",
                     "Events were fewer among those on amber than among those with baseline data.",
                     "We enrolled more adults among those receiving amber.",
                     "Events were fewer among those taking amber in this subgroup.",
                     "Among those receiving amber, more adults were eligible."):
            with self.subTest(text=text):
                self.abstains(design=design_article(extra=[ARMS, text]))
        self.abstains(design=design_article(title=ARMS))
        self.abstains(design=design_article(title="A secondary analysis", extra=[ARMS]))
        self.abstains(origin=result_article(text=OVERALL, extra=[ARMS]))
        self.abstains(design=design_article(extra=[GROUPS]))
        self.abstains(design=design_article(method=METHOD[:-1] + " among those receiving more amber."))

    def test_require_trial_entry_and_exact_bound(self):
        origin = result_article(text=OVERALL, extra=[GROUPS])
        for method in ("We included adults with a baseline index ≤47% in the analysis.",
                       "We did not enroll adults with a baseline index ≤47%.",
                       "We enrolled adults unless their baseline index was ≤47%.",
                       "We included previously randomized adults with a baseline index ≤47%.",
                       "We randomly assigned adults with a baseline index ≤47% for secondary analysis.",
                       "We enrolled adults with a baseline index ≤47% at follow-up.",
                       *(METHOD.replace("≤47%", x) for x in ("<47%", "≥47%", "≤47 years",
                                                              "≤47% or less", "≤47% reduction",
                                                              "≤47%–50%", "≤47% to 52%"))):
            with self.subTest(method=method):
                self.abstains(origin=origin, design=design_article(method=method, extra=[ARMS]))
        self.abstains(origin=origin, design=design_article(extra=[ARMS, METHOD.replace("47", "52")]))

    def test_skipped_lines_can_veto_but_never_supply_scope_or_a_number(self):
        padding = "Additional information " * 80  # longer than the reader's per-line limit
        for key, conflict in ((B, METHOD.replace("47", "52")), (A, "We pooled the results.")):
            s, w = fixture(origin=result_article(text=OVERALL, extra=[GROUPS]))
            sent = request(s, w, 2)
            self.assertIsNotNone(sent)
            s.docs[key]["abstract"] += "\n" + padding + conflict
            self.assertIsNone(request(s, w, 2))
        s, w = fixture(origin=result_article(extra=[GROUPS]))
        s.docs[A]["abstract"] += "\n" + padding + OVERALL
        self.assertIsNone(request(s, w, 2))
        s, w = fixture(origin=result_article(text=OVERALL, extra=[GROUPS]), claim=CLAIM.replace("23", "31"))
        s.docs[A]["abstract"] += "\n" + padding + EXTRA
        self.assertIsNone(request(s, w, 2))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.s, self.w = fixture()
        self.req = request(self.s, self.w, 2)
        # Synthetic parser input only. Never install a verdict in State.
        self.reply = dict(case=self.req[1]["case"], identity="match", field="match",
                          population="match", observation=A+"#a0", attribution=A+"#a0",
                          registration=B+"#a1", enrollment=B+"#a0", analyzed_population=A+"#a0",
                          sentence_phrase="baseline index of 47% or less", method_phrase="baseline index ≤47%")

    def test_only_original_excerpts_no_leading_answers(self):
        system, data, schema = self.req
        self.assertEqual(set(data), {"case", "sentence", "excerpts"})
        self.assertEqual(data["sentence"], CLAIM)
        self.assertEqual(set(data["excerpts"]), {A+"#a0", B+"#a0", B+"#a1"})
        for sid, source in data["excerpts"].items():
            self.assertEqual(source["text"], self.s.spans[sid]["text"])
        for role in ("observation", "registration", "attribution", "analyzed_population", "enrollment"):
            self.assertEqual(set(schema["properties"][role]["enum"]), {*data["excerpts"], "unknown"})
        for hidden in (EXTRA, self.s.question, "unlocated_number", "P1R1", "U1", "one_declaration"):
            self.assertNotIn(hidden, json.dumps(self.req))
        self.assertNotIn("VELVET", system)
        result = validate(self.s, self.w, 2, self.req, self.reply)
        self.assertEqual(result["status"], "review_recorded")
        self.assertEqual(result["admission"], "not_run")
        self.assertEqual(result["pointers"]["enrollment"], B+"#a0")
        self.assertNotIn("candidate", result)

    def test_on_path_caution_is_visible_bound_and_cannot_stand_for_the_population(self):
        origin = article(A, "VELVET", [GROUPS, OVERALL, DECL], 4, 3, [2, 4], role="population")
        s, w = fixture(origin=origin, design=design_article(extra=[ARMS]))
        before = deepcopy((s, w))
        p = offered(s, w)
        self.assertEqual(p["population_sources"], [A+"#a1"])
        self.assertEqual(p["identity"]["basis"], "two_declarations")
        req = request(s, w, 2)
        system, data, _ = req
        self.assertIn("site", system)
        self.assertIn("subgroup", system)
        self.assertEqual(data["excerpts"][A+"#a0"]["text"], GROUPS)
        self.assertEqual(set(data["excerpts"]), {*p["candidate"]["spans"], *p["additions"]})
        self.assertNotIn(ARMS, json.dumps(req))
        reply = dict(self.reply, case=data["case"], observation=A+"#a1", attribution=A+"#a2",
                     analyzed_population=A+"#a1")
        recorded = validate(s, w, 2, req, reply)
        self.assertEqual((recorded["status"], recorded["admission"]), ("review_recorded", "not_run"))
        for change in (dict(population="unknown"), dict(population="conflict"), dict(field="unknown"),
                       dict(identity="unknown"), dict(observation=A+"#a0"), dict(analyzed_population=A+"#a0")):
            self.assertEqual(validate(s, w, 2, req, dict(reply, **change))["status"], "abstain")
        del data["excerpts"][A+"#a0"]
        self.assertEqual(validate(s, w, 2, req, reply)["status"], "abstain")
        self.assertEqual((s, w), before)

    def test_unknown_negative_wrong_role_wrong_quote_all_abstain(self):
        for name in ("identity", "field", "population"):
            for value in ("unknown", "conflict", True, "yes", None):
                reply = dict(self.reply, **{name: value})
                self.assertEqual(validate(self.s, self.w, 2, self.req, reply)["status"], "abstain")
        for changes in (dict(attribution=B+"#a1"), dict(registration=B+"#a0"),
                        dict(enrollment=B+"#a1"), dict(observation=B+"#a2"),
                        dict(analyzed_population=B+"#a0"), dict(observation="unknown"),
                        dict(case="other"), dict(extra=True), dict(method_phrase="≤47%"),
                        dict(sentence_phrase="47% or less"), dict(method_phrase="index ≥47%"),
                        dict(method_phrase="baseline index"), dict(enrollment=None)):
            with self.subTest(changes=changes):
                result = validate(self.s, self.w, 2, self.req, dict(self.reply, **changes))
                self.assertEqual(result["status"], "abstain")
        for malformed in (None, {}, [], "ok", 1):
            self.assertEqual(validate(self.s, self.w, 2, self.req, malformed)["status"], "abstain")

    def test_different_variable_is_a_semantic_question(self):
        # The same unit, direction and number can describe another variable.
        s, w = fixture(design=design_article(method=METHOD.replace("index", "fraction")))
        p = offered(s, w)
        self.assertEqual(p["field_review"], "unknown")
        req = request(s, w, 2)
        reply = dict(self.reply, case=req[1]["case"], field="conflict",
                     method_phrase="baseline fraction ≤47%")
        result = validate(s, w, 2, req, reply)
        self.assertEqual(result["status"], "abstain")
        self.assertEqual(result["judgments"]["field"], "conflict")

    def test_separate_attribution_cannot_substitute_for_an_observation(self):
        a = article(A, "VELVET", ["We conducted the VELVET trial.", "Results: Adults had 14 or 23 events."],
                    2, 3, [2])
        s, w = fixture(origin=a)
        req = request(s, w, 2)
        reply = dict(self.reply, case=req[1]["case"], observation=A+"#a1", analyzed_population=A+"#a1")
        self.assertEqual(validate(s, w, 2, req, reply)["status"], "review_recorded")
        for field in ("observation", "analyzed_population"):
            self.assertEqual(validate(s, w, 2, req, dict(reply, **{field: A+"#a0"}))["status"], "abstain")

    def test_request_or_input_drift(self):
        changed = deepcopy(self.req)
        changed[1]["excerpts"][B+"#a0"]["text"] = "Copied from somewhere else."
        self.assertEqual(validate(self.s, self.w, 2, changed, self.reply)["status"], "abstain")
        self.assertEqual(validate(self.s, self.w, 1, self.req, self.reply)["status"], "abstain")
        self.w["candidate"][1]["text"] = CLAIM.replace("index", "score")
        updated = request(self.s, self.w, 2)
        self.assertNotEqual(updated[1]["case"], self.req[1]["case"])
        for sent in (self.req, updated):
            self.assertEqual(validate(self.s, self.w, 2, sent, self.reply)["status"], "abstain")
        event(self.s, A, "study_check")["accepted"] = False
        self.assertIsNone(request(self.s, self.w, 2))

    def test_pure_deterministic_and_detached(self):
        before = deepcopy((self.s, self.w, self.req, self.reply))
        fail = AssertionError("Unexpected side effect")
        with (patch("builtins.open", side_effect=fail),
              patch("socket.socket", side_effect=fail),
              patch("medharness.llm.LLM.chat", side_effect=fail),
              patch.object(State, "log", side_effect=fail),
              patch.object(protocol, "admit", side_effect=fail)):
            a = propose(self.s, self.w)
            self.assertEqual(a, propose(self.s, self.w))
            sent = request(self.s, self.w, 2)
            self.assertEqual(self.req, sent)
            decision = validate(self.s, self.w, 2, sent, self.reply)
            decision["pointers"].clear()
            sent[1]["excerpts"].clear()
            a["proposals"][0]["candidate"]["spans"].clear()
            a["proposals"][0]["uses"].clear()
            self.assertEqual((self.s, self.w, self.req, self.reply), before)

    def test_ignores_question_delivery_and_late_checks(self):
        # Six-field view and upstream prefix must suffice even on a post-delivery State.
        class Forbidden:
            def __getattribute__(self, key):
                raise AssertionError(key)

        restricted = SimpleNamespace(spans=self.s.spans, docs=self.s.docs,
                                     events=self.s.events + [Forbidden()])
        summary = dict(self.w, admitted=Forbidden(), final_indices=Forbidden(),
                       status=Forbidden(), kept=Forbidden(), reason=Forbidden())
        self.assertEqual(self.req, request(restricted, summary, 2))
        self.assertEqual(propose(self.s, self.w), propose(restricted, summary))

    def test_bounds_and_invalid_inputs(self):
        for w in (None, {}, dict(self.w, uses="U1"), dict(self.w, candidate=[]),
                  dict(self.w, original=self.w["original"] * 30),
                  dict(self.w, candidate=self.w["candidate"] * 6,
                       uses=self.w["uses"] * 6, flags=self.w["flags"] * 6)):
            self.assertEqual(propose(self.s, w)["status"], "invalid_input")
            self.assertIsNone(request(self.s, w, 2))
        self.assertIsNone(request(None, self.w, 2))
        self.assertIsNone(request(self.s, self.w, 2.0))


if __name__ == "__main__":
    unittest.main()
