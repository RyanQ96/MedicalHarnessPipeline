"""S54 CPU controls. Fictional wind rigs, decoded edits, no model or verdicts."""

from copy import deepcopy
from hashlib import sha256
from itertools import permutations
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import _writer_contract as wc, comparison_completion as cc, full_writer as fw

from . import completion_patch as cp


DRAFT = "The “Élan” rig always yielded 8 W vs. 5 W for the vane."
FINAL = "At hour 4, the “Élan” rig yielded 8 W vs. 5 W for the vane, with an uncertain gap."
RIG = (["U1"], DRAFT)
SHED = (["U3"], "The shed stored spare vanes.")


def edit(quote, replacement):
    return dict(quote=quote, replacement=replacement)


def changes():
    return [edit("The", "At hour 4, the"), edit("always ", ""),
            edit("vane", "vane, with an uncertain gap")]


def native(p, rows, **mode):
    return wc.wire("write", *cc.request(p["question"], p["sources"], rows, **mode))


def pin(p, rows):
    return sha256(native(p, rows, explicit=True)).hexdigest()


def inputs(*cases):
    state = SimpleNamespace(question="How did the two rigs’ outputs compare?",
                            docs={}, spans={}, answer=[])
    for key, title in (("mill", "Wind tunnel Δ"), ("yard", "Yard inventory")):
        state.docs[key] = dict(key=key, pmid=key, pmcid="Book" + key, title=title, year=2041)
    for key, sid, view, text in (
        ("mill", "Bookmill:r", "fulltext",
         "At hour 4, the “Élan” rig yielded 8 W vs. 5 W for the vane.\n"
         "The gap was uncertain (interval −1 to 7 W)."),
        ("mill", "mill#a", "abstract", "30 rotors registered, 18 analyzed in the original run."),
        ("mill", "mill#b", "abstract", "In follow-up, speed reached 1,200.5 rpm and torque rose by 6%."),
        ("mill", "mill#t", "title", "Wind tunnel Δ"),
        ("yard", "yard#a", "abstract", "The shed stored 42 replacement vanes."),
    ):
        state.spans[sid] = dict(id=sid, key=key, view=view, section=None, text=text)
    for path in (["Bookmill:r", "mill#a"], ["mill#a", "mill#b"], ["yard#a"], ["mill#t"]):
        state.answer.append(dict(text="Hidden lead.", spans=path))
    payload, _, excluded = fw.project(state)
    assert not excluded
    uses = [links.copy() for links, _ in cases]
    first = fw.expand(payload, dict(sentences=[dict(uses=links, text=text) for links, text in cases]))
    return payload, uses, first, pin(payload, first)


class String(str):
    pass


