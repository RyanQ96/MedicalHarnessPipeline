"""Fictional lamp experiments. Real native slicing, graph, witness and fixed W1/W2 binding."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import _writer_contract as p, comparison_completion, full_writer
from research.relation_slots26 import adapter, s23b

# The native reader imports the search index. No index is opened in these tests.
_stub = ModuleType("tantivy")
sys.modules.setdefault("tantivy", _stub)
try:
    from medharness import report_reader, study_binding as sb
    from medharness.pipeline import Harness
finally:
    if sys.modules.get("tantivy") is _stub:
        del sys.modules["tantivy"]


ALL = "In every experiment, glow was lower under lamp than sham."
NAMES = ("AMBER", "COBALT", "LILAC", "MINT")


def studies(n=2, *, dual=True, named=True, multi=False, repeat=False, title=False):
    state = SimpleNamespace(question="Compare glow under lamp and sham.", events=[], docs={},
                            spans={}, answer=[])
    maps, options = [], {}
    for i, name in enumerate(NAMES[:n], 1):
        key = str(i)
        shape = "square" if i == 3 else "round"
        claim = ("In " + name + ", " if named else "") + "lamp yielded lower glow than sham."
        label = f"The {name} study" if named else "The experiment"
        body = [f"{label} recruited tiles from {name} quarry.",
                f"We assigned {shape} tiles to lamp or sham.",
                "Glow was lower under lamp than sham at dusk.",
                "Width was also lower under lamp at dusk.",
                "The glow interval excluded zero.",
                "We assigned polished tiles to lamp or sham.",
                "This unused hint must stay out of the request."]
        doc = state.docs[key] = dict(key=key, pmid=key, title=label if title else "A lamp experiment",
                                     abstract="\n".join(body), year=None, pub_types=[])
        lines = Harness.spans_of(None, doc)
        state.spans.update((s["id"], s) for s in lines)
        findings = [dict(text=claim, result=[4, 6] if multi else [4], context=[3] if named else [3, 2]),
                    dict(text=body[3], result=[5], context=[4] if dual else [3])]
        if repeat and i == 2:
            findings.append(dict(text=f"In {name}, polished tiles had lower glow under lamp.",
                                 result=[4], context=[7]))
        graph = sb.graph(lines, dict(name=name if named else "", identity=1 if title else 2,
                                     intervention=3, conditions=8, findings=findings))
        assert len(graph["findings"]) == len(findings)
        state.events.append(dict(stage="report_read", error=None, key=key, sources=graph["sources"][:]))
        maps.append(dict(stage="study_map", error=None, **graph))
        options[f"P{i}R1"] = graph, graph["findings"][0]
        if repeat and i == 2:
            options["P2R3"] = graph, graph["findings"][2]
    state.events.extend(maps)
    # Pick, check and W1 order are deliberately different.
    selected = list(reversed(options))
    state.events.append(dict(stage="study_pick", error=None, selected=selected))
    answers = {}
    with patch.object(sb, "ask", return_value=(dict(supported=True, reason="HIDDEN VOTE"), None, None)):
        for cid in selected:
            node, finding = options[cid]
            check = sb.check(None, node, finding, state.spans, cid)
            assert check["accepted"], check
            state.events.append(deepcopy(check))
            answers[cid] = deepcopy(check["candidate"])
    state.answer = [answers[k] for k in options]
    state.answer.insert(1, dict(text="Excluded comparison.", spans=["1#a2", "2#a2"]))
    return state


def fixed(state, text=ALL, ids=None):
    native = full_writer.project(state)
    cards = native[0]["cards"]
    used = ids or [c["id"] for c in cards]
    uses = [[used[0]]] + [[uid] for uid in used]
    first = full_writer.expand(native[0], dict(sentences=[dict(text="First draft.", uses=u) for u in uses]))
    edits = {f"sentence{i}": "Lamp yielded lower glow." for i in range(2, len(uses) + 1)}
    rows = comparison_completion.apply(first, dict(sentence1=text, **edits))
    return state, native, uses, rows


def alias(args, sid):
    return next(k for k, v in args[1][1].items() if v == sid)


def event(state, stage, key=None):
    return next(e for e in state.events if e["stage"] == stage and (not key or e["key"] == key))


def slot(data, uid):
    return next(label for label, o in data["slots"].items() if o["cards"] == [uid])


def vote(args, *, scope="all", count=None, named=True):
    state, native, uses, rows = args
    data = s23b.offer(*args).data
    sides, coverage = [], []
    for i, name in enumerate(NAMES[:count or len(state.docs)], 1):
        key, uid = str(i), f"U{i}"
        study = alias(args, key + ("#t" if key + "#t" in native[1].values() else "#a0"))
        methods, result = alias(args, key + "#a1"), alias(args, key + "#a2")
        results = [result]
        if key + "#a4" in native[1].values():
            results.append(alias(args, key + "#a4"))
        sides.append(dict(slot=slot(data, uid), origin=f"P{i+1}", results=results,
                          study=study, population=methods, intervention=methods, comparator=methods,
                          endpoint=result, timing=result, fit="matched", direction="lower",
                          basis="named_study" if named else "recruitment",
                          identity=name if named else f"{name} quarry",
                          recruitment="" if named else f"recruited tiles from {name} quarry",
                          uncertainty="preserved", significance="unreported", inference="estimate_only"))
        why, source = {"named": ("named_here", study), "scoped": ("matches_scope", methods),
                       "all": ("required", result)}[scope]
        coverage.append(dict(card=uid, disposition=why, source=source, detail=""))
    return dict(scope=scope, restriction="", coverage=coverage, position="P1", relation="shared_lower",
                complete=True, independent=True, comparable=True, sides=sides)


def run_vote(args, value):
    return s23b.validate(*args, s23b.offer(*args).wire, value)


class OriginTests(unittest.TestCase):
    def reject(self, args, value):
        out = run_vote(args, value)
        self.assertEqual(out["status"], "no_op")
        self.assertIs(out["rows"], args[-1])
        self.assertEqual(out["added"], [])

    def test_native_dual_roles_and_automatic_identity(self):
        args = fixed(studies())
        state, native, uses, rows = args
        before = deepcopy(args)
        self.assertIsNone(adapter.offer(state, *native[:2], uses, rows))
        self.assertEqual(native[2], [2])
        review = s23b.offer(*args)
        self.assertEqual(review.wire, p.wire("local", *review))
        for token in (b"HIDDEN VOTE", b"unused hint", b"P2R1", b"Excluded comparison", b"supported"):
            self.assertNotIn(token, p.line(review.data).encode())
        for i, card in enumerate(native[0]["cards"], 1):
            key = str(i)
            o = review.data["slots"][slot(review.data, card["id"])]
            self.assertEqual(o["results"], [alias(args, key + "#a2")])
            self.assertEqual(o["context"], [alias(args, key + "#a1"), alias(args, key + "#a0")])
            self.assertEqual(o["results"] + o["context"], card["source_ids"])
            self.assertEqual(o["positions"], ["P1", "P2"] if i == 1 else ["P3"])
            node = event(state, "study_map", key)
            self.assertEqual(node["findings"][0]["context"], [key + "#a1"])
            self.assertEqual(node["findings"][1]["context"], [key + "#a2"])
        out = run_vote(args, vote(args))
        self.assertEqual(out["status"], "proposed")
        self.assertEqual(out["position"], 1)
        self.assertEqual(out["requires"], ["static", "local", "whole"])
        self.assertEqual(out["added"], [alias(args, "2#a2"), alias(args, "2#a0"), alias(args, "2#a1")])
        self.assertEqual(out["rows"][0], dict(text=ALL, source_ids=rows[0]["source_ids"] + out["added"]))
        self.assertEqual(out["rows"][1:], rows[1:])
        self.assertEqual(before, args)

    def test_unblocked_result_still_needs_witness_identity(self):
        args = fixed(studies(dual=False))
        old = adapter.offer(args[0], *args[1][:2], *args[2:])
        self.assertTrue(all(len(o["context"]) == 1 for o in old.data["slots"].values()))
        self.assertEqual(run_vote(args, vote(args))["status"], "proposed")

    def test_recruitment_is_local_and_registration_optional(self):
        args = fixed(studies(named=False))
        good = vote(args, named=False)
        self.assertEqual(run_vote(args, good)["status"], "proposed")
        for update in (dict(basis="unclear"), dict(basis="overlap"), dict(basis="registration"),
                       dict(identity=""), dict(identity="quarry"), dict(identity="outside the report"),
                       dict(identity=good["sides"][0]["identity"]), dict(study=alias(args, "2#a1"))):
            bad = deepcopy(good)
            bad["sides"][1].update(update)
            self.reject(args, bad)
        assignment = fixed(studies(3, named=False))
        bad = vote(assignment, named=False)
        bad["sides"][-1].update(study=alias(assignment, "3#a1"), identity="square tiles")
        self.reject(assignment, bad)
        for clause in ("", "AMBER quarry", "recruited tiles from another quarry"):
            bad = deepcopy(good)
            bad["sides"][0]["recruitment"] = clause
            self.reject(args, bad)
        for side in good["sides"]:
            side["identity"] = "recruited tiles"
        self.reject(args, good)

    def test_title_stays_identity_only(self):
        args = fixed(studies(title=True))
        good = vote(args)
        self.assertEqual(run_vote(args, good)["status"], "proposed")
        for update in (dict(basis="recruitment", identity="COBALT study"),
                       dict(results=[alias(args, "2#t")]), dict(population=alias(args, "2#t"))):
            bad = deepcopy(good)
            bad["sides"][1].update(update)
            self.reject(args, bad)

    def test_no_legacy_or_question_link_escape(self):
        state = studies(dual=False)
        node = event(state, "study_map", "2")
        state.answer.append(dict(text="A different observation.", spans=["2#a5"]))
        state.events.append(dict(stage="question_links", sources=node["sources"],
                                 links=[dict(result=4, request="glow", population=7)]))
        args = fixed(state)
        data = s23b.offer(*args).data
        self.assertEqual(len(data["slots"]), 2)
        self.assertNotIn(alias(args, "2#a5"), data["slots"][slot(data, "U2")]["context"])
        self.assertIsNone(s23b.offer(*fixed(state, ids=["U1", "U3"])))

    def test_same_result_two_checked_contexts_stay_separate(self):
        args = fixed(studies(repeat=True), "All round tiles showed lower glow under lamp than sham.")
        data = s23b.offer(*args).data
        a, b = [data["slots"][slot(data, u)] for u in ("U2", "U3")]
        self.assertEqual(a["results"], b["results"])
        self.assertEqual((a["positions"], b["positions"]), (["P3"], ["P4"]))
        self.assertNotIn(alias(args, "2#a5"), a["context"])
        self.assertIn(alias(args, "2#a5"), b["context"])
        self.assertNotIn(slot(data, "U3"), data["choices"]["P3"])
        good = vote(args, scope="scoped")
        good["restriction"] = "round tiles"
        good["coverage"].append(dict(card="U3", disposition="different_population",
                                     source=alias(args, "2#a5"), detail="polished tiles"))
        self.assertEqual(run_vote(args, good)["status"], "proposed")
        for update in (dict(origin="P4"), dict(population=alias(args, "2#a5")),
                       dict(slot=slot(data, "U3")), dict(study=alias(args, "1#a0"))):
            bad = deepcopy(good)
            bad["sides"][1].update(update)
            self.reject(args, bad)

    def test_stale_native_proof_and_sent(self):
        args = fixed(studies())
        sent, reply = s23b.offer(*args).wire, vote(args)
        self.assertEqual(s23b.validate(*args, sent + b" ", reply)["status"], "no_op")
        for part in range(3):
            altered = deepcopy(args)
            altered[1][part].clear()
            self.assertIsNone(s23b.offer(*altered))
        for part in (2, 3):
            altered = deepcopy(args)
            altered[part][0].clear()
            self.assertIsNone(s23b.offer(*altered))
        args[0].events.insert(0, dict(stage="unrelated"))
        self.assertNotEqual(s23b.offer(*args).wire, sent)
        self.assertEqual(s23b.validate(*args, sent, reply)["reason"], "unavailable_or_stale")
        args[0].events.pop(0)
        event(args[0], "study_check")["response"]["reason"] = "Another reason"
        args[0].events.extend([dict(stage="scope_pool"), dict(stage="full_writer", checks="unused")])
        self.assertEqual(s23b.offer(*args).wire, sent)
        event(args[0], "study_check")["accepted"] = False
        self.assertEqual(s23b.validate(*args, sent, reply)["status"], "no_op")

    def test_invented_or_inexact_proof_cannot_rescue_a_dual_role(self):
        for mutation in ("missing", "future", "spoof", "unselected", "reordered", "repair", "failed",
                         "unsupported", "flagged", "duplicate", "text", "context", "result", "window"):
            state = studies()
            check, pick = event(state, "study_check", "2"), event(state, "study_pick")
            if mutation == "missing":
                state.events.remove(pick)
            elif mutation == "future":
                state.events.insert(state.events.index(pick), dict(stage="scope_review"))
            elif mutation == "spoof":
                check["candidate_id"] = pick["selected"][0] = "P2R2"
            elif mutation == "unselected":
                pick["selected"].pop(0)
            elif mutation == "reordered":
                pick["selected"].reverse()
            elif mutation == "repair":
                check["repair"] = True
            elif mutation == "failed":
                check["error"] = "no review"
            elif mutation == "unsupported":
                check["response"]["supported"] = False
            elif mutation == "flagged":
                check["flags"] = ["unresolved"]
            elif mutation == "duplicate":
                state.events.append(deepcopy(check))
            elif mutation == "text":
                state.answer[-1]["text"] += " Changed."
            elif mutation == "context":
                state.answer[-1]["spans"][1:] = ["2#a0", "2#a1"]
                check["candidate"] = deepcopy(state.answer[-1])
            elif mutation == "result":
                check["result_ids"] = ["2#a2", "2#a1"]
            else:
                state.docs["2"]["abstract"] = "A different study of many lamps."
            with self.subTest(mutation=mutation):
                self.assertIsNone(s23b.offer(*fixed(state)))

    def test_original_no_proof_bytes_and_abstention(self):
        for dual in (False, True):
            state = studies(dual=dual)
            state.events = [e for e in state.events if e["stage"] != "study_check"]
            args = fixed(state)
            old = adapter.offer(state, *args[1][:2], *args[2:])
            current = s23b.offer(*args)
            if dual:
                self.assertIsNone(current)
            else:
                self.assertEqual(current.wire, old.wire)
                keep = dict(position="none", relation="abstain", complete=False, comparable=False,
                            independent=False, sides=[])
                self.assertEqual(s23b.validate(*args, old.wire, keep)["reason"], "abstain")

    def test_failed_replay_keeps_exact_original_request(self):
        state = studies(dual=False)
        event(state, "study_pick")["selected"].reverse()
        args = fixed(state)
        old = adapter.offer(state, *args[1][:2], *args[2:])
        self.assertEqual(s23b.offer(*args).wire, old.wire)
        args[1][2].clear()
        self.assertIsNone(s23b.offer(*args))

    def test_all_reports_and_all_ordered_results_required(self):
        for text in (ALL, "Not one experiment departed from the lower glow pattern.",
                     "Glow fell under lamp versus sham throughout the series."):
            args = fixed(studies(3, multi=True), text)
            good = vote(args)
            out = run_vote(args, good)
            self.assertEqual(out["status"], "proposed")
            self.assertEqual(len(out["added"]), 8)
            self.reject(args, vote(args, count=2))
            self.reject(args, dict(good, sides=good["sides"][:2]))
            self.reject(args, dict(good, coverage=good["coverage"][:2]))
            self.reject(args, dict(good, coverage=good["coverage"][:2] + [good["coverage"][0]]))
            for change in (dict(disposition="unclear"), dict(disposition="outside_named",
                           detail="LILAC", source=alias(args, "3#a0")), dict(source="unknown"),
                           dict(disposition="context_only"), dict(source=alias(args, "2#a2"))):
                bad = deepcopy(good)
                bad["coverage"][2].update(change)
                self.reject(args, bad)
            for results in (good["sides"][2]["results"][:1], good["sides"][2]["results"][::-1]):
                bad = deepcopy(good)
                bad["sides"][2]["results"] = results
                self.reject(args, bad)

    def test_named_subset_must_be_explicit_in_claim_and_evidence(self):
        state = studies(3)
        args = fixed(state, "AMBER and COBALT both showed lower glow under lamp than sham.")
        good = vote(args, scope="named", count=2)
        good["coverage"].append(dict(card="U3", disposition="outside_named",
                                     source=alias(args, "3#a0"), detail="LILAC"))
        self.assertEqual(run_vote(args, good)["status"], "proposed")
        self.assertNotIn(alias(args, "3#a2"), run_vote(args, good)["added"])
        self.reject(fixed(state), good)
        self.reject(args, vote(args))
        all_three = fixed(state, "AMBER, COBALT and LILAC all showed lower glow under lamp.")
        for phrase in ("LILAC", "The LILAC study", "LILAC quarry"):
            bad = deepcopy(good)
            bad["coverage"][-1]["detail"] = phrase
            self.reject(all_three, bad)
        self.reject(args, dict(good, sides=vote(args)["sides"]))
        for change in (dict(detail="missing"), dict(detail="tiles"), dict(source=alias(args, "3#a1")),
                       dict(source=alias(args, "1#a0")), dict(disposition="different_population")):
            bad = deepcopy(good)
            bad["coverage"][-1].update(change)
            self.reject(args, bad)

    def test_scoped_all_and_only_qualifying_cards(self):
        state = studies(4)
        args = fixed(state, "Glow was lower under lamp than sham in each study of round tiles.")
        good = vote(args, scope="scoped")
        good["restriction"] = "round tiles"
        good["sides"].pop(2)
        good["coverage"][2].update(disposition="different_population",
                                   source=alias(args, "3#a1"), detail="square tiles")
        out = run_vote(args, good)
        self.assertEqual(out["status"], "proposed")
        self.assertIn(alias(args, "4#a2"), out["added"])
        self.assertNotIn(alias(args, "3#a2"), out["added"])
        self.reject(args, dict(good, scope="all"))
        self.reject(args, dict(good, sides=good["sides"][:2]))
        self.reject(args, dict(good, sides=vote(args)["sides"]))
        for restriction in ("", "unknown", "lamp", "square tiles"):
            self.reject(args, dict(good, restriction=restriction))
        # Even a second omission asserted as out of scope conflicts with its own card.
        bad = deepcopy(good)
        bad["sides"].pop()
        bad["coverage"][-1].update(disposition="different_population",
                                   source=alias(args, "4#a0"), detail="MINT quarry")
        self.reject(args, bad)
        bad = vote(args, scope="scoped")
        bad["restriction"] = "round tiles"
        self.reject(args, bad)

    def test_unselectable_card_cannot_silently_disappear_from_all(self):
        state = studies(3)
        event(state, "study_check", "3")["accepted"] = False
        args = fixed(state)
        review = s23b.offer(*args)
        self.assertIn("U3", review.data["cards"])
        self.assertEqual(len(review.data["slots"]), 2)
        self.reject(args, vote(args, count=2))

    def test_preserve_all_s23_gates_and_abstention(self):
        args = fixed(studies())
        good = vote(args)
        keep = dict(scope="unclear", restriction="", coverage=[], position="none", relation="abstain",
                    complete=False, comparable=False, independent=False, sides=[])
        self.assertEqual(run_vote(args, keep)["reason"], "abstain")
        for change in (dict(position="none"), dict(complete=1), dict(comparable=False),
                       dict(independent=False), dict(scope="unclear"), dict(relation="shared_higher"),
                       dict(proof=True), dict(sides=good["sides"][:1]*2), dict(coverage=[])):
            self.reject(args, dict(good, **change))
        for change in (dict(study="unknown"), dict(population="unknown"), dict(intervention="unknown"),
                       dict(comparator="unknown"), dict(endpoint="unknown"), dict(timing="unknown"),
                       dict(origin="P1"), dict(origin="card_only"), dict(basis="unclear"), dict(fit="pooled"),
                       dict(significance="unclear"), dict(inference="significant"), dict(direction="unclear"),
                       dict(uncertainty="lost"), dict(results=[alias(args, "2#a0")]),
                       dict(identity=3), dict(identity="COBALT"*60), dict(proof={})):
            with self.subTest(change=change):
                bad = deepcopy(good)
                bad["sides"][1].update(change)
                self.reject(args, bad)
        for value in (None, [], {}, dict(good, sides=[None]), dict(good, coverage="unknown")):
            self.reject(args, value)
        for text in ("All 7 studies showed less glow.", ALL * 1600):
            altered = fixed(studies(), text)
            review = s23b.offer(*altered)
            self.assertTrue(review is None or "P1" not in review.data["choices"])

    def test_conflicting_or_ineligible_reports_are_not_restored(self):
        for field in ("doi", "pmcid", "pub_types", "name", "registrations"):
            state = studies()
            if field == "pub_types":
                state.docs["1"][field] = ["Review"]
            elif field == "name":
                # Create a real shared name and replay the graph with the same source label.
                state.docs["2"]["abstract"] = state.docs["2"]["abstract"].replace("COBALT", "AMBER")
                state.spans["2#a0"]["text"] = state.spans["1#a0"]["text"]
                node = event(state, "study_map", "2")
                node["name"] = "AMBER"
                node["findings"][0]["text"] = state.answer[0]["text"]
                state.answer[-1]["text"] = state.answer[0]["text"]
                event(state, "study_check", "2")["candidate"]["text"] = state.answer[0]["text"]
            elif field == "registrations":
                for k in ("1", "2"):
                    state.docs[k]["title"] = state.spans[k + "#t"]["text"] = "NCT12345678"
                    event(state, "study_map", k)["registrations"] = {"NCT12345678": [k + "#t"]}
            else:
                state.docs["1"][field] = "shared"
                state.docs["2"][field] = "SHARED"
            with self.subTest(field=field):
                self.assertIsNone(s23b.offer(*fixed(state)))

    def test_unused_proofs_cannot_introduce_studies(self):
        args = fixed(studies(3), ids=["U1", "U2"])
        review = s23b.offer(*args)
        self.assertEqual(set(review.data["cards"]), {"U1", "U2"})
        self.assertNotIn("3", review.data["reports"])
        self.assertNotIn(alias(args, "3#a2"), review.data["sources"])
        self.assertIsNone(s23b.offer(*fixed(studies(), ids=["U1"])))

    def test_report_reader_path_before_map_without_study_pick(self):
        state = studies()
        maps = [event(state, "study_map", k) for k in state.docs]
        state.events = []
        for node, answer in zip(maps, (state.answer[0], state.answer[-1]), strict=True):
            node["findings"].pop(0)  # Not a map proposal.
            lines = Harness.spans_of(None, state.docs[node["key"]])
            plans = dict(findings=[dict(text=answer["text"], result=[4], context=[3, 2])])
            replies = [(plans, None, None), (dict(supported=True, reason=""), None, None)]
            with patch.object(report_reader, "_ask", side_effect=replies):
                state.events.extend(report_reader.inspect_report(
                    SimpleNamespace(llm=None), None, state.question, lines))
        state.events.extend(maps)
        args = fixed(state)
        self.assertEqual(run_vote(args, vote(args))["status"], "proposed")
        event(state, "report_check", "2")["context_ids"].reverse()
        self.assertIsNone(s23b.offer(*args))

    def test_late_scope_uses_full_slate_not_writer_card_number(self):
        state = studies()
        early, late = [event(state, "study_check", k) for k in state.docs]
        late["candidate_id"] = "U1R0"
        papers = ["1", "2"]  # The old paper still occupies the first address.
        state.events = [
            event(state, "report_read", "1"), event(state, "study_map", "1"),
            dict(stage="study_pick", error=None, selected=["P1R1"]), early,
            dict(stage="scope_selection", papers=papers, before=["1"], added=["2"]),
            event(state, "report_read", "2"), event(state, "study_map", "2"),
            dict(stage="study_pick", error=None, selected=["U1R0"]), late,
            dict(stage="scope_review"), dict(stage="scope_pool", new_reports=papers),
        ]
        args = fixed(state)
        self.assertEqual(run_vote(args, vote(args))["status"], "proposed")
        late["candidate_id"] = state.events[7]["selected"][0] = "U0R0"
        self.assertIsNone(s23b.offer(*args))

    def test_original_single_card_slot_can_pair_without_borrowing(self):
        state = studies(named=False)
        # The first report retains its ordinary unblocked S23 map path.
        node = event(state, "study_map", "1")
        node["findings"].pop()
        state.events.remove(event(state, "study_check", "1"))
        event(state, "study_pick")["selected"].remove("P1R1")
        args = fixed(state)
        good = vote(args, named=False)
        self.assertEqual(run_vote(args, good)["status"], "proposed")
        node["findings"][0]["context"].append("1#a5")
        state.answer.append(dict(text="More design details.", spans=["1#a5"]))
        self.assertIsNone(s23b.offer(*fixed(state)))

    def test_original_study_role_can_also_show_recruitment(self):
        state = studies(named=False)
        for key in state.docs:
            line = state.spans[key + "#a0"]["text"].replace("tiles from", "round tiles from")
            doc = state.docs[key]
            doc["abstract"] = doc["abstract"].replace(state.spans[key + "#a0"]["text"], line)
            state.spans[key + "#a0"]["text"] = line
        args = fixed(state)
        good = vote(args, named=False)
        for side in good["sides"]:
            side["population"] = side["study"]
            side["recruitment"] = side["recruitment"].replace("tiles from", "round tiles from")
        self.assertEqual(run_vote(args, good)["status"], "proposed")

    def test_registration_requires_literal_code_on_card(self):
        state = studies()
        for i, key in enumerate(state.docs, 1):
            sp = state.spans[key + "#a0"]
            code = f"NCT{i:08d}"
            line = sp["text"][:-1] + f" ({code})."
            doc = state.docs[key]
            doc["abstract"] = doc["abstract"].replace(sp["text"], line)
            sp["text"] = line
            event(state, "study_map", key)["registrations"] = {code: [sp["id"]]}
        args = fixed(state)
        good = vote(args)
        for i, side in enumerate(good["sides"], 1):
            side.update(basis="registration", identity=f"NCT{i:08d}")
        self.assertEqual(run_vote(args, good)["status"], "proposed")
        good["sides"][1]["identity"] = "NCT00000001"
        self.reject(args, good)

    def test_wrong_card_contains_the_entire_checked_path(self):
        state = studies()
        state.answer.append(dict(text="A different finding.", spans=state.answer[-1]["spans"][:]))
        self.assertIsNone(s23b.offer(*fixed(state, ids=["U1", "U3"])))
        args = fixed(state)
        data = s23b.offer(*args).data
        self.assertEqual(data["slots"][slot(data, "U2")]["positions"], ["P3"])
        self.assertNotIn(slot(data, "U2"), data["choices"].get("P4", []))

    def test_original_context_anchor_requires_the_exact_role(self):
        state = studies()
        state.answer.append(dict(text="Enrollment details.", spans=["1#a0"]))
        args = fixed(state, ids=["U3", "U1", "U2"])
        value = vote(args)
        value["coverage"].append(dict(card="U3", disposition="context_only",
                                      source=alias(args, "1#a0"), detail=""))
        value["sides"][0]["origin"] = "P3"
        value["sides"][1]["origin"] = "P4"
        self.assertEqual(run_vote(args, value)["status"], "proposed")
        value["coverage"][-1]["source"] = alias(args, "1#a1")
        self.reject(args, value)

    def test_dynamic_module_and_original_helpers(self):
        spec = importlib.util.spec_from_file_location("audit_s23b", Path(__file__).with_name("s23b.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertIs(module._select, adapter._select)
        args = fixed(studies())
        self.assertEqual(module.offer(*args).wire, s23b.offer(*args).wire)


if __name__ == "__main__":
    unittest.main()
