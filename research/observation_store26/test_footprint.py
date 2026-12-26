"""Public synthetic looms only. Votes are fixtures, never model outputs."""
from copy import deepcopy
import json
import unittest

from .test_pairs import State, loom
from . import adapter, footprint as fp
from medharness import _writer_contract as wc, full_writer, relation_completion as rc


ALL = "Every loom study observed greater sparkle at dusk."
PAIR = "Aster and Bloom both found increased dusk sparkle."
NAMES = ("Aster", "Bloom", "Coil")
RESULTS = tuple(f"{n} looms showed more sparkle at dusk." for n in NAMES)
OBS = tuple(f"{n} reported a rise in dusk sparkle." for n in NAMES)


def case(*, pair=False, third=True, second="NCT00000002", line=RESULTS[1],
         supported=True, target=None):
    s = State("hidden-id", "Compare changes in sparkle across looms.")
    loom(s, "reed", RESULTS[0], "NCT00000001", extra=True)
    loom(s, "bobbin", line, second, supported=supported)
    if third:
        loom(s, "heddle", RESULTS[2], "NCT00000003")
    native = full_writer.project(s)
    uses = [["U1", "U3"], ["U4"]] + ([["U5"]] if third else []) + [["U2"]]
    texts = [*OBS[:len(uses)-1], target or (PAIR if pair else ALL)]
    rows = full_writer.expand(native[0], dict(sentences=[
        dict(uses=ids, text=text) for ids, text in zip(uses, texts)]))
    return s, native, uses, rows


def positive(args, *, pair=False, positions=None, side_positions=None, target=None):
    _, native, uses, rows = args
    positions = positions or list(range(1, len(rows)+1))
    target = target or positions[-1]
    side_positions = side_positions or positions[:2 if pair else 3]
    votes = []
    for i in positions:
        if i == target:
            kind = "missing_named_pair" if pair else "missing_all"
        else:
            kind = "standalone_result" if i in side_positions else "not_relation"
        votes.append(dict(position=i, kind=kind))
    cards = {c["id"]: c for c in native[0]["cards"]}
    sides = [dict(position=i, role="missing" if j else "cited",
                  name=NAMES[j] if pair else "", result=cards[uses[i-1][0]]["source_ids"][0],
                  observation=OBS[j][:-1], evidence=RESULTS[j][:-1])
             for j, i in enumerate(side_positions)]
    proposal = dict(position=target, predicate=rows[target-1]["text"][:-1],
                    sides=sides, decision="withhold", residual="standalone_preserves_caveats")
    return dict(votes=votes, proposal=[proposal])


