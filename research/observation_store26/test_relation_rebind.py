"""CPU-only forced votes over fictional gauges. No inference or transport."""

from copy import deepcopy
import json
import unittest

from . import adapter, relation_rebind as rr
from .test_footprint_slots import State, aliases, auxiliary, expand, grouped, report
from . import footprint_slots
from medharness import _writer_contract as wc, full_writer


def positive(review, slot, direction):
    """00 fixture only. Force a result-only response for an exact offered slot ID."""
    if direction not in ("higher", "lower"):
        raise ValueError("name an explicit direction")
    data = review.data
    choice = data["slots"][slot]
    target = choice["position"]
    sides = []
    for address in choice["sides"]:
        row = data["evidence"][str(address["position"])][address["result"]]
        sides.append(dict(
            address, primary=list(row["primary"]), conditions=[], basis="result_only",
            target_direction=direction, witness_direction=direction, result_direction=direction,
            primary_direction=direction,
            identity="distinct_primary_exact", observation="standalone_direct",
            comparator="own_comparator_exact", endpoint="same", units="same_scale",
            population_arm="matched", time="matched", scope="matched",
            evidence="direct_result_primary_sufficient"))
    votes = {}
    for name, other in data["slots"].items():
        if other["position"] == target:
            votes[name] = "select" if name == slot else "wrong_mapping"
        elif any(side["position"] == other["position"] for side in sides):
            votes[name] = "standalone"
        else:
            votes[name] = "not_target"
    return dict(votes=votes, proposal=[dict(
        menu=data["menu"], slot=slot, position=target, direction=direction,
        role="cross_report", predicate="descriptive_direction", coverage="all_and_only",
        gap="missing_direct_results", comparison="common_outcome_comparable",
        final="fully_entailed_as_written", sides=sides)])


def gauges(direction="higher", *, second=None, repeats=False, registered=False, third=False):
    state = State("not-visible", "Compare dusk gloss in the two reports.")
    comparison = f"{direction} gloss on the upper rack than on the lower rack"
    lines = []
    instruments = [("plate", "Axle"), ("beam", "Beryl")]
    if third:
        state.question = "Compare dusk gloss in the three reports."
        instruments.append(("rack", "Crown"))
    for i, (key, name) in enumerate(instruments):
        text = f"{name} measured {comparison} for brass discs in gloss units."
        if i and second:
            text = second
        context = (2, 4, 6) if registered and i else (2, 4)
        add, (direct,) = report(state, key, name, f"NCT0000001{i+1}", text,
                                groups=(((1,), context),), checks=((1, *context),))
        lines.append(([direct], f"{name} measured {comparison} for brass discs."))
        if i and repeats:
            extra = add("A second beam observation.", 1)
            lines.append(([extra], f"In Beryl the readings showed {comparison}."))
    scope = "All three" if third else "Both"
    lines.append((lines[0][0].copy(), f"{scope} reports found {comparison} for brass discs."))
    return expand(state, lines)


def choose(review, target):
    return next(k for k, v in review.data["slots"].items() if v["position"] == target)


def replace_uses(args, i, cards):
    _, native, uses, rows = args
    uses[i] = cards
    rows[i], = full_writer.expand(native[0], dict(sentences=[dict(uses=cards, text=rows[i]["text"])]))


def switches(spec, value):
    """Every other enum, every other position, and invalid decoded types at every leaf."""
    kind = spec["type"]
    if kind == "object":
        for key, child in spec["properties"].items():
            for change in switches(child, value[key]):
                yield {**value, key: change}
    elif kind == "array":
        for i, item in enumerate(value):
            for change in switches(spec["items"], item):
                yield value[:i] + [change] + value[i+1:]
    else:
        values = spec.get("enum", ())
        if kind == "integer":
            values = range(spec["minimum"], spec["maximum"] + 1)
        yield from (v for v in values if v != value)
        yield True
        yield None


