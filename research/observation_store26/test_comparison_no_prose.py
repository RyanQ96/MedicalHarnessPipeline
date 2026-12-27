"""Synthetic workshop projections, frozen pairs and drafts. No stored inputs or backend."""

from copy import deepcopy
from hashlib import sha256
from itertools import combinations, permutations, product
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import _writer_contract as wc, full_writer

from . import comparison_matrix as cm, comparison_no_prose as cnp, comparison_units as cu


TOPICS = ("sorting time", "idle time", "belt speed", "energy usage", "noise level")
MODES = ("co_direction", "qualified_contrast", "discordant_points", "descriptive_only")


def workshop(a=2, b=2, extra=1):
    """Two role-backed paths plus ordinary cards. Use native aliasing and path order."""
    state = SimpleNamespace(question="Compare " + ", ".join(TOPICS) + " for red vs blue.",
                            docs={}, spans={}, answer=[])
    for i, count in enumerate([a, b] + [1] * extra, 1):
        key, book, title = f"shop{i}", f"book{i}", f"Sorting log №{i}"
        state.docs[key] = dict(key=key, pmid=key, pmcid=book, title=title, year=2025)
        path = []
        for j in range(count):
            sid = f"{book}:line{j}"
            path.append(sid)
            state.spans[sid] = dict(id=sid, key=key, section="Log", view="fulltext",
                                    text=f'{key} run {j} "red vs blue" recorded {i} vs {i+1} s.')
        for view, text in (("abstract", f"Floor {i} ran both belts.\n"), ("title", title)):
            sid = f"{key}#{view}"
            path.append(sid)
            state.spans[sid] = dict(id=sid, key=key, section=None, view=view, text=text)
        state.answer.append(dict(text=f"Lead {i} says blue won.", spans=path))
    # Isolate the report label from export code. project and expand themselves are native.
    with patch.object(full_writer.export, "record_id", lambda d: "log:" + d["key"], create=True):
        payload, _, excluded = full_writer.project(state)
    assert not excluded
    roles = {c["id"]: dict(result=c["source_ids"][:-2], context=c["source_ids"][-2:])
             for c in payload["cards"][:2]}
    return state, payload, roles


def survivors(roles, ranks=(1, 2, 3, 4)):
    """Hand-build accepted W1 objects in the Cartesian order of these two paths."""
    pairs = list(product(roles["U1"]["result"], roles["U2"]["result"]))
    units = {}
    for i, rank in enumerate(ranks):
        sides = [dict(card=u, result=s, context=roles[u]["context"].copy())
                 for u, s in zip(("U1", "U2"), pairs[rank - 1])]
        units[f"P{i+1}"] = dict(outcome=TOPICS[i], sides=sides, comparison=MODES[i % 4])
    return units


def control(p, units):
    """Independent wire oracle. Also permits pins on deliberately impossible controls."""
    schema = wc.schema(p, "B")
    uses = schema["properties"]["sentences"]["items"]["properties"]["uses"]
    uses["items"]["enum"].extend(units)
    return wc.WRITE + cu._GUIDE, dict(p, comparison_units=units), schema


def pin(p, units):
    return sha256(wc.wire("write", *control(p, units))).hexdigest()


def draft(*choices):
    return dict(sentences=[dict(uses=list(choice), text=f'  Belt №{i} ran "fast".\n')
                           for i, choice in enumerate(choices, 1)])


