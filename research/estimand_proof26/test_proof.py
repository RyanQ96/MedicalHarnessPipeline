"""Fictional in-memory records only. No reader, verifier or Writer execution."""
from copy import deepcopy
import sys
from types import ModuleType, SimpleNamespace
import unittest

_stub = ModuleType("tantivy")
sys.modules.setdefault("tantivy", _stub)
try:
    from medharness import study_binding as sb
    from medharness.pipeline import Harness
    from research.context_witness26.test_context import project
    from research.estimand_proof26 import prepare
finally:
    if sys.modules.get("tantivy") is _stub:
        sys.modules.pop("tantivy")


METHOD = "The analysis set was the per-protocol population."
DESIGN = "We randomly assigned sensors to amber or slate."
SOURCE = "The first sensor failure had HR 0.72 (95% CI 0.54–0.96)."
CARD = "In the per-protocol population, the first sensor failure had HR 0.72 (95% CI 0.54 to 0.96)."
CLAIM = "The sensor failure had HR 0.72 (95% confidence interval, 0.54 to 0.96)."
REG = "Trial registration: NCT00000000."


def article(s, key, title, body, raw):
    doc = s.docs[key] = dict(key=key, pmid=key, title=title, year=None, abstract="\n".join(body))
    lines, left = [], 7200
    for sp in Harness.spans_of(None, doc):
        if len(sp["text"]) <= min(left, 1600):
            lines.append(sp)
            left -= len(sp["text"])
            s.spans[sp["id"]] = sp
    node = sb.graph(lines, raw)
    read = dict(stage="report_read", key=key, sources=node["sources"][:], error=None)
    return read, dict(stage="study_map", error=None, **node)


def example(kind="P", *, second=False, name="GROVE", registration="", extra="", method=METHOD,
            source=SOURCE, card=CARD, claim=CLAIM):
    s = SimpleNamespace(docs={}, spans={}, events=[])
    papers = []
    if second:
        before, earlier = article(s, "prior", "Other sensors", [DESIGN], {})
        papers.append("prior")
        s.events.append(before)
        if kind == "U":
            s.events.append(earlier)
    if kind == "U":
        papers.append("main")
        s.events.append(dict(stage="scope_selection", papers=papers[:]))
    first = dict(text=DESIGN, result=[4], context=[])
    target = dict(text=card, result=[3], context=[4, 2])
    raw = dict(name=name, identity=1 if name else 0, population=2,
               findings=([first] if second else []) + [target])
    read, node = article(s, "main", f"The {name} trial" if name else "Sensor monitoring",
                         [method, source, DESIGN, registration, extra], raw)
    s.events.append(read)
    row = dict(text=card, spans=["main#a1", "main#a2", "main#a0"])
    check = dict(key="main", accepted=True, flags=[], error=None, result_ids=row["spans"][:1],
                 response=dict(supported=True, reason=""), candidate=deepcopy(row))
    if kind == "report":
        # The report proposal need not appear in the later map.
        node["findings"] = []
        s.events.append(dict(check, stage="report_check", context_ids=row["spans"][1:]))
    if second and kind != "U":
        s.events.append(earlier)
    s.events.append(node)
    if kind != "report":
        cid = ("P2R2" if second else "P1R1") if kind == "P" else ("U1R1" if second else "U0R0")
        s.events.append(dict(stage="study_pick", selected=[cid], error=None))
        s.events.append(dict(check, stage="study_check", candidate_id=cid, repair=False))
    s.events.extend([dict(stage="scope_review"), dict(stage="scope_pool", new_reports=papers)])
    return s, project(s, [row], [dict(text=claim, uses=["U1"])])


def event(s, stage):
    return next(e for e in s.events if e["stage"] == stage)


