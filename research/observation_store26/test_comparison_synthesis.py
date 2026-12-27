"""Fictional tile workshops. All requests and scripted replies stay in memory."""

from copy import deepcopy
from hashlib import sha256
import unittest

from medharness import _writer_contract as wc

from . import comparison_lead as cl, comparison_matrix as cm, comparison_synthesis as cs


TAGS = ("relation_write", "relation_left", "relation_right", "relation_local", "relation_whole")
ROLES = ("write", "local", "local", "local", "whole")
# Prompt digests from b65a1b7d:medharness/full_relation.py with the shared contract.
PROMPTS = {
    "_WRITE": "fb4f539e43dfc9ae0e69250d182092760c3189dbecec1c33d611bbde9636b3bf",
    "_SIDE": "5360b878a9329d94f0e327132d8fdbb791bdf523068f576726c91d7c41ef9464",
    "_RELATION": "8eef30b535b90dc6de3ca122d1370a8e1af161ae34712640d34b610c8ea0ea05",
    "_WHOLE": "ffa7dbec16d6c778139db43ae09bc2f167034e90006a309d6c4024161e996e72",
}

LEFT, RIGHT = ["S6", "S4", "S1"], ["S2", "S5", "S3"]
A = "Flint reported a significant gain of 12 tiles per shift with the new press versus the old press"
B = "Quartz reported a nonsignificant gain of 7 tiles per shift with the new press versus the old press"
LEAD = "Private lead claims Quartz outperformed Flint."
HINT = "Untrusted card wording."
DEFECT = "Private verifier note."


def workshops():
    sources = {}

    def source(sid, name, text):
        sources[sid] = dict(record_id="shop-" + name, title=name + " ledger", year=None,
                            view="fulltext", section="Log", text=text)

    source("S1", "Flint", "Flint used equal shifts for both presses.")
    source("S2", "Quartz", "Quartz made 22 blue tiles.")
    source("S3", "Quartz", "Quartz used equal shifts for both presses.")
    source("S4", "Flint", A + ".")
    source("S5", "Quartz", B + ".")
    source("S6", "Flint", "Flint made 18 blue tiles.")
    source("S7", "Clay", "Clay recorded the shift schedules.")
    source("S8", "Sand", "Unused inventory from Sand.")
    # The shorter lead paths are themselves complete U cards. Each P side also
    # includes another result before the approved one, and a definition after it.
    paths = [LEFT, RIGHT, ["S4"], ["S5"], ["S7"], ["S8"]]
    cards = [dict(id=f"U{i}", text=HINT, source_ids=path.copy()) for i, path in enumerate(paths, 1)]
    payload = dict(question="Compare throughput and color at Flint and Quartz.", cards=cards, sources=sources)
    roles = {c["id"]: dict(result=c["source_ids"][:2], context=c["source_ids"][2:]) for c in cards[:2]}
    lead = dict(text=LEAD, paths=[["S4"], ["S5"]])
    rows = [dict(text="Quartz gained 7 tiles per shift.", source_ids=RIGHT.copy()),
            dict(text="Clay logged shifts and Flint gained 12 tiles per shift.", source_ids=["S7"] + LEFT)]
    return payload, roles, lead, rows


def freeze(multiple=False, mode="qualified_contrast"):
    payload, roles, lead, rows = workshops()
    matrix = cm.review(payload, roles)[1]["matrix"]
    decisions = {key: dict(comparison="skip", outcome="") for key in matrix}
    decisions["M4"] = dict(comparison=mode, outcome="throughput")
    if multiple:
        decisions["M1"] = dict(comparison="descriptive_only", outcome="color")
    original, audit = cm.prepare(payload, roles, decisions)
    assert original and audit["accepted"] == (2 if multiple else 1)
    pin = sha256(wc.wire("write", *original)).hexdigest()
    return [payload, roles, original[1]["comparison_units"], pin, lead, rows], original


def proposal(left=A, right=B):
    return dict(propose=True, left=dict(clause=left, result=["S4"]),
                right=dict(clause=right, result=["S5"]), sentence=f"{left}, while {right}.")


def approvals(index=3):
    side = dict(observed=True, scoped=True, supported=True, defect=DEFECT)
    local = dict(sentences=[dict(index=index, supported=True, defect=DEFECT)],
                 same_endpoint=True, comparable=True, warranted=True)
    whole = dict(reject=[], residual_safe=True, necessary=True, defect=DEFECT)
    return [proposal(), side.copy(), side.copy(), local, whole]


