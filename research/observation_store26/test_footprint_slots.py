"""Fictional gauges only. Every review response is a hand-authored fixture."""

from copy import deepcopy
import json
import unittest

from .test_store import Harness, State, aliases
from . import adapter, footprint_slots as fp
from medharness import _writer_contract as wc, full_writer, study_binding
from research import writer_lineage26 as lineage


METHOD = "Methods: We randomly assigned brass discs to two racks."
SECOND = "Gloss increased by 17%."
FIRST = "Gloss increased by 12%."
THIRD = "Gloss increased by 26%."
EXTRA = "The change in roughness was 31%."
CONTEXT = "Readings were taken at dusk."
PRIVATE = "The spare dial was ivory."


def report(state, key, name, code, result, *, groups=(((1,), (2,)),),
           checks=(), title="", edges=None, context_line=CONTEXT):
    # Off-card registration. Graph line numbers below use zero-based span indices.
    extra = f"On the {key}, " + EXTRA.lower() if groups else "The gauge had a brass case."
    lines = [result, METHOD, extra, context_line, PRIVATE]
    if code:
        lines.append(f"The register lists {code}.")
    doc = state.docs[key] = dict(key=key, pmid=key, title=title or f"{name} gauge study on {key}",
                                 year=2041, abstract=" ".join(lines), passages={})
    spans = Harness.spans_of(None, doc)
    assert [s["text"] for s in spans] == [doc["title"], *lines]
    ids = [s["id"] for s in spans]
    state.spans.update(zip(ids, spans))
    state.events.append(dict(stage="report_read", key=key, sources=ids, error=None))

    def add(text, *indices):
        card = dict(text=text, spans=[ids[i] for i in indices])
        state.answer.append(card)
        return f"U{len(state.answer)}"

    typed = []
    for i, *context in checks:
        typed.append(add(spans[i]["text"], i, *context))
        card = state.answer[-1]
        state.events.append(dict(stage="report_check", key=key, candidate=card, error=None,
                                 result_ids=card["spans"][:1], context_ids=card["spans"][1:],
                                 accepted=True, flags=[],
                                 response=dict(supported=True, reason="unused")))
    findings = [dict(text=spans[r[0]]["text"], result=[i+1 for i in r],
                     context=[i+1 for i in c]) for r, c in groups]
    node = study_binding.graph(spans, dict(name=name, identity=1, findings=findings, **(edges or {})))
    state.events.append(dict(stage="study_map", error=None, **node))
    return add, typed


def expand(state, sentences):
    native = full_writer.project(state)
    uses = [u for u, _ in sentences]
    rows = full_writer.expand(native[0], dict(sentences=[dict(uses=u, text=t) for u, t in sentences]))
    return state, native, uses, rows


def grouped(*, groups=(((1, 3), (2,)),), summary=(1, 3, 4), second=SECOND,
            code="NCT00000012", name="Beryl", title="", edges=None):
    state = State("private-id", "Compare the dusk gloss changes across the gauges.")
    a, _ = report(state, "plate", "Axle", "NCT00000011", FIRST, groups=groups, edges=edges)
    first = [a("One lead about gloss.", 1), a("Another reading of the same value.", 1, 2)]
    last = [a("Two gauge measurements were recorded.", *summary)]
    b, (direct, _) = report(state, "beam", name, code, second, title=title,
                            groups=(((1,), (2,)), ((3,), (1,))), checks=((1, 2), (3, 1)))
    middle = [b("A lead from the beam gauge.", 1, 4), direct]
    c, (direct,) = report(state, "rack", "Crown", "ISRCTN00000013", THIRD, checks=((1, 2),))
    end = [c("A lead from the rack gauge.", 1), direct]
    return expand(state, [(first, "Axle recorded a gloss increase of 12%."),
                          (middle, "Beryl recorded a gloss increase of 17%."),
                          (end, "Crown recorded a gloss increase of 26%."),
                          (last, "All three studies reported an increase in gloss.")])


