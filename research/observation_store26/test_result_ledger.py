"""S58 offline controls using the fictional S57 cart races."""

from copy import deepcopy
from hashlib import sha256
import unittest
from unittest.mock import patch

from medharness import _writer_contract as wc, comparison_completion as cc

from . import adapter, map_rebind, result_ledger as ledger
from .test_map_rebind import SPARE, WHEELS, String, case, offer, pin


def inputs(*options):
    args = case(*options)
    _, sources, _, audit = map_rebind.prepare(*args)
    bound = audit.get("proposed_complete_sha256", args[3])
    roles = dict(U1=dict(result=["S2"], context=["S1"]),
                 U2=dict(result=["S1"], context=["S6"]))
    edges = {s: [] for s in reversed(sources)}
    edges["S1"] = ["population", "identity", "conditions", "intervention", "comparator"]
    edges["S6"] = ["conditions"]
    return args + [roles, edges, bound]


def path(result=(), context=(), unresolved=()):
    return dict(result=list(result), context=list(context), unresolved=list(unresolved))


class ResultLedger(unittest.TestCase):
    def check(self, args):
        saved = deepcopy(args)
        native, sources, rows, rebind = map_rebind.prepare(*args[:6])
        if native is None:
            native = cc.request(args[0]["question"], sources, rows, explicit=True)
        with patch.object(map_rebind, "prepare", wraps=map_rebind.prepare) as prepare, \
                patch.object(cc, "request", wraps=cc.request) as request:
            triple, got_sources, got_rows, audit = ledger.prepare(*args)
        prepare.assert_called_once_with(*args[:6])
        self.assertEqual(request.call_count, 2)  # Original replay plus one bound control.
        request.assert_called_with(args[0]["question"], sources, rows, explicit=True)
        self.assertEqual(args, saved)
        self.assertEqual((got_sources, got_rows), (sources, rows))
        self.assertEqual(list(got_sources), list(sources))
        raw = wc.wire("write", *triple)
        bound = sha256(wc.wire("write", *native)).hexdigest()
        self.assertEqual(audit, dict(status="ready", rebind=rebind,
                                     bound_complete_sha256=bound,
                                     proposed_complete_sha256=sha256(raw).hexdigest()))
        self.assertNotEqual(triple[0], native[0])
        for field in ("result_paths", "method_edges", "extra_context", "unresolved"):
            self.assertIn(field, triple[0])
        self.assertNotIn("Hidden card lead.", raw.decode())
        self.assertNotIn(SPARE, raw.decode())
        self.assertNotRegex(raw.decode(), r'\b[US]\d+\b')
        stripped = deepcopy(triple[1])
        for pos, row in zip(stripped["positions"], rows, strict=True):
            pos.pop("result_paths")
            pos.pop("extra_context")
            self.assertEqual(pos.pop("method_edges"), [args[7][s] for s in row["source_ids"]])
        self.assertEqual((stripped, triple[2]), native[1:])
        reply = {p["position"]: p["draft"] for p in stripped["positions"]}
        self.assertEqual(cc.apply(got_rows, reply), rows)
        self.assertEqual(ledger.prepare(*args), (triple, sources, rows, audit))
        return triple[1]["positions"], got_sources, got_rows, audit

    def reject(self, args, status="invalid_input"):
        saved = deepcopy(args)
        self.assertEqual(ledger.prepare(*args), (None, None, None, dict(status=status)))
        self.assertEqual(args, saved)

    def test_unchanged_shared_excerpt_has_two_roles_and_unresolved_stays_local(self):
        for args in (inputs(), inputs(offer(2), offer(1, SPARE))):
            positions, _, _, audit = self.check(args)
            self.assertEqual(audit["rebind"]["status"], "unchanged")
            self.assertEqual(audit["bound_complete_sha256"], args[3])
            self.assertEqual([p["result_paths"] for p in positions], [
                [path([1], [2]), path([2], [3])],
                [path([1], [2]), path(unresolved=[3])],
                [path([1], [2])], [path([1], [2])], [path(unresolved=[1])]])
            self.assertTrue(all(p["extra_context"] == [] for p in positions))
        args = inputs()
        args[6] = {}
        positions, *_ = self.check(args)
        self.assertEqual(positions[0]["result_paths"],
                         [path(unresolved=[1, 2]), path(unresolved=[2, 3])])

    def test_ready_reused_additions_in_position_order_with_distinct_anchors(self):
        args = inputs(offer(3, anchor="S2"), offer(2), offer(1, WHEELS, "S6"),
                      offer(4, SPARE), offer(1), offer(4, WHEELS, "S1"))
        args[7].update(S7=["conditions"], S8=["comparator", "identity"])
        positions, _, rows, audit = self.check(args)
        self.assertEqual(audit["rebind"]["mask"], "101011")
        self.assertNotEqual(args[8], args[3])
        self.assertEqual(rows[0]["source_ids"], ["S2", "S1", "S6", "S8", "S7"])
        self.assertEqual([p["extra_context"] for p in positions], [
            [dict(result=3, context=4), dict(result=2, context=5)], [],
            [dict(result=1, context=3)], [dict(result=1, context=3)], []])
        self.assertEqual(positions[0]["result_paths"], [path([1], [2]), path([2], [3])])
        self.assertEqual(positions[1]["result_paths"], [path([1], [2]), path(unresolved=[3])])
        self.assertEqual(positions[3]["method_edges"][-1], ["comparator", "identity"])

    def test_same_text_different_reports_and_nonmonotonic_indexes(self):
        west = offer(5, anchor="S3")
        west["source"].update(record_id="West", title=None, year=None)
        args = inputs(west, offer())
        args[7]["S8"] = ["population"]
        args[0]["cards"].append(dict(id="U6", text="Another lead.", source_ids=["S6", "S1"]))
        args[1][0] = ["U1", "U6"]
        args[6]["U6"] = dict(result=["S6", "S1"], context=[])
        positions, _, _, _ = self.check(args)
        self.assertEqual(positions[0]["result_paths"], [path([1], [2]), path([3, 2])])
        self.assertEqual(positions[0]["method_edges"][-1], ["population"])
        self.assertEqual(positions[4]["method_edges"][-1], [])
        self.assertEqual(positions[4]["extra_context"], [dict(result=1, context=2)])

    def test_duplicate_paths_repeated_rows_and_mutable_aliases(self):
        for args in (inputs(), inputs(offer(), offer(3))):
            payload, uses, first, _, _, _, roles, edges, _ = args
            payload["cards"].append(dict(payload["cards"][0], id="U6"))
            uses[0] = uses[2] = ["U6", "U1"]
            first[0] = first[2]
            edges["S2"] = edges["S1"]
            args[3] = pin(payload, first)
            _, _, _, rebind = map_rebind.prepare(*args[:6])
            args[8] = rebind.get("proposed_complete_sha256", args[3])
            positions, *_ = self.check(args)
            self.assertEqual(positions[0]["result_paths"],
                             [path(unresolved=[1, 2]), path([1], [2])])
            roles["U6"] = roles["U1"]
            saved = deepcopy(args)
            positions, sources, rows, audit = self.check(args)
            a, b = positions[0], positions[2]
            self.assertEqual(a["result_paths"], [path([1], [2])] * 2)
            original = deepcopy(b)
            a["result_paths"][0]["result"].clear()
            self.assertEqual(a["result_paths"][1], path([1], [2]))
            a["method_edges"][0].clear()
            self.assertEqual(a["method_edges"][1], edges["S1"])
            a["excerpts"][-1].clear()
            a["extra_context"].clear()
            self.assertEqual(b, original)
            self.assertEqual(sources[rows[0]["source_ids"][-1]], b["excerpts"][-1])
            sources["S1"].clear()
            rows[0]["source_ids"].clear()
            audit["rebind"]["actions"].clear()
            self.assertEqual(b, original)
            self.assertTrue(rows[2]["source_ids"])
            self.assertEqual(args, saved)

    def test_role_partition_is_exact_even_for_unused_cards(self):
        args = inputs(offer())
        good = args[6]["U1"]
        for bad in (None, [], {"U7": good}, {String("U1"): good}, {"U4": good},
                    {"U1": None}, {"U1": {}}, {"U1": dict(result=["S2", "S1"])},
                    {"U1": dict(good, unresolved=[])},
                    {"U1": {String("result"): ["S2"], "context": ["S1"]}}):
            self.reject(args[:6] + [bad] + args[7:])
        for result, context in (([], ["S2", "S1"]), (["S1"], ["S2"]), (["S2"], []),
                                (["S2"], ["S2", "S1"]), (["S2", "S2"], ["S1"]),
                                (["S2"], ["S1", "S1"]), (["S2"], ["S7"]), (["S3"], ["S1"]),
                                (["S2"], ("S1",)), ("S2", ["S1"]), ([String("S2")], ["S1"]),
                                (["S2"], [String("S1")]), (["S2"], [[]]), (None, None)):
            args[6]["U1"] = dict(result=result, context=context)
            self.reject(args)

    def test_edge_inventory_and_label_types(self):
        args = inputs(offer())
        edges = args[7]
        for bad in (None, [], dict(edges, S8=[]), {String(s): v for s, v in edges.items()}):
            self.reject(args[:7] + [bad, args[8]])
        for sid in ("S1", "S4", "S7"):
            self.reject(args[:7] + [{k: v for k, v in edges.items() if k != sid}, args[8]])
            for labels in (None, "identity", (), ["result"], ["study"], ["Identity"], [True],
                           [String("population")], [[]], ["conditions", "conditions"]):
                self.reject(args[:7] + [dict(edges, **{sid: labels}), args[8]])

    def test_binding_replay_and_both_pins_are_mandatory(self):
        for args in (inputs(), inputs(offer())):
            for i in (3, 8):
                for bad in (None, args[i].upper(), String(args[i]), "0" * 64):
                    self.reject(args[:i] + [bad] + args[i + 1:])
            args[2][0]["source_ids"].reverse()
            args[3] = args[8] = pin(args[0], args[2])
            self.reject(args)
        args = inputs(offer())
        self.reject(args[:8] + [args[3]])
        args[4][0]["source"]["text"] += " New surface."
        self.reject(args)
        args = inputs(offer())
        args[5][0]["blocked"] = 1
        self.reject(args)

    def test_exact_write_budget_and_atomic_failure(self):
        for args in (inputs(), inputs(offer())):
            triple, *_ = ledger.prepare(*args)
            room = 32768 - wc.CAP["write"] - 1024 - len(wc.wire("write", *triple))
            args[2][0]["text"] += "Δ" * (room // 2) + "x" * (room % 2)
            for extra in ("", "x"):
                args[2][0]["text"] += extra
                args[3] = pin(args[0], args[2])
                _, _, _, audit = map_rebind.prepare(*args[:6])
                args[8] = audit.get("proposed_complete_sha256", args[3])
                if extra:
                    self.reject(args, "over_budget")
                else:
                    self.check(args)
        args = inputs(offer())
        args[4][0]["source"]["text"] = "Δ" * 16000
        self.reject(args, "over_budget")