class Rebind(unittest.TestCase):
    def no_op(self, args, sent, reply, eligible=None):
        result = rr.validate(*args, sent, reply)
        self.assertEqual(result, dict(status="no_op", reason=result["reason"], rows=args[3],
                                     position=None, added=[], witnesses=[], independence="unknown",
                                     eligible=eligible if eligible is not None else
                                     list(range(1, len(args[3])+1))), reply)
        return result

    def proposed(self, args, review, reply, added, witnesses, eligible=None):
        original = deepcopy(args[3])
        target = reply["proposal"][0]["position"]
        result = rr.validate(*args, review.wire, reply)
        expected = deepcopy(original)
        expected[target-1] = dict(expected[target-1],
                                  source_ids=original[target-1]["source_ids"] + added)
        self.assertEqual(result, dict(status="proposed", reason="append_citations", rows=expected,
                                     position=target, added=added, witnesses=witnesses,
                                     independence="unknown", eligible=eligible if eligible is not None
                                     else list(range(1, len(original)+1))))
        self.assertEqual(args[3], original)
        result["rows"][0]["source_ids"].clear()
        self.assertEqual(args[3], original)

    def test_both_directions_wire_and_exact_original_menu(self):
        for direction in ("higher", "lower"):
            args = gauges(direction)
            review = rr.offer(*args)
            self.assertIsInstance(review, adapter.Review)
            for k, v in footprint_slots.offer(*args).data.items():
                self.assertEqual(review.data[k], v)
            wire = json.loads(review.wire)
            self.assertEqual((wire["model"], wire["reasoning_effort"]), (wc.GPT, "low"))
            self.assertEqual(review.wire, wc.wire("local", *review))
            self.assertTrue(adapter._fits(review.wire, "local"))
            self.assertNotIn(b"NCT000", review.wire)
            self.assertNotIn(b"not-visible", review.wire)
            reply = positive(review, choose(review, 3), direction)
            self.proposed(args, review, reply, [args[3][1]["source_ids"][0]], [1, 2])
            with self.assertRaises(ValueError):
                positive(review, choose(review, 3), "unknown")

    def test_three_direct_comparisons_and_shared_list_inputs(self):
        args = gauges("lower", third=True)
        rows = args[3]
        rows[-1]["source_ids"] = rows[0]["source_ids"]
        review = rr.offer(*args)
        reply = positive(review, choose(review, 4), "lower")
        self.proposed(args, review, reply, [rows[1]["source_ids"][0], rows[2]["source_ids"][0]],
                      [1, 2, 3])
        reply["proposal"][0]["sides"][2]["primary_direction"] = "higher"
        self.no_op(args, review.wire, reply)

    def test_every_one_field_contradiction(self):
        count = 0
        for args in (gauges(), grouped(), gauges(repeats=True)):
            review = rr.offer(*args)
            reply = positive(review, choose(review, len(args[3])), "higher")
            for switched in switches(review.schema, reply):
                self.no_op(args, review.wire, switched)
                count += 1
        self.assertGreater(count, 1000)

    def test_every_slot_and_repeated_addresses_are_position_bound(self):
        args = gauges(repeats=True)
        review = rr.offer(*args)
        slots = review.data["slots"]
        self.assertEqual(sum(v["position"] == 4 for v in slots.values()), 2)
        for name, slot in slots.items():
            reply = positive(review, name, "higher")
            self.proposed(args, review, reply, [s["result"] for s in slot["sides"]
                                               if s["role"] == "missing"],
                          [s["position"] for s in slot["sides"]])
        a, b = [k for k, v in slots.items() if v["position"] == 4]
        old = positive(review, a, "higher")
        new = positive(review, b, "higher")
        new["proposal"][0]["sides"] = old["proposal"][0]["sides"]
        self.no_op(args, review.wire, new)
        for bad in ("select", "uncertain", "competing", "standalone", "not_target"):
            old["votes"][b] = bad
            self.no_op(args, review.wire, old)

    def test_supplement_and_held_but_uncited_card_never_transfer(self):
        for args in (auxiliary(), auxiliary(alias_groups=(((3,), (2,)),),
                                            alias_line="Background: The Axle gauge was catalogued earlier.")):
            _, native, _, rows = args
            labels = aliases(native)
            review = rr.offer(*args)
            reply = positive(review, choose(review, 3), "higher")
            missing, cited = reply["proposal"][0]["sides"]
            self.assertEqual(missing["primary"], rows[0]["source_ids"][:2])
            self.assertEqual(cited["primary"], rows[1]["source_ids"])
            self.assertNotIn(labels["beam#a4"], review.data["sources"])
            self.assertNotIn(b"On the rim,", review.wire)
            self.assertEqual(missing["role"], "missing")
            self.assertEqual(cited["role"], "cited")
            missing["basis"] = "needs_conditions"
            for bad in ("rim#a0", "rim#a1", "beam#a1", "beam#a4", "beam#t", "plate#a0"):
                missing["conditions"] = [labels[bad]]
                self.no_op(args, review.wire, reply)
            missing["conditions"] = [labels["plate#a1"]]
            self.proposed(args, review, reply, [labels["plate#a0"], labels["plate#a1"]], [1, 2])
            cited["basis"] = "needs_conditions"
            cited["conditions"] = [labels["beam#a1"]]
            self.proposed(args, review, reply,
                          [labels["plate#a0"], labels["plate#a1"], labels["beam#a1"]], [1, 2])

    def test_registration_and_duplicate_or_reversed_conditions(self):
        args = gauges(registered=True)
        review = rr.offer(*args)
        reply = positive(review, choose(review, 3), "higher")
        cited, missing = reply["proposal"][0]["sides"]
        result, method, time, registration = args[3][1]["source_ids"]
        self.assertNotIn(registration, missing["primary"])
        missing["basis"] = "needs_conditions"
        for bad in ([], [method, method], [time, method], [registration], [result],
                    [cited["result"]], ["S999"], [True]):
            missing["conditions"] = bad
            self.no_op(args, review.wire, reply)
        missing["conditions"] = [method, time]
        self.proposed(args, review, reply, [result, method, time], [1, 2])
        cited.update(basis="needs_conditions", conditions=cited["primary"][1:])
        self.no_op(args, review.wire, reply)  # already on target

    def test_multiple_reports_reverse_order_static_gap_original_indices(self):
        args = grouped()
        _, native, uses, rows = args
        for seq in (uses, rows):
            seq.insert(0, seq.pop())
        uses.insert(2, ["U5"])
        rows.insert(2, dict(text="A spare reading.", source_ids=["S999"]))
        review = rr.offer(*args)
        self.assertEqual(review.data["draft"][2], dict(rows[2], position=3))
        self.assertNotIn("S999", review.data["sources"])
        reply = positive(review, choose(review, 1), "higher")
        labels = aliases(native)
        self.proposed(args, review, reply, [labels["beam#a0"], labels["rack#a0"]],
                      [2, 4, 5], [1, 2, 4, 5])
        reply["proposal"][0]["sides"].reverse()
        self.no_op(args, review.wire, reply, [1, 2, 4, 5])

    def test_same_row_different_result_candidates_and_wrong_selection(self):
        args = grouped()
        replace_uses(args, 1, ["U4", "U5"])
        review = rr.offer(*args)
        gloss = aliases(args[1])["beam#a0"]
        options = {v["sides"][1]["result"]: k for k, v in review.data["slots"].items()
                   if v["position"] == 4}
        roughness, = set(options) - {gloss}
        reply = positive(review, options[gloss], "higher")
        self.proposed(args, review, reply, [gloss, aliases(args[1])["rack#a0"]], [1, 2, 3])
        wrong = positive(review, options[roughness], "higher")
        wrong["proposal"][0]["sides"] = reply["proposal"][0]["sides"]
        self.no_op(args, review.wire, wrong)
        side = reply["proposal"][0]["sides"][1]
        side.update(basis="needs_conditions", conditions=[roughness])
        self.no_op(args, review.wire, reply)

    def test_heterogeneous_quantities_and_predicates_are_model_votes(self):
        args = gauges(second="Beryl measured higher mass in grams for the upper versus lower rack.")
        args[3][-1]["text"] = "Both reports found higher readings on the upper rack."
        review = rr.offer(*args)
        reply = positive(review, choose(review, 3), "higher")
        # Deliberately false consensus is structurally valid. Only the model
        # knows what the measurements mean. This is a forced failure control.
        self.proposed(args, review, reply, [args[3][1]["source_ids"][0]], [1, 2])
        for field, value in (("units", "different"), ("endpoint", "different"),
                             ("result_direction", "lower"), ("evidence", "conflict")):
            veto = deepcopy(reply)
            veto["proposal"][0]["sides"][1][field] = value
            self.no_op(args, review.wire, veto)
        for predicate, text in (
            ("separate_significance", "Both comparisons were significant."),
            ("significance_difference", "The reports disagreed because only one was significant."),
            ("interaction", "The rack effect depended on the report."),
            ("superiority", "Axle outperformed Beryl."),
            ("equivalent_magnitude", "The effects in both reports were equal."),
            ("unclassified", "The results were interesting."),
        ):
            args[3][-1]["text"] = text
            review = rr.offer(*args)
            reply = positive(review, choose(review, 3), "higher")
            reply["proposal"][0]["predicate"] = predicate
            self.no_op(args, review.wire, reply)

    def test_no_proposal_closed_types_exact_sets_order_and_reversed_roles(self):
        args = gauges()
        review = rr.offer(*args)
        reply = positive(review, choose(review, 3), "lower")
        p, = reply["proposal"]
        a, b = p["sides"]
        first, last = reply["votes"]
        abstain = dict(votes={first: "uncertain", last: "uncertain"}, proposal=[])
        self.assertEqual(self.no_op(args, review.wire, abstain)["reason"], "abstained")
        for bad in (None, [], {}, dict(reply, reason="ok"), dict(reply, proposal=[p, p]),
                    dict(reply, votes={last: "select"}), dict(reply, votes=dict(reply["votes"], x="select")),
                    dict(reply, votes={first: "select", last: "standalone"}),
                    dict(reply, votes={first: "select", last: "select"})):
            self.no_op(args, review.wire, bad)
        for change in (dict(position=3.0), dict(slot=True), dict(text="Altered."), dict(quote="words"),
                       dict(sides=[]), dict(sides=[a]), dict(sides=[a, a]), dict(sides=[b, a]),
                       dict(sides=[a, b, b]), dict(sides=[a, dict(b, position=True)]),
                       dict(sides=[a, dict(b, primary=b["primary"] * 2)]),
                       dict(sides=[a, dict(b, primary=b["primary"][::-1])]),
                       dict(sides=[a, dict(b, primary=[])]),
                       dict(sides=[a, dict(b, quote="free")])):
            self.no_op(args, review.wire, dict(reply, proposal=[dict(p, **change)]))

    def test_stale_bytes_replies_detachment_and_postwriter(self):
        args = gauges()
        review = rr.offer(*args)
        sent = review.wire
        reply = positive(review, choose(review, 3), "higher")
        for wrong in (sent + b" ", sent.decode(), bytearray(sent), None, footprint_slots.offer(*args).wire):
            self.no_op(args, wrong, reply)
        review.data["draft"][0]["source_ids"].clear()
        review.data["sources"].clear()
        self.assertEqual(rr.offer(*args).wire, sent)
        args[3][1]["text"] += " "
        self.no_op(args, sent, reply)
        self.no_op(args, rr.offer(*args).wire, reply)
        args[1][1].clear()
        self.assertIsNone(rr.offer(*args))
        self.no_op(args, sent, reply, [])
        args = gauges()
        args[0].events.append(dict(stage="full_writer_write"))
        self.assertIsNone(rr.offer(*args))
        self.no_op(args, sent, reply, [])

    def test_graph_only_change_keeps_original_slot_but_invalidates_vote(self):
        args = auxiliary()
        before = rr.offer(*args)
        reply = positive(before, choose(before, 3), "higher")
        node, = [e for e in args[0].events if e["stage"] == "study_map" and e["key"] == "beam"]
        node["findings"][0]["context"] = ["beam#a3"]
        after = rr.offer(*args)
        self.assertEqual(before.data["slots"], after.data["slots"])
        self.assertNotEqual(before.data["menu"], after.data["menu"])
        self.no_op(args, after.wire, reply)
        self.no_op(args, before.wire, reply)

    def test_duplicate_input_unbound_source_absent_candidate_and_static_indices(self):
        args = gauges()
        args[3][1]["source_ids"].append(args[3][1]["source_ids"][0])
        self.assertIsNone(rr.offer(*args))
        self.no_op(args, b"", None, [1, 3])
        args = gauges()
        args[3][-1]["source_ids"].append(args[3][1]["source_ids"][1])
        self.assertIsNone(rr.offer(*args))
        self.no_op(args, b"", None, [1, 2])
        args = gauges()
        replace_uses(args, 2, ["U1", "U2"])
        self.assertIsNone(rr.offer(*args))
        self.no_op(args, b"", None)
        for args in (auxiliary(alias="Other"), auxiliary(second_code="NCT00000011"),
                     auxiliary(alias_code="NCT00000011")):
            self.assertIsNone(rr.offer(*args))
            self.no_op(args, b"", None)

    def test_witness_local_context_only_no_union_even_for_repeated_s(self):
        args = gauges(repeats=True)
        review = rr.offer(*args)
        options = [(k, s) for k, slot in review.data["slots"].items() if slot["position"] == 4
                   for s in slot["sides"] if s["position"] == 3]
        (key, address), = options
        self.assertEqual(review.data["evidence"]["3"][address["result"]]["conditions"], [])
        reply = positive(review, key, "higher")
        reply["proposal"][0]["sides"][1].update(basis="needs_conditions",
                                                 conditions=[args[3][1]["source_ids"][1]])
        self.no_op(args, review.wire, reply)

    def test_local_wire_boundary_and_malformed_inputs(self):
        args = gauges()
        limit = 32768 - 1024 - wc.CAP["local"]
        args[3][0]["text"] += "x" * (limit - len(rr.offer(*args).wire))
        review = rr.offer(*args)
        self.assertEqual(len(review.wire), limit)
        args[3][0]["text"] += "x"
        self.assertIsNone(rr.offer(*args))
        self.no_op(args, review.wire, positive(review, choose(review, 3), "higher"))
        state, native, uses, rows = gauges()
        for bad in ((None, native, uses, rows), (state, None, uses, rows),
                    (state, native, uses, None), (state, native, uses*4, rows*4),
                    (state, native, uses[:-1], rows)):
            self.assertIsNone(rr.offer(*bad))
            self.no_op(bad, None, None, [])


if __name__ == "__main__":
    unittest.main()