def auxiliary(*, alias="Axle", alias_code="", alias_groups=(), alias_line=CONTEXT, second_name="Beryl",
              second_code="NCT00000012", second=SECOND, checks=((1, 0, 5),),
              second_groups=(((1,), (2,)),), summary=(1, 4), extra_title="", context_line=CONTEXT):
    state = State("private-id", "What were the two gauge readings?")
    _, (a,) = report(state, "plate", "Axle", "NCT00000011", FIRST, checks=((1, 2),))
    extra, _ = report(state, "rim", alias, alias_code, alias_line, groups=alias_groups,
                      title=f"{alias} gauge follow-up", edges={"conditions": 3})
    supplement = extra("Rack allocation and timing.", 2, 1)
    b, _ = report(state, "beam", second_name, second_code, second, checks=checks,
                  title=extra_title, groups=second_groups, context_line=context_line)
    row = [b("An untyped gloss lead.", 1), b("Rack conditions for the gauge.", 2, 4)]
    last = [b("A separate note about the measurement.", *summary)]
    return expand(state, [([a, supplement], "Axle recorded a gloss increase of 12%."),
                          (row, "Beryl recorded a gloss increase of 17%."),
                          (last, "Axle and Beryl both reported increases in gloss.")])


def positive(review, target):
    slots = review.data["slots"]
    chosen, = [k for k, v in slots.items() if v["position"] == target]
    votes = {k: "missing" if k == chosen else "standalone" for k in slots}
    return dict(votes=votes, proposal=[dict(slot=chosen,
                conclusion="cross_study_unsupported_as_cited", scope="all_named_and_implied_exactly",
                observations="each_stands_alone_at_its_result", residual="coherent_without_loss")])


