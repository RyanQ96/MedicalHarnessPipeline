"""Entirely invented reports, writer rows and structured selections. No model or files."""
import json
import unittest
from copy import deepcopy
from types import SimpleNamespace

from medharness import _writer_contract as p, comparison_completion, full_writer
from research.relation_slots26 import adapter


SUMMARY = "Across the experiments, glow tended to be lower with lamp than with sham."
ATOMS = [("The amber group had lower glow.", [1]), ("Glow fell in blue.", [3])]
KEEP = dict(position="none", relation="abstain", complete=False, independent=False,
            comparable=False, sides=[])


def studies(count=2):
    state = SimpleNamespace(question="Compare lamp and sham for glow across experiments.",
                            answer=[], docs={}, spans={}, events=[])
    for n in range(count):
        key = str(n + 1)
        group = ("amber", "blue", "coral", "dune", "elm", "fern", "gray", "haze")[n]
        lines = [f"The {group} experiment assigned {group} tiles to lamp or sham for six days.",
                 f"Day six mean glow was {n+1} under lamp versus {n+8} under sham.",
                 f"Day six mean width was {n+4} under lamp versus {n+5} under sham.",
                 "Outside the payload, the maximum brightness was 88."]
        state.docs[key] = dict(key=key, pmid=key, title=f"The {group} experiment", year=2000,
                               abstract=" ".join(lines), pub_types=[])
        paths = [f"{key}#a{i}" for i in range(len(lines))]
        for sid, text in zip(paths, lines):
            state.spans[sid] = dict(key=key, id=sid, view="abstract", section="Abstract", text=text)
        method, glow, width, hidden = paths
        # Context is present only via a different card, never by a report-wide union.
        state.answer.extend([dict(text=f"Glow was lower for {group} tiles.", spans=[glow]),
                             dict(text=f"Width was lower for {group} tiles.", spans=[width, method])])
        findings = [dict(result=[s], context=[method, hidden], text="PRIVATE MAP PROSE")
                    for s in (glow, width)]
        state.events.append(dict(stage="study_map", key=key, sources=paths, name=group,
                                 edges=dict(intervention=[method]), registrations={}, findings=findings))
    return state


def native(state, specification=None):
    payload, aliases, _ = full_writer.project(state)
    spec = specification or [(SUMMARY, [1]), *ATOMS]
    uses = [[f"U{n}" for n in ids] for _, ids in spec]
    first = full_writer.expand(payload, dict(sentences=[dict(uses=u, text="First pass.") for u in uses]))
    rows = comparison_completion.apply(first, {f"sentence{i}": text for i, (text, _) in enumerate(spec, 1)})
    return state, payload, aliases, uses, rows


def alias(args, key, index):
    return next(s for s, sid in args[2].items() if sid == f"{key}#a{index}")


def selection(args, keys="12", pos="P1"):
    slots = adapter.offer(*args).data["slots"]
    sides = []
    for key in keys:
        r, m = alias(args, key, 1), alias(args, key, 0)
        label = next(k for k, o in slots.items() if r in o["results"])
        origin = next(iter(slots[label]["positions"]), "card_only")
        sides.append(dict(slot=label, origin=origin, basis="named_study", results=[r], study=m,
                          population=m, intervention=m,
                          comparator=m, endpoint=r, timing=r, direction="lower", fit="matched",
                          significance="unreported", inference="estimate_only", uncertainty="preserved"))
    return dict(position=pos, relation="shared_lower", complete=True, independent=True,
                comparable=True, sides=sides)


def check(args, reply):
    return adapter.validate(*args, adapter.offer(*args).wire, reply)