class Proof(unittest.TestCase):
    def proof(self, s, w):
        out = prepare(s, w)
        self.assertEqual(out["status"], "ready", out)
        return out["positions"][0]["proof"]

    def closed(self, s, w):
        out = prepare(s, w)
        self.assertEqual(out["status"], "abstain", out)
        self.assertIn("reason", out["positions"][0])

    def test_direct_registration_unquoted_not_an_identity(self):
        for reg in ("This trial was registered at ClinicalTrials.gov, identifier NCT00000000.",
                    "This study is registered with ClinicalTrials.gov, number NCT00000000.",
                    "(ClinicalTrials.gov registry: NCT00000000)."):
            for origin in ("P", "U"):
                s, w = example(origin, name="", registration=reg)
                proof = self.proof(s, w)
                self.assertEqual(proof["identity"], "unknown")
                self.assertNotIn("NCT", str(proof))
                self.assertEqual([r["id"] for r in proof["result"] + proof["context"]],
                                 w["candidate"][0]["spans"])

    def test_indirect_negated_and_wrong_registry(self):
        for reg in ("That trial was registered with ClinicalTrials.gov, number NCT00000000.",
                    "This trial was not registered at ClinicalTrials.gov, number NCT00000000.",
                    "This study is registered with ClinicalTrials.gov, number ISRCTN00000000.",
                    "This study is registered with ClinicalTrials.gov, number NCT00000000, in error.",
                    "This study is registered with ClinicalTrials.gov, number NCT00000000 or NCT00000001.",
                    "ClinicalTrials.gov registry: ISRCTN00000000."):
            self.closed(*example("U", name="", registration=reg))

    def test_selected_addresses_and_ordered_roles(self):
        for kind, second, cid in (("P", False, "P1R1"), ("P", True, "P2R2"),
                                  ("U", False, "U0R0"), ("U", True, "U1R1")):
            with self.subTest(cid=cid):
                s, w = example(kind, second=second)
                proof = self.proof(s, w)
                self.assertEqual((proof["stage"], proof["candidate_id"]), ("study_check", cid))
                self.assertEqual(s.events[proof["pick_event"]-1]["selected"], [cid])
                self.assertEqual(s.events[proof["check_event"]-1]["candidate_id"], cid)
                self.assertEqual([sp["text"] for sp in proof["result"]], [SOURCE])
                self.assertEqual([sp["text"] for sp in proof["context"]], [DESIGN, METHOD])
                self.assertNotIn("per-protocol", proof["result"][0]["text"])
                self.assertEqual(proof["effect_id"], "main#a1")
                self.assertEqual(proof["identity"], "named_map")

    def test_both_passes_and_writer_aliases_are_independent(self):
        s, w = example("U", second=True)
        other = "The alarm rate had RR 1.26 (95% CI 1.12 to 1.43)."
        raw = dict(name="MIST", identity=1, findings=[dict(text=other, result=[2], context=[])])
        read, node = article(s, "prior", "The MIST study", [other], raw)
        row = dict(text=other, spans=["prior#a0"])
        s.events[:2] = [read, node, dict(stage="study_pick", error=None, selected=["P1R1"]),
                        dict(stage="study_check", key="prior", candidate_id="P1R1", repair=False,
                             candidate=deepcopy(row), result_ids=["prior#a0"], accepted=True,
                             error=None, flags=[], response=dict(supported=True, reason=""))]
        event(s, "scope_selection").update(before=["prior"], added=["main"])
        w = project(s, [row, *w["original"]], [dict(text=CLAIM, uses=["U2"]),
                                             dict(text=other, uses=["U1"])])
        a, b = prepare(s, w)["positions"]
        self.assertEqual([x["proof"]["candidate_id"] for x in (a, b)], ["U1R1", "P1R1"])
        self.assertEqual([x["proof"]["report"] for x in (a, b)], ["main", "prior"])
        event(s, "scope_selection")["added"] = ["prior"]
        a, b = prepare(s, w)["positions"]
        self.assertNotIn("proof", a)
        self.assertIn("proof", b)

    def test_shifted_or_relabelled_even_with_matching_pick(self):
        for kind, wrong in (("P", ["P1R0", "P0R1", "P01R1", "P2R1", "U0R0"]),
                            ("U", ["U1R0", "U0R1", "U0R00", "P1R1", "policy-0", "U0R0x"])):
            for cid in wrong:
                with self.subTest(cid=cid):
                    s, w = example(kind)
                    event(s, "study_pick")["selected"] = [cid]
                    event(s, "study_check")["candidate_id"] = cid
                    self.closed(s, w)
        s, w = example("U", second=True)
        event(s, "study_pick")["selected"] = ["U1R0"]
        event(s, "study_check")["candidate_id"] = "U1R0"
        self.closed(s, w)  # an existing, different finding

    def test_selection_is_required_and_unique(self):
        for change in (
            lambda s: s.events.remove(event(s, "study_pick")),
            lambda s: s.events.remove(event(s, "scope_selection")),
            lambda s: s.events.remove(event(s, "scope_pool")),
            lambda s: event(s, "scope_pool")["new_reports"].append("bogus"),
            lambda s: event(s, "scope_selection")["papers"].insert(0, "bogus"),
            lambda s: event(s, "study_pick").update(error="failed"),
            lambda s: event(s, "study_pick").update(selected=[]),
            lambda s: event(s, "study_pick")["selected"].append("U0R0"),
            lambda s: event(s, "study_pick")["selected"].append("U0R7"),
            lambda s: s.events.insert(-2, deepcopy(event(s, "study_pick"))),
            lambda s: s.events.insert(-2, deepcopy(event(s, "study_check"))),
            lambda s: s.events.insert(-2, dict(stage="study_repair", candidate_id="U0R0")),
            lambda s: s.events.append(s.events.pop(s.events.index(event(s, "study_check")))),
        ):
            s, w = example("U")
            change(s)
            self.closed(s, w)

    def test_prior_representation_and_scope_boundary(self):
        s, w = example("U")
        design = dict(stage="report_check", key="main", error=None, accepted=True, flags=[],
                      candidate=dict(text=DESIGN, spans=["main#a2"]), result_ids=["main#a2"],
                      context_ids=[], response=dict(supported=True, reason=""))
        s.events.insert(2, design)
        self.proof(s, w)  # Freshly read even though its reader already accepted a different row.
        selection = s.events.pop(0)
        s.events.insert(2, selection)
        self.closed(s, w)  # Read and map straddle the boundary.
        s.events.insert(3, s.events.pop(2))
        self.closed(s, w)  # A prior and already represented paper cannot be picked again.
        s.events.remove(design)
        self.proof(s, w)  # Prior, but unrepresented.
        selection["papers"].append("invented")
        event(s, "scope_pool")["new_reports"].append("invented")
        self.closed(s, w)

    def test_ordered_batch_and_unselected_extra(self):
        s, w = example("P", second=True)
        sibling = dict(event(s, "study_check"), candidate_id="P2R1", result_ids=["main#a2"],
                       candidate=dict(text=DESIGN, spans=["main#a2"]))
        s.events.insert(-2, sibling)
        self.closed(s, w)
        ids = event(s, "study_pick")["selected"]
        ids.append("P2R1")
        self.proof(s, w)
        ids.reverse()
        self.closed(s, w)

    def test_direction_pointers_are_replayed(self):
        source = "The sensor failure HR for amber versus slate was 0.72 (95% CI 0.54 to 0.96)."
        card = "The sensor failure HR was 0.72 (95% CI 0.54 to 0.96), with slate as the reference."
        s, w = example(source=source, card=card)
        check = event(s, "study_check")
        check.update(orientation="match", orientation_span="main#a1")
        check["response"].update(source_id="S1", claim_id="C1", same_observation=True,
                                 source_numerator="S1@26", source_reference="S1@39",
                                 claim_reference="C1@59")
        self.proof(s, w)
        check["orientation_span"] = "main#a0"
        self.closed(s, w)
        check["orientation_span"] = "main#a1"
        check["response"]["source_reference"] = "S1@26"
        self.closed(s, w)

    def test_even_reprojected_extra_cannot_extend_witness(self):
        s, w = example()
        row, = w["original"]
        row["spans"].append("main#t")
        event(s, "study_check")["candidate"] = deepcopy(row)
        self.closed(s, project(s, [row], [dict(text=CLAIM, uses=["U1"])]))

    def test_no_alias_or_alternative_proof(self):
        for stage, edits in (
            ("report_read", [dict(error="failed"), dict(sources=["main#a1"])]),
            ("study_map", [dict(name="OTHER"), dict(edges={}), dict(aliases=["main#a0"])]),
            ("study_check", [dict(accepted=1), dict(repair=0), dict(repair=True), dict(key="prior"),
                             dict(error="failed"), dict(flags=["bad"]), dict(result_ids=["main#a0"]),
                             dict(context_ids=["main#a2", "main#a0"]), dict(orientation="match"),
                             dict(response=dict(supported=True, reason="", source_id="fake")),
                             dict(response=dict(supported=False, reason=""))]),
            ("report_check", [dict(context_ids=[]), dict(candidate_id="U0R0"), dict(repair=False),
                              dict(orientation_span="main#a1"), dict(result_ids=["main#a0"])]),
        ):
            for change in edits:
                with self.subTest(stage=stage, change=change):
                    s, w = example("report" if stage == "report_check" else "P")
                    event(s, stage).update(change)
                    self.closed(s, w)

    def test_anonymous_local_only(self):
        for kind in ("report", "P", "U"):
            for reg in (REG, REG + " More details.",
                        "(Funded by Pine Foundation; ClinicalTrials.gov number, NCT00000000.)"):
                s, w = example(kind, name="", registration=reg)
                proof = self.proof(s, w)
                self.assertEqual(proof["identity"], "unknown")
                self.assertNotIn("NCT", str(proof))
                self.assertNotIn("main#a3", str(proof))
                if kind == "report":
                    self.assertEqual(proof["stage"], "report_check")
                    self.assertNotIn("candidate_id", proof)
                    self.assertLess(proof["check_event"], proof["map_event"])

    def test_anonymous_refusals_including_outside_window(self):
        for reg in ("", "NCT00000000.", "Other work cited NCT00000000.",
                    REG[:-1] + " or an earlier record.",
                    "Trial registration: ClinicalTrials.gov identifier: ISRCTN00000000."):
            self.closed(*example(name="", registration=reg))
        for extra in (REG, "Trial registration: NCT11111111.", "Data from two trials were pooled.",
                      "Another trial tested amber.", "Results of the SKY trial.",
                      "Study A and Study B were compared.", "This was a meta-analysis."):
            self.closed(*example(name="", registration=REG, extra="x" * 1700 + " " + extra))
        self.closed(*example(name="", registration=REG, claim="In the MIST trial, " + CLAIM))
        self.closed(*example(name="", registration=REG, method="Results across multiple studies."))
        self.closed(*example(extra="Both trials measured sensor drift."))
        s, w = example(name="", registration=REG)
        s.docs["main"]["passages"] = {"piece": dict(text="An earlier record cited NCT11111111.")}
        self.closed(s, w)

    def test_replay_window_and_graph_even_when_uncited(self):
        for change in (
            lambda s: s.spans["main#a3"].update(text="Registration drift."),
            lambda s: event(s, "study_map")["registrations"].clear(),
            lambda s: event(s, "study_map")["findings"][0].update(bindings={}),
            lambda s: event(s, "study_map")["findings"][0]["context"].reverse(),
            lambda s: s.events.insert(-2, deepcopy(event(s, "study_map"))),
            lambda s: s.events.remove(event(s, "study_map")),
            lambda s: s.events.insert(0, deepcopy(event(s, "report_read"))),
        ):
            s, w = example(name="", registration=REG)
            change(s)
            self.closed(s, w)

    def test_observation_must_be_identical_unique_and_in_result(self):
        for change in ("HR", "0.72", "95%", "0.54", "0.96"):
            self.closed(*example(claim=CLAIM.replace(change, "RR" if change == "HR" else "0.73")))
        self.closed(*example(card=CARD.replace("HR", "RR")))
        self.closed(*example(method=SOURCE))
        self.closed(*example(claim=CLAIM.replace("HR", "HR 0.88, mean")))
        self.closed(*example(source=SOURCE.replace("HR", "HR 0.88, mean")))
        malformed = "The sensor failure had HR 0.72 (95% CI unavailable)."
        self.closed(*example(source=malformed, card=malformed, claim=malformed))
        # Even a flag-free native witness may locate a point ratio only in context.
        s, w = example(source="The sensor failures were counted.", method="Sensor failure had HR 0.72.",
                       card="Sensor failure had HR 0.72.", claim="Sensor failure had HR 0.72.")
        self.assertEqual(prepare(s, w)["positions"][0]["reason"], "effect only in context")

    def test_complete_inventory_and_detachment(self):
        s, w = example(second=True)
        row, = w["original"]
        other = dict(text=DESIGN, spans=["prior#a0"])
        excluded = dict(text="Two reports.", spans=[row["spans"][0], "prior#a0"])
        w = project(s, [excluded, row, other], [dict(text=CLAIM, uses=["U1"]),
                    dict(text=CLAIM, uses=["U2", "U1"]), dict(text=DESIGN, uses=["U2"])])
        w["first_draft"] = deepcopy(w["candidate"])
        w["first_draft"][0]["text"] = CARD
        w.update(admitted=[], final_indices=[2])
        s.events.append(dict(stage="study_check", error="late"))
        saved = deepcopy((s, w))
        out = prepare(s, w)
        self.assertEqual([p["position"] for p in out["positions"]], [1, 2, 3])
        a, b, c = out["positions"]
        self.assertEqual(a["proof"]["original_position"], 2)
        self.assertEqual(a["first_draft"]["text"], CARD)
        self.assertEqual(b["reason"], "multiple cards")
        self.assertNotIn("proof", c)
        a["proof"]["context"].clear()
        a["candidate"]["spans"].clear()
        self.assertEqual((s, w), saved)

    def test_projection_drift_invalidates_all(self):
        for change in (
            lambda w: w["aliases"].update(S1="fake"),
            lambda w: w["aliases"].update(S99="main#t"),
            lambda w: w["candidate"][0]["spans"].reverse(),
            lambda w: w["first_draft"][0]["spans"].reverse(),
            lambda w: w["original"][0]["spans"].append("main#t"),
            lambda w: w.update(excluded_positions=[True]),
            lambda w: w.update(flags=[["unlocated_number"]]),
            lambda w: w.update(uses=[["U1", "U1"]]),
        ):
            s, w = example()
            w["first_draft"] = deepcopy(w["candidate"])
            change(w)
            self.assertEqual(prepare(s, w)["status"], "invalid_input")
