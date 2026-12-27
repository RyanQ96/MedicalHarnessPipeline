"""S56 CPU controls. Fictional glider launches and hand-written decisions only."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest

from medharness import _writer_contract as wc, comparison_completion as cc, full_writer

from . import condition_recovery as cr


QUESTION = "For foam gliders on wet runways, what was the distance and trial day?"
DRAFT = "In paired launches amber reached 8 m versus 5 m for silver."
RESULT = "Amber reached 8 m and silver 5 m."
DAY = "The flight distances were recorded on day 3."
RUNWAY = "Both flights used wet runways."
PAIR = "These were paired launches from the same ramp."


def source(text, **changes):
    src = dict(record_id="Bay", title="Glider log", year=2042, view="fulltext",
               section="Design", text=text)
    src.update(changes)
    return src


def option(position=1, anchor="S1", text=DAY):
    return dict(position=position, anchor=anchor, source=source(text))


def complete(payload, first, **mode):
    return wc.wire("write", *cc.request(payload["question"], payload["sources"], first, **mode))


def inputs(*options):
    sources = dict(S1=source(RESULT, view="abstract", section=None),
                   S2=source("Two launch sites participated."),
                   S3=source(RUNWAY),
                   S4=source("Spare propellers only.", record_id="Hangar", title=None, year=None),
                   S5=source("Glider log", view="title", section=None),
                   S6=source("Silver gliders reached 5 m."))
    paths = [["S2", "S1"], ["S3"], ["S4"], ["S5"], ["S1", "S6"]]
    cards = [dict(id=f"U{i}", source_ids=path, text="Never show this card lead.")
             for i, path in enumerate(paths, 1)]
    payload = dict(question=QUESTION, sources=sources, cards=cards)
    uses = [["U1", "U5"], ["U3"], ["U1"], ["U2"]]
    drafts = [DRAFT, "The hangar had spare propellers.", "Amber reached 8 m.", "The runway was wet."]
    first = full_writer.expand(payload, dict(sentences=[
        dict(uses=u, text=draft) for u, draft in zip(uses, drafts)]))
    pin = sha256(complete(payload, first, explicit=True)).hexdigest()
    return payload, uses, first, pin, list(options)


def add(need="trial day", support="recorded on day 3"):
    return dict(decision="add", need=need, support=support)


class String(str):
    pass


class ConditionRecovery(unittest.TestCase):
    def invalid(self, args):
        original = deepcopy(args)
        request, audit = cr.prepare(*args)
        self.assertIsNone(request)
        self.assertEqual(audit["status"], "invalid_input")
        self.assertEqual(audit["actions"], [])
        with self.assertRaises(ValueError):
            cr.apply(*args, None)
        self.assertEqual(args, original)

    def unchanged(self, args, reply):
        sources, rows, audit = cr.apply(*args, reply)
        self.assertEqual((sources, rows), (args[0]["sources"], args[2]))
        self.assertEqual(audit["status"], "unchanged")
        self.assertEqual([a["index"] for a in audit["actions"]], list(range(1, len(args[4]) + 1)))
        return audit

    def test_local_wire_grouping_and_limits(self):
        args = inputs(option(3), option(anchor="S6", text=PAIR), option())
        original = deepcopy(args)
        request, audit = cr.prepare(*args)
        system, body, schema = request
        wire = wc.wire("local", *request)
        self.assertEqual(json.loads(wire)["model"], wc.GPT)
        self.assertEqual(audit["status"], "ready")
        self.assertEqual(audit["prior_complete_sha256"], args[3])
        self.assertEqual(audit["review_bytes"], len(wire))
        self.assertEqual(audit["review_sha256"], sha256(wire).hexdigest())
        self.assertEqual(body["question"], QUESTION)
        first, third = body["positions"]
        self.assertEqual((first["position"], third["position"]), (1, 3))
        self.assertEqual(first["draft"], DRAFT)
        self.assertEqual([e["text"] for e in first["excerpts"]],
                         [args[0]["sources"][s]["text"] for s in ("S2", "S1", "S6")])
        self.assertEqual(first["options"], [
            dict(key="M2", checked_result=3, proposed=PAIR),
            dict(key="M3", checked_result=2, proposed=DAY)])
        self.assertEqual(third["options"], [dict(key="M1", checked_result=2, proposed=DAY)])
        for excluded in ("Never show", "propellers", "Hangar", "Bay", RUNWAY, "S1", args[3]):
            self.assertNotIn(excluded, wire.decode())
        for term in ("comparator", "analysis", "regimen", "endpoint", "timepoint", "secondary",
                     "primary", "phase", "population", "uncertain", "verbatim"):
            self.assertIn(term, system)
        self.assertEqual(schema["required"], ["M1", "M2", "M3"])
        self.assertFalse(schema["additionalProperties"])
        for field in schema["properties"].values():
            self.assertEqual(field["required"], ["decision", "need", "support"])
            self.assertFalse(field["additionalProperties"])
            self.assertEqual(field["properties"]["decision"]["enum"], ["add", "skip", "uncertain"])
        first["excerpts"][0]["text"] = "mutated"
        schema["properties"]["M1"]["properties"]["decision"]["enum"].clear()
        self.assertEqual(args, original)
        self.assertEqual(wc.wire("local", *cr.prepare(*args)[0]), wire)

    def test_no_options_still_requires_pin(self):
        args = inputs()
        request, audit = cr.prepare(*args)
        self.assertIsNone(request)
        self.assertEqual(audit["status"], "no_options")
        self.unchanged(args, None)
        with self.assertRaises(ValueError):
            cr.apply(*args, {})
        self.invalid((*args[:3], "0" * 64, []))

    def test_limits_and_no_truncation(self):
        offered = [option(text=DAY + f" Log {i}.") for i in range(11)]
        args = inputs(*offered[:10])
        request, _ = cr.prepare(*args)
        names = [f"M{i}" for i in range(1, 11)]
        self.assertEqual(request[2]["required"], names)
        reply = {key: dict(decision="skip") for key in names}
        reply["M10"] = add()
        sources, rows, log = cr.apply(*args, reply)
        self.assertEqual(sources["S7"], offered[9]["source"])
        self.assertEqual(log["actions"][9]["index"], 10)
        self.assertEqual(rows[0]["source_ids"][-1], "S7")
        self.invalid(inputs(*offered))
        self.invalid(inputs(option(text="Δ" * 15000)))
        self.invalid(inputs(option(text=DAY + "\ud800")))

    def test_shared_rows_and_unselected_offers_stay_detached(self):
        p, uses, first, _, options = inputs(option(3), option())
        first = [first[2]] * 10
        uses = [uses[2]] * 10
        pin = sha256(complete(p, first, explicit=True)).hexdigest()
        args = p, uses, first, pin, options
        _, rows, audit = cr.apply(*args, dict(M1=add(), M2=dict(decision="uncertain")))
        self.assertEqual([r["source_ids"] for r in rows],
                         [["S2", "S1", "S7"] if i == 3 else ["S2", "S1"] for i in range(1, 11)])
        self.assertEqual(first[2]["source_ids"], ["S2", "S1"])
        self.assertEqual(audit["actions"][0]["source_id"], "S7")
        self.invalid((p, uses + uses[:1], first + first[:1], pin, options))
        self.invalid((p, [], [], pin, options))

    def test_frozen_digest_covers_inputs_outside_native_wire(self):
        args = inputs(option())
        request, before = cr.prepare(*args)
        args[0]["cards"][0]["text"] = "A changed hidden lead."
        args[4][0]["source"]["section"] = None
        detached, after = cr.prepare(*args)
        self.assertEqual(request, detached)
        self.assertEqual(before["prior_complete_sha256"], after["prior_complete_sha256"])
        self.assertNotEqual(before["frozen_sha256"], after["frozen_sha256"])

    def test_pin_native_bytes_and_replay(self):
        p, uses, first, pin, options = inputs(option())
        for wrong in (pin.upper(), String(pin), None, sha256(complete(p, first)).hexdigest(),
                      sha256(complete(p, first, preserve=True)).hexdigest()):
            self.invalid((p, uses, first, wrong, options))
        for change in ("text", "question", "path", "source", "unused", "alias", "card"):
            args = inputs(option())
            p, uses, first, pin, options = args
            if change == "text":
                first[1]["text"] += " "
            elif change == "question":
                p["question"] += " "
            elif change == "path":
                first[0]["source_ids"].reverse()
                pin = sha256(complete(p, first, explicit=True)).hexdigest()
            elif change == "source":
                p["sources"]["S1"]["section"] = "Elsewhere"
            elif change == "unused":
                p["cards"][3]["text"] = "\ud800"
            elif change == "alias":
                p["sources"]["S7"] = p["sources"]["S1"].copy()
                p["cards"][3]["source_ids"].append("S7")
            else:
                uses[0] = ["U1", "U1"]
            with self.subTest(change=change):
                self.invalid((p, uses, first, pin, options))

    def test_strict_envelope_and_context(self):
        p, uses, first, pin, _ = inputs()
        invalid = [None, (option(),), [None], [{}], [dict(option(), extra=True)],
                   [dict(option(), source="S3")], [dict(option(), source=dict(source(DAY), sid="S7"))],
                   [option(), option(anchor="S6")], [option(text=RUNWAY, position=4, anchor="S3")],
                   [option(anchor="S3")], [option(anchor=String("S1"))], [option(anchor="U1")],
                   [option(2, "S4")], [option(3, "S6")], [option(text="Glider log")],
                   [option(), dict(option(3), source=source(DAY, section="Drift"))]]
        invalid.extend([option(pos)] for pos in (True, 1.0, 0, 5, "1", -1, None))
        for changes in (dict(view="title"), dict(view="other"), dict(section=1),
                        dict(record_id="Hangar"), dict(title=None), dict(year="2042"),
                        dict(year=2042.0), dict(year=True), dict(text="   "), dict(text=String(DAY)),
                        dict(text=None), dict(text=RESULT, view="abstract", section=None),
                        dict(text=RESULT), dict(text=RUNWAY, section="Drift")):
            invalid.append([dict(option(), source=dict(source(DAY), **changes))])
        for n, options in enumerate(invalid):
            with self.subTest(case=n):
                self.invalid((p, uses, first, pin, options))

    def test_title_anchor_and_second_report(self):
        p, uses, first, _, _ = inputs()
        for key, anchor in (("U4", "S5"), ("U3", "S4")):
            uses[0] = ["U1", key]
            first[0]["source_ids"] = ["S2", "S1", anchor]
            pin = sha256(complete(p, first, explicit=True)).hexdigest()
            self.invalid((p, uses, first, pin, [option(anchor=anchor)]))
            if key == "U3":
                args = p, uses, first, pin, [option()]
                pos = cr.prepare(*args)[0][1]["positions"][0]
                self.assertEqual([e["report"] for e in pos["excerpts"]], [1, 1, 2])
                self.assertEqual(pos["options"][0]["checked_result"], 2)

    def test_scoped_append_reuse_order_and_detachment(self):
        args = inputs(option(text="Unused."), option(3), option(text=RUNWAY),
                      option(), option(anchor="S6", text=PAIR))
        reply = dict(M5=add("paired launches", "paired launches from the same ramp"),
                     M4=add(), M3=add("wet runways", "Both flights used wet runways"),
                     M2=add(), M1=dict(decision="skip"))
        saved = deepcopy((args, reply))
        sources, rows, audit = cr.apply(*args, reply)
        self.assertEqual(audit["status"], "changed")
        self.assertEqual([a.get("source_id") for a in audit["actions"]], [None, "S7", "S3", "S7", "S8"])
        self.assertEqual([a["index"] for a in audit["actions"]], [1, 2, 3, 4, 5])
        self.assertEqual([a["reason"] for a in audit["actions"]], ["skip"] + ["applied"] * 4)
        self.assertEqual([r["source_ids"] for r in rows],
                         [["S2", "S1", "S6", "S3", "S7", "S8"], ["S4"], ["S2", "S1", "S7"], ["S3"]])
        self.assertEqual(sources, dict(args[0]["sources"], S7=source(DAY), S8=source(PAIR)))
        self.assertEqual([r["text"] for r in rows], [r["text"] for r in args[2]])
        self.assertEqual(audit["actions"][4]["need"]["origin"], "draft")
        self.assertEqual(cr.apply(*args, json.dumps(reply).encode()), (sources, rows, audit))
        after = complete(dict(args[0], sources=sources), rows, explicit=True)
        self.assertNotEqual(sha256(after).hexdigest(), args[3])
        self.assertEqual(json.loads(after)["messages"][0]["content"], cc.PRESERVE_EXPLICIT)
        rows[0]["source_ids"].clear()
        sources["S7"].clear()
        sources["S3"].clear()
        self.assertEqual((args, reply), saved)

    def test_broken_reply_abstains_before_any_add(self):
        args = inputs(option(), option(3))
        one = json.dumps(add())
        for reply in (None, [], {}, dict(M1=add()), dict(M1=add(), M2=add(), M3=add()),
                      {String("M1"): add(), "M2": add()}, dict(M1=add(), M2=[]),
                      dict(M1=add(), M2=dict(decision="raw secret")),
                      dict(M1=add(), M2=dict(add(), explanation="raw secret")),
                      '{"M1":' + one + ',"M2":' + one + ',"M1":' + one + '}',
                      '{"M1":' + one + ',"M2":{"decision":"skip","decision":"add"}}',
                      '{"M1":' + one + ',"M2":NaN}', b"\xff", "{", "[" * 1500):
            audit = self.unchanged(args, reply)
            self.assertEqual([a["reason"] for a in audit["actions"]], ["invalid_reply"] * 2)
            self.assertNotIn("raw secret", wc.line(audit))

    def test_bad_proofs_isolated_and_text_free(self):
        args = inputs(option(3), option(text=PAIR))
        good = add("paired launches", "These were paired launches")
        for bad in (add("paired launches"), add("spare propellers"), add("launch sites"),
                    add("Trial day"), add("trial  day"), add("trial da"), add("day", "day"),
                    add(support=good["support"]), add(support="Glider log"), add(support="Design"),
                    add(support="corded on day 3"),
                    add(support="recorded  on day 3"), add(support="3"), add(support="."),
                    add(support="raw secret"), add(support=String(DAY)), add(support=None),
                    dict(decision="add"), add(need=[]), add(need="a" * 97), add(support="b" * 161)):
            sources, rows, audit = cr.apply(*args, dict(M1=bad, M2=good))
            self.assertEqual(audit["status"], "changed")
            self.assertNotEqual(audit["actions"][0]["reason"], "applied")
            self.assertEqual(audit["actions"][1]["source_id"], "S7")
            self.assertEqual(sources["S7"]["text"], PAIR)
            self.assertEqual(rows[2], args[2][2])
            for raw in ("raw secret", "paired launches", "trial day", "recorded", QUESTION):
                self.assertNotIn(raw, wc.line(audit))

    def test_skip_uncertain_ignore_redundant_strings(self):
        args = inputs(option(), option(3))
        for decision in ("skip", "uncertain"):
            reply = dict(M1=dict(decision=decision), M2=dict(decision=decision, need="raw secret",
                                                             support="raw secret"))
            audit = self.unchanged(args, reply)
            self.assertEqual([a["reason"] for a in audit["actions"]], [decision] * 2)
            self.assertNotIn("raw secret", wc.line(audit))

    def test_repeated_exact_literals_and_unicode_offsets(self):
        passage = "🪁 Midday 3, then day 3 and day 3."
        args = inputs(option(text=passage))
        _, _, audit = cr.apply(*args, dict(M1=add(support="day 3")))
        action = audit["actions"][0]
        start = passage.index("day 3", passage.index(","))
        self.assertEqual(action["support"], dict(start=start, end=start + 5,
                         sha256=sha256(b"day 3").hexdigest()))
        self.assertEqual(action["need"]["origin"], "question")
        self.assertEqual(action["need"]["start"], QUESTION.index("trial day"))

    def test_token_quantity_and_specificity(self):
        for text, quote in (("day 30", "day 3"), ("day 3.5", "day 3"),
                            ("day 3,000", "day 3"), ("day 3e-4", "day 3"),
                            ("day ３．５", "day ３"), ("day 3\u202f000", "day 3"),
                            ("day 3/7", "day 3"), ("day 3%", "day 3"), ("3.1 m", "1 m"),
                            ("trial day.", "trial day."), ("day_3", "day"), ("1e-3", "1e-3"),
                            ("off-day launches", "day launches"), ("runway’s cover", "runway"),
                            ("cafe\u0301", "cafe"), ("cafe\u0301", "café"), ("  day 3", " day 3"),
                            ("a" * 161, "a" * 161)):
            with self.subTest(text=text):
                self.unchanged(inputs(option(text=text)), dict(M1=add(support=quote)))

    def test_exact_quote_limits_and_arbitrary_vocabulary(self):
        for length in (96, 97):
            p, uses, first, _, options = inputs(option(text="Ω" * 160))
            p["question"] = "ζ" * length
            pin = sha256(complete(p, first, explicit=True)).hexdigest()
            args = p, uses, first, pin, options
            reply = dict(M1=add(p["question"], "Ω" * 160))
            expected = "changed" if length == 96 else "unchanged"
            self.assertEqual(cr.apply(*args, reply)[2]["status"], expected)
