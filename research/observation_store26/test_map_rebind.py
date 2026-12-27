"""CPU-only S57 controls using fictional cart races. No review replies or inference."""

from copy import deepcopy
from hashlib import sha256
import unittest
from unittest.mock import patch

from medharness import _writer_contract as wc, comparison_completion as cc, full_writer

from . import map_rebind as mr


TRACK = "The carts ran on polished wood."
WHEELS = "The silver cart had cork wheels."
SPARE = "Spare wheels were stored indoors."


def source(text, **changes):
    src = dict(record_id="East", title="Cart log", year=2048, view="fulltext",
               section="Setup", text=text)
    src.update(changes)
    return src


def offer(pos=1, text=TRACK, anchor="S1"):
    return dict(position=pos, anchor=anchor, source=source(text))


def edge(*roles, retained=False, blocked=False):
    return dict(roles=list(roles), retained=retained, blocked=blocked)


def pin(payload, first, explicit=True):
    triple = cc.request(payload["question"], payload["sources"], first, explicit=explicit)
    return sha256(wc.wire("write", *triple)).hexdigest()


def case(*options):
    sources = dict(S1=source("Silver rolled 8.05 m.", view="abstract", section=None),
                   S2=source("Blue rolled 5 m."),
                   S3=source("Green rolled 7 m.", record_id="West", title=None, year=None),
                   S4=source(SPARE), S5=source("Cart log", view="title"),
                   S6=source("Both carts used the same ramp."))
    paths = [["S2", "S1"], ["S1", "S6"], ["S3"], ["S4"], ["S5"]]
    cards = [dict(id=f"U{i}", text="Hidden card lead.", source_ids=path)
             for i, path in enumerate(paths, 1)]
    payload = dict(question="How far did the carts roll?", sources=sources, cards=cards)
    uses = [["U1", "U2"], ["U1", "U3"], ["U1"], ["U2"], ["U3"]]
    drafts = ["  Silver rolled 8.05 m versus 5 m for blue.  ",
              "Silver rolled 8.05 m and green rolled 7 m.",
              "Blue rolled 5 m.", "The carts shared a ramp.", "Green rolled 7 m."]
    first = full_writer.expand(payload, dict(sentences=[
        dict(text=t, uses=u) for t, u in zip(drafts, uses)]))
    return [payload, uses, first, pin(payload, first), list(options),
            [edge("conditions") for _ in options]]


class String(str):
    pass