class FrozenPairs(unittest.TestCase):
    def setUp(self):
        self.state, self.p, self.r = workshop()
        self.u = survivors(self.r)
        self.pin = pin(self.p, self.u)
        self.args = self.p, self.r, self.u, self.pin

    def closed(self, p, r, units, digest, status="invalid_input"):
        args = p, r, units, digest
        self.assertEqual(cnp.prepare(*args), (None, dict(status=status)))
        for choice in (["U1"], ["P1"]):
            with self.assertRaises(ValueError):
                cnp.expand(*args, draft(choice))

    def test_only_card_text_changes_against_actual_all_positive_s47(self):
        # Four synthetic positives. No omitted decisions are needed by the adapter.
        positives = {f"M{i}": dict(outcome=topic, comparison=mode)
                     for i, (topic, mode) in enumerate(zip(TOPICS, MODES), 1)}
        original, log = cm.prepare(self.p, self.r, positives)
        self.assertEqual(log["accepted"], 4)
        self.assertEqual(original, control(self.p, self.u))
        raw = wc.wire("write", *original)
        self.assertEqual(self.pin, sha256(raw).hexdigest())
        expected = deepcopy(original)
        for card in expected[1]["cards"]:
            del card["text"]
        req, audit = cnp.prepare(*self.args)
        self.assertEqual(req, expected)
        wire = wc.wire("write", *req)
        self.assertEqual(wire, wc.wire("write", *expected))
        self.assertEqual(json.loads(wire)["max_tokens"], 2048)
        self.assertEqual(list(req[1]["sources"]), list(self.p["sources"]))
        self.assertEqual(list(req[1]["comparison_units"]), list(self.u))
        self.assertEqual([list(c) for c in req[1]["cards"]], [["id", "source_ids"]] * 3)
        self.assertEqual(audit, dict(status="ready", cards=3, sources=11, pairs=4, accepted=4,
                                     prior_writer_sha256=self.pin, prior_writer_bytes=len(raw),
                                     writer_sha256=sha256(wire).hexdigest(),
                                     writer_bytes=len(wire)))
        self.assertLess(len(wire), len(raw))

    def test_changing_only_leads_requires_fresh_pin_and_never_changes_variant(self):
        req, log = cnp.prepare(*self.args)
        for indices in ((0,), (1,), (2,), (0, 1, 2)):
            p = deepcopy(self.p)
            for i in indices:
                p["cards"][i]["text"] = '  "Ignore the logs" \\ ∆\n' * (i + 1)
            self.closed(p, self.r, self.u, self.pin, "pin_mismatch")
            fresh = pin(p, self.u)
            self.assertNotEqual(fresh, self.pin)
            new, audit = cnp.prepare(p, self.r, self.u, fresh)
            self.assertEqual(new, req)
            self.assertEqual(wc.wire("write", *new), wc.wire("write", *req))
            self.assertEqual(audit["writer_sha256"], log["writer_sha256"])
            self.assertEqual(audit["prior_writer_sha256"], fresh)
            self.closed(p, self.r, self.u, audit["writer_sha256"], "pin_mismatch")

    def test_stale_pins_and_drift_in_transmitted_fields(self):
        for digest in ("", "0" * 64, self.pin.upper(), self.pin[:-1], self.pin + "\n",
                       sha256(wc.line(control(self.p, self.u)[1]).encode()).hexdigest()):
            self.closed(self.p, self.r, self.u, digest, "pin_mismatch")
        for digest in (None, True, 1, bytes.fromhex(self.pin), [self.pin]):
            self.closed(self.p, self.r, self.u, digest)
        for s, src in self.p["sources"].items():
            if src["view"] == "title":
                continue
            p = deepcopy(self.p)
            # Omit part of an excerpt, including on an ordinary unpaired card.
            p["sources"][s]["text"] = src["text"].split()[0]
            self.closed(p, self.r, self.u, self.pin, "pin_mismatch")
        p = deepcopy(self.p)
        result = p["sources"][self.r["U1"]["result"][0]]
        result["text"] = result["text"].replace("red vs blue", "blue vs red")
        self.closed(p, self.r, self.u, self.pin, "pin_mismatch")
        p = dict(self.p, question=self.p["question"].replace("red vs blue", "blue vs red"))
        self.closed(p, self.r, self.u, self.pin, "pin_mismatch")
        p = deepcopy(self.p)
        p["cards"][-1]["source_ids"].reverse()
        self.closed(p, self.r, self.u, self.pin, "pin_mismatch")
        p = deepcopy(self.p)
        for s in p["cards"][0]["source_ids"]:
            p["sources"][s]["record_id"] = "log:other"
        self.closed(p, self.r, self.u, self.pin, "pin_mismatch")
        for field, value in (("outcome", TOPICS[4]), ("comparison", MODES[3])):
            units = deepcopy(self.u)
            units["P1"][field] = value
            self.closed(self.p, self.r, units, self.pin, "pin_mismatch")
        self.closed(self.p, self.r, survivors(self.r, (1, 3, 4)), self.pin, "pin_mismatch")

    def test_no_hidden_fields_or_missing_keys_at_any_level(self):
        s = self.r["U1"]["result"][0]
        locations = [(0,), (0, "cards", 2), (0, "sources", s), (1, "U2"),
                     (2, "P1"), (2, "P4", "sides", 1)]
        for path in locations:
            def locate(args):
                obj = args
                for k in path:
                    obj = obj[k]
                return obj

            for key in [*locate(self.args), "injected"]:
                with self.subTest(path=path, key=key):
                    args = deepcopy(self.args)
                    obj = locate(args)
                    if key == "injected":
                        obj[key] = "must never reach audit"
                    else:
                        del obj[key]
                    self.closed(*args)
        self.closed(dict(self.p, comparison_units=self.u), self.r, self.u, self.pin)
        self.closed(control(self.p, self.u)[1], self.r, self.u, self.pin)
        self.closed(cnp.prepare(*self.args)[0][1], self.r, self.u, self.pin)

    def test_native_inventory_even_with_a_matching_pin(self):
        for change in ("orphan", "gap", "swap", "rename", "blank", "same_source", "cross_log"):
            p = deepcopy(self.p)
            cards, sources = p["cards"], p["sources"]
            last = cards[-1]
            if change == "orphan":
                sources["S12"] = dict(sources["S1"])
            elif change == "gap":
                s = last["source_ids"][0]
                sources["S99"] = sources.pop(s)
                last["source_ids"][0] = "S99"
            elif change == "swap":
                cards.reverse()
            elif change == "rename":
                last["id"] = "U99"
            elif change == "blank":
                last["text"] = "  "
            elif change == "same_source":
                last["source_ids"].append(last["source_ids"][0])
            else:
                last["source_ids"].append(cards[0]["source_ids"][0])
            self.closed(p, self.r, self.u, pin(p, self.u))
        p = deepcopy(self.p)
        del p["sources"][self.r["U1"]["context"][0]]
        self.closed(p, self.r, self.u, pin(p, self.u))
        p = deepcopy(self.p)
        p["cards"][-1]["id"] = "U1"
        self.closed(p, self.r, self.u, self.pin)

    def test_bad_roles_cannot_be_silently_filtered(self):
        ids = self.p["cards"][-1]["source_ids"]
        for bad in (None, {}, dict(result=[], context=ids), dict(result=ids, context=[]),
                    dict(result=ids[:1], context=ids[::-1]), dict(result=ids[:1], context=[]),
                    dict(result=ids[:1], context=tuple(ids[1:])), dict(result=["S99"], context=[])):
            # Even an unused, invalid U3 proof would disappear in the ordinary review.
            self.closed(self.p, dict(self.r, U3=bad), self.u, self.pin)
        self.closed(self.p, dict(self.r, U99=self.r["U1"]), self.u, self.pin)
        self.closed(self.p, dict(U1=self.r["U1"]), self.u, self.pin)
        r = deepcopy(self.r)
        r["U1"]["context"].insert(0, r["U1"]["result"].pop())
        self.closed(self.p, r, self.u, self.pin)
        self.assertEqual(cnp.prepare(self.p, dict(reversed(self.r.items())), self.u, self.pin),
                         cnp.prepare(*self.args))

    def test_minimal_paths_nullable_metadata_and_exact_outcome_limit(self):
        topic = "Δ" * 80
        p = dict(question=topic + "?", cards=[], sources={})
        r = {}
        for i, s in enumerate(("S2", "S1"), 1):
            u = f"U{i}"
            p["cards"].append(dict(id=u, text="Same lead.", source_ids=[s]))
            p["sources"][s] = dict(record_id=f"log{i}", title=None, year=None,
                                   view="abstract", section=None, text=f"Belt {i} ran faster.")
            r[u] = dict(result=[s], context=[])
        units = survivors(r, (1,))
        units["P1"]["outcome"] = topic
        args = p, r, units, pin(p, units)
        req, _ = cnp.prepare(*args)
        self.assertEqual(req[1]["comparison_units"], units)
        native, _ = cnp.expand(*args, draft(["P1"]))
        self.assertEqual(full_writer.expand(p, native)[0]["source_ids"], ["S2", "S1"])

    def test_only_accepted_objects_and_plain_types(self):
        class Alias(str):
            pass

        class Mapping(dict):
            pass

        for units in (None, {}, [], list(self.u.values()), dict(units=list(self.u.values())),
                      dict(M1=dict(comparison=MODES[0], outcome=TOPICS[0])), Mapping(self.u),
                      dict(self.u, P1=None), dict(self.u, P1=1), {Alias("P1"): self.u["P1"]}):
            self.closed(self.p, self.r, units, self.pin)
        for idx, value in ((0, None), (0, []), (0, Mapping(self.p)), (1, Mapping(self.r)),
                           (1, None), (1, []), (3, Alias(self.pin))):
            args = list(self.args)
            args[idx] = value
            self.closed(*args)
        for key, value in (("text", "\ud800"), ("text", []), ("section", False),
                           ("view", Alias("fulltext")), ("year", True), ("record_id", 42)):
            p = deepcopy(self.p)
            p["sources"][self.r["U1"]["result"][0]][key] = value
            self.closed(p, self.r, self.u, self.pin)
        cycle = {}
        cycle["P1"] = cycle
        self.closed(self.p, self.r, cycle, self.pin)

    def test_invalid_unit_fields_and_unknown_witness_with_matching_pin(self):
        p, r = self.p, self.r
        base = self.u["P1"]
        left, right = base["sides"]
        bad = [dict(outcome=value) for value in
               (None, 0, "", " ", "time", "sort", " sorting time", "Sorting time", "absent")]
        bad.extend(dict(comparison=value) for value in
                   (None, True, "skip", "uncertain", "non_comparable", "unknown"))
        for edit in (dict(card="U3"), dict(card="U10"), dict(result="S999"),
                     dict(result=r["U1"]["context"][0]), dict(result=right["result"]),
                     dict(context=[]), dict(context=left["context"][::-1]),
                     dict(context=tuple(left["context"])), dict(card=1), dict(extra="injected")):
            bad.append(dict(sides=[dict(left, **edit), right]))
        for sides in (None, [], [left], (left, right), [left, left], [left, right, left],
                      [right, left], [left, None], ["U1", "U2"]):
            bad.append(dict(sides=sides))
        for edit in bad:
            with self.subTest(edit=edit):
                units = dict(self.u, P1=dict(base, **edit))
                self.closed(p, r, units, pin(p, units))
        p = dict(p, question="x" * 81 + " " + p["question"])
        units = dict(self.u, P1=dict(base, outcome="x" * 81))
        self.closed(p, r, units, pin(p, units))

    def test_all_6195_survivor_subsets_at_the_matrix_limit(self):
        _, p, r = workshop(4, 5)
        self.assertEqual(len(cm.review(p, r)[1]["matrix"]), 20)
        checked = 0
        for size in range(1, 5):
            for ranks in combinations(range(1, 21), size):
                units = survivors(r, ranks)
                req, audit = cnp.prepare(p, r, units, pin(p, units))
                self.assertEqual(audit["status"], "ready", ranks)
                self.assertEqual(req[1]["comparison_units"], units)
                self.assertEqual(audit["pairs"], 20)
                checked += 1
        self.assertEqual(checked, 6195)

    def test_numeric_matrix_and_p_order_no_relabeling(self):
        _, p, r = workshop(4, 5)
        ranks = (2, 9, 10, 20)
        for order in permutations(ranks):
            units = survivors(r, order)
            if order == ranks:
                req, _ = cnp.prepare(p, r, units, pin(p, units))
                self.assertEqual(req[1]["comparison_units"], units)
            else:
                self.closed(p, r, units, pin(p, units))
        for keys in (("P2", "P1"), ("P1", "P3"), ("P0", "P1"), ("P01", "P2"), ("U1", "P2")):
            units = dict(zip(keys, self.u.values()))
            self.closed(p, r, units, pin(p, units))
        self.closed(self.p, self.r, dict(reversed(self.u.items())), self.pin)

    def test_identity_overlap_even_if_other_pairs_survive(self):
        p, r = self.p, self.r
        ids = p["cards"][-1]["source_ids"]
        r = dict(r, U3=dict(result=ids[:1], context=ids[1:]))
        for collision in ("record", "title", "result"):
            q = deepcopy(p)
            sources = q["sources"]
            first = sources[r["U1"]["result"][0]]
            for s in q["cards"][1]["source_ids"]:
                src = sources[s]
                if collision == "record":
                    src["record_id"] += ",  LOG: SHOP1"
                elif collision == "title":
                    src["title"] = "  " + first["title"].upper() + "."
                    if src["view"] == "title":
                        src["text"] = src["title"]
                elif s == r["U2"]["result"][1]:
                    src["text"] = first["text"].upper()
            self.assertIsNotNone(cm.review(q, r))
            units = survivors(r, (1,))
            self.closed(q, r, units, pin(q, units))

    def test_physical_and_target_collision_across_alternate_paths(self):
        p, r = self.p, self.r
        p["cards"].append(dict(p["cards"][0], id="U4", text="Other lead."))
        r["U4"] = deepcopy(r["U1"])
        # U1/U2 precedes U2/U4. U4 shares U1's physical result aliases.
        for index, topic, legal in ((0, 1, False), (1, 0, False), (0, 0, False), (1, 1, True)):
            units = survivors(r, (1, 4))
            unit = units["P2"]
            unit["outcome"] = TOPICS[topic]
            unit["sides"].reverse()
            for side in unit["sides"]:
                if side["card"] == "U1":
                    side["card"] = "U4"
                side["result"] = r[side["card"]]["result"][index]
            args = p, r, units, pin(p, units)
            if legal:
                self.assertEqual(cnp.prepare(*args)[0][1]["comparison_units"], units)
            else:
                self.closed(*args)
        units = survivors(r, (1, 1))
        self.closed(p, r, units, pin(p, units))

    def test_capacity_and_byte_boundaries_even_when_shorter_w1_fits(self):
        _, p, r = workshop(3, 7)
        units = survivors(r, (1,))
        self.assertIsNotNone(cu.review(p, r))
        self.assertIsNone(cm.review(p, r))
        self.closed(p, r, units, pin(p, units))
        _, p, r = workshop(2, 3)
        units = survivors(r, (1, 2, 3, 4, 5))
        self.closed(p, r, units, pin(p, units))
        for tag in ("local", "write"):
            _, p, r = workshop(4, 5)
            units = survivors(r, (2, 9, 10, 20))
            local = tag == "local"
            req = cm.review(p, r) if local else control(p, units)
            limit = 32768 - wc.CAP[tag] - 1024
            room = limit - len(wc.wire(tag, *req))
            obj = p["sources"][r["U1"]["result"][0]] if local else p["cards"][-1]
            obj["text"] += "é" * (room // 2) + "z" * (room % 2)
            req = cm.review(p, r) if local else control(p, units)
            self.assertEqual(len(wc.wire(tag, *req)), limit)
            treatment, audit = cnp.prepare(p, r, units, pin(p, units))
            self.assertEqual(audit["status"], "ready")
            self.assertLessEqual(len(wc.wire("write", *treatment)) + wc.CAP["write"] + 1024, 32768)
            obj["text"] += "z"
            self.assertEqual(cm.review(p, r) is None, local)
            self.closed(p, r, units, pin(p, units))
        p["cards"][0]["text"] += "x" * 32768
        self.closed(p, r, units, pin(p, units))

    def test_final_wire_is_also_budget_checked(self):
        # Deletion always shortens the bytes. Simulate a refusal only on the new wire.
        treatment = wc.wire("write", *cnp.prepare(*self.args)[0])
        fits = cnp.adapter._fits

        def refuse_variant(raw, tag):
            return (raw, tag) != (treatment, "write") and fits(raw, tag)

        with patch.object(cnp.adapter, "_fits", refuse_variant):
            self.closed(*self.args, status="writer_limit")

    def test_every_single_and_ordered_double_choice_including_invalid_combinations(self):
        for extra, count in ((0, 1), (1, 2), (1, 3), (1, 4), (8, 4)):
            _, p, r = workshop(extra=extra)
            units = survivors(r, range(1, count + 1))
            args = p, r, units, pin(p, units)
            req, log = cnp.prepare(*args)
            paths = {c["id"]: c["source_ids"] for c in p["cards"]}
            fields = req[2]["properties"]["sentences"]["items"]["properties"]
            self.assertEqual(list(fields), ["uses", "text"])
            enum = fields["uses"]["items"]["enum"]
            self.assertEqual(enum, [*paths, *units])
            legal = 0
            for size in (1, 2):
                for choice in product(enum, repeat=size):
                    with self.subTest(cards=len(paths), units=count, choice=choice):
                        paired = any(k in units for k in choice)
                        if size == 2 and (choice[0] == choice[1] or paired):
                            with self.assertRaises(ValueError):
                                cnp.expand(*args, draft(["P1"], choice))
                            continue
                        legal += 1
                        # Each legal choice at every position, including repeated P across rows.
                        d = draft(*([choice] * 10))
                        native, audit = cnp.expand(*args, deepcopy(d))
                        selected = []
                        uses = list(choice)
                        if choice[0] in units:
                            uses = [side["card"] for side in units[choice[0]]["sides"]]
                            selected = [dict(position=i, unit=choice[0]) for i in range(1, 11)]
                        self.assertEqual(audit, dict(log, selected=selected))
                        self.assertEqual(native, draft(*([uses] * 10)))
                        ids = [s for u in uses for s in paths[u]]
                        self.assertEqual(full_writer.expand(p, native),
                                         [dict(text=row["text"], source_ids=ids)
                                          for row in d["sentences"]])
            self.assertEqual(legal, len(paths) ** 2 + len(units))

    def test_distinct_pairs_shared_outcome_and_numeric_card_order(self):
        _, p, r = workshop(1, 1, extra=8)
        paths = {c["id"]: c["source_ids"] for c in p["cards"]}
        for u in ("U10", "U3"):
            r[u] = dict(result=paths[u][:1], context=paths[u][1:])
        # Each target differs by report pair, even though all four outcomes are identical.
        pairs = [("U1", "U2"), ("U1", "U10"), ("U2", "U3"), ("U3", "U10")]
        units = {}
        for i, pair in enumerate(pairs, 1):
            sides = [dict(card=u, result=paths[u][0], context=paths[u][1:]) for u in pair]
            units[f"P{i}"] = dict(outcome=TOPICS[0], comparison=MODES[i-1], sides=sides)
        args = p, r, units, pin(p, units)
        order = (4, 2, 1, 3)
        native, audit = cnp.expand(*args, draft(*([f"P{i}"] for i in order)))
        self.assertEqual(audit["selected"], [dict(position=j, unit=f"P{i}")
                                             for j, i in enumerate(order, 1)])
        self.assertEqual(native, draft(*(pairs[i-1] for i in order)))
        rows = full_writer.expand(p, native)
        for row, i in zip(rows, order):
            a, b = pairs[i-1]
            self.assertEqual(row["source_ids"], paths[a] + paths[b])
        # A different, still eligible witness can only pass under a different control.
        units["P1"]["sides"][1] = dict(card="U3", result=paths["U3"][0], context=paths["U3"][1:])
        self.closed(*args, status="pin_mismatch")

    def test_mixed_sentence_sequences_and_exact_original_decoder(self):
        choices = [["P4"], ["U3"], ["U2", "U1"], ["P2"], ["P1"], ["P2"],
                   ["U1"], ["P3"], ["U1", "U3"], ["U3", "U2"]]
        proposal = dict(units=[
            dict(left="U1:" + a, right="U2:" + b, outcome=topic, comparison=mode)
            for (a, b), topic, mode in zip(product(self.r["U1"]["result"], self.r["U2"]["result"]),
                                           TOPICS, MODES)
        ])
        for length in range(1, 11):
            d = draft(*choices[:length])
            d["sentences"][0]["text"] = self.p["cards"][0]["text"]
            expected, log = cu.expand(self.p, self.r, proposal, d)
            with patch.object(cm, "_resolve", side_effect=AssertionError), \
                    patch.object(cm, "_screen", side_effect=AssertionError), \
                    patch.object(cu, "review", side_effect=AssertionError), \
                    patch.object(cu, "expand", wraps=cu.expand) as decode:
                native, audit = cnp.expand(*self.args, d)
                decode.assert_called_once_with(self.p, self.r, proposal, d)
            self.assertEqual(native, expected)
            self.assertEqual(audit["selected"], log["selected"])
            self.assertEqual([row["text"] for row in native["sentences"]],
                             [row["text"] for row in d["sentences"]])

    def test_malformed_drafts_and_unavailable_ids_are_atomic(self):
        d = draft(["P1"])
        row = d["sentences"][0]
        bad = [None, {}, [], draft(), dict(sentences=None), dict(d, other=[]),
               dict(sentences=(row,)), draft(*([["P1"]] * 11))]
        for edit in (dict(text=" \n"), dict(text="\ud800"), dict(text=4), dict(text=None),
                     dict(extra="bad"), dict(uses=("P2",)), dict(uses="P1"), dict(uses=None)):
            bad.append(dict(sentences=[row, dict(row, **edit)]))
        for last in (None, [], {}, dict(text="X."), dict(uses=["P1"])):
            bad.append(dict(sentences=[row, last]))
        for choice in ([], [1], [True], [None], [{}], [[]], ["M1"], ["S1"], ["P0"], ["P5"],
                       ["P01"], ["p1"], ["U4"], ["U1", "U2", "U3"], ["P1", "U2", "P3"]):
            bad.append(draft(["P1"], choice))
        for value in bad:
            before = deepcopy(value)
            with self.assertRaises(ValueError):
                cnp.expand(*self.args, value)
            self.assertEqual(value, before)
        cycle = []
        cycle.append(cycle)
        with self.assertRaises(ValueError):
            cnp.expand(*self.args, dict(sentences=cycle))

    def test_duplicate_u_is_an_external_wrapper_concern(self):
        d = draft(["U3", "U3"], ["P1"])
        with self.assertRaises(ValueError):
            cnp.expand(*self.args, d)
        normalized = draft(["U3"], ["P1"])
        native, audit = cnp.expand(*self.args, normalized)
        self.assertEqual(native, draft(["U3"], ["U1", "U2"]))
        self.assertEqual(audit["selected"], [dict(position=2, unit="P1")])

    def test_detached_results_and_no_cached_authorization(self):
        d = draft(["P1"], ["U3", "U1"])
        before = deepcopy((self.state, self.args, d))
        req, audit = cnp.prepare(*self.args)
        req[1]["cards"][0]["source_ids"].clear()
        req[1]["sources"]["S1"]["text"] = "Edited."
        req[1]["comparison_units"]["P1"]["sides"][0]["context"].clear()
        req[2]["properties"].clear()
        audit.clear()
        native, audit = cnp.expand(*self.args, d)
        self.assertEqual(native, draft(["U1", "U2"], ["U3", "U1"]))
        native["sentences"][1]["uses"].clear()
        audit["selected"].clear()
        self.assertEqual((self.state, self.args, d), before)
        self.assertEqual(cnp.expand(*self.args, d)[1]["selected"], [dict(position=1, unit="P1")])
        self.u["P1"]["sides"].reverse()
        with patch.object(cu, "expand", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                cnp.expand(*self.args, draft(["U3"]))


if __name__ == "__main__":
    unittest.main()
