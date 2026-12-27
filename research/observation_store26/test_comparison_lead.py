"""Invented textile ledgers only. All requests, aliases and drafts stay in memory."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import combinations, product
import unittest
from unittest.mock import patch

from medharness import _writer_contract as wc

from . import adapter, comparison_lead as cl, comparison_matrix as cm
from . import comparison_no_prose as cp, comparison_units as cu


TOPICS = ("strip count", "roll width", "weaving time", "thread tension")
TEXT = "Maple wove more strips than Cedar."
LEFT, RIGHT = ["S1", "S3"], ["S5", "S6"]


def add_card(payload, path):
    cards = payload["cards"]
    uid = f"U{len(cards) + 1}"
    cards.append(dict(id=uid, text=f'Candidate {len(cards)} says “check the loom”.',
                      source_ids=list(path)))
    return uid


def mills(left=2, right=2, context=1):
    payload = dict(question="Compare " + ", ".join(TOPICS) + " at the mills.",
                   cards=[], sources={})
    roles = {}
    for name, count in (("Maple", left), ("Cedar", right)):
        path = []
        for i in range(count + context):
            n = len(payload["sources"]) + 1
            sid = f"S{n}"
            path.append(sid)
            text = (f"{name} wove {30+n} strips." if i < count
                    else f"{name} used {30+n} shuttles.")
            payload["sources"][sid] = dict(record_id="mill:" + name, title=name + " ledger",
                                           year=None, view="fulltext", section="Log", text=text)
        u = add_card(payload, path)
        roles[u] = dict(result=path[:count], context=path[count:])
    return payload, roles


def freeze(payload, roles, ranks):
    """Produce an actual S47 control and an independent expected decoder proposal."""
    matrix = cm.review(payload, roles)[1]["matrix"]
    decisions = {key: dict(comparison="skip", outcome="") for key in matrix}
    rows = []
    for i, rank in enumerate(ranks):
        key = f"M{rank}"
        decisions[key] = dict(comparison=cu._MODES[i], outcome=TOPICS[i])
        rows.append(dict(matrix[key], **decisions[key]))
    original, log = cm.prepare(payload, roles, decisions)
    assert original and log["accepted"] == len(ranks)
    pin = sha256(wc.wire("write", *original)).hexdigest()
    args = payload, roles, deepcopy(original[1]["comparison_units"]), pin
    return args, original, dict(units=rows)


def lead(left=LEFT, right=RIGHT, text=TEXT):
    return dict(text=text, paths=[list(left), list(right)])


def draft(*choices):
    return dict(sentences=[dict(text=f'  Loom {i} ran “slowly”.\n', uses=list(ids))
                           for i, ids in enumerate(choices, 1)])


class ComparisonLead(unittest.TestCase):
    def setUp(self):
        p, r = mills()
        for path in (LEFT, RIGHT, LEFT, RIGHT):
            add_card(p, path)
        self.args, self.original, self.proposal = freeze(p, r, (1, 2, 3, 4))
        self.lead = lead(text='Maple wove 31 “bleu” strips, while Cedar wove 35 "écru" strips.')

    def closed(self, args, candidate, status="invalid_input"):
        before = deepcopy((args, candidate))
        self.assertEqual(cl.prepare(*args, candidate), (None, dict(status=status)))
        with patch.object(cu, "expand", side_effect=AssertionError):
            for uses in (["U1"], ["P1"]):
                with self.assertRaises(ValueError):
                    cl.expand(*args, candidate, draft(uses))
        self.assertEqual((args, candidate), before)

    def test_exact_one_field_on_original_wire_and_detached_outputs(self):
        before = deepcopy((self.args, self.lead, self.original))
        with patch.object(cp, "_replay", wraps=cp._replay) as replay, \
                patch.object(wc, "issues", wraps=wc.issues) as issues, \
                patch.object(cm, "_resolve", side_effect=AssertionError):
            request, audit = cl.prepare(*self.args, self.lead)
        replay.assert_called_once_with(*self.args)
        issues.assert_called_once_with(dict(text=self.lead["text"], source_ids=LEFT + RIGHT),
                                       self.args[0]["sources"])
        expected = deepcopy(self.original)
        expected[1]["comparison_units"]["P2"]["unverified_lead"] = self.lead["text"]
        self.assertEqual(request, expected)
        prior = wc.wire("write", *self.original)
        wire = wc.wire("write", *request)
        self.assertEqual(wire, wc.wire("write", *expected))
        self.assertEqual(audit, dict(status="ready", unit="P2", prior_writer_bytes=len(prior),
                                     writer_bytes=len(wire), prior_writer_sha256=self.args[3],
                                     writer_sha256=sha256(wire).hexdigest()))
        del request[1]["comparison_units"]["P2"]["unverified_lead"]
        self.assertEqual(wc.wire("write", *request), prior)
        request[1]["cards"][0]["source_ids"].clear()
        request[1]["sources"]["S1"]["text"] = "Edited."
        request[1]["comparison_units"]["P2"]["sides"][0]["context"].clear()
        request[2]["properties"].clear()
        audit.clear()
        self.assertEqual((self.args, self.lead, self.original), before)
        self.assertEqual(cl.prepare(*self.args, self.lead)[0], expected)

    def test_proposal_only_and_full_citation_paths_even_with_shorter_aliases(self):
        p, r, _, _ = self.args
        choices = [["U3"], ["P2"], ["U5", "U4"], ["P4"], ["P2"], ["U2", "U1"]]
        d = draft(*choices)
        before = deepcopy((self.args, self.lead, d))
        expected, log = cu.expand(p, r, self.proposal, d)
        with patch.object(cu, "expand", wraps=cu.expand) as decode:
            native, audit = cl.expand(*self.args, self.lead, d)
        decode.assert_called_once_with(p, r, self.proposal, d)
        self.assertEqual(native, expected)
        _, prepared = cl.prepare(*self.args, self.lead)
        self.assertEqual(audit, dict(prepared, selected=log["selected"]))
        self.assertEqual(audit["selected"], [dict(position=i, unit=k)
                                             for i, k in ((2, "P2"), (4, "P4"), (5, "P2"))])
        paths = {c["id"]: c["source_ids"] for c in p["cards"]}
        cited = [[s for u in row["uses"] for s in paths[u]] for row in native["sentences"]]
        full = ["S1", "S2", "S3", "S4", "S5", "S6"]
        self.assertEqual(cited, [LEFT, full, LEFT + RIGHT, full, full, full[3:] + full[:3]])
        native["sentences"][0]["uses"].clear()
        audit["selected"].clear()
        self.assertEqual((self.args, self.lead, d), before)
        self.assertEqual(cl.expand(*self.args, self.lead, d)[1]["selected"], log["selected"])

    def test_no_candidate_or_malformed_lead_never_yields_control(self):
        self.closed(self.args, None, "no_lead")

        class Alias(str):
            pass

        bad = [{}, [], False, TEXT, dict(text=TEXT), dict(paths=[LEFT, RIGHT]),
               dict(lead(), note="private"), {Alias("text"): TEXT, "paths": [LEFT, RIGHT]}]
        for paths in (None, (), (LEFT, RIGHT), LEFT + RIGHT, [LEFT], [LEFT, RIGHT, RIGHT],
                      [tuple(LEFT), RIGHT], ["S1", RIGHT], [[], RIGHT], [LEFT, {}],
                      [["S1", "S1"], RIGHT], [LEFT, ["S99"]], [LEFT, ["U2"]],
                      [[Alias("S1"), "S3"], RIGHT], [[1], RIGHT], [[True], RIGHT],
                      [LEFT, [None]], [[{}], RIGHT], [["S1"] * 1000, RIGHT]):
            bad.append(dict(text=TEXT, paths=paths))
        for text in (None, [], True, Alias(TEXT), "", " " * 40, "x" * 23, "x" * 651,
                     " " + TEXT, TEXT + " ", TEXT + "\ud800"):
            bad.append(lead(text=text))
        for candidate in bad:
            with self.subTest(candidate=candidate):
                self.closed(self.args, candidate)
        cycle = []
        cycle.append(cycle)
        self.assertEqual(cl.prepare(*self.args, dict(text=TEXT, paths=[cycle, RIGHT])),
                         (None, dict(status="invalid_input")))

    def test_text_limits_native_format_and_numbers_only_on_joint_paths(self):
        for length in (24, 650):
            text = "É" * (length - 1) + "."
            req, _ = cl.prepare(*self.args, lead(text=text))
            self.assertEqual(req[1]["comparison_units"]["P2"]["unverified_lead"], text)
        for token in ("S1", "U1", "P2", "M3", "[31]", "PMID:31", "\t", "\r", "\n",
                      "\x00", "\u202e", "\u200b", ". Maple", "999", "32", "34"):
            # 32 and 34 exist on the full paired paths only.
            self.closed(self.args, lead(text=f"Maple wove {token} strips while Cedar wove 35."))
        self.assertIsNotNone(cl.prepare(*self.args, lead(
            text="Maple used 33 shuttles while Cedar used 36."))[0])
        # Native number presence is joint and does not certify attribution.
        self.assertIsNotNone(cl.prepare(*self.args, lead(
            text="Cedar wove 31 strips while Maple wove 35."))[0])

    def test_both_paths_must_fit_the_same_ordered_unit(self):
        p, r = mills()
        p["sources"]["S7"] = dict(p["sources"]["S1"], text="Maple wove a satin ribbon.")
        for path in (LEFT, RIGHT, ["S1", "S7"], ["S3", "S1"], ["S3"], ["S2"], ["S4"]):
            add_card(p, path)
        args, _, _ = freeze(p, r, (1, 4))
        self.closed(args, lead(["S1"], ["S4"]))  # Ordered but no complete U.
        for candidate in (lead(), lead(RIGHT, LEFT), lead(LEFT, LEFT), lead(["S3"], ["S4"]),
                          lead(["S1", "S7"], ["S4"]), lead(["S3", "S1"], ["S4"]),
                          lead(["S2"], ["S4"])):
            self.closed(args, candidate, "no_match")
        both = lead(p["cards"][0]["source_ids"], p["cards"][1]["source_ids"])
        self.closed(args, both, "ambiguous")
        for candidate, pid in ((lead(LEFT, ["S4"]), "P1"), (lead(["S2"], RIGHT), "P2")):
            self.assertEqual(cl.prepare(*args, candidate)[1]["unit"], pid)

    def test_overlapping_reports_alternate_cards_and_unpaired_card(self):
        p, r = mills(1, 1)
        for i, name in enumerate(("Birch", "Birch", "Birch", "Willow"), 5):
            p["sources"][f"S{i}"] = dict(p["sources"]["S1"], record_id="mill:" + name,
                                          title=name + " ledger", text=f"{name} cut {40+i} rolls.")
        for path in (["S1"], ["S5", "S6", "S7"], ["S5"], ["S3"], ["S6"], ["S8"]):
            add_card(p, path)
        r.update(U3=dict(result=["S1"], context=[]),
                 U4=dict(result=["S5", "S6"], context=["S7"]))
        # Maple-Cedar, Cedar-Birch, alternate Maple-Birch. Willow is unpaired.
        args, original, _ = freeze(p, r, (1, 5, 8))
        candidate = lead(["S3"], ["S5"], "Cedar wove more strips than Birch.")
        req, log = cl.prepare(*args, candidate)
        self.assertEqual(log["unit"], "P2")
        self.assertEqual(req[1]["cards"], original[1]["cards"])
        d = draft(["P2"], ["P3"], ["P1"], ["U8"])
        native, audit = cl.expand(*args, candidate, d)
        self.assertEqual(native, draft(["U2", "U4"], ["U3", "U4"], ["U1", "U2"], ["U8"]))
        self.assertEqual([s["unit"] for s in audit["selected"]], ["P2", "P3", "P1"])
        self.closed(args, lead(["S1"], ["S5"]), "no_match")
        self.closed(args, lead(["S1", "S2"], ["S6"]), "no_match")
        self.closed(args, lead(["S3"], ["S1"]), "no_match")
        # An approved reverse report order through U3 must stay in that order.
        reverse, _, _ = freeze(p, r, (4,))
        self.closed(reverse, lead(["S1"], ["S3"]), "no_match")
        native, _ = cl.expand(*reverse, lead(["S3"], ["S1"]), draft(["P1"]))
        self.assertEqual(native, draft(["U2", "U3"]))

    def test_all_735_ordered_path_subsets_and_survivor_sets(self):
        # One context and two results per side. Register every tested subset
        # as an ordinary U. The oracle just intersects Cartesian products.
        def subsets(items):
            for size in range(1, len(items) + 1):
                yield from combinations(items, size)

        pairs = list(product(("S1", "S2"), ("S4", "S5")))
        counts = Counter()
        for left, right in product(subsets(["S1", "S2", "S3"]), subsets(["S4", "S5", "S6"])):
            p, r = mills()
            add_card(p, left)
            add_card(p, right)
            possible = set(product(left, right))
            for ranks in subsets(range(1, 5)):
                args, _, _ = freeze(p, r, ranks)
                req, audit = cl.prepare(*args, lead(left, right))
                hits = [f"P{i}" for i, rank in enumerate(ranks, 1) if pairs[rank - 1] in possible]
                if len(hits) == 1:
                    self.assertEqual(audit["unit"], hits[0])
                    annotated = [pid for pid, unit in req[1]["comparison_units"].items()
                                 if "unverified_lead" in unit]
                    self.assertEqual(annotated, hits)
                else:
                    self.assertIsNone(req)
                    self.assertEqual(audit, dict(status="ambiguous" if hits else "no_match"))
                counts[audit["status"]] += 1
        self.assertEqual(counts, dict(ready=272, ambiguous=108, no_match=355))

    def test_all_single_and_double_selections_across_sizes(self):
        for a, b, ranks in ((1, 1, (1,)), (1, 3, (1, 3)), (2, 3, (1, 4, 6)),
                            (4, 5, (2, 9, 10, 20))):
            p, r = mills(a, b, context=0)
            # Match the last pair, including numeric M20 after M9 and M10.
            paths = [[r["U1"]["result"][-1]], [r["U2"]["result"][-1]]]
            if len(ranks) > 1:
                for path in paths:
                    add_card(p, path)
            if a * b == 20:
                for _ in range(6):
                    add_card(p, paths[0])
            args, original, _ = freeze(p, r, ranks)
            candidate = lead(*paths)
            req, log = cl.prepare(*args, candidate)
            self.assertEqual(log["unit"], f"P{len(ranks)}")
            self.assertEqual(req[2], original[2])
            cards, pairs = [c["id"] for c in p["cards"]], list(args[2])
            enum = cards + pairs
            legal = 0
            for size in (1, 2):
                for choice in product(enum, repeat=size):
                    if size == 2 and (choice[0] == choice[1] or any(k in pairs for k in choice)):
                        with self.assertRaises(ValueError):
                            cl.expand(*args, candidate, draft(["P1"], choice))
                        continue
                    legal += 1
                    paired = choice[0] in pairs
                    uses = ["U1", "U2"] if paired else choice
                    d = draft(*([choice] * 10))
                    native, audit = cl.expand(*args, candidate, d)
                    self.assertEqual(native, draft(*([uses] * 10)))
                    selected = [dict(position=i, unit=choice[0]) for i in range(1, 11)]
                    self.assertEqual(audit, dict(log, selected=selected if paired else []))
            self.assertEqual(legal, len(cards)**2 + len(pairs))

    def test_replay_rejects_mutants_even_with_recomputed_pins(self):
        p, r, units, digest = self.args
        for pin in (None, 0, digest.upper(), digest[:-1], "0" * 64):
            self.closed((p, r, units, pin), self.lead,
                        "pin_mismatch" if type(pin) is str else "invalid_input")
        for edit in ("question", "card", "source", "mode", "extra", "role", "sides",
                     "result", "context", "candidate", "order", "unknown", "record", "missing"):
            with self.subTest(edit=edit):
                data, roles, pairs = deepcopy((p, r, units))
                side = pairs["P2"]["sides"][0]
                if edit == "question":
                    data["question"] += " Compare all looms."
                elif edit == "card":
                    data["cards"][-1]["text"] = "Other woven goods."
                elif edit == "source":
                    data["sources"]["S2"]["text"] = "A loom ran slowly."
                elif edit == "mode":
                    pairs["P2"]["comparison"] = "descriptive_only"
                elif edit == "extra":
                    data["sources"]["S3"]["private"] = "hidden metadata"
                elif edit == "role":
                    roles["U8"] = roles["U1"]
                elif edit == "sides":
                    pairs["P2"]["sides"].reverse()
                elif edit == "result":
                    side["result"] = "S3"
                elif edit == "context":
                    side["context"].clear()
                elif edit == "candidate":
                    pairs["P2"]["unverified_lead"] = TEXT
                elif edit == "order":
                    pairs["P1"], pairs["P2"] = pairs["P2"], pairs["P1"]
                elif edit == "unknown":
                    data["other"] = "private"
                elif edit == "record":
                    for sid in ("S4", "S5", "S6"):
                        data["sources"][sid]["record_id"] = "mill:Maple"
                elif edit == "missing":
                    del data["cards"][0]["text"]
                if edit in ("question", "card", "source", "mode"):
                    self.closed((data, roles, pairs, digest), self.lead, "pin_mismatch")
                else:
                    system, _, schema = self.original
                    body = dict(data, comparison_units=pairs)
                    pin = sha256(wc.wire("write", system, body, schema)).hexdigest()
                    self.closed((data, roles, pairs, pin), self.lead)

    def test_second_render_must_still_hash_to_original(self):
        # Simulate a renderer changing after a successful replay.
        changed = deepcopy(self.original)
        changed[1]["cards"][0]["text"] = "Drift after replay."
        replay = cp._replay(*self.args)
        with patch.object(cp, "_replay", return_value=replay), \
                patch.object(cu, "prepare", return_value=(changed, {})):
            self.closed(self.args, self.lead, "pin_mismatch")

    def test_byte_budget_includes_new_field_escaping_and_multibyte_text(self):
        p, r, _, _ = self.args
        candidate = lead(text='Maple used a "café" weave while Cedar used plain twill.')
        expected = deepcopy(self.original)
        expected[1]["comparison_units"]["P2"]["unverified_lead"] = candidate["text"]
        limit = 32768 - wc.CAP["write"] - 1024
        gap = limit - len(wc.wire("write", *expected))
        self.assertGreater(gap, 0)
        for over in (0, 1):
            data = deepcopy(p)
            data["cards"][-1]["text"] += "x" * (gap + over)
            args, original, _ = freeze(data, r, (1, 2, 3, 4))
            self.assertTrue(adapter._fits(wc.wire("write", *original), "write"))
            if over:
                self.closed(args, candidate, "writer_limit")
            else:
                req, audit = cl.prepare(*args, candidate)
                self.assertEqual(audit["writer_bytes"], limit)
                self.assertEqual(len(wc.wire("write", *req)), limit)
                self.assertEqual(cl.expand(*args, candidate, draft(["U4"]))[1]["selected"], [])

    def test_bad_drafts_fail_atomically(self):
        good = draft(["P2"])["sentences"][0]
        bad = [None, [], {}, draft(), dict(sentences=(good,)), dict(sentences=[good], other=1),
               draft(*([["U1"]] * 11))]
        for uses in ([], [False], [None], ["P5"], ["P02"], ["U7"], ["S1"], ["M1"],
                     ["U1", "U2", "U3"], ("P2",), "P2", [[]], [{}]):
            bad.append(dict(sentences=[good, dict(good, uses=uses)]))
        for row in (None, {}, dict(good, text="  "), dict(good, text="\ud800"),
                    dict(good, text=False), dict(good, unverified_lead=TEXT)):
            bad.append(dict(sentences=[good, row]))
        for value in bad:
            before = deepcopy(value)
            with self.assertRaises(ValueError):
                cl.expand(*self.args, self.lead, value)
            self.assertEqual(value, before)
        cycle = []
        cycle.append(cycle)
        with self.assertRaises(ValueError):
            cl.expand(*self.args, self.lead, dict(sentences=cycle))


if __name__ == "__main__":
    unittest.main()