class Footprint(unittest.TestCase):
    def unchanged(self, args, reply, sent=None):
        if sent is None:
            sent = fp.offer(*args).wire
        got = fp.validate(*args, sent, reply)
        self.assertEqual(got["status"], "no_op")
        self.assertEqual(got["withheld"], [])
        self.assertEqual(got["rows"], args[3])
        return got

    def proposed(self, args, reply, target):
        before = deepcopy((args, reply))
        review = fp.offer(*args)
        self.assertIsInstance(review, adapter.Review)
        got = fp.validate(*args, review.wire, reply)
        self.assertEqual(got["status"], "proposed", got)
        self.assertEqual(got["independence"], "unknown")
        self.assertEqual(got["withheld"], [target])
        self.assertEqual(got["eligible"], [i for i in review.data["positions"] if i != target])
        self.assertEqual(got["rows"], args[3][:target-1] + args[3][target:])
        got["rows"][0]["source_ids"].clear()
        self.assertEqual(before, (args, reply))
        return review

    def test_rephrased_all_shared_address_complementary_cards_and_context(self):
        args = case()
        state, native, uses, rows = args
        self.assertNotIn(ALL, [c["text"] for c in native[0]["cards"]])
        self.assertIsNone(rc.offer(state, *native[:2], uses, rows))
        review = self.proposed(args, positive(args), 4)
        paths = review.data["paths"]
        self.assertEqual(paths["U1"]["direct"], paths["U2"]["direct"])
        self.assertEqual(paths["U1"]["direct"], paths["U3"]["context"])
        self.assertTrue(set(paths["U1"]["direct"]).isdisjoint(paths["U3"]["direct"]))
        self.assertEqual(paths["U1"]["report"], "PMID: reed")
        self.assertEqual(review.data["positions"], [1, 2, 3, 4])

    def test_payload_budget_privacy_and_detachment(self):
        args = case()
        s, native, _, rows = args
        for ev in s.events:
            if ev["stage"] == "report_check":
                ev["response"]["reason"] = "secret reasoning"
        s.events.append(dict(stage="scope_pool", error=None, gold="secret gold"))
        before = deepcopy(args)
        review = fp.offer(*args)
        data = review.data
        self.assertEqual(set(data), {"question", "positions", "draft", "paths", "sources"})
        self.assertEqual(data["sources"], native[0]["sources"])
        self.assertEqual([r["text"] for r in data["draft"]], [r["text"] for r in rows])
        wire = review.wire
        self.assertEqual(wire, wc.wire("local", *review))
        request = json.loads(wire)
        self.assertEqual(request["model"], wc.GPT)
        self.assertEqual(request["reasoning_effort"], "low")
        self.assertEqual(request["max_tokens"], wc.CAP["local"])
        for hidden in (b"secret", b"hidden-id", b"unseen note", b"flags", b"accepted",
                       b"NCT", b"report_check", b"study_map", b"reed#a", b"supported\""):
            self.assertNotIn(hidden, wire)
        data["paths"]["U1"]["source_ids"].clear()
        data["sources"].clear()
        data["draft"][0]["source_ids"].reverse()
        data["draft"][0]["uses"].reverse()
        self.assertEqual(args, before)
        self.assertEqual(full_writer.project(s), native)
        self.assertEqual(fp.offer(*args).wire, wire)

    def test_two_names_with_and_without_unrelated_third(self):
        for third in (True, False):
            args = case(pair=True, third=third)
            self.proposed(args, positive(args, pair=True), len(args[3]))

    def test_named_pair_second_report_cited_and_shared_u(self):
        args = case(pair=True, third=False)
        args[2][-1] = ["U4"]
        args[3][-1]["source_ids"] = list(args[3][1]["source_ids"])
        reply = positive(args, pair=True)
        self.unchanged(args, reply)
        left, right = reply["proposal"][0]["sides"]
        left["role"], right["role"] = "missing", "cited"
        self.proposed(args, reply, 3)

    def test_named_pair_anchors_are_not_title_guesses(self):
        args = case(pair=True)
        for wrong in ("", "Aster", "Bloom looms", "Bloo", "bobbin", "loom"):
            reply = positive(args, pair=True)
            reply["proposal"][0]["sides"][1]["name"] = wrong
            self.unchanged(args, reply)
        args = case(pair=True, target="Aster and bobbin both found increased dusk sparkle.")
        reply = positive(args, pair=True)
        reply["proposal"][0]["sides"][1]["name"] = "bobbin"
        self.unchanged(args, reply)

    def test_no_cross_report_decision(self):
        for text, vote in (
            ("Both loom groups showed greater sparkle.", "not_relation"),
            ("Both the red and brass shuttles were tested in each subgroup.", "not_relation"),
            ("A pooled analysis found increased sparkle.", "not_relation"),
            ("The paper reports increased sparkle in its two studies.", "not_relation"),
            ("The same loom showed improvement at follow-up.", "not_relation"),
            ("By contrast, Bloom showed an increase.", "not_relation"),
            ("Only Aster reported a significant increase.", "uncertain"),
            ("The two studies may overlap, so agreement remains unclear.", "uncertain"),
            ("Across looms, the estimates rose.", "supported_as_cited"),
        ):
            with self.subTest(text=text):
                args = case(target=text)
                reply = positive(args)
                reply["votes"][-1]["kind"] = vote
                self.unchanged(args, reply)
                reply["proposal"] = []
                self.assertEqual(self.unchanged(args, reply)["reason"], "abstained")

    def test_caveat_or_unsafe_residual_and_contradiction(self):
        args = case(target="All studies found more sparkle, but precision was unclear.")
        for change in (dict(residual="uncertain"), dict(decision="keep"),
                       dict(decision=True), dict(position=1), dict(text="Edited."),
                       dict(source_ids=["S2"])):
            reply = positive(args)
            reply["proposal"][0].update(change)
            self.unchanged(args, reply)
        for vote in ("uncertain", "not_relation", "supported_as_cited", "missing_all"):
            reply = positive(args)
            reply["votes"][1]["kind"] = vote
            self.unchanged(args, reply)

    def test_coverage_order_and_closed_types(self):
        args = case()
        reply = positive(args)
        votes = reply["votes"]
        for bad in (None, [], {}, dict(reply, reasoning="ignore"), dict(reply, votes=votes[1:]),
                    dict(reply, votes=votes[::-1]), dict(reply, votes=[votes[1]] + votes[1:]),
                    dict(reply, proposal=reply["proposal"] * 2)):
            self.unchanged(args, bad)
        for value in (1.0, True, "1", -1, 11):
            reply = positive(args)
            reply["votes"][0]["position"] = value
            self.unchanged(args, reply)
        sides = positive(args)["proposal"][0]["sides"]
        for bad in ([], sides[:1], sides[1:], sides[:-1], sides[::-1], [sides[0]] * 3):
            reply = positive(args)
            reply["proposal"][0]["sides"] = bad
            self.unchanged(args, reply)

    def test_predicate_observation_and_source_anchors(self):
        args = case()
        for bad in ("", "Every", "Every loom stud", " ", "Across all reports", ALL.lower()):
            reply = positive(args)
            reply["proposal"][0]["predicate"] = bad
            self.unchanged(args, reply)
        for change in (dict(position=4), dict(position=2), dict(result="S999"),
                       dict(role="missing"), dict(evidence="Brass looms ran at dawn."),
                       dict(observation="Aster showed more sparkle"), dict(observation="Aster"),
                       dict(evidence="more sparkle at dusk"), dict(name="Aster")):
            reply = positive(args)
            reply["proposal"][0]["sides"][0].update(change)
            self.unchanged(args, reply)
        args = case(target="All studies agree that all studies agree about sparkle.")
        reply = positive(args)
        reply["proposal"][0]["predicate"] = "studies agree"
        self.unchanged(args, reply)

    def test_distinct_missing_side_cannot_be_same_report_or_same_line(self):
        args = case()
        reply = positive(args)
        first, second, _ = reply["proposal"][0]["sides"]
        second.update(result=first["result"], evidence=first["evidence"])
        self.unchanged(args, reply)
        args[2][1] = ["U2"]
        args[3][1] = dict(args[3][-1], text=OBS[1])
        self.unchanged(args, reply)

    def test_context_cannot_supply_result_on_its_own(self):
        args = case()
        state, native, uses, rows = args
        reply = positive(args)
        uses[0] = ["U3"]
        rows[0]["source_ids"] = list(native[0]["cards"][2]["source_ids"])
        sid = reply["proposal"][0]["sides"][0]["result"]
        self.assertIn(sid, rows[0]["source_ids"])
        self.unchanged(args, reply)
        # A different genuine result from this report still cannot replace the shared anchor.
        reply = positive(args)
        reply["proposal"][0]["sides"][0]["evidence"] = "Ribbon tilt was 19%"
        self.unchanged(args, reply)

    def test_unknown_ambiguous_repeated_registrations_and_failed_replay(self):
        for args in (case(second=""), case(second="NCT00000001"),
                     case(second="NCT00000002 and NCT00000009"), case(supported=False),
                     case(line=RESULTS[0])):
            review = fp.offer(*args)
            if review:
                self.assertFalse(review.data["paths"]["U4"]["direct"])
            self.unchanged(args, positive(args), review.wire if review else b"stale")
        for code in ("", "NCT00000001", "NCT00000002 and NCT00000009"):
            self.assertIsNone(fp.offer(*case(third=False, second=code)))
        for field in ("pmcid", "doi", "title"):
            s, _, uses, rows = case()
            s.docs["reed"][field] = "DUP"
            s.docs["bobbin"][field] = "dup"
            self.assertIsNone(fp.offer(s, full_writer.project(s), uses, rows))

    def test_ineligible_primary_and_map_edges(self):
        for kind in ("Review", "Clinical Trial Protocol", "Meta-Analysis"):
            args = case()
            args[0].docs["bobbin"]["pub_types"] = [kind]
            self.unchanged(args, positive(args))
        args = case()
        node = next(e for e in args[0].events if e["stage"] == "study_map" and e["key"] == "bobbin")
        node["edges"]["conditions"] = ["bobbin#a0"]
        node["findings"][0]["bindings"]["conditions"] = ["bobbin#a0"]
        self.unchanged(args, positive(args))
        args = case()
        args[0].events.append(deepcopy(node))
        self.unchanged(args, positive(args))

    def test_replay_per_card_even_when_alias_has_another_path(self):
        args = case()
        check = next(e for e in args[0].events if e["stage"] == "report_check")
        check["accepted"] = False
        self.assertFalse(fp.offer(*args).data["paths"]["U1"]["direct"])
        self.unchanged(args, positive(args))

    def test_skipped_static_rows_do_not_renumber_or_supply_evidence(self):
        for bad in (dict(text="The count was 932.", source_ids=[]),
                    dict(text="Unexpected 932.", source_ids=None),
                    dict(text="Extra sentence. Another one.", source_ids=None),
                    dict(text="Unbound.", source_ids=["S999"])):
            args = case()
            _, native, uses, rows = args
            if bad["source_ids"] is None:
                bad["source_ids"] = list(native[0]["cards"][1]["source_ids"])
            uses.insert(1, ["U2"])
            rows.insert(1, bad)
            positions = [1, 3, 4, 5]
            reply = positive(args, positions=positions)
            review = self.proposed(args, reply, 5)
            self.assertEqual(review.data["positions"], positions)
            self.assertEqual(review.data["draft"][1], dict(position=2, text=bad["text"]))
            reply["proposal"][0]["sides"][1]["position"] = 2
            self.unchanged(args, reply)

    def test_multiple_cues_no_cascade_no_partial_proposal(self):
        args = case()
        args[2].append(["U2"])
        args[3].append(dict(args[3][-1], text=PAIR))
        reply = positive(args, target=4)
        reply["votes"][-1]["kind"] = "missing_named_pair"
        self.unchanged(args, reply)
        second = positive(args, pair=True)["proposal"][0]
        reply["proposal"].append(second)
        self.unchanged(args, reply)

    def test_target_first_and_original_side_order(self):
        args = case()
        for seq in args[2:]:
            seq.insert(0, seq.pop())
        reply = positive(args, target=1, side_positions=[2, 3, 4])
        self.proposed(args, reply, 1)
        reply["proposal"][0]["sides"].reverse()
        self.unchanged(args, reply)

    def test_multireport_citation_is_never_a_single_side(self):
        for index in (0, -1):
            args = case()
            args[2][index] = ["U1", "U4"]
            args[3][index] = full_writer.expand(args[1][0], dict(sentences=[
                dict(uses=args[2][index], text=args[3][index]["text"])]))[0]
            self.unchanged(args, positive(args))

    def test_native_relation_append_is_visible_and_frozen(self):
        args = case()
        s, native, uses, rows = args
        pl, aliases, _ = native
        uses[0] = ["U1"]
        rows[0]["source_ids"] = list(pl["cards"][0]["source_ids"])
        rows[-1]["text"] = pl["cards"][1]["text"]
        plan = rc.offer(s, pl, aliases, uses, rows)
        self.assertEqual(plan["position"], 4)
        expanded, _ = rc.apply(rows, plan, dict(decision="bind_higher", witnesses=[
            dict(result=x["result"], direction="higher") for x in plan["sides"]]))
        args = s, native, uses, expanded
        review = fp.offer(*args)
        self.assertEqual(review.data["positions"], [1, 2, 3, 4])
        self.assertEqual(review.data["draft"][-1]["source_ids"], expanded[-1]["source_ids"])
        self.unchanged(args, positive(args))
        for changed in (expanded[-1]["source_ids"][:-1],
                        expanded[-1]["source_ids"][:2] + expanded[-1]["source_ids"][2:][::-1]):
            forged = deepcopy(args)
            forged[3][-1]["source_ids"] = changed
            self.assertNotIn(4, fp.offer(*forged).data["positions"])
            self.unchanged(forged, positive(args), review.wire)

    def test_stale_forged_or_post_writer(self):
        args = case()
        review = fp.offer(*args)
        sent = review.wire
        reply = positive(args)
        review.data["draft"][0]["source_ids"].clear()
        for stale in (review.wire, sent + b" ", bytearray(sent), sent.decode()):
            self.unchanged(args, reply, stale)
        for index in (0, 1, 2):
            forged = deepcopy(args)
            if index == 0:
                forged[1][0]["cards"][0]["text"] = "New claim."
            elif index == 1:
                forged[1][1].clear()
            else:
                forged[1][2].append(1)
            self.assertIsNone(fp.offer(*forged))
            self.unchanged(forged, reply, sent)
        args[3][0]["text"] += " "
        self.unchanged(args, reply, sent)
        args[0].events.append(dict(stage="full_writer_write"))
        self.assertIsNone(fp.offer(*args))
        self.unchanged(args, reply, sent)

    def test_shapes_positions_and_no_last_answer(self):
        args = case()
        s, native, uses, rows = args
        for invalid in ((None, native, uses, rows), (s, None, uses, rows),
                        (s, native, uses[:1], rows), (s, native, [], []),
                        (s, native, uses[:1], rows[:1]), (s, native, uses[:2], rows[:2]),
                        (s, native, uses, None)):
            self.assertIsNone(fp.offer(*invalid))
            self.unchanged(invalid, positive(args), b"bad")
        for bad in (["U1", "U1"], ["U404"], "U2", [], [True]):
            forged = deepcopy(args)
            forged[2][1] = bad
            self.assertEqual(fp.offer(*forged).data["positions"], [1, 3, 4])
            self.unchanged(forged, positive(args))

    def test_methods_veto_despite_design_fact_on_checked_result_path(self):
        method = "Methods: We enrolled looms and randomly assigned colors."
        args = case(line=method)
        path = fp.offer(*args).data["paths"]["U4"]
        self.assertTrue(path["result"])
        self.assertEqual(path["direct"], [])
        reply = positive(args)
        reply["proposal"][0]["sides"][1]["evidence"] = method
        self.unchanged(args, reply)

    def test_unbound_but_static_clean_neighbor_cannot_be_laundered(self):
        args = case()
        args[2].append(["U2"])
        args[3].append(deepcopy(args[3][1]))
        review = fp.offer(*args)
        self.assertEqual(review.data["positions"], [1, 2, 3, 4])
        self.unchanged(args, positive(args, positions=[1, 2, 3, 4]))

    def test_distinct_observations_must_survive(self):
        args = case()
        args[3][1]["text"] = OBS[0]
        reply = positive(args)
        reply["proposal"][0]["sides"][1]["observation"] = OBS[0][:-1]
        self.unchanged(args, reply)

    def test_missing_side_not_recoverable_from_an_unused_card(self):
        args = case()
        # U4 is in the Writer projection but never used by the draft.
        args[2][1] = ["U3"]
        args[3][1]["source_ids"] = list(args[1][0]["cards"][2]["source_ids"])
        review = fp.offer(*args)
        self.assertNotIn("U4", review.data["paths"])
        self.assertNotIn(RESULTS[1].encode(), review.wire)
        reply = positive(args)
        reply["proposal"][0]["sides"][1]["result"] = args[1][0]["cards"][3]["source_ids"][0]
        self.unchanged(args, reply)

    def test_native_admission_can_still_reject_the_entire_remainder(self):
        args = case()
        review = fp.offer(*args)
        audit = fp.validate(*args, review.wire, positive(args))
        self.assertEqual(audit["withheld"], [4])
        calls = []

        def reject(tag, system, data, schema):
            calls.append(tag)
            if tag == "local":
                return dict(sentences=[dict(index=c["index"], supported=c["index"] != 2,
                                            defect="") for c in data["cases"]])
            self.assertEqual([c["index"] for c in data["answer"]], [1, 3])
            return dict(reject=[], residual_safe=False, defect="incomplete")

        payload = args[1][0]
        checks = wc.admit(payload["sources"], audit["rows"], payload["question"], reject)
        self.assertEqual(calls, ["local", "whole"])
        self.assertEqual(checks["final_indices"], [])
        self.assertEqual(checks["status"], "residual_unresolved")
        self.assertNotIn("final_indices", audit)

    def test_baseline_writer_wire_also_has_to_fit(self):
        args = case()
        s, _, uses, rows = args
        s.answer.append(dict(text="unused " * 5000, spans=["reed#a0"]))
        self.assertIsNone(fp.offer(s, full_writer.project(s), uses, rows))

    def test_native_position_cap_and_local_wire_boundary(self):
        args = case()
        _, _, uses, rows = args
        for _ in range(6):
            uses.append(["U4"])
            rows.append(deepcopy(rows[1]))
        review = fp.offer(*args)
        self.assertEqual(review.data["positions"], list(range(1, 11)))
        self.proposed(args, positive(args, target=4), 4)
        uses.append(["U4"])
        rows.append(deepcopy(rows[1]))
        self.assertIsNone(fp.offer(*args))
        self.unchanged(args, positive(args, target=4), review.wire)
        args = case()
        limit = 32768 - wc.CAP["local"] - 1024
        args[3][0]["text"] += "x" * (limit - len(fp.offer(*args).wire))
        self.assertEqual(len(fp.offer(*args).wire), limit)
        args[3][0]["text"] += "x"
        self.assertIsNone(fp.offer(*args))


if __name__ == "__main__":
    unittest.main()