class FootprintSlots(unittest.TestCase):
    def no_op(self, args, sent=b"", reply=None, eligible=None):
        audit = fp.validate(*args, sent, reply)
        self.assertEqual(audit, dict(status="no_op", reason=audit["reason"], rows=args[3],
                                     eligible=audit["eligible"] if eligible is None else eligible,
                                     withheld=[], witnesses=[], independence="unknown"))
        return audit["reason"]

    def unavailable(self, args):
        self.assertIsNone(fp.offer(*args))
        self.no_op(args)

    def proposed(self, args, target, witnesses, eligible=None):
        before = deepcopy(args)
        review = fp.offer(*args)
        self.assertIsInstance(review, adapter.Review)
        sent = review.wire
        reply = positive(review, target)
        original = deepcopy(reply)
        got = fp.validate(*args, sent, reply)
        self.assertEqual(got, dict(status="proposed", reason="missing_side", withheld=[target],
                                   rows=args[3][:target-1] + args[3][target:],
                                   eligible=eligible or witnesses, witnesses=witnesses,
                                   independence="unknown"))
        got["rows"][0]["source_ids"].clear()
        self.assertEqual((args, reply), (before, original))
        self.assertEqual(sent, fp.offer(*args).wire)
        return review

    def test_a_group_visible_on_summary_only(self):
        args = grouped()
        state, native, uses, rows = args
        labels = aliases(native)
        s, t = labels["plate#a0"], labels["plate#a2"]
        self.assertNotIn(rows[-1]["text"], [c["text"] for c in native[0]["cards"]])
        review = self.proposed(args, 4, [1, 2, 3])
        paths = review.data["paths"]
        for u in uses[0] + uses[3]:
            self.assertEqual(set(paths[u]), {"source_ids"})
            self.assertIn(s, paths[u]["source_ids"])
        for i in (1, 2):
            lead, typed = uses[i]
            self.assertNotIn("result", paths[lead])
            self.assertIn(paths[typed]["result"][0], paths[lead]["source_ids"])
        inventory = lineage.project(state).inventory
        self.assertIn(labels["beam#a0"], inventory[4].proof.context)
        self.assertIn(t, rows[3]["source_ids"])
        self.assertFalse(any(t in r["source_ids"] for r in rows[:3]))
        slots = list(review.data["slots"].values())
        self.assertEqual([v["position"] for v in slots], [1, 4])
        self.assertEqual(slots[1]["sides"], [
            dict(position=1, result=s, role="cited"),
            dict(position=2, result=labels["beam#a0"], role="missing"),
            dict(position=3, result=labels["rack#a0"], role="missing")])
        self.assertEqual(slots[0]["sides"][-1], dict(position=4, result=s, role="cited"))

    def test_b_methods_alias_title_only_and_unused_typed_path(self):
        args = auxiliary()
        state, native, uses, rows = args
        review = self.proposed(args, 3, [1, 2])
        data = review.data
        self.assertNotIn("Beryl", state.docs["beam"]["abstract"])
        self.assertIn("Beryl", data["sources"][aliases(native)["beam#a0"]]["title"])
        self.assertEqual([s["position"] for s in data["slots"].values()], [2, 3])
        self.assertEqual(list(data["slots"].values())[1]["sides"], [
            dict(position=1, result=aliases(native)["plate#a0"], role="missing"),
            dict(position=2, result=aliases(native)["beam#a0"], role="cited")])
        self.assertIn("result", data["paths"][uses[0][0]])
        for u in uses[1] + uses[2]:
            self.assertNotIn("result", data["paths"][u])
        self.assertIsNotNone(lineage.project(state).inventory[2].proof)
        self.assertNotIn("U3", data["paths"])
        for key in ("beam#t", "beam#a4"):
            self.assertNotIn(aliases(native)[key], data["sources"])
        self.proposed(auxiliary(checks=()), 3, [1, 2])

    def test_ancillary_results_outside_citation_do_not_vote(self):
        text = "Background: The Axle gauge was catalogued earlier."
        args = auxiliary(alias_groups=(((3,), (2,)),), alias_line=text)
        review = self.proposed(args, 3, [1, 2])
        sources = review.data["sources"]
        self.assertNotIn("On the rim,", json.dumps(sources))
        self.assertIn(text, [sp["text"] for sp in sources.values()])
        for slot in review.data["slots"].values():
            self.assertNotIn("rim", {sources[x["result"]]["record_id"] for x in slot["sides"]})

    def test_no_ambiguous_supplement_or_result_injection(self):
        for text in ["Background: The Axles gauge was catalogued earlier.",
                     "Background: Axle changed the reading by 80%.",
                     "Results: Axle improved.", "Background: Axle measured a mean value."]:
            self.unavailable(auxiliary(alias_groups=(((3,), (2,)),), alias_line=text))
        text = "Background: The Axle gauge was catalogued earlier."
        for group in [((3,), (4,)), ((1, 3), (2,)), ((2, 3), (4,))]:
            self.unavailable(auxiliary(alias_groups=(group,), alias_line=text))
        for alias in ["Other", ""]:
            self.unavailable(auxiliary(alias=alias, alias_groups=(((3,), (2,)),), alias_line=text))

    def test_wire_exact_and_detached(self):
        args = auxiliary()
        state, native, uses, rows = args
        before = deepcopy(args)
        review = fp.offer(*args)
        sent = review.wire
        data = review.data
        self.assertEqual(set(data), {"positions", "draft", "question", "sources", "slots", "paths"})
        self.assertEqual(data["question"], state.question)
        self.assertEqual(data["draft"], [dict(row, position=i, uses=uses[i-1])
                                         for i, row in enumerate(rows, 1)])
        held = {s for r in rows for s in r["source_ids"]}
        self.assertEqual(data["sources"], {s: native[0]["sources"][s] for s in held})
        self.assertEqual(wc.wire("local", *review), sent)
        req = json.loads(sent)
        self.assertEqual(req["model"], wc.GPT)
        self.assertEqual(req["reasoning_effort"], "low")
        self.assertEqual(req["max_tokens"], wc.CAP["local"])
        for hidden in ("NCT", "ISRCTN", "report_check", "study_map", "accepted", "private-id",
                       "A separate note", "beam#", PRIVATE, "unused"):
            self.assertNotIn(hidden.encode(), sent)
        data["draft"][0]["uses"].clear()
        data["sources"].clear()
        data["paths"]["U1"]["result"].clear()
        next(iter(data["slots"].values()))["sides"].clear()
        self.assertEqual(args, before)
        self.assertEqual(fp.offer(*args).wire, sent)

    def test_context_group_edge_methods_and_no_shared_result(self):
        for args in (grouped(summary=(3, 4)), grouped(summary=(1, 4)),
                     grouped(groups=(((1,), (2,)), ((1, 3), (4,)))),
                     grouped(groups=(((1,), (2,)), ((3,), (1,)))),
                     grouped(edges={"conditions": 2}),
                     auxiliary(summary=(2, 4)), auxiliary(second_groups=()),
                     auxiliary(second_groups=(((2,), (1,)),), summary=(2, 1)),
                     auxiliary(second="Methods: We enrolled 17% of the discs."),
                     auxiliary(second_groups=(((1, 5), (2,)),))):
            self.unavailable(args)

    def test_no_laundering_context_or_rejected_check(self):
        args = grouped()
        # S on the untyped U is ambiguous in the map. The other U has S as context only.
        state, native, uses, rows = args
        uses[1][1] = "U5"
        rows[1] = full_writer.expand(native[0], dict(sentences=[
            dict(text=rows[1]["text"], uses=uses[1])]))[0]
        review = fp.offer(*args)
        for slot in review.data["slots"].values():
            # The different roughness reading remains a possible address only.
            side, = [v for v in slot["sides"] if v["position"] == 2]
            self.assertEqual(side["result"], aliases(native)["beam#a2"])
        self.assertEqual(review.data["paths"]["U5"]["context"], [aliases(native)["beam#a0"]])
        args = auxiliary()
        check = next(e for e in args[0].events if e["stage"] == "report_check")
        check["accepted"] = False
        self.unavailable(args)

    def test_identity_registration_and_derived_exclusions(self):
        for args in (grouped(code=""), grouped(code="NCT00000011"),
                     grouped(code="NCT00000012 and NCT00000014"), grouped(name="Axle"),
                     grouped(title="A pooled analysis of gauge readings"),
                     auxiliary(alias=""), auxiliary(alias="Other"), auxiliary(alias_code="NCT00000015"),
                     auxiliary(alias_code="NCT00000011"), auxiliary(second_name="Axle"),
                     auxiliary(alias_groups=(((3,), (2,)),)), auxiliary(second_code=""),
                     auxiliary(second_code="NCT000012"), auxiliary(second_code="NCT00000011")):
            self.unavailable(args)
        for field in ("pmcid", "doi"):
            args = grouped()
            args[0].docs["beam"][field] = "same"
            args[0].docs["rack"][field] = " SAME "
            self.unavailable(args)
        for kind in ("Review", "Meta-Analysis", "Clinical Trial Protocol"):
            args = auxiliary()
            args[0].docs["plate"]["pub_types"] = [kind]
            self.unavailable(args)

    def test_copied_observation_and_result(self):
        args = grouped(second=FIRST)
        args[3][1]["text"] = "Beryl recorded a gloss increase of 12%."
        self.unavailable(args)
        args = auxiliary()
        args[3][0]["text"] = args[3][1]["text"] = "The gauge changed."
        review = fp.offer(*args)
        self.assertEqual([v["position"] for v in review.data["slots"].values()], [2])

    def test_map_registration_and_window_replay(self):
        for attack in ("duplicate", "false_code", "wrong_anchor", "bad_source", "name", "context"):
            args = auxiliary()
            state = args[0]
            node = next(e for e in state.events if e["stage"] == "study_map" and e["key"] == "beam")
            if attack == "duplicate":
                state.events.append(deepcopy(node))
            elif attack == "false_code":
                node["registrations"] = {"NCT00000044": ["beam#a5"]}
            elif attack == "wrong_anchor":
                node["registrations"]["NCT00000012"] = ["plate#a5"]
            elif attack == "bad_source":
                state.spans["beam#a5"]["text"] = "Unknown registration."
            elif attack == "name":
                node["name"] = "Unknown"
            else:
                node["findings"][0]["context"] = ["plate#a1"]
            self.unavailable(args)

    def test_supported_multisource_and_off_draft(self):
        for ids in (["U1", "U4"], ["U4"], ["U3", "U7"]):
            args = grouped()
            _, native, uses, rows = args
            uses[-1] = ids
            rows[-1] = full_writer.expand(native[0], dict(sentences=[
                dict(uses=ids, text=rows[-1]["text"])]))[0]
            # Even a new shared beam S cannot replace the lost plate group.
            self.unavailable(args)

    def test_alternate_typed_side_and_off_draft_result(self):
        args = grouped()
        _, native, uses, rows = args
        # The extra beam result becomes available only on its own attached U.
        unused = aliases(native)["beam#a2"]
        self.assertNotIn(unused, fp.offer(*args).data["sources"])
        uses[1] = ["U4", "U5"]
        rows[1] = full_writer.expand(native[0], dict(sentences=[
            dict(uses=uses[1], text=rows[1]["text"])]))[0]
        review = fp.offer(*args)
        targets = {k: v["sides"][1]["result"] for k, v in review.data["slots"].items()
                   if v["position"] == 4}
        gloss = aliases(native)["beam#a0"]
        self.assertEqual(set(targets.values()), {gloss, unused})
        reply = positive(fp.offer(*grouped()), 4)
        chosen, = [k for k, v in targets.items() if v == gloss]
        reply["proposal"][0]["slot"] = chosen
        reply["votes"] = {k: "standalone" for k in review.data["slots"]}
        reply["votes"][chosen] = "missing"
        self.no_op(args, review.wire, reply)
        other, = set(targets) - {chosen}
        reply["votes"][other] = "missing"
        self.no_op(args, review.wire, reply)
        reply["votes"][other] = "wrong_sides"
        self.assertEqual(fp.validate(*args, review.wire, reply)["witnesses"], [1, 2, 3])

    def test_semantic_vetoes_do_not_use_wording_as_a_trigger(self):
        for text, vote in (
                ("Both racks in one study showed a change.", "within_study"),
                ("The pooled estimate increased.", "pooled"),
                ("One paper directly compared both gauge studies.", "supported_as_cited"),
                ("At dusk, the readings may have differed.", "uncertain"),
                ("Only one study measured the brass discs.", "other")):
            args = auxiliary()
            args[3][-1]["text"] = text
            review = fp.offer(*args)
            reply = positive(review, 3)
            reply["votes"][reply["proposal"][0]["slot"]] = vote
            self.assertEqual(self.no_op(args, review.wire, reply), "invalid_reply")
            reply["proposal"] = []
            self.assertEqual(self.no_op(args, review.wire, reply), "abstained")

    def test_one_cited_report_directly_supports_both_studies(self):
        comparison = "Gloss rose more in Beryl than in Axle."
        args = auxiliary(context_line=comparison)
        args[3][-1]["text"] = "Beryl showed a larger increase in gloss than Axle."
        review = fp.offer(*args)
        self.assertIn(comparison, [review.data["sources"][s]["text"]
                                  for s in args[3][-1]["source_ids"]])
        reply = positive(review, 3)
        reply["votes"][reply["proposal"][0]["slot"]] = "supported_as_cited"
        self.no_op(args, review.wire, reply)
        reply["proposal"] = []
        self.assertEqual(self.no_op(args, review.wire, reply), "abstained")

    def test_same_shared_address_with_imperfect_upstream_roles(self):
        args = auxiliary()
        state, _, uses, _ = args
        # A repaired card lacks exact replay. The independent map still has S.
        candidate = state.answer[-1]
        event = dict(stage="study_check", key="beam", accepted=True, repair=True,
                     error=None, flags=[], response=dict(supported=True, reason="unused"),
                     result_ids=candidate["spans"][:1], candidate=candidate)
        state.events.append(event)
        review = self.proposed(args, 3, [1, 2])
        self.assertNotIn("result", review.data["paths"][uses[-1][0]])
        event["result_ids"] = candidate["spans"][1:]
        self.unavailable(args)

    def test_multiple_eligible_standalones_and_static_gap(self):
        args = auxiliary()
        _, native, uses, rows = args
        uses.insert(0, ["U1"])
        rows.insert(0, dict(text="The reading was 905%.",
                            source_ids=list(native[0]["cards"][0]["source_ids"])))
        uses.append(["U5"])
        rows.append(dict(text="Readings were taken at dusk.",
                         source_ids=list(native[0]["cards"][4]["source_ids"])))
        review = self.proposed(args, 4, [2, 3], eligible=[2, 3, 5])
        self.assertEqual(review.data["positions"], [2, 3, 4, 5])
        self.assertEqual(review.data["draft"][0]["source_ids"], rows[0]["source_ids"])
        self.assertNotIn(5, {s["position"] for slot in review.data["slots"].values()
                             for s in slot["sides"]})

    def test_exact_votes_one_selection_no_free_text(self):
        args = grouped()
        review = fp.offer(*args)
        reply = positive(review, 4)
        first, last = reply["votes"]
        proposal, = reply["proposal"]
        for bad in (None, [], {}, dict(reply, reason="ok"), dict(reply, votes={last: "missing"}),
                    dict(reply, votes=dict(reply["votes"], unknown="other")),
                    dict(reply, proposal=[proposal, proposal])):
            self.no_op(args, review.wire, bad)
        for value in ("missing", "pooled", "other", "uncertain", True, 1):
            self.no_op(args, review.wire, dict(reply, votes={first: value, last: "missing"}))
        for change in ([{key: "uncertain"} for key in proposal] +
                       [dict(slot=first), dict(slot=True), dict(position=4), dict(sides=[]),
                        dict(text="Revised."), dict(source_ids=[]), dict(quote="literal")]):
            self.no_op(args, review.wire, dict(reply, proposal=[dict(proposal, **change)]))

    def test_static_gap_first_target_and_witness_mapping(self):
        args = grouped()
        _, _, uses, rows = args
        for seq in (uses, rows):
            seq.insert(0, seq.pop())
        uses.insert(2, ["U5"])
        rows.insert(2, dict(text="Another 979 readings.", source_ids=["S999"]))
        review = self.proposed(args, 1, [2, 4, 5])
        self.assertEqual(review.data["positions"], [1, 2, 4, 5])
        self.assertEqual(review.data["draft"][2], dict(rows[2], position=3))
        self.assertNotIn("S999", review.data["sources"])
        self.no_op(args, b"stale", positive(review, 1), [1, 2, 4, 5])

    def test_no_offer_still_lists_static_positions_and_no_unbound_neighbors(self):
        args = auxiliary()
        args[3][-1]["text"] = "The reading was 908%."
        self.unavailable(args)
        self.no_op(args, eligible=[1, 2])
        args = grouped()
        args[2].append(["U1"])
        args[3].append(deepcopy(args[3][2]))
        self.unavailable(args)
        for bad in (None, [], ["U404"], ["U1", "U1"], [False]):
            args = grouped()
            args[2][0] = bad
            self.unavailable(args)

    def test_stale_request_reply_and_projection(self):
        args = auxiliary()
        review = fp.offer(*args)
        reply = positive(review, 3)
        for bad in (review.wire + b" ", review.wire.decode(), bytearray(review.wire), None):
            self.no_op(args, bad, reply, [1, 2, 3])
        args[3][1]["text"] += " "
        self.no_op(args, review.wire, reply)
        self.no_op(args, fp.offer(*args).wire, reply)
        args[1][1].clear()
        self.unavailable(args)
        args = grouped()
        args[0].events.append(dict(stage="full_writer_write"))
        self.unavailable(args)

    def test_budgets_and_shape(self):
        args = grouped()
        limit = 32768 - 1024 - wc.CAP["local"]
        args[3][0]["text"] += "x" * (limit - len(fp.offer(*args).wire))
        self.assertEqual(len(fp.offer(*args).wire), limit)
        args[3][0]["text"] += "x"
        self.unavailable(args)
        state, native, uses, rows = auxiliary()
        for args in ((None, native, uses, rows), (state, native, uses[:1], rows),
                     (state, native, uses, None), (state, native, uses*4, rows*4)):
            self.unavailable(args)
        state.answer.append(dict(text="Spare " * 5000, spans=["plate#a0"]))
        self.unavailable((state, full_writer.project(state), uses, rows))


if __name__ == "__main__":
    unittest.main()