class CompletionPatch(unittest.TestCase):
    def closed(self, args, status="invalid_input"):
        offer, audit = cp.prepare(*args)
        self.assertIsNone(offer)
        self.assertEqual(audit["status"], status)
        with self.assertRaises(ValueError):
            cp.apply(*args, dict(sentence1=[]))

    def rejected(self, field, reason=None, case=RIG):
        args = inputs(case)
        rows, audit = cp.apply(*args, dict(sentence1=field))
        self.assertEqual(rows, args[2])
        self.assertEqual(audit["changed"], [])
        self.assertEqual(audit["rejected"], [1])
        action, = audit["actions"]
        self.assertEqual(set(action), {"index", "count", "reason", "edits"})
        self.assertEqual(action["count"], len(field) if type(field) is list else None)
        self.assertEqual(action["edits"], [])
        if reason:
            self.assertEqual(action["reason"], reason)
        return audit

    def test_explicit_body_and_writer_wire_for_every_position(self):
        args = inputs((["U2", "U1"], DRAFT), *([RIG] * 9))
        p, uses, first, digest = args
        before = deepcopy(args)
        old = native(p, first, explicit=True)
        with patch.object(wc, "wire", wraps=wc.wire) as wire:
            triple, audit = cp.prepare(*args)
            self.assertEqual([c.args[0] for c in wire.call_args_list], ["write", "write"])
            self.assertEqual(wire.call_args_list[0].args[1], cc.PRESERVE_EXPLICIT)
        system, data, schema = triple
        raw = wc.wire("write", *triple)
        control, offer = json.loads(old), json.loads(raw)
        self.assertEqual(offer["messages"][1], control["messages"][1])
        self.assertEqual(data, cc.request(p["question"], p["sources"], first, explicit=True)[1])
        self.assertEqual(len(first[0]["source_ids"]), 3)  # Stable dedup across two cards.
        for i, pos in enumerate(data["positions"], 1):
            self.assertEqual(pos, dict(position=f"sentence{i}", draft=DRAFT, excerpts=[
                p["sources"][s] for s in first[i-1]["source_ids"]]))
        self.assertTrue(system.startswith(cc.PRESERVE_EXPLICIT.split("Return only the requested JSON")[0]))
        self.assertTrue(system.endswith(cc.PRESERVE_EXPLICIT.split("in order. ")[-1]))
        self.assertNotIn("Return only the requested JSON, one complete", system)
        for word in ("recruitment", "analyzed", "follow-up", "simultaneous", "uncertainty", "[]"):
            self.assertIn(word, system)
        for hidden in ("Hidden lead", "Yard inventory", "42 replacement", digest):
            self.assertNotIn(hidden, raw.decode())
        self.assertEqual(offer["model"], wc.QWEN)
        self.assertEqual(offer["max_tokens"], wc.CAP["write"])
        self.assertLessEqual(len(raw) + wc.CAP["write"] + 1024, 32768)
        control["messages"][0]["content"] = system
        control["response_format"]["json_schema"]["schema"] = schema
        self.assertEqual(offer, control)
        self.assertEqual(schema["required"], [f"sentence{i}" for i in range(1, 11)])
        self.assertFalse(schema["additionalProperties"])
        for field in schema["properties"].values():
            self.assertEqual(field, dict(type="array", minItems=0, maxItems=3, items=wc.obj(
                quote=dict(type="string", minLength=1, maxLength=64),
                replacement=dict(type="string", minLength=0, maxLength=96))))
        self.assertEqual(audit, dict(status="ready", rows=10, prior_complete_sha256=digest,
                                     prior_complete_bytes=len(old), patch_bytes=len(raw),
                                     patch_sha256=sha256(raw).hexdigest(),
                                     frozen_sha256=sha256(wc.line([p, uses, first]).encode()).hexdigest(),
                                     changed=[], rejected=[], actions=[]))
        reply = {f"sentence{i}": changes() if i in (2, 10) else [] for i in range(10, 0, -1)}
        rows, log = cp.apply(*args, reply)
        self.assertEqual(log["changed"], [2, 10])
        self.assertEqual([row["text"] for row in rows], [DRAFT, FINAL] + [DRAFT] * 7 + [FINAL])
        self.assertEqual(args, before)

    def test_verify_prior_bytes_before_any_patch_wire(self):
        p, uses, first, digest = args = inputs(RIG)
        _, log = cp.prepare(*args)
        for bad in (digest.upper(), digest + "\n", "0" * 64, log["patch_sha256"],
                    sha256(native(p, first)).hexdigest(),
                    sha256(native(p, first, preserve=True)).hexdigest()):
            with patch.object(wc, "wire", wraps=wc.wire) as wire:
                self.closed((p, uses, first, bad), "pin_mismatch")
                self.assertEqual([c.args[1] for c in wire.call_args_list], [cc.PRESERVE_EXPLICIT] * 2)
        for change in ("question", "draft", "excerpt"):
            p, uses, first, digest = args = inputs(RIG)
            if change == "question":
                p["question"] += " "
            elif change == "draft":
                first[0]["text"] = DRAFT.replace("É", "E\u0301")
            else:
                p["sources"][first[0]["source_ids"][0]]["section"] = "Output"
            self.closed(args, "pin_mismatch")
        for bad in (None, True, digest.encode(), String(digest)):
            self.closed((p, uses, first, bad))

    def test_replay_includes_binding_and_unused_inventory(self):
        p, uses, first, digest = args = inputs((["U1", "U2"], DRAFT))
        for bad in (None, tuple(uses), [["U1", "U1"]], [["U1", "U2", "U3"]], [["U9"]],
                    [["U2", "U1"]], [[String("U1")]], [[True]], []):
            self.closed((p, bad, first, digest))
        self.closed((p, uses * 11, first * 11, digest))
        ids = first[0]["source_ids"]
        for path in (ids[::-1], ids[:-1], ids + ids[:1], ids + p["cards"][2]["source_ids"]):
            drift = [dict(first[0], source_ids=path)]
            self.closed((p, uses, drift, pin(p, drift)))
        for bad in (None, tuple(first), [], [dict(first[0], text=" ")], [dict(first[0], extra=0)],
                    [dict(first[0], text="\ud800")], [dict(first[0], source_ids=[[]])]):
            self.closed((p, uses, bad, digest))
        for bad in (None, dict(p, history=[]), dict(p, question=False), dict(p, cards=p["cards"][::-1])):
            self.closed((bad, uses, first, digest))
        for change in (dict(text="\ud800"), dict(year=True), dict(view="unknown"), dict(extra=1)):
            other = deepcopy(p)
            other["sources"][p["cards"][2]["source_ids"][0]].update(change)
            self.closed((other, uses, first, digest))
        # The original wire cannot pin omitted card prose. The caller can pin frozen_sha256.
        offer, audit = cp.prepare(*args)
        p["cards"][0]["text"] = "New lead."
        same, fresh = cp.prepare(*args)
        self.assertEqual(offer, same)
        self.assertNotEqual(audit["frozen_sha256"], fresh["frozen_sha256"])

    def test_budget_never_truncates_or_drops_a_position(self):
        p, uses, first, _ = inputs(RIG, SHED)
        p["sources"][first[1]["source_ids"][0]]["text"] = "é" * 16000
        self.closed((p, uses, first, pin(p, first)), "over_budget")

    def test_outer_drift_is_fatal(self):
        args = inputs(RIG, SHED)
        for bad in (None, 1, [], [[], []], {}, dict(sentence1=changes()), dict(sentence2=[]),
                    dict(sentence1=[], sentence2=[], reason=False), {1: [], 2: []},
                    {String("sentence1"): [], "sentence2": []}, dict(sentence1=[], sentence3=[])):
            with self.assertRaises(ValueError):
                cp.apply(*args, bad)

    def test_reversible_unicode_offsets_and_order_independence(self):
        args = inputs(RIG)
        results = [cp.apply(*args, dict(sentence1=list(order))) for order in permutations(changes())]
        for result in results:
            self.assertEqual(result, results[0])
        rows, audit = results[0]
        self.assertEqual(rows[0]["text"], FINAL)
        self.assertEqual(audit["changed"], [1])
        self.assertEqual(audit["rejected"], [])
        self.assertEqual(audit["status"], "changed")
        action, = audit["actions"]
        self.assertEqual((action["index"], action["count"], action["reason"]), (1, 3, "applied"))
        self.assertEqual(len(action["edits"]), 3)
        restored = FINAL
        for item, pair in zip(reversed(action["edits"]), reversed(changes())):
            self.assertEqual(set(item), {"start", "end", "new_start", "new_end",
                                         "quote_sha256", "replacement_sha256"})
            a, b = item["start"], item["end"]
            x, y = item["new_start"], item["new_end"]
            self.assertEqual(DRAFT[a:b], pair["quote"])
            self.assertEqual(FINAL[x:y], pair["replacement"])
            for k in ("quote", "replacement"):
                self.assertEqual(item[k + "_sha256"], sha256(pair[k].encode()).hexdigest())
            restored = restored[:x] + DRAFT[a:b] + restored[y:]
        self.assertEqual(restored, DRAFT)
        for hidden in ("Élan", "always", "uncertain", "vane", DRAFT, FINAL, args[0]["question"]):
            self.assertNotIn(hidden, wc.line(audit))

    def test_literal_quotes_unicode_and_spaces_are_not_relocated(self):
        name = '"Café (A+B)\\\\Δ"'
        old = f"The 🪁 rig {name} spun slowly."
        case = (["U1"], old)
        field = [edit(name, "“Élan”")]
        rows, audit = cp.apply(*inputs(case), dict(sentence1=field))
        self.assertEqual(rows[0]["text"], old.replace(name, "“Élan”"))
        self.assertEqual(audit["actions"][0]["edits"][0]["start"], old.index(name))
        for wrong in (name.lower(), name.replace("é", "e\u0301"), name.replace('"', "”"),
                      "  " + name, name + "  ", name.replace("\\\\", "\\"), "\udfff"):
            self.rejected([edit(wrong, "“Élan”")], "missing", case)
        self.rejected([edit(name, name.replace("é", "e\u0301"))], "no_op", case)
        self.rejected([edit("ana", "ina")], "ambiguous", (["U1"], "A banana spun."))
        self.rejected([edit("rig", "mill")], "ambiguous", (["U1"], "A rig led a rig."))

    def test_simultaneous_spans_no_overlap_or_total_rewrite(self):
        case = (["U1"], "Red sails moved.")
        valid = edit("Red", "Blue")
        for field, reason in (
            ([valid, edit("Blue", "Grey")], "missing"),
            ([valid, valid], "overlap"),
            ([edit("sails", "rings"), edit("Red sa", "Gold sa")], "overlap"),
            ([edit(case[1], "Clouds moved.")], "coverage"),
            ([edit(case[1][:-1], "Clouds moved")], "coverage"),
            ([valid, edit(" sails moved.", " skies cleared.")], "coverage"),
            ([valid, edit("sails", "skies"), edit("moved", "cleared")], "coverage"),
            ([edit("Red", "Re"), edit(" sails", "d sails")], "no_op"),
            ([valid, edit("moved", "moved")], "no_op"),
            ([valid, edit("sails", "ＳＡＩＬＳ")], "no_op"),
        ):
            self.rejected(field, reason, case)
        adjacent = [edit(" sails", " vanes"), valid]
        rows, _ = cp.apply(*inputs(case), dict(sentence1=adjacent))
        self.assertEqual(rows[0]["text"], "Blue vanes moved.")
        # A replacement creates a second occurrence of a later quote. Only W1 offsets count.
        rows, _ = cp.apply(*inputs(case), dict(sentence1=[edit("Red", "Red sails and blue"),
                                                         edit("sails", "vanes")]))
        self.assertEqual(rows[0]["text"], "Red sails and blue vanes moved.")

    def test_fragment_bounds_and_blank_insertion(self):
        quote = "é" * 64
        replacement = "λ" * 96
        case = (["U1"], "The mark was " + quote + ".")
        rows, _ = cp.apply(*inputs(case), dict(sentence1=[edit(quote, replacement)]))
        self.assertEqual(rows[0]["text"], "The mark was " + replacement + ".")
        for pair in (edit("", "now"), edit(" ", " so "), edit(quote, " "),
                     edit(quote + ".", "changed."), edit(quote, replacement + "λ")):
            self.rejected([pair], "fragment", case)
        self.rejected(changes() + [edit("rig", "rotor")], "array")

    def test_multiple_errors_have_a_stable_reason_in_any_order(self):
        field = [edit("vane", "vane"), edit("W", "watts"), edit("missing", "watts")]
        for order in permutations(field):
            self.rejected(list(order), "missing")

    def test_dirty_draft_can_be_repaired_and_complete_draft_can_be_left_alone(self):
        dirty = "The rig, labeled S1, yielded 8 W."
        args = inputs((["U1"], dirty), (["U1"], FINAL))
        self.assertEqual(wc.issues(args[2][0], args[0]["sources"]), ["text_format"])
        rows, audit = cp.apply(*args, dict(sentence1=[edit(", labeled S1,", "")], sentence2=[]))
        self.assertEqual([row["text"] for row in rows], ["The rig yielded 8 W.", FINAL])
        self.assertEqual(audit["changed"], [1])
        self.assertEqual(audit["rejected"], [])
        self.assertEqual(audit["actions"][1], dict(index=2, count=0, reason="unchanged", edits=[]))

    def test_independent_transactions_and_malformed_fields(self):
        marker = "PRIVATE_DECOY"
        args = inputs(RIG, SHED, RIG, RIG, SHED)
        for bad in (None, False, {}, "[]", (), (edit("rig", "rotor"),), changes() * 2,
                    [None], [True], [marker], [[]], [{}], [dict(quote="rig")],
                    [edit(3, "rotor")], [edit(True, "rotor")], [edit("rig", [])],
                    [edit("rig", None)], [edit(String("rig"), "rotor")],
                    [edit("rig", String("rotor"))], [edit("rig", "\ud800")],
                    [{String("quote"): "rig", "replacement": "rotor"}],
                    [dict(edit("rig", "rotor"), reason=marker)],
                    [edit("always ", ""), edit(marker, "rotor")],
                    [edit("always ", ""), edit("rig", marker + " S1")]):
            with self.subTest(field=bad):
                reply = dict(sentence5=[edit("spare", "42 replacement")],
                             sentence4=[edit("5", "8")], sentence3=bad,
                             sentence2=[], sentence1=changes())
                saved = deepcopy((args, reply))
                rows, audit = cp.apply(*args, reply)
                self.assertEqual([row["text"] for row in rows],
                                 [FINAL, SHED[1], DRAFT, DRAFT, "The shed stored 42 replacement vanes."])
                self.assertEqual([r["source_ids"] for r in rows], [r["source_ids"] for r in args[2]])
                self.assertEqual(audit["changed"], [1, 5])
                self.assertEqual(audit["rejected"], [3, 4])
                self.assertEqual([r["index"] for r in audit["actions"]], [1, 2, 3, 4, 5])
                for action in audit["actions"][1:4]:
                    self.assertEqual(action["edits"], [])
                self.assertNotIn(marker, wc.line(audit))
                self.assertEqual((args, reply), saved)

    def test_clean_final_sentence_including_cross_edit_injections(self):
        for bad in ("rig.", "rig. extra", "rig.More", "rig? another", "rig! More", "rig。more",
                    "rig\nmore", "rig\rmore", "rig\x00", "rig\u2028", "rig\u200b", "rig\u202e",
                    "rig\udfff", "rig [4]", "rig ｓ１", "rig Ｕ４", "rig Card 4", "rig sentence4",
                    "rig (Source #4)", "rig W1", "rig PMID99", "rig X99", "rig DOI", "rig S-4",
                    "rig Result: more", "rig <think>", "rig {answer}", "rig Ｄｒａｆｔ：", "rig ###"):
            with self.subTest(replacement=bad):
                self.rejected([edit("rig", bad)])
        for pair in (edit("The", " The original"), edit("The", "Answer: The"),
                     edit("The", "Revised wording: The"), edit("The", "Analysis — The"),
                     edit("The", "1) The"), edit("vane.", "vane"), edit("vane.", "vane ."),
                     edit("vane.", "vane...")):
            self.rejected([pair], "format" if pair["quote"] == "vane." else None)
        self.rejected([edit("vane.", "vane. ")], "no_op")
        self.rejected([edit("rig", "rig U"), edit(" always", "4 often")], "identifier")
        self.rejected([edit("always", "once."), edit("yielded", "it yielded")], "format")

    def test_lexical_preservation_and_own_excerpts_only(self):
        self.rejected([edit("8 W", "five watts")], "lost_number")
        self.rejected([edit("8 W", "5 W")], "lost_number")
        self.rejected([edit("always", "at hour 99")], "static")
        self.rejected([edit("Wind", "Mill")], "static", (["U4"], "Wind rose."))
        # 42 occurs on the other position's path only.
        rows, log = cp.apply(*inputs(RIG, SHED),
                             dict(sentence1=[edit("always", "at hour 42")],
                                  sentence2=[edit("spare", "42 replacement")]))
        self.assertEqual(log["rejected"], [1])
        self.assertEqual(log["changed"], [2])
        self.assertEqual(rows[0]["text"], DRAFT)
        old = "Speed reached １,２００.５０ rpm."
        new = "Speed reached 1200.5 rpm and torque rose by ６％."
        args = inputs((["U2"], old))
        rows, log = cp.apply(*args, dict(sentence1=[edit("１,２００.５０ rpm",
                                                         "1200.5 rpm and torque rose by ６％")]))
        self.assertEqual(log["changed"], [1])
        self.assertEqual(rows[0]["text"], new)
        self.assertEqual(wc.numbers(new) - wc.numbers(old), {"6"})
        self.assertEqual(wc.issues(rows[0], args[0]["sources"]), [])

    def test_detached_inputs_requests_results_and_audit(self):
        args = inputs(RIG, RIG)
        saved = deepcopy(args)
        triple, offer = cp.prepare(*args)
        expected = deepcopy((triple, offer))
        triple[1]["positions"][0]["excerpts"][0]["text"] = "changed"
        self.assertNotEqual(triple[1]["positions"][1]["excerpts"][0]["text"], "changed")
        triple[2]["properties"]["sentence1"]["items"]["required"].clear()
        self.assertTrue(triple[2]["properties"]["sentence2"]["items"]["required"])
        offer["changed"].append(-1)
        self.assertEqual(cp.prepare(*args), expected)
        reply = dict(sentence1=changes(), sentence2=[])
        rows, audit = cp.apply(*args, reply)
        pristine = deepcopy((rows, audit))
        rows[0]["text"] = "changed"
        rows[1]["source_ids"].clear()
        audit["actions"][0]["edits"].clear()
        self.assertEqual(cp.apply(*args, reply), pristine)
        self.assertEqual(args, saved)

    def test_all_empty_and_dirty_rows_still_go_to_native_admission(self):
        dirty = (["U1"], "  Wind rose 99 W.\nWind fell.  ")
        p, _, first, _ = args = inputs(RIG, dirty, SHED, dirty)
        old = native(p, first, explicit=True)
        writer = wc.wire("write", wc.WRITE, p, wc.schema(p, "B"))
        empty = {f"sentence{i}": [] for i in range(1, 5)}
        with patch.object(wc, "admit", side_effect=AssertionError("caller only")):
            with patch.object(wc, "issues", side_effect=AssertionError("no edit")):
                same, log = cp.apply(*args, empty)
            changed, mixed = cp.apply(*args, dict(empty, sentence1=changes(),
                                                  sentence4=[edit("rose", "grew")]))
        self.assertEqual(same, first)
        self.assertEqual(log["status"], "unchanged")
        self.assertEqual(log["rejected"], [])
        self.assertEqual(mixed["rejected"], [4])
        self.assertEqual(changed[1:], first[1:])
        self.assertEqual(old, native(p, first, explicit=True))
        self.assertEqual(writer, wc.wire("write", wc.WRITE, p, wc.schema(p, "B")))

        def admission_input(rows):
            calls = []

            def capture(tag, system, body, schema):
                calls.append((tag, wc.wire(tag, system, body, schema)))
                return None  # No verdict. Stop at the native local request.

            outcome = wc.admit(p["sources"], rows, p["question"], capture)
            flags = ["text_format", "multiple_sentences"]
            self.assertEqual(outcome["flags"], [[], flags, [], flags])
            self.assertEqual(outcome["final_indices"], [])
            self.assertEqual([tag for tag, _ in calls], ["local"])
            return calls[0][1]

        self.assertEqual(admission_input(first), admission_input(same))
        cases = [dict(index=i, text=changed[i-1]["text"],
                      excerpts={s: p["sources"][s] for s in first[i-1]["source_ids"]})
                 for i in (3, 1)]
        self.assertEqual(admission_input(changed), wc.wire("local", wc.ATOM, dict(cases=cases), wc.LOCAL))

    def test_static_success_cannot_establish_scientific_correctness(self):
        args = inputs(RIG, RIG)
        # 30 registered but only 18 analyzed. Swapping both values also conserves the set.
        rows, audit = cp.apply(*args, dict(
            sentence1=[edit("The", "Among 30 analyzed rotors, the"), edit("always ", "")],
            sentence2=[edit("8 W", "5 W"), edit("5 W", "8 W")]))
        self.assertIn("30 analyzed", rows[0]["text"])
        self.assertIn("5 W vs. 8 W", rows[1]["text"])
        self.assertEqual(audit["changed"], [1, 2])
        self.assertEqual([wc.issues(r, args[0]["sources"]) for r in rows], [[], []])