class RelationTests(unittest.TestCase):
    def test_paraphrase_two_trials_and_native_wire(self):
        args = native(studies())
        before = deepcopy(args)
        request = adapter.offer(*args)
        self.assertNotIn(SUMMARY, [c["text"] for c in args[1]["cards"]])
        self.assertEqual(request.wire, p.wire("local", *request))
        wire = json.loads(request.wire)
        self.assertEqual((wire["model"], wire["temperature"], wire["seed"], wire["reasoning_effort"]),
                         (p.GPT, 0, 0, "low"))
        self.assertEqual(json.loads(wire["messages"][1]["content"]), request.data)
        self.assertEqual(wire["response_format"]["json_schema"]["schema"], request.schema)
        self.assertNotIn(b"Outside the payload", request.wire)
        self.assertNotIn(b"PRIVATE MAP PROSE", request.wire)
        out = check(args, selection(args))
        self.assertEqual(out["status"], "proposed")
        self.assertEqual(out["requires"], ["static", "local", "whole"])
        self.assertEqual(out["added"], [alias(args, 1, 0), alias(args, 2, 1), alias(args, 2, 0)])
        self.assertEqual(out["rows"][0], dict(text=SUMMARY, source_ids=args[-1][0]["source_ids"] + out["added"]))
        self.assertEqual(out["rows"][1:], args[-1][1:])
        self.assertEqual(before, args)
        # The native verifier can reject the proposed relation. No prior checks are reused.
        calls = []

        def ask(tag, system, data, schema):
            calls.append(tag)
            if tag == "local":
                self.assertEqual(set(data["cases"][-1]["excerpts"]), set(out["rows"][0]["source_ids"]))
                return dict(sentences=[dict(index=c["index"], supported=True, defect="") for c in data["cases"]])
            return dict(reject=[1], residual_safe=True, defect="synthetic")

        result = p.admit(args[1]["sources"], out["rows"], args[0].question, ask)
        self.assertEqual(calls, ["local", "whole"])
        self.assertEqual(result["final_indices"], [2, 3])

    def test_three_studies_middle_position_many_endpoints_and_unrelated_rows(self):
        state = studies(4)
        state.events[3]["findings"] = []
        spec = [ATOMS[0], ("Width was also measured.", [2]), (SUMMARY, [3]), ATOMS[1],
                ("Coral tiles glowed less.", [5]), ("A separate experiment measured width.", [8])]
        args = native(state, spec)
        slots = adapter.offer(*args).data["slots"]
        self.assertEqual(sum(o["report"] == "1" for o in slots.values()), 2)
        out = check(args, selection(args, "123", "P3"))
        self.assertEqual(out["position"], 3)
        self.assertEqual(set(out["rows"][2]["source_ids"]),
                         {alias(args, k, j) for k in "123" for j in (0, 1)})
        self.assertEqual([r["text"] for r in out["rows"]], [text for text, _ in spec])

    def test_embedded_contrasts_and_significance(self):
        state = studies()
        key = "2#a1"
        state.spans[key]["text"] = "Glow was higher on lamp than sham at day six, a nonsignificant finding."
        state.spans["1#a1"]["text"] += " This difference was significant."
        args = native(state, [("Glow was lower with lamp in amber but higher in blue.", [1]), ATOMS[1]])
        reply = selection(args)
        reply["sides"][1]["direction"] = "higher"
        self.assertEqual(check(args, reply)["status"], "no_op")
        reply["relation"] = "opposite_directions"
        self.assertEqual(check(args, reply)["status"], "proposed")
        args = native(state, [("Only amber showed a significant effect on glow.", [1, 3])])
        reply = selection(args)
        reply["relation"] = "significance_contrast"
        for side, sig in zip(reply["sides"], ("significant", "nonsignificant")):
            side.update(significance=sig, inference=sig)
        reply["sides"][1]["direction"] = "higher"
        self.assertEqual(check(args, reply)["added"], [alias(args, 1, 0), alias(args, 2, 0)])
        reply["sides"][1].update(inference="significant")
        self.assertEqual(check(args, reply)["status"], "no_op")

    def test_absence_of_significance_is_not_direction(self):
        state = studies()
        for k in "12":
            state.spans[f"{k}#a1"]["text"] = "Lamp versus sham glow at day six was not significantly different."
        args = native(state, [("Neither test found a significant glow difference.", [1, 3])])
        reply = selection(args)
        for side in reply["sides"]:
            side.update(significance="nonsignificant", inference="nonsignificant", direction="unreported")
        self.assertEqual(check(args, reply)["status"], "no_op")
        reply["relation"] = "shared_nonsignificance"
        self.assertEqual(check(args, reply)["status"], "proposed")

    def test_question_link_reaches_unused_card_only_for_its_request(self):
        state = studies()
        spec = [(SUMMARY, [1])]
        self.assertIsNone(adapter.offer(*native(state, spec)))
        state.events.append(dict(stage="report_links", sources=state.events[1]["sources"],
                                 links=[dict(request="glow", result=2, treatment=1, population=1)]))
        args = native(state, spec)
        self.assertEqual(check(args, selection(args))["status"], "proposed")
        state.question = "What are the width measurements?"
        self.assertIsNone(adapter.offer(*native(state, spec)))

    def test_context_outside_payload_and_unrelated_same_paper_line(self):
        state = studies()
        state.events[1]["findings"][0]["context"] = ["2#a3"]
        args = native(state, [*ATOMS, ("Width was lower.", [4])])
        reply = selection(args)
        slot = adapter.offer(*args).data["slots"][reply["sides"][1]["slot"]]
        self.assertEqual(slot["context"], [])
        self.assertEqual(check(args, reply)["status"], "no_op")

    def test_independent_rows_and_pooled_observation_abstain(self):
        state = studies()
        args = native(state, ATOMS)
        self.assertEqual(check(args, KEEP), dict(status="no_op", reason="abstain", rows=args[-1], added=[]))
        pooled = native(state, [("The pooled glow was lower.", [1]), *ATOMS])
        self.assertEqual(check(pooled, KEEP)["status"], "no_op")
        state.docs["1"]["pub_types"] = ["Meta-Analysis"]
        self.assertIsNone(adapter.offer(*native(state)))
        self.assertIsNone(adapter.offer(*native(studies(1), [("Glow was lower.", [1]), ("Width fell.", [2])])))

    def test_study_conflicts_even_across_distinct_reports(self):
        for field in ("doi", "pmcid", "name", "registrations"):
            state = studies()
            for k, node in state.docs.items():
                if field in ("doi", "pmcid"):
                    node[field] = "same"
                elif field == "name":
                    state.events[int(k)-1]["name"] = "Tile-A" if k == "1" else "tile a"
                else:
                    state.events[int(k)-1]["registrations"] = {"NCT00000001": [k + "#a3"]}
            with self.subTest(field=field):
                self.assertIsNone(adapter.offer(*native(state)))
        state = studies(3)
        state.events[2]["name"] = state.events[1]["name"]
        args = native(state, [(SUMMARY, [1]), *ATOMS, ("Coral tiles glowed less.", [5])])
        self.assertEqual(check(args, selection(args, "123"))["status"], "no_op")
        self.assertEqual(check(args, selection(args))["status"], "proposed")

    def test_dual_roles_and_bad_edges(self):
        for mutation in ("context", "role", "mixed", "duplicate", "error"):
            state = studies()
            node = state.events[0]
            if mutation == "context":
                node["findings"][1]["context"].append("1#a1")
            elif mutation == "role":
                node["edges"]["identity"] = ["1#a1"]
            elif mutation == "mixed":
                node["findings"][0]["context"].append("2#a0")
            elif mutation == "duplicate":
                state.events.append(node)
            else:
                node["error"] = "failed map"
            with self.subTest(mutation=mutation):
                self.assertIsNone(adapter.offer(*native(state)))

    def test_malformed_and_incomplete_selections(self):
        args = native(studies())
        good = selection(args)
        a, b = good["sides"]
        for change in (dict(position="P42"), dict(position=1), dict(position="none"), dict(complete=1),
                       dict(complete=False), dict(comparable=False), dict(independent=False),
                       dict(text="New text."), dict(sides=[a]), dict(sides=[b, b]), dict(sides=[None, b])):
            with self.subTest(change=change):
                self.assertEqual(check(args, dict(good, **change))["status"], "no_op")
        for change in (dict(estimate=42), dict(study="S999"), dict(population=a["study"]),
                       dict(comparator="unknown"), dict(endpoint="unknown"), dict(timing="unknown"),
                       dict(origin="P1"), dict(origin="card_only"), dict(basis="overlap"),
                       dict(basis="unclear"), dict(basis="registration"),
                       dict(results=[]), dict(results=[b["study"]]), dict(results=a["results"]),
                       dict(results=b["results"] * 2), dict(slot=a["slot"]), dict(fit="wrong_endpoint"),
                       dict(fit="wrong_arms"), dict(fit="pooled"), dict(uncertainty="lost"),
                       dict(direction="unclear"), dict(inference="overstated"), dict(inference="significant")):
            with self.subTest(change=change):
                out = check(args, dict(good, sides=[a, dict(b, **change)]))
                self.assertEqual(out["status"], "no_op")
                self.assertEqual(out["rows"], args[-1])

    def test_drift_prior_votes_and_unlocated_numbers(self):
        args = native(studies())
        raw = adapter.offer(*args).wire
        reply = selection(args)
        args[0].events.extend([dict(stage="study_check", accepted=True, flags=["secret"]),
                               dict(stage="scope_pool"), dict(stage="study_map", key="1"),
                               dict(stage="full_writer", final_indices=[2])])
        self.assertEqual(adapter.offer(*args).wire, raw)
        self.assertEqual(adapter.validate(*args, raw + b" ", reply)["status"], "no_op")
        for i in range(1, len(args)):
            altered = deepcopy(args)
            altered[i].clear()
            self.assertIsNone(adapter.offer(*altered))
        args[-1][0]["text"] = "Glow was lower in 9 settings."
        self.assertNotIn("P1", adapter.offer(*args).data["choices"])
        self.assertEqual(adapter.validate(*args, raw, reply)["status"], "no_op")

    def test_separate_one_sided_summary_card_and_no_registry_or_map_names(self):
        state = studies()
        for e in state.events:
            e["name"] = ""
        sid = "1#a4"
        state.spans[sid] = dict(state.spans["1#a1"], id=sid, text="The lamp group had lower day six glow.")
        state.events[0]["sources"].append(sid)
        state.events[0]["findings"].append(dict(result=[sid], context=["1#a0"]))
        state.answer.append(dict(text="Lower glow was seen with lamp.", spans=[sid]))
        args = native(state, [(SUMMARY, [5]), *ATOMS])
        reply = selection(args)
        self.assertEqual(check(args, reply)["status"], "no_op")  # other result from that report
        r = alias(args, 1, 4)
        slots = adapter.offer(*args).data["slots"]
        label = next(k for k, o in slots.items() if r in o["results"])
        reply["sides"][0].update(slot=label, origin="P1", results=[r], endpoint=r, timing=r)
        for side in reply["sides"]:
            side["basis"] = "recruitment"
        out = check(args, reply)
        self.assertEqual(out["status"], "proposed")
        self.assertNotIn(alias(args, 1, 1), out["added"])

    def test_context_only_anchor_and_multiline_result(self):
        state = studies()
        state.answer.append(dict(text="Design details for amber tiles.", spans=["1#a0"]))
        # A split observation can need two result lines, in addition to a methods line.
        sid = "2#a4"
        state.spans[sid] = dict(state.spans["2#a1"], id=sid, text="The glow interval included zero.")
        state.events[1]["sources"].append(sid)
        state.events[1]["findings"][0]["result"].append(sid)
        state.answer[2]["spans"].append(sid)
        args = native(state, [(SUMMARY, [5]), *ATOMS])
        reply = selection(args)
        extra = alias(args, 2, 4)
        reply["sides"][1]["results"].append(extra)
        out = check(args, reply)
        self.assertEqual(out["added"], [alias(args, 1, 1), alias(args, 2, 1), extra, alias(args, 2, 0)])
        reply["sides"][0].update(study=alias(args, 1, 1), intervention=alias(args, 1, 1),
                                 population=alias(args, 1, 1), comparator=alias(args, 1, 1))
        self.assertEqual(check(args, reply)["status"], "no_op")

    def test_multiline_selection_cannot_smuggle_an_unused_result(self):
        state = studies()
        state.events[1]["findings"][0]["result"].append("2#a2")
        for spec in (ATOMS, [*ATOMS, ("Width was measured separately.", [4])]):
            args = native(state, spec)
            reply = selection(args)
            reply["sides"][1]["results"].append(alias(args, 2, 2))
            self.assertEqual(check(args, reply)["status"], "no_op")

    def test_existing_binding_and_repeated_study_are_no_ops(self):
        state = studies(3)
        for i in (0, 1):
            state.answer[2*i]["spans"].append(f"{i+1}#a0")
        spec = [(SUMMARY, [1, 3]), ("A different pair was studied.", [5])]
        args = native(state, spec)
        reply = selection(args)
        self.assertEqual(check(args, reply)["reason"], "unchanged")
        # A new side cannot silently replace a side already cited in the claim.
        self.assertEqual(check(args, selection(args, "13"))["status"], "no_op")
        self.assertIsNone(adapter.offer(*native(state, spec[:1])))

    def test_title_and_role_limits(self):
        state = studies()
        title = "2#t"
        state.spans[title] = dict(id=title, view="title", key="2", text=state.docs["2"]["title"],
                                  section="Title")
        state.events[1]["sources"].append(title)
        state.events[1]["findings"][0]["context"].append(title)
        state.answer[3]["spans"].append(title)
        args = native(state)
        tid = next(s for s, sid in args[2].items() if sid == title)
        reply = selection(args)
        reply["sides"][1]["study"] = tid
        self.assertIn(tid, check(args, reply)["added"])
        reply["sides"][1]["endpoint"] = tid
        self.assertEqual(check(args, reply)["status"], "no_op")
        state.events[1]["findings"][0]["result"] = [title]
        self.assertIsNone(adapter.offer(*native(state)))

    def test_question_ranking_and_same_report_endpoint_swap(self):
        state = studies()
        spec = [(SUMMARY, [1]), *ATOMS, ("Width was also assessed.", [2])]
        args = native(state, spec)
        choices = adapter.offer(*args).data
        self.assertEqual(choices["slots"]["O1"]["results"], [alias(args, 1, 1)])
        state.question = "Compare width for lamp and sham."
        args = native(state, spec)
        choices = adapter.offer(*args).data
        self.assertEqual(choices["slots"]["O1"]["results"], [alias(args, 1, 2)])
        self.assertNotIn("O1", choices["choices"]["P1"])
        reply = selection(args)
        reply["sides"][0].update(slot="O1", origin="P4", results=[alias(args, 1, 2)],
                                 endpoint=alias(args, 1, 2), timing=alias(args, 1, 2))
        self.assertEqual(check(args, reply)["status"], "no_op")

    def test_missing_role_and_identity_uncertainty(self):
        state = studies()
        state.spans["2#a0"]["text"] = "Blue tiles received a lamp."
        state.spans["2#a1"]["text"] = "A measurement was collected."
        args = native(state)
        reply = selection(args)
        reply["sides"][1].update(fit="wrong_arms", comparator="unknown", endpoint="unknown")
        self.assertEqual(check(args, reply)["status"], "no_op")
        state.events[0]["registrations"] = {"NCT00000001": ["1#a2"], "NCT00000002": ["1#a1"]}
        self.assertIsNone(adapter.offer(*native(state)))

    def test_binding_integrity_and_request_limits(self):
        args = native(studies())
        for change in ("order", "unknown", "duplicate", "foreign", "source", "aliases", "too_large"):
            state, payload, aliases, uses, rows = altered = deepcopy(args)
            if change == "order":
                rows[1], rows[2] = rows[2], rows[1]
            if change == "unknown":
                uses[0][0] = "U99"
            if change == "duplicate":
                uses[0].append(uses[0][0])
            if change == "foreign":
                rows[0]["source_ids"].append(alias(args, 2, 1))
            if change == "source":
                payload["sources"]["S1"]["text"] = "tampered"
            if change == "aliases":
                aliases["S1"], aliases["S2"] = aliases["S2"], aliases["S1"]
            if change == "too_large":
                rows[0]["text"] *= 1000
            with self.subTest(change=change):
                self.assertIsNone(adapter.offer(*altered))
                self.assertEqual(adapter.validate(*altered, None, None)["status"], "no_op")

    def test_ten_position_request_budget(self):
        state = studies(8)
        spec = [(SUMMARY, [1])] + [(f"Observation {chr(65+i)}.", [2*i+1]) for i in range(8)] + [("Width.", [2])]
        args = native(state, spec)
        review = adapter.offer(*args)
        self.assertLess(len(p.line(review.schema)), 5000)
        self.assertEqual(len(review.data["choices"]), 10)
        data = json.loads(json.loads(review.wire)["messages"][1]["content"])
        self.assertEqual([r["position"] for r in data["draft"]], [f"P{i}" for i in range(1, 11)])
        self.assertEqual(check(args, selection(args, "12345678"))["status"], "proposed")


if __name__ == "__main__":
    unittest.main()
