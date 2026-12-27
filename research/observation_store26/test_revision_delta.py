"""S53 controls using fictional glider workshops and decoded decisions only."""

from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import _writer_contract as wc, comparison_completion as cc, full_writer as fw

from . import revision_delta as delta


OLD = "Red gliders definitely flew farther at 8 m versus 5 m for blue on day 4."
NEW = "Among 30 analyzed gliders on day 4, red flew 8 m versus 5 m for blue, with an uncertain gap."
FIX = "On day 4, red gliders flew 8 m versus 5 m for blue, with an uncertain gap."
DRAFT = "  On day 4, red flew 8 m and blue 5 m, with an uncertain gap.  "
UNLOCATED = "On day 4, 91 red gliders flew 8 m and blue flew 5 m."
SPARE = (["U2"], "The hangar had spare wings.", "The hangar stored spare wings.")
PAIR = (["U1"], OLD, NEW)


def projection():
    state = SimpleNamespace(question="How far did the red and blue gliders fly?",
                            docs={}, spans={}, answer=[])
    for key, title, year in (("bay", "The bay’s glider trial", 2041), ("hill", "Hill inventory", None)):
        state.docs[key] = dict(key=key, pmid=key, pmcid="Book" + key, title=title, year=year)

    def span(key, sid, view, section, text):
        state.spans[sid] = dict(id=sid, key=key, view=view, section=section, text=text)

    span("bay", "bay#a", "abstract", None, "30 registered.\n18 flew on day 4.")
    span("bay", "Bookbay:r", "fulltext", "Distance Δ",
         'At day 4, "red" flew 8 m and blue 5 m. The gap was uncertain (interval −1 to 7 m).')
    span("bay", "bay#t", "title", None, state.docs["bay"]["title"])
    span("bay", "bay#b", "abstract", "Wind", "Wind speed was 1,200.5 cm/s. Gusts rose by 6%.")
    span("hill", "hill#a", "abstract", None, "The hangar had 42 spare wings.")
    for path in (["Bookbay:r", "bay#a", "bay#t"], ["hill#a"], ["bay#a", "bay#b"], ["bay#t"]):
        state.answer.append(dict(text="Hidden card lead.", spans=path))
    payload, _, excluded = fw.project(state)
    assert not excluded
    return payload


def complete(payload, first, **mode):
    return wc.wire("write", *cc.request(payload["question"], payload["sources"], first, **mode))


def inputs(*cases):
    p = projection()
    cases = cases or (PAIR,)
    uses = [links.copy() for links, _, _ in cases]
    first = fw.expand(p, dict(sentences=[dict(uses=links, text=old) for links, old, _ in cases]))
    # Exercise native numbered fields independently of decoded insertion order.
    reply = {f"sentence{i+1}": cases[i][2] for i in reversed(range(len(cases)))}
    revised = cc.apply(first, reply)
    return p, uses, first, revised, sha256(complete(p, first, explicit=True)).hexdigest()


def vote(decision, text=""):
    return dict(decision=decision, text=text)


class String(str):
    pass