class MapRebind(unittest.TestCase):
    def invalid(self, args):
        saved = deepcopy(args)
        self.assertEqual(mr.prepare(*args),
                         (None, None, None, dict(status="invalid_input", mask="", actions=[])))
        self.assertEqual(args, saved)

    def test_native_order_refs_and_text_free_audit(self):
        args = case(offer(3), offer(2), offer(text=WHEELS), offer(), offer(4, SPARE))
        payload, _, first, old, _, evidence = args
        evidence[2] = edge("intervention", "comparator", "population", "conditions")
        saved = deepcopy(args)
        triple, sources, rows, audit = mr.prepare(*args)
        self.assertEqual(list(sources), [f"S{i}" for i in range(1, 9)])
        self.assertEqual(sources, dict(payload["sources"], S7=source(TRACK), S8=source(WHEELS)))
        self.assertEqual([r["source_ids"] for r in rows], [
            ["S2", "S1", "S6", "S8", "S7"], ["S2", "S1", "S3"],
            ["S2", "S1", "S7"], ["S1", "S6"], ["S3"]])
        self.assertEqual([r["text"] for r in rows], [r["text"] for r in first])
        self.assertEqual(triple, cc.request(payload["question"], sources, rows, explicit=True))
        raw = wc.wire("write", *triple)
        new = sha256(raw).hexdigest()
        self.assertNotEqual(new, old)
        self.assertEqual(audit, dict(status="ready", mask="10110", prior_complete_sha256=old,
                                     proposed_complete_sha256=new, actions=[
            dict(index=1, reason="applied", source_id="S7"),
            dict(index=2, reason="multiple_reports"),
            dict(index=3, reason="applied", source_id="S8"),
            dict(index=4, reason="applied", source_id="S7"),
            dict(index=5, reason="visible")]))
        for hidden in (SPARE, "Hidden card lead.", "retained", "blocked", old):
            self.assertNotIn(hidden, raw.decode())
        self.assertEqual(mr.prepare(*args), (triple, sources, rows, audit))
        triple[1]["positions"][0]["excerpts"][-1].clear()
        self.assertEqual(sources["S7"], source(TRACK))
        sources["S7"].clear()
        sources["S1"].clear()
        rows[0]["source_ids"].clear()
        self.assertEqual(args, saved)

    def test_shared_input_repeated_lines_and_no_leakage(self):
        args = case(offer(3), offer(1))
        args[1] = [args[1][2]] * 4
        args[2] = [args[2][2]] * 4
        args[3] = pin(args[0], args[2])
        args[5] = [edge("conditions", "population"), edge("population", "conditions")]
        triple, sources, rows, audit = mr.prepare(*args)
        self.assertEqual(audit["mask"], "11")
        self.assertEqual(len(sources), 7)
        for i, (row, pos) in enumerate(zip(rows, triple[1]["positions"])):
            expected = ["S2", "S1"] + (["S7"] if i in (0, 2) else [])
            self.assertEqual(row["source_ids"], expected)
            self.assertEqual(pos["excerpts"], [sources[s] for s in expected])
        rows[0]["source_ids"].clear()
        self.assertEqual(rows[2]["source_ids"], ["S2", "S1", "S7"])
        self.assertEqual(args[2][0]["source_ids"], ["S2", "S1"])

    def test_different_anchors_independent_same_literal(self):
        args = case(offer(), offer(3, anchor="S2"), offer(4, anchor="S6"))
        args[5][1] = edge("conditions", retained=True)
        _, sources, rows, audit = mr.prepare(*args)
        self.assertEqual(audit["mask"], "101")
        self.assertEqual(len(sources), 7)
        self.assertEqual(rows[2], args[2][2])
        self.assertEqual(rows[0]["source_ids"][-1], rows[3]["source_ids"][-1])

    def test_rejected_first_and_rejected_only_passages_do_not_leak(self):
        args = case(offer(2), offer(3, "Red paint."), offer(3, "Dry wheels."),
                    offer(4, "Wind tunnel."), offer())
        args[5][1:4] = [edge(), edge("conditions", retained=True), edge("conditions", blocked=True)]
        triple, sources, rows, audit = mr.prepare(*args)
        self.assertEqual(audit["mask"], "00001")
        self.assertEqual(rows[1:], args[2][1:])
        self.assertEqual(sources, dict(args[0]["sources"], S7=source(TRACK)))
        raw = wc.wire("write", *triple).decode()
        self.assertEqual(raw.count(TRACK), 1)
        for option in args[4][1:4]:
            self.assertNotIn(option["source"]["text"], raw)

    def test_equal_text_in_distinct_reports_has_distinct_aliases(self):
        west = offer(5, anchor="S3")
        west["source"].update(record_id="West", title=None, year=None)
        args = case(west, offer())
        _, sources, rows, audit = mr.prepare(*args)
        self.assertEqual(audit["mask"], "11")
        self.assertEqual(rows[4]["source_ids"], ["S3", "S7"])
        self.assertEqual(rows[0]["source_ids"], ["S2", "S1", "S6", "S8"])
        self.assertEqual([sources[s]["record_id"] for s in ("S7", "S8")], ["West", "East"])

    def test_all_zero_only_replays_original_no_local_gate(self):
        args = case(offer(), offer(3, WHEELS), offer(4, "New ramp."),
                    offer(1, SPARE), offer(3, "Both carts used the same ramp."), offer(2, "Flat."))
        args[5][:3] = [edge(), edge("comparator", blocked=True), edge("population", retained=True)]
        saved = deepcopy(args)
        with patch.object(wc, "wire", wraps=wc.wire) as wire:
            triple, sources, rows, audit = mr.prepare(*args)
        self.assertEqual([c.args[0] for c in wire.call_args_list], ["write"])
        self.assertIsNone(triple)
        self.assertEqual((sources, rows), (args[0]["sources"], args[2]))
        reasons = ["no_roles", "blocked", "retained", "visible", "visible", "multiple_reports"]
        self.assertEqual(audit, dict(status="unchanged", mask="000000", prior_complete_sha256=args[3],
                                     actions=[dict(index=i, reason=r)
                                              for i, r in enumerate(reasons, 1)]))
        sources["S4"].clear()
        rows[1]["source_ids"].clear()
        self.assertEqual(args, saved)

    def test_empty_still_requires_authentication(self):
        args = case()
        triple, sources, rows, audit = mr.prepare(*args)
        self.assertIsNone(triple)
        self.assertEqual((sources, rows), (args[0]["sources"], args[2]))
        self.assertEqual(audit, dict(status="unchanged", mask="", actions=[],
                                     prior_complete_sha256=args[3]))
        args[3] = "0" * 64
        self.invalid(args)

    def test_exact_evidence_schema_and_types(self):
        good = edge("population")
        bad = [None, (), [], [good, good], [None], [{}], [dict(good, extra="hidden")]]
        for field in good:
            bad.append([{k: v for k, v in good.items() if k != field}])
        for field in ("blocked", "retained"):
            bad.extend([dict(good, **{field: value})] for value in (0, 1, None, "false", []))
        for roles in (None, "conditions", ("conditions",), ["study"], ["identity"], ["result"],
                      ["Conditions"], ["population", "population"], [True], [String("conditions")],
                      [["population"]], ["conditions", "other"]):
            bad.append([dict(good, roles=roles)])
        for n, malformed in enumerate(bad):
            with self.subTest(n=n):
                args = case(offer())
                args[5] = malformed
                self.invalid(args)

    def test_conflicts_including_rejected_positions_fail_atomically(self):
        for mismatch in (edge(), edge("intervention"), edge("conditions", blocked=True),
                         edge("conditions", retained=True)):
            args = case(offer(), offer(2))
            args[5][1] = mismatch
            self.invalid(args)
        args = case(offer(), offer(3))
        args[4][1]["source"]["section"] = "Other"
        self.invalid(args)
        self.invalid(case(offer(), offer(anchor="S2")))

    def test_option_source_and_anchor_validation(self):
        for options in (None, (), [None], [{}], [dict(offer(), extra=1)], [offer(True)],
                        [offer(0)], [offer(6)], [offer(3, anchor="S6")], [offer(text="Cart log")],
                        [offer(text="Silver rolled 8.05 m.")], [offer(), offer(3, WHEELS, "S7")]):
            args = case(offer())
            args[4] = options
            if type(options) is list:
                args[5] = [edge("conditions") for _ in options]
            self.invalid(args)
        for change in (dict(record_id="West"), dict(view="title"), dict(title=None),
                       dict(year=2048.0), dict(year=True), dict(text="\ud800"), dict(section=3),
                       dict(unknown="hidden"), dict(text=SPARE, section="changed")):
            args = case(offer())
            args[4][0]["source"].update(change)
            args[5][0]["blocked"] = True
            self.invalid(args)

    def test_replay_rejects_repinned_path_drift_and_unused_card_errors(self):
        args = case(offer())
        args[2][0]["source_ids"].reverse()
        args[3] = pin(args[0], args[2])
        self.invalid(args)
        for change in (dict(text="\ud800"), dict(source_ids=["S5", "S3"]), dict(extra="bad")):
            args = case(offer())
            args[0]["cards"][-1].update(change)
            self.invalid(args)
        args = case(offer())
        args[1][0] = ["U1", "U1"]
        self.invalid(args)
        args = case(offer())
        args[0]["sources"]["S4"] = args[0]["sources"]["S1"].copy()
        self.invalid(args)

    def test_old_pin_and_numeric_drift(self):
        args = case(offer())
        for wrong in (None, String(args[3]), args[3].upper(), pin(args[0], args[2], False)):
            self.invalid(args[:3] + [wrong] + args[4:])
        for target in ("source", "draft", "question"):
            args = case(offer())
            if target == "source":
                args[0]["sources"]["S1"]["text"] = "Silver rolled 8.5 m."
            elif target == "draft":
                args[2][0]["text"] = args[2][0]["text"].replace("8.05", "8.050")
            else:
                args[0]["question"] += " "
            self.invalid(args)

    def test_ten_options_in_order_no_truncation_or_review(self):
        options = [offer(text=f"Track segment {i}.") for i in range(11)]
        args = case(*options[:10])
        with patch.object(wc, "wire", wraps=wc.wire) as wire:
            _, sources, rows, audit = mr.prepare(*args)
        self.assertEqual([c.args[0] for c in wire.call_args_list], ["write", "write"])
        self.assertEqual(audit["mask"], "1" * 10)
        self.assertEqual(rows[0]["source_ids"][3:], [f"S{i}" for i in range(7, 17)])
        self.assertEqual(sources["S16"], options[9]["source"])
        self.invalid(case(*options))

    def test_budget_is_for_entire_native_write_in_bytes(self):
        args = case(offer(), offer(3, "Δ" * 15000), offer(4, SPARE))
        saved = deepcopy(args)
        triple, sources, rows, audit = mr.prepare(*args)
        self.assertEqual((triple, sources, rows), (None, None, None))
        self.assertEqual((audit["status"], audit["mask"]), ("over_budget", "000"))
        self.assertEqual([a["reason"] for a in audit["actions"]],
                         ["over_budget", "over_budget", "visible"])
        self.assertFalse(any("source_id" in a for a in audit["actions"]))
        self.assertEqual(args, saved)