def inventory(rows, sources):
    """First-use excerpt order by fictional report."""
    seen = {}
    for row in rows:
        for sid in row["source_ids"]:
            seen.setdefault(sources[sid]["record_id"], {}).setdefault(sid, sources[sid]["text"])
    return [(key, list(excerpts.items())) for key, excerpts in seen.items()]


class ComparisonSynthesis(unittest.TestCase):
    def setUp(self):
        self.args, self.original = freeze()

    def repin(self, args):
        system, _, schema = self.original
        body = dict(args[0], comparison_units=args[2])
        args[3] = sha256(wc.wire("write", system, body, schema)).hexdigest()

    def closed(self, args, reason=None):
        before = deepcopy(args)
        request, audit = cs.prepare(*args)
        self.assertIsNone(request)
        self.assertEqual(audit["status"], "skipped")
        self.assertEqual(set(audit), {"status", "reason"})
        if reason:
            self.assertEqual(audit["reason"], reason)
        self.assertEqual(cs.run(*args, lambda *_: self.fail("unexpected callback")), (None, audit))
        self.assertEqual(args, before)

    def play(self, replies, args=None, damage=False):
        args = self.args if args is None else args
        before = deepcopy((args, replies))
        calls = []

        def ask(tag, system, data, schema):
            i = len(calls)
            self.assertEqual(tag, TAGS[i])
            raw = wc.wire(ROLES[i], system, data, schema)
            self.assertLessEqual(len(raw) + wc.CAP[ROLES[i]] + 1024, 32768)
            calls.append(deepcopy((system, data, schema)))
            if damage:
                if "sides" in data:
                    data["sides"]["left"].clear()
                if "excerpts" in data:
                    next(iter(data["excerpts"].values())).clear()
                data.clear()
                next(iter(schema["properties"].values())).clear()
                schema.clear()
            return replies[i]

        addition, audit = cs.run(*args, ask)
        self.assertEqual(len(calls), len(replies))
        self.assertEqual((args, replies), before)
        self.assertEqual(set(audit), {"status", "reason"})
        for private in (LEAD, HINT, DEFECT, A, B):
            self.assertNotIn(private, wc.line(audit))
        return addition, audit, calls

    def stop(self, stage, reply, reason, status="vetoed"):
        replies = approvals()[:stage] + [reply]
        addition, audit, _ = self.play(replies)
        self.assertIsNone(addition)
        self.assertEqual(audit, dict(status=status, reason=reason))

    def test_exact_five_requests_and_append_only_inventory(self):
        p, _, _, _, _, rows = self.args
        sources = p["sources"]
        before = deepcopy(self.args)
        prior = wc.wire("write", *cl.prepare(*self.args[:-1])[0])
        request, audit = cs.prepare(*self.args)
        self.assertEqual(audit, dict(status="ready", reason="eligible"))
        addition, audit, calls = self.play(approvals())
        self.assertEqual(audit, dict(status="appended", reason="accepted"))
        self.assertEqual(addition, dict(text=proposal()["sentence"], source_ids=LEFT + RIGHT))
        self.assertEqual(inventory(rows + [addition], sources), inventory(rows, sources))
        self.assertEqual(wc.wire("write", *calls[0]), wc.wire("write", *request))
        self.assertEqual(self.args, before)
        self.assertEqual(wc.wire("write", *cl.prepare(*self.args[:-1])[0]), prior)

        def excerpts(ids):
            return {s: sources[s] for s in ids}

        def side_spec(result):
            return wc.obj(clause=wc.STR, result=dict(type="array", maxItems=1,
                                                    items=dict(type="string", enum=[result])))

        sides = dict(left=dict(result_options=["S4"], excerpts=excerpts(LEFT)),
                     right=dict(result_options=["S5"], excerpts=excerpts(RIGHT)))
        write_data = dict(question=p["question"], existing=[r["text"] for r in rows], sides=sides)
        write_schema = wc.obj(propose=wc.BOOL, left=side_spec("S4"), right=side_spec("S5"), sentence=wc.STR)
        side_schema = wc.obj(observed=wc.BOOL, scoped=wc.BOOL, supported=wc.BOOL, defect=wc.STR)
        local_schema = wc.obj(**wc.LOCAL["properties"], same_endpoint=wc.BOOL, comparable=wc.BOOL,
                              warranted=wc.BOOL)
        whole_schema = wc.obj(**wc.GLOBAL["properties"], necessary=wc.BOOL)
        cases = [dict(index=i, text=r["text"], excerpts=excerpts(r["source_ids"]))
                 for i, r in enumerate(rows + [addition], 1)]
        bindings = dict(left=dict(proposal()["left"], source_ids=LEFT),
                        right=dict(proposal()["right"], source_ids=RIGHT))
        expected = [
            (cs._WRITE, write_data, write_schema),
            (cs._SIDE, dict(proposal()["left"], excerpts=excerpts(LEFT)), side_schema),
            (cs._SIDE, dict(proposal()["right"], excerpts=excerpts(RIGHT)), side_schema),
            (cs._RELATION, dict(cases=cases[-1:], sides=bindings), local_schema),
            (cs._WHOLE, dict(question=p["question"], answer=cases), whole_schema),
        ]
        for name, digest in PROMPTS.items():
            self.assertEqual(sha256(getattr(cs, name).encode()).hexdigest(), digest)
        for role, actual, wanted in zip(ROLES, calls, expected, strict=True):
            wire = wc.wire(role, *actual)
            self.assertEqual(wire, wc.wire(role, *wanted))
            for hidden in (LEAD, HINT, DEFECT, "unverified_lead", "qualified_contrast",
                           "comparison_units", "Unused inventory"):
                self.assertNotIn(hidden.encode(), wire)

    def test_detached_requests_stable_wires_and_no_upstream_hints(self):
        control, _, expected = self.play(approvals())
        before = deepcopy(self.args)
        request, _ = cs.prepare(*self.args)
        request[1]["sides"]["left"]["excerpts"]["S4"].clear()
        request[1]["sides"]["right"]["result_options"].clear()
        request[2]["properties"]["propose"].clear()
        result, _, calls = self.play(approvals(), damage=True)
        self.assertEqual(result, control)
        result["source_ids"].clear()
        self.assertEqual(self.args, before)
        self.assertEqual(calls, expected)
        args, _ = freeze(mode="discordant_points")
        args[4]["text"] = "Another unverified comparison from before writing."
        args[0]["cards"][0]["text"] = "A different private hint."
        self.repin(args)
        addition, _, other = self.play(approvals(), args)
        self.assertEqual(addition, control)
        for role, first, second in zip(ROLES, expected, other, strict=True):
            self.assertEqual(wc.wire(role, *first), wc.wire(role, *second))

    def test_one_approved_pair_one_valid_lead_and_pin_rechecked(self):
        self.assertIsNotNone(cs.prepare(*self.args)[0])
        self.closed(self.args[:4] + [None, self.args[-1]], "no_lead")
        self.closed(self.args[:3] + ["0" * 64] + self.args[4:], "pin_mismatch")
        for lead in (dict(self.args[4], paths=[["S5"], ["S4"]]),
                     dict(self.args[4], text="bad"), dict(self.args[4], old_vote=True),
                     dict(self.args[4], paths=[["S6", "S4"], RIGHT])):
            self.closed(self.args[:4] + [lead, self.args[-1]])
        many, _ = freeze(multiple=True)
        self.assertEqual(cl.prepare(*many[:-1])[1]["status"], "ready")
        self.closed(many, "multiple_units")
        many[4]["paths"] = [LEFT, RIGHT]
        self.closed(many, "ambiguous")
        self.args[0]["cards"][0]["text"] += " Drift."
        self.closed(self.args, "pin_mismatch")

    def test_recomputed_pin_cannot_legitimize_mixed_or_ambiguous_evidence(self):
        for edit in ("mixed", "shared_id", "shared_title", "shared_result", "title_result",
                     "role", "stale_context", "metadata", "diagnostic", "result", "side_order"):
            with self.subTest(edit=edit):
                args = deepcopy(self.args)
                p, roles, units = args[:3]
                src = p["sources"]
                sides = units["P1"]["sides"]
                if edit == "mixed":
                    src["S1"] = src["S3"]
                elif edit == "shared_id":
                    for sid in RIGHT:
                        src[sid]["record_id"] += ", SHOP- Flint"
                elif edit == "shared_title":
                    for sid in RIGHT:
                        src[sid]["title"] = " FLINT  ledger. "
                elif edit == "shared_result":
                    src["S2"]["text"] = src["S6"]["text"].upper()
                elif edit == "title_result":
                    src["S4"].update(view="title", text=src["S4"]["title"])
                elif edit == "role":
                    roles["U1"]["result"].reverse()
                elif edit == "stale_context":
                    sides[1]["context"] = []
                elif edit == "metadata":
                    src["S8"]["extra"] = DEFECT
                elif edit == "diagnostic":
                    units["P1"]["decision"] = DEFECT
                elif edit == "result":
                    sides[1]["result"] = sides[0]["result"]
                else:
                    sides.reverse()
                self.repin(args)
                self.closed(args, "invalid_input")

    def test_delivery_shape_and_inventory(self):
        right, left = self.args[-1]
        for rows in (None, {}, [], (right, left), [right], [left], [right, left] * 5):
            self.closed(self.args[:-1] + [rows])
        for extra in (None, {}, dict(right, note=DEFECT), "text", [right],
                      *[dict(right, text=t) for t in (None, True, 1, "  ", "S1", "999 tiles.", "\ud800")],
                      *[dict(right, source_ids=ids) for ids in (
                          None, [], "S5", ("S5",), ["S5", "S5"], ["U1"], ["S09"], ["S99"],
                          [True], [5], [None], [[]], [{}])]):
            self.closed(self.args[:-1] + [[right, left, extra]], "invalid_row")
        self.closed(self.args[:-1] + [[right, left, dict(left, source_ids=LEFT + RIGHT)]], "joint_row")
        for i, path in enumerate((RIGHT, LEFT)):
            rows = deepcopy(self.args[-1])
            rows[i] = dict(text="The log covers the shift.", source_ids=path[1:])
            self.closed(self.args[:-1] + [rows], "uncited_excerpt")
            rows.append(dict(text="A color was recorded.", source_ids=path[:1]))
            self.closed(self.args[:-1] + [rows], "split_path")
            rows[i]["source_ids"] = path[-1:]
            self.closed(self.args[:-1] + [rows], "missing_result")

    def test_every_original_result_pair_on_two_bare_cards(self):
        p, roles, lead, rows = workshops()
        p["cards"] = p["cards"][:2]
        del p["sources"]["S7"], p["sources"]["S8"]
        rows[1] = dict(text="Flint gained 12 tiles per shift.", source_ids=LEFT.copy())
        lead["paths"] = [LEFT.copy(), RIGHT.copy()]
        matrix = cm.review(p, roles)[1]["matrix"]
        self.assertEqual(len(matrix), 4)
        for key, pair in matrix.items():
            decisions = {k: dict(comparison="skip", outcome="") for k in matrix}
            decisions[key] = dict(comparison="descriptive_only", outcome="throughput")
            original, _ = cm.prepare(p, roles, decisions)
            pin = sha256(wc.wire("write", *original)).hexdigest()
            args = p, roles, original[1]["comparison_units"], pin, lead, rows
            request, audit = cs.prepare(*args)
            self.assertEqual(audit["status"], "ready")
            for name, path in (("left", LEFT), ("right", RIGHT)):
                side = request[1]["sides"][name]
                self.assertEqual(side["result_options"], [pair[name].split(":")[1]])
                self.assertEqual(list(side["excerpts"]), path)
            if key == "M4":
                addition, _, _ = self.play(approvals(), args)
                self.assertEqual(addition["source_ids"], LEFT + RIGHT)
                self.closed(args[:-1] + (rows + [addition],), "joint_row")

    def test_nine_rows_and_old_delivery_order(self):
        rows = self.args[-1]
        rows.extend(dict(text="Clay recorded the shift schedules.", source_ids=["S7"]) for _ in range(7))
        addition, audit, calls = self.play(approvals(10))
        self.assertEqual(audit["status"], "appended")
        self.assertEqual(calls[3][1]["cases"][0]["index"], 10)
        self.assertEqual([case["text"] for case in calls[4][1]["answer"]],
                         [r["text"] for r in rows] + [addition["text"]])
        self.closed(self.args[:-1] + [rows + [addition]], "no_room")

    def test_abstention_inconsistent_abstention_and_duplicate(self):
        empty = dict(propose=False, left=dict(clause="", result=[]),
                     right=dict(clause="", result=[]), sentence="")
        self.stop(0, empty, "no_proposal", "abstained")
        for reply in (dict(empty, sentence="Unused."), dict(empty, left=dict(clause=A, result=[])),
                      dict(empty, right=dict(clause="", result=["S5"])), dict(proposal(), propose=False)):
            self.stop(0, reply, "inconsistent_abstention", "failed")
        duplicate = proposal("Flint reported a gain", "Quartz reported a gain")
        self.args[-1][1]["text"] = duplicate["sentence"]
        self.stop(0, duplicate, "duplicate")

    def test_result_addresses_cannot_move_or_expand(self):
        for name, options in (("left", ["S6", "S1", "S5", "S7", "S99"]),
                              ("right", ["S2", "S3", "S4", "S7", "S99"])):
            for other in options:
                reply = proposal()
                reply[name]["result"] = [other]
                self.stop(0, reply, "invalid_write", "failed")
            for bad in (None, True, [True], [4], [{}], "S4", ("S4",), ["S4", "S4"], ["S4", "S5"]):
                reply = proposal()
                reply[name]["result"] = bad
                self.stop(0, reply, "invalid_write", "failed")
            reply = proposal()
            reply[name]["result"] = []
            self.stop(0, reply, "invalid_result")
        self.stop(0, proposal(B, A), "side_static")
        self.stop(0, proposal(A.replace("12", "7"), B.replace("7", "12")), "side_static")

    def test_clause_locations_sentence_form_and_number_locality(self):
        for text in (A + " while " + B, " " + proposal()["sentence"], proposal()["sentence"] + " "):
            self.stop(0, dict(proposal(), sentence=text), "sentence_format")
        for left in ("", " " + A, A + " ", "Something else"):
            self.stop(0, dict(proposal(), left=dict(clause=left, result=["S4"])), "clause_location")
        self.stop(0, dict(proposal(), sentence=f"{A}, {A} and {B}."), "clause_location")
        self.stop(0, dict(proposal(), sentence=f"x{A} while {B}."), "partial_word")
        self.stop(0, dict(proposal(), sentence=f"{A} while {B}x."), "partial_word")
        overlap = proposal("Flint used presses", "presses in Quartz")
        self.stop(0, dict(overlap, sentence="Flint used presses in Quartz."), "overlapping_clauses")
        for text in (f"After 12 shifts {A} and {B}.", f"{A} and 7 more than {B}.",
                     f"{A} and {B} in 12.", f"{A} at .7 versus {B}.", f"{A} or Q7 with {B}."):
            self.stop(0, dict(proposal(), sentence=text), "unassigned_number")
        self.stop(0, proposal(A + " [12]", B), "side_static")
        self.stop(0, dict(proposal(), sentence=f"{A}. {B}."), "sentence_static")

    def test_each_independent_veto_and_whole_cannot_prune(self):
        for stage in (1, 2):
            for field in ("observed", "scoped", "supported"):
                vote = approvals()[stage]
                vote[field] = False
                self.stop(stage, vote, ("left" if stage == 1 else "right") + "_unsupported")
        for field in ("supported", "same_endpoint", "comparable", "warranted"):
            vote = approvals()[3]
            if field == "supported":
                vote["sentences"][0]["supported"] = False
            else:
                vote[field] = False
            self.stop(3, vote, "unsupported_relation")
        for reject in ([1], [2], [3], [3, 1], [1, 2, 3]):
            self.stop(4, dict(approvals()[4], reject=reject), "combination_rejected")
        self.stop(4, dict(approvals()[4], residual_safe=False), "combination_rejected")
        self.stop(4, dict(approvals()[4], necessary=False), "not_needed")

    def test_separate_significance_does_not_establish_interaction(self):
        # Both observed clauses pass. The new inference needs independent review.
        spurious = f"{A}, while {B}, proving a workshop by press interaction."
        for stage in (3, 4):
            replies = approvals()[:stage+1]
            replies[0]["sentence"] = spurious
            if stage == 3:
                replies[stage]["warranted"] = False
            else:
                replies[stage]["reject"] = [3]
            addition, audit, calls = self.play(replies)
            self.assertEqual(calls[3][1]["cases"][0]["text"], spurious)
            self.assertIsNone(addition)
            self.assertEqual(audit["reason"], "unsupported_relation" if stage == 3 else "combination_rejected")

    def test_reject_bad_decoded_types_and_extra_fields_at_every_stage(self):
        class Alias(str):
            pass

        for stage, good in enumerate(approvals()):
            reason = "invalid_" + TAGS[stage].removeprefix("relation_")
            key = next(iter(good))
            missing = good.copy()
            item = missing.pop(key)
            bad = [None, [], 1, False, missing, dict(missing, **{Alias(key): item}),
                   dict(good, extra=DEFECT)]
            for field, value in good.items():
                if type(value) is bool:
                    bad.extend((dict(good, **{field: 1}), dict(good, **{field: "true"})))
                if type(value) is str:
                    bad.extend(dict(good, **{field: x}) for x in (None, [], Alias(value), "\udfff"))
            for reply in bad:
                with self.subTest(stage=stage, reply=reply):
                    self.stop(stage, reply, reason, "failed")
        for bad_side in (None, {}, dict(proposal()["left"], extra=DEFECT),
                         dict(clause=5, result=["S4"]), dict(clause=A, result=[Alias("S4")])):
            self.stop(0, dict(proposal(), left=bad_side), "invalid_write", "failed")

    def test_exact_local_and_whole_indices_including_bool_as_int(self):
        local = approvals()[3]
        one = local["sentences"][0]
        bad = [[], (one,), [None], [one, one], [dict(one, extra=True)], [dict(one, supported=1)],
               [dict(one, defect=1)], [dict(one, index=1), one]]
        bad.extend([dict(one, index=i)] for i in (None, True, False, 3.0, "3", 0, 1, 2, 4))
        for votes in bad:
            self.stop(3, dict(local, sentences=votes), "invalid_local", "failed")
        for reject in (None, (), [True], [False], [1.0], ["1"], [0], [-1], [4], [1, 1], [3, 3], [{}]):
            self.stop(4, dict(approvals()[4], reject=reject), "invalid_whole", "failed")

    def test_callback_exceptions_escape_unchanged_at_every_call(self):
        before = deepcopy(self.args)
        for stage, tag in enumerate(TAGS):
            for failure in (ValueError(DEFECT), OSError(DEFECT), TypeError(DEFECT)):
                seen = []

                def ask(current, *_):
                    seen.append(current)
                    if current == tag:
                        raise failure
                    return approvals()[len(seen)-1]

                with self.assertRaises(type(failure)) as caught:
                    cs.run(*self.args, ask)
                self.assertIs(caught.exception, failure)
                self.assertEqual(seen, list(TAGS[:stage+1]))
                self.assertEqual(self.args, before)

    def test_real_serialized_byte_limits_before_each_call(self):
        _, _, calls = self.play(approvals())
        for stage in (0, 4):
            role = ROLES[stage]
            limit = 32768 - wc.CAP[role] - 1024
            gap = limit - len(wc.wire(role, *calls[stage]))
            # Include both escaped and multibyte data in the exact boundary case.
            padding = 'é"' + "x" * (gap - 6)
            args = deepcopy(self.args)
            args[-1][0]["text"] = padding + args[-1][0]["text"]
            if stage == 0:
                request, audit = cs.prepare(*args)
                self.assertEqual(audit["status"], "ready")
                self.assertEqual(len(wc.wire(role, *request)), limit)
                args[-1][0]["text"] += "x"
                self.closed(args, "relation_write_limit")
            else:
                _, _, at_limit = self.play(approvals(), args)
                self.assertEqual(len(wc.wire(role, *at_limit[stage])), limit)
                args[-1][0]["text"] += "x"
                addition, audit, _ = self.play(approvals()[:4], args)
                self.assertIsNone(addition)
                self.assertEqual(audit, dict(status="failed", reason="relation_whole_limit"))

        # Artificial decoded strings isolate all three Local request guards.
        for stage, size_a, size_b in ((1, 30000, 0), (2, 0, 30000), (3, 8000, 8000)):
            replies = approvals()[:stage]
            replies[0] = proposal("a" * size_a + A, "b" * size_b + B)
            addition, audit, _ = self.play(replies)
            self.assertIsNone(addition)
            self.assertEqual(audit, dict(status="failed", reason=TAGS[stage] + "_limit"))


if __name__ == "__main__":
    unittest.main()