class RevisionDelta(unittest.TestCase):
    def closed(self, args, status="invalid_input"):
        before = repr(args)
        self.assertEqual(delta.prepare(*args), (None, dict(status=status)))
        with self.assertRaises(ValueError):
            delta.apply(*args, {"sentence1": vote("restore_draft")})
        self.assertEqual(repr(args), before)

    def test_sparse_closed_review_and_exact_local_excerpts(self):
        args = inputs(SPARE, (["U3", "U1"], DRAFT, UNLOCATED), *([SPARE] * 7), PAIR)
        p, _, first, revised, digest = args
        saved = deepcopy(args)
        request, audit = delta.prepare(*args)
        system, data, schema = request
        raw = wc.wire("local", *request)
        self.assertEqual(json.loads(raw)["model"], wc.GPT)
        self.assertEqual(audit["triggered"], [2, 10])
        self.assertEqual(audit["prior_complete_sha256"], digest)
        self.assertEqual(audit["prior_complete_bytes"], len(complete(p, first, explicit=True)))
        self.assertEqual(audit["review_sha256"], sha256(raw).hexdigest())
        self.assertEqual(audit["review_bytes"], len(raw))
        self.assertEqual(len(first[1]["source_ids"]), 4)  # Overlapping card paths.
        expected = []
        for i, added in ((2, ["91"]), (10, ["30"])):
            row = first[i - 1]
            expected.append(dict(position=f"sentence{i}", draft=row["text"],
                                 revision=revised[i - 1]["text"], added=added,
                                 excerpts=[p["sources"][s] for s in row["source_ids"]]))
        self.assertEqual(data, dict(question=p["question"], positions=expected))
        self.assertEqual(schema["required"], ["sentence2", "sentence10"])
        self.assertFalse(schema["additionalProperties"])
        for field in schema["properties"].values():
            self.assertFalse(field["additionalProperties"])
            self.assertEqual(field["required"], ["decision", "text"])
            self.assertEqual(field["properties"]["decision"]["enum"],
                             ["keep_revision", "restore_draft", "repair", "uncertain"])
            self.assertEqual(field["properties"]["text"], dict(type="string", maxLength=650))
        for excluded in ("Hidden card lead", "Hill inventory", "hangar", "unlocated_number", digest):
            self.assertNotIn(excluded, raw.decode())
        self.assertIn("enrollment", system)
        self.assertIn("uncertainty", system)
        rows, log = delta.apply(*args, {"sentence10": vote("repair", FIX),
                                       "sentence2": vote("restore_draft")})
        self.assertEqual(log["changed"], [2, 10])
        self.assertEqual((rows[1]["text"], rows[9]["text"]), (DRAFT, FIX))
        self.assertEqual([r["source_ids"] for r in rows], [r["source_ids"] for r in first])
        self.assertEqual(args, saved)

    def test_exact_numeric_and_static_trigger(self):
        cases = [
            (["U1"], FIX, NEW),  # Located, yet wrong analysis count.
            (["U1"], DRAFT, UNLOCATED),
            (["U1"], OLD, "Report published in 2041."),  # Metadata year.
            (["U1"], OLD, "Interval −1 to 7 m."),  # Uncertainty.
            (["U1"], OLD, "Red flew ８.００ m on day 4."),  # Dropping a group alone.
            (["U1"], "Red flew 91 m.", NEW),  # W1 unlocated.
            (["U1"], "Red flew. Blue flew.", NEW),
            (["U1"], OLD, "Red flew. Blue flew 5 m on day 30."),
            (["U1"], OLD, "Red flew 8 m on day 4 [30]."),
            (["U4"], "Gliders flew.", "Gliders flew in 2041."),  # Title only.
        ]
        p, _, first, revised, _ = args = inputs(*cases)
        self.assertEqual(wc.issues(revised[1], p["sources"]), ["unlocated_number"])
        request, log = delta.prepare(*args)
        self.assertEqual(log["triggered"], [1, 2, 3, 4])
        self.assertEqual([c["added"] for c in request[1]["positions"]], [["30"], ["91"], ["2041"], ["1", "7"]])
        self.assertEqual(request[1]["positions"][3]["draft"], first[3]["text"])

    def test_unicode_and_supported_detail(self):
        old = "Wind speed was １,２００.５０ cm/s."
        new = "Wind speed was 1200.5 cm/s, and gusts rose by ６％."
        fix = "Gusts rose by 6% with wind at 1,200.5 cm/s."
        args = inputs((["U3"], old, new), (["U3"], old, "Wind reached 1200.500 cm/s."))
        request, audit = delta.prepare(*args)
        self.assertEqual(audit["triggered"], [1])
        self.assertEqual(request[1]["positions"][0]["added"], ["6"])
        self.assertIn(old.encode(), wc.wire("local", *request))
        for decision, text, expected in (("keep_revision", "", new), ("restore_draft", "", old),
                                         ("repair", fix, fix), ("uncertain", "", new)):
            rows, log = delta.apply(*args, dict(sentence1=vote(decision, text)))
            self.assertEqual(rows[0]["text"], expected)
            self.assertEqual(log["rejected"], [])
            self.assertEqual(rows[1], args[3][1])

    def test_no_trigger_requires_no_reply_even_for_static_failures(self):
        args = inputs(SPARE, (["U1"], OLD, "Red flew 5 m."), (["U1"], "Red flew 97 m.", NEW))
        request, log = delta.prepare(*args)
        self.assertIsNone(request)
        self.assertEqual(log["status"], "no_triggers")
        self.assertEqual(delta.apply(*args, None), (args[3], log))
        for reply in ({}, [], dict(sentence1=vote("uncertain"))):
            with self.assertRaises(ValueError):
                delta.apply(*args, reply)
        self.closed((*args[:-1], "0" * 64), "pin_mismatch")

    def test_native_bytes_and_pin_scope(self):
        p, uses, first, revised, pin = args = inputs(PAIR, SPARE)
        request, audit = delta.prepare(*args)
        for other in (pin.upper(), pin + "\n", pin[:-1], audit["review_sha256"],
                      sha256(complete(p, first)).hexdigest(),
                      sha256(complete(p, first, preserve=True)).hexdigest(),
                      sha256(complete(p, revised, explicit=True)).hexdigest()):
            self.closed((*args[:-1], other), "pin_mismatch")
        for i in range(3):
            pl, links, one, two, _ = deepcopy(args)
            if i == 0:
                one[1]["text"] += " "
            elif i == 1:
                pl["sources"][one[1]["source_ids"][0]]["section"] = "Spare"
            else:
                pl["question"] += " When?"
            changed = pl, links, one, two
            self.closed((*changed, pin), "pin_mismatch")
            current = sha256(complete(pl, one, explicit=True)).hexdigest()
            fresh, log = delta.prepare(*changed, current)
            self.assertEqual(log["prior_complete_sha256"], current)
            self.assertEqual(fresh == request, i != 2)
        # W2 and card prose are absent from the complete request. The snapshot still records drift.
        pl, links, one, two, _ = deepcopy(args)
        pl["cards"][0]["text"] = "Different lead."
        two[1]["text"] = "Spare wings were in stock."
        same, log = delta.prepare(pl, links, one, two, pin)
        self.assertEqual(same, request)
        self.assertNotEqual(log["frozen_sha256"], audit["frozen_sha256"])

    def test_ordered_paths_and_all_lines_replayed_even_with_matching_pin(self):
        for side in (2, 3):
            for kind in ("reverse", "truncate", "repeat", "extra", "raw", "swap"):
                with self.subTest(side=side, kind=kind):
                    p, uses, first, revised, _ = args = inputs(PAIR, (["U1", "U2"], "Hangar.", "Hangar."))
                    rows = args[side]
                    ids = rows[1]["source_ids"]
                    if kind == "reverse":
                        ids.reverse()
                    elif kind == "truncate":
                        ids.pop()
                    elif kind == "repeat":
                        ids.append(ids[0])
                    elif kind == "extra":
                        ids.append(p["cards"][2]["source_ids"][-1])
                    elif kind == "raw":
                        ids[0] = "bay#a"
                    else:
                        rows.reverse()
                    pin = args[-1] if kind == "raw" else sha256(complete(p, first, explicit=True)).hexdigest()
                    self.closed((p, uses, first, revised, pin))
        p, uses, first, revised, digest = inputs((["U1", "U2"], OLD, NEW))
        uses[0].reverse()
        self.closed((p, uses, first, revised, digest))

    def test_impossible_inputs(self):
        p, uses, first, revised, pin = args = inputs()
        for bad in (None, True, pin.encode(), String(pin)):
            self.closed((*args[:-1], bad))
        for bad in (None, [], tuple(uses), ["U1"], [("U1",)], [[]], [[True]], [[String("U1")]],
                    [["U1", "U1"]], [["U1", "U2", "U3"]], [["P1"]], [["U7"]]):
            self.closed((p, bad, first, revised, pin))
        self.closed((p, uses * 11, first * 11, revised * 11, pin))
        for side in (2, 3):
            for bad in (None, (), [], [None], [first[0], first[0]], [dict(first[0], extra=1)],
                        [dict(first[0], text=" ")], [dict(first[0], text=3)], [dict(first[0], text="\ud800")],
                        [dict(first[0], source_ids=())], [dict(first[0], source_ids=[[]])],
                        [dict(first[0], source_ids=list(map(String, first[0]["source_ids"])))]):
                values = list(args)
                values[side] = bad
                self.closed(values)

    def test_entire_projection_including_unused_inventory(self):
        p = projection()
        for bad in (None, {}, dict(p, question=" "), dict(p, cards=[]),
                    dict(p, relation=True), dict(p, sources={}), dict(p, cards=p["cards"][::-1]),
                    dict(p, sources={**p["sources"], "S6": p["sources"]["S1"]})):
            self.closed((bad, *inputs()[1:]))
        for change in (
            lambda card, src: card.update(extra=None),
            lambda card, src: card.update(id="U1"),
            lambda card, src: card.update(text="\ud800"),
            lambda card, src: card.update(source_ids=[]),
            lambda card, src: card["source_ids"].append(card["source_ids"][0]),
            lambda card, src: card["source_ids"].append("S99"),
            lambda card, src: src.update(record_id="different"),
            lambda card, src: src.update(year=True),
            lambda card, src: src.update(year=2040),
            lambda card, src: src.update(view="unknown"),
            lambda card, src: src.update(view="title"),
            lambda card, src: src.update(text=" "),
            lambda card, src: src.update(section=[]),
            lambda card, src: src.update(status="extra"),
            lambda card, src: src.pop("title"),
        ):
            p, *rest = inputs()
            card = p["cards"][2]
            change(card, p["sources"][card["source_ids"][-1]])
            self.closed((p, *rest))

    def test_outer_protocol_errors(self):
        args = inputs(PAIR, SPARE, PAIR)
        valid = vote("restore_draft")
        for bad in (None, False, [], [valid, valid], {}, {"sentence1": valid},
                    {"sentence1": valid, "sentence2": valid},
                    {"sentence1": valid, "sentence3": valid, "sentence2": valid},
                    {String("sentence1"): valid, "sentence3": valid}, {1: valid, 3: valid}):
            with self.assertRaises(ValueError):
                delta.apply(*args, bad)

    def test_mixed_changes_and_one_local_rejection(self):
        args = inputs(PAIR, (["U1"], DRAFT, UNLOCATED), PAIR, PAIR, (["U1"], DRAFT, UNLOCATED))
        reply = dict(sentence5=vote("uncertain"), sentence4=vote("keep_revision"),
                     sentence3=vote("repair", FIX), sentence2=vote("restore_draft"),
                     sentence1=vote("repair", FIX.replace("day 4", "day 4 among 18 gliders")))
        before = deepcopy((args, reply))
        rows, log = delta.apply(*args, reply)
        self.assertEqual([r["text"] for r in rows], [NEW, DRAFT, FIX, NEW, UNLOCATED])
        self.assertEqual(log["changed"], [2, 3])
        self.assertEqual(log["rejected"], [1])
        self.assertEqual(log["actions"][0], dict(index=1, action="repair", reason="new_number"))
        self.assertEqual([a["action"] for a in log["actions"]],
                         ["repair", "restore_draft", "repair", "keep_revision", "uncertain"])
        self.assertEqual((args, reply), before)
        for value in (NEW, DRAFT, FIX, UNLOCATED, args[0]["question"], "glider", "U1", "S1"):
            self.assertNotIn(value, wc.line(log))

    def test_malformed_fields_are_local_and_never_echoed(self):
        args = inputs(PAIR, PAIR)
        marker = "untrusted message"
        for field in (None, [], {}, {"decision": "restore_draft"}, vote(marker), vote(True),
                      vote(["repair"]), vote(String("repair"), FIX), vote("repair", String(FIX)),
                      {String("decision"): "restore_draft", "text": ""},
                      dict(vote("repair", FIX), source_ids=["S2"]), dict(vote("repair", FIX), reason=marker),
                      vote("repair", None), vote("repair", 3), vote("repair", "\ud800."),
                      vote("uncertain", " "), vote("keep_revision", marker), vote("restore_draft", OLD)):
            with self.subTest(field=field):
                rows, log = delta.apply(*args, dict(sentence1=field, sentence2=vote("repair", FIX)))
                self.assertEqual(rows[0], args[3][0])
                self.assertEqual(rows[1]["text"], FIX)
                self.assertEqual(log["changed"], [2])
                self.assertEqual(log["rejected"], [1])
                self.assertNotIn(marker, wc.line(log))

    def test_repair_bounds_and_lexical_vetoes(self):
        args = inputs(PAIR, (["U1"], DRAFT, UNLOCATED))
        at_limit = "A" * (650 - len(FIX)) + FIX
        rows, _ = delta.apply(*args, dict(sentence1=vote("repair", at_limit), sentence2=vote("uncertain")))
        self.assertEqual(rows[0]["text"], at_limit)
        for bad in ("", ".", "  ", "4 8 5.", OLD, NEW, OLD.lower(), NEW.replace("30", "３０"),
                    FIX[:-1], " " + FIX, FIX + " ", FIX + ".", FIX + " More.", FIX + " more.",
                    FIX[:-1] + " .", "Repair: " + FIX, "source 4 " + FIX, "PMID99 " + FIX,
                    "W1 " + FIX, "A９９ " + FIX, FIX.replace("8 m", "8e99 m"),
                    FIX + "more.", "Why? " + FIX, "Other。 " + FIX, "A" + at_limit,
                    "A\x00" + FIX, "A\n" + FIX, "A\r" + FIX, "A\u2028" + FIX, "A\u200b" + FIX,
                    "S1 " + FIX, "Ｕ４ " + FIX, "sentence4 " + FIX, "PMID 4 " + FIX, "[8] " + FIX,
                    FIX.replace("5 m", "five meters"), FIX.replace("4", "30"),
                    FIX.replace("8 m", "8 to 18 m"), FIX.replace("8 m", "8 to ９９ m")):
            with self.subTest(text=bad):
                reply = dict(sentence1=vote("repair", bad), sentence2=vote("repair", "In 91 trials, " + FIX))
                rows, log = delta.apply(*args, reply)
                self.assertEqual(rows, args[3])
                self.assertEqual(log["rejected"], [1, 2])
                self.assertEqual(log["actions"][1]["reason"], "static")
                self.assertFalse(log["changed"])

    def test_existing_names_can_survive_but_cannot_supply_fresh_digits(self):
        old = "The K9 glider flew 8 m."
        new = "The K9 glider flew 8 m on day 4."
        args = inputs((["U1"], old, new))
        text = "On day 4 the K9 glider flew 8 m."
        rows, audit = delta.apply(*args, dict(sentence1=vote("repair", text)))
        self.assertEqual(audit["changed"], [1])
        self.assertEqual(rows[0]["text"], text)
        rows, audit = delta.apply(*args, dict(sentence1=vote("repair", text.replace("K9", "K4"))))
        self.assertEqual(audit["rejected"], [1])
        self.assertEqual(rows, args[3])

    def test_harmful_repairs_can_pass_lexically(self):
        # Same digit groups can reverse arms, change time into a count or erase uncertainty.
        for bad in ("On day 4 blue flew 8 m versus 5 m for red, with an uncertain gap.",
                    "For 4 gliders, red flew 8 m versus 5 m for blue, with an uncertain gap.",
                    "On day 4 red certainly beat blue by flying 8 m versus 5 m."):
            args = inputs()
            rows, log = delta.apply(*args, dict(sentence1=vote("repair", bad)))
            self.assertEqual(log["changed"], [1])
            self.assertEqual(rows[0]["text"], bad)
            self.assertEqual(wc.issues(rows[0], args[0]["sources"]), [])
            self.assertEqual(wc.numbers(bad), wc.numbers(OLD))

    def test_fresh_outputs_without_aliases_or_state(self):
        args = inputs(PAIR, PAIR)
        original = deepcopy(args)
        request, log = delta.prepare(*args)
        expected = deepcopy((request, log))
        request[1]["positions"][0]["excerpts"][0]["title"] = "changed"
        self.assertNotEqual(request[1]["positions"][1]["excerpts"][0]["title"], "changed")
        request[2]["properties"]["sentence2"]["properties"]["decision"]["enum"].clear()
        log["triggered"].clear()
        self.assertEqual(delta.prepare(*args), expected)
        for base, reply in ((args, dict(sentence1=vote("repair", FIX), sentence2=vote("uncertain"))),
                            (inputs(SPARE), None)):
            saved = deepcopy(base)
            rows, audit = delta.apply(*base, reply)
            expected = deepcopy((rows, audit))
            rows[0]["text"] = "changed"
            rows[0]["source_ids"].clear()
            audit["changed"].append(-1)
            self.assertEqual(delta.apply(*base, reply), expected)
            self.assertEqual(base, saved)
        self.assertEqual(args, original)

    def test_native_noop_round_trip_and_external_admission(self):
        args = inputs(PAIR, SPARE)
        p, _, first, revised, _ = args
        baseline = complete(p, first, explicit=True)
        writer = wc.wire("write", wc.WRITE, p, wc.schema(p, "B"))
        with patch.object(wc, "admit", side_effect=AssertionError("caller only")):
            kept, log = delta.apply(*args, dict(sentence1=vote("keep_revision")))
            changed, _ = delta.apply(*args, dict(sentence1=vote("repair", FIX)))
        self.assertEqual(kept, revised)
        self.assertEqual(log["status"], "unchanged")
        self.assertEqual(baseline, complete(p, first, explicit=True))
        self.assertEqual(writer, wc.wire("write", wc.WRITE, p, wc.schema(p, "B")))

        def external(rows):
            calls = []

            def scripted(tag, system, body, schema):
                calls.append((tag, wc.wire(tag, system, body, schema)))
                if tag == "local":
                    return dict(sentences=[dict(index=c["index"], supported=True, defect="")
                                           for c in body["cases"]])
                self.assertEqual(tag, "whole")
                return dict(reject=[], residual_safe=True, defect="")

            result = wc.admit(p["sources"], rows, p["question"], scripted)
            self.assertEqual(result["flags"], [[], []])
            self.assertEqual([tag for tag, _ in calls], ["local", "whole"])
            return calls

        control = external(revised)
        self.assertEqual(external(kept), control)
        for (_, wire), (_, prior) in zip(external(changed), control):
            self.assertIn(FIX.encode(), wire)
            self.assertNotIn(NEW.encode(), wire)
            self.assertNotEqual(wire, prior)
