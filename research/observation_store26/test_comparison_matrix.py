"""Offline tests using synthetic workshop observations and drafts only."""

from copy import deepcopy
import json
import unittest

from medharness import _writer_contract as wc, full_writer

from . import comparison_matrix as cm, comparison_units as cu

TOPICS = ("sorting time at dawn", "sorting time at noon", "error rate", "idle time", "belt speed")
MODES = ("co_direction", "qualified_contrast", "discordant_points", "descriptive_only")


def workshops(*sizes):
    """One card per report with the requested number of result pointers."""
    question = "Compare the sorters for " + ", ".join(TOPICS) + " across workshops."
    cards, sources, roles = [], {}, {}
    for i, size in enumerate(sizes, 1):
        u, title = f"U{i}", f"Workshop {i} sorter comparison"
        results = [
            f"Line {j} in workshop {i} recorded dawn and noon sorting times of {i} and {j} s, "
            f"an error rate of {i}%, idle time of {j} s and belt speed of {i} m/s."
            for j in range(1, size + 1)
        ]
        method = f"Workshop {i} assigned the lines to sorters by drawing lots."
        ids = []
        for text in results + [method, title]:
            s = f"S{len(sources) + 1}"
            ids.append(s)
            sources[s] = dict(record_id=f"workshop:{i}, log:{i}", title=title, year=2025,
                              view="title" if text == title else "abstract", section=None, text=text)
        roles[u] = dict(result=ids[:size], context=ids[size:])
        cards.append(dict(id=u, text=f"Unverified lead {i}.", source_ids=ids))
    return dict(question=question, cards=cards, sources=sources), roles


def answers(payload, roles, **positives):
    keys = cm.review(payload, roles)[2]["required"]
    return {key: dict(comparison="descriptive_only", outcome=positives[key])
            if key in positives else dict(comparison="skip", outcome="") for key in keys}


def draft(*uses):
    return dict(sentences=[dict(uses=list(uses), text=" Unchanged workshop observation. ")])


class ComparisonMatrix(unittest.TestCase):
    def setUp(self):
        self.p, self.r = workshops(2, 2, 1)
        # An alternative path to S1 puts S2 in context. The last report is unverified.
        self.p["cards"][-1]["id"] = "U4"
        self.p["cards"].insert(2, dict(id="U3", text="Another lead.", source_ids=["S1", "S2"]))
        self.r["U3"] = dict(result=["S1"], context=["S2"])
        self.v = answers(self.p, self.r, M1=TOPICS[0], M4=TOPICS[2])

    def test_closed_review_and_no_side_channels(self):
        p = deepcopy(self.p)
        p["comparison_units"] = p["gold"] = p["cards"][0]["prior"] = "injected"
        p["sources"]["S1"]["notes"] = "injected"
        r = dict(reversed(list(self.r.items())))
        r["U99"] = dict(result=["S9"], context=[])
        request = cm.review(p, r)
        system, data, spec = request
        wire = json.loads(wc.wire("local", *request))
        self.assertEqual((wire["model"], wire["max_tokens"]), (wc.GPT, 3072))
        self.assertEqual(data.keys(), {"question", "paths", "sources", "matrix"})
        self.assertEqual(data["question"], self.p["question"])
        self.assertEqual(data["paths"], self.r)
        self.assertEqual(data["sources"], {s: self.p["sources"][s]
                                          for c in self.p["cards"][:3] for s in c["source_ids"]})
        for text in ("lead", "Workshop 3", "injected"):
            self.assertNotIn(text, wc.line(wire))
        expected = [("U1:S1", "U2:S5"), ("U1:S1", "U2:S6"), ("U1:S2", "U2:S5"),
                    ("U1:S2", "U2:S6"), ("U2:S5", "U3:S1"), ("U2:S6", "U3:S1")]
        self.assertEqual(data["matrix"], {f"M{i}": dict(left=a, right=b)
                                          for i, (a, b) in enumerate(expected, 1)})
        self.assertEqual(spec["required"], list(data["matrix"]))
        self.assertFalse(spec["additionalProperties"])
        for row in spec["properties"].values():
            self.assertFalse(row["additionalProperties"])
            self.assertEqual(row["required"], ["comparison", "outcome"])
            self.assertEqual(row["properties"]["comparison"]["enum"],
                             [*MODES, "non_comparable", "skip", "uncertain"])
            self.assertEqual(row["properties"]["outcome"],
                             dict(type="string", minLength=0, maxLength=80))
        for term in ("Methods alone", "attribution", "overlapping", "interaction",
                     "context", "multiple endpoints", "side-by-side"):
            self.assertIn(term, system)
        self.assertEqual(cm.prepare(p, r, self.v), cm.prepare(self.p, self.r, self.v))

    def test_exact_roles_and_context(self):
        ids = self.p["cards"][1]["source_ids"]
        for bad in (None, {}, dict(result=[], context=ids), dict(result=ids, context=[]),
                    dict(result=ids[1:], context=ids[:1]), dict(result=ids[:1], context=ids[2:]),
                    dict(result=ids[:2], context=tuple(ids[2:])), dict(self.r["U2"], extra=True)):
            self.assertIsNone(cm.review(self.p, dict(self.r, U2=bad)))
        self.assertIsNone(cm.review(self.p, {}))
        self.assertIsNone(cm.review(self.p, None))
        # Include an explicit third report. A method on an exact result path is still
        # only a reading pointer. It cannot become a selection on its own.
        r = dict(self.r, U4=dict(result=["S9"], context=["S10", "S11"]))
        self.p["sources"]["S9"]["text"] = "The team planned to measure sorting time."
        value = answers(self.p, r, M1=TOPICS[0])
        req, audit = cm.prepare(self.p, r, value)
        self.assertEqual(audit["accepted"], 1)
        sides = req[1]["comparison_units"]["P1"]["sides"]
        self.assertEqual(sides, [dict(card="U1", result="S1", context=["S3", "S4"]),
                                 dict(card="U2", result="S5", context=["S7", "S8"])])
        self.assertNotIn("S9", wc.line(sides))
        self.p["sources"]["S7"]["record_id"] = "mixed"
        self.assertIsNone(cm.review(self.p, r))
        self.assertEqual(cm.prepare(self.p, r, value)[1]["status"], "invalid_input")

    def test_overlap_blocks_only_affected_reports(self):
        for cause in ("record_id", "title", "text"):
            p, r = workshops(1, 1, 1)
            for s in p["cards"][1]["source_ids"]:
                src = p["sources"][s]
                if cause == "record_id":
                    src["record_id"] = "workshop:2,  LOG: 1"
                elif cause == "title":
                    src["title"] = " WORKSHOP 1 sorter comparison. "
                    if src["view"] == "title":
                        src["text"] = src["title"]
                elif s == "S4":
                    src["text"] = p["sources"]["S1"]["text"].upper()
            self.assertIsNone(cm.review(p, dict(U1=r["U1"], U2=r["U2"])))
            matrix = cm.review(p, r)[1]["matrix"]
            self.assertEqual(matrix, dict(M1=dict(left="U1:S1", right="U3:S7"),
                                          M2=dict(left="U2:S4", right="U3:S7")))

    def test_independent_locators_and_no_proposal_text_in_audit(self):
        self.p["question"] += " Include ababa."
        for phrase, reason in (("", "empty_outcome"), (" dawn", "outcome_padding"),
                               (".", "no_letter"), ("Error rate", "not_in_question"),
                               ("unsupported claim", "not_in_question"), ("aba", "repeated_outcome"),
                               ("sorting time", "repeated_outcome"), ("daw", "word_boundary"),
                               ("ime at noon", "word_boundary")):
            with self.subTest(phrase=phrase):
                self.v["M1"]["outcome"] = phrase
                req, audit = cm.prepare(self.p, self.r, self.v)
                self.assertEqual(audit["matrix"]["M1"]["rejected"], reason)
                self.assertEqual(audit["matrix"]["M4"]["unit"], "P1")
                self.assertEqual((audit["proposed"], audit["skipped"], audit["rejected"],
                                  audit["accepted"], audit["invalid"]), (2, 4, 1, 1, 0))
                self.assertEqual(req[1]["comparison_units"]["P1"]["outcome"], TOPICS[2])
                for text in ("unsupported claim", "error rate", "descriptive_only", "Workshop"):
                    self.assertNotIn(text, wc.line(audit))
                self.assertNotIn("unsupported claim", wc.line(req))
        self.v["M4"]["outcome"] = "absent"
        req, audit = cm.prepare(self.p, self.r, self.v)
        self.assertIsNone(req)
        self.assertEqual(audit["status"], "no_survivors")
        self.assertEqual(audit["units"], {})

    def test_negatives_never_assign_direction_or_reserve_addresses(self):
        v = answers(self.p, self.r)
        for key, label in zip(v, ["non_comparable", "skip", "uncertain"] * 2):
            v[key]["comparison"] = label
        request, audit = cm.prepare(self.p, self.r, v)
        self.assertIsNone(request)
        self.assertEqual((audit["status"], audit["skipped"], audit["accepted"]), ("abstained", 6, 0))
        for key, row in v.items():
            self.assertEqual(audit["matrix"][key]["negative"], row["comparison"])
        with self.assertRaises(ValueError):
            cm.expand(self.p, self.r, v, draft("P1"))
        v["M5"] = self.v["M1"]
        req, log = cm.prepare(self.p, self.r, v)
        self.assertEqual(log["matrix"]["M5"]["unit"], "P1")
        self.assertEqual(req[1]["comparison_units"]["P1"]["comparison"], "descriptive_only")
        self.assertEqual(log["units"]["P1"]["witnesses"], ["U2:S5", "U3:S1"])

    def test_shape_and_negative_protocol_errors_close_the_whole_review(self):
        v = self.v
        bad = [None, {}, [v], dict(units=[v]), dict(v, M7=v["M1"]), dict(v, M2=None),
               {k: row for k, row in v.items() if k != "M2"}, dict(v, M2=dict(comparison="skip"))]
        for edit in (dict(outcome=0), dict(outcome="\ud800"), dict(comparison=True),
                     dict(comparison="stronger"),
                     dict(outcome="x" * 81), dict(left="U2:S7"), dict(prose="extra")):
            bad.append(dict(v, M1=dict(v["M1"], **edit)))
        negative = dict(v, M2=dict(comparison="skip", outcome="injected"))
        for value in bad + [negative]:
            req, audit = cm.prepare(self.p, self.r, value)
            self.assertIsNone(req)
            self.assertEqual(audit["status"], "negative_outcome" if value is negative
                             else "review_shape")
            self.assertEqual((audit["invalid"], audit["accepted"], audit["rejected"]), (1, 0, 6))
            self.assertEqual(audit["units"], {})
            self.assertNotIn("injected", wc.line(audit))
            with self.assertRaises(ValueError):
                cm.expand(self.p, self.r, value, draft("P1"))
        with self.assertRaises(ValueError):
            json.loads('{"M1":{},"M1":{}}', object_pairs_hook=full_writer._unique)

    def test_all_collisions_rejected_together(self):
        # M1 and M5 share S1/S5 across reversed reports. M5 and M4 share
        # a target. Dropping either collision group first could let one through.
        v = answers(self.p, self.r, M1=TOPICS[0], M5=TOPICS[1], M4=TOPICS[1], M3=TOPICS[2])
        req, audit = cm.prepare(self.p, self.r, v)
        m = audit["matrix"]
        self.assertEqual([m[k]["rejected"] for k in ("M1", "M5", "M4")],
                         ["duplicate_pair", "duplicate_pair_and_target", "duplicate_target"])
        self.assertEqual((m["M3"]["unit"], audit["accepted"], audit["rejected"]), ("P1", 1, 3))
        self.assertEqual(list(req[1]["comparison_units"]), ["P1"])
        v["M5"]["outcome"] = "sorting time"
        _, audit = cm.prepare(self.p, self.r, v)
        self.assertEqual([audit["matrix"][k]["unit"] for k in ("M1", "M3", "M4")],
                         ["P1", "P2", "P3"])
        p, r = workshops(1, 1, 1)
        _, audit = cm.prepare(p, r, answers(p, r, M1=TOPICS[0], M2=TOPICS[0], M3=TOPICS[0]))
        self.assertEqual(audit["accepted"], 3)

    def test_pair_ceiling_and_no_truncation(self):
        p, r = workshops(4, 5)
        request = cm.review(p, r)
        self.assertEqual(request[2]["required"], [f"M{i}" for i in range(1, 21)])
        self.assertEqual(request[1]["matrix"]["M20"], dict(left="U1:S4", right="U2:S11"))
        self.assertLessEqual(len(wc.wire("local", *request)) + 3072 + 1024, 32768)
        p, r = workshops(3, 7)
        self.assertIsNotNone(cu.review(p, r))
        self.assertIsNone(cm.review(p, r))
        req, audit = cm.prepare(p, r, self.v)
        self.assertIsNone(req)
        self.assertEqual((audit["status"], audit["pairs"], audit["matrix"]), ("pair_limit", 21, {}))
        with self.assertRaises(ValueError):
            cm.expand(p, r, self.v, draft("P1"))

    def test_unit_limit_applies_after_rejections(self):
        p, r = workshops(2, 3)
        v = answers(p, r, **{f"M{i}": term for i, term in enumerate(TOPICS, 1)})
        req, audit = cm.prepare(p, r, v)
        self.assertIsNone(req)
        self.assertEqual((audit["status"], audit["surviving"], audit["accepted"], audit["units"]),
                         ("over_capacity", 5, 0, {}))
        self.assertEqual([audit["matrix"][f"M{i}"]["rejected"] for i in range(1, 6)],
                         ["over_capacity"] * 5)
        with self.assertRaises(ValueError):
            cm.expand(p, r, v, draft("P1"))
        v["M6"] = v["M5"].copy()
        req, audit = cm.prepare(p, r, v)
        self.assertEqual((audit["proposed"], audit["rejected"], audit["accepted"]), (6, 2, 4))
        self.assertEqual(list(req[1]["comparison_units"]), ["P1", "P2", "P3", "P4"])

    def test_numeric_matrix_order_and_byte_identical_s46_writer(self):
        p, r = workshops(4, 5)
        keys = ["M2", "M3", "M10", "M20"]
        v = answers(p, r)
        matrix = cm.review(p, r)[1]["matrix"]
        rows = []
        for key, mode, topic in zip(keys, MODES, TOPICS):
            v[key] = dict(comparison=mode, outcome=topic)
            rows.append(dict(matrix[key], **v[key]))
        reversed_v = dict(reversed(list(v.items())))
        req, audit = cm.prepare(p, r, reversed_v)
        expected, log = cu.prepare(p, r, dict(units=rows))
        self.assertEqual(wc.wire("write", *req), wc.wire("write", *expected))
        self.assertEqual(audit["units"], log["units"])
        self.assertEqual(audit["writer_bytes"], len(wc.wire("write", *req)))
        self.assertEqual(req[0], wc.WRITE + cu._GUIDE)
        spec = wc.schema(p, "B")
        uses = spec["properties"]["sentences"]["items"]["properties"]["uses"]
        uses["items"]["enum"].extend(["P1", "P2", "P3", "P4"])
        self.assertEqual(req[2], spec)
        for i, key in enumerate(keys, 1):
            pid = f"P{i}"
            self.assertEqual(audit["matrix"][key]["unit"], pid)
            start, end = audit["units"][pid]["at"]
            self.assertEqual(p["question"][start:end], TOPICS[i - 1])
            self.assertEqual(audit["matrix"][key]["witnesses"], audit["units"][pid]["witnesses"])
        self.assertEqual((req, audit), cm.prepare(p, r, v))

    def test_expand_only_singletons_and_preserve_ordinary_drafts(self):
        v = answers(self.p, self.r, M5=TOPICS[0])
        proposal = dict(units=[dict(v["M5"], left="U2:S5", right="U3:S1")])
        d = draft("P1")
        d["sentences"].extend(draft("U4")["sentences"])
        original = deepcopy((self.p, self.r, v, d))
        with self.assertRaises(ValueError):
            full_writer.expand(self.p, d)
        native, audit = cm.expand(self.p, self.r, v, d)
        expected, log = cu.expand(self.p, self.r, proposal, d)
        self.assertEqual(native, expected)
        self.assertEqual(audit["selected"], log["selected"])
        self.assertEqual(audit, dict(cm.prepare(self.p, self.r, v)[1],
                                     selected=[dict(position=1, unit="P1")]))
        self.assertEqual(native["sentences"][0]["uses"], ["U2", "U3"])
        self.assertEqual(full_writer.expand(self.p, native)[0]["source_ids"],
                         ["S5", "S6", "S7", "S8", "S1", "S2"])
        self.assertEqual((self.p, self.r, v, d), original)
        ordinary = draft("U4", "U1")
        for value in (None, {}, answers(self.p, self.r), self.v):
            result, log = cm.expand(self.p, self.r, value, ordinary)
            self.assertEqual(result, ordinary)
            self.assertEqual(log["selected"], [])
        for uses in ([], ["M1"], ["P3"], ["U4", "P1"], ["P1", "P2"], ["P1", "P1"],
                     ["U1", "U1"], ["U5"], ["S1"], ["U1", "U2", "U3"]):
            bad = draft("P1")
            bad["sentences"].extend(draft(*uses)["sentences"])
            with self.assertRaises(ValueError):
                cm.expand(self.p, self.r, self.v, bad)
        with self.assertRaises(ValueError):
            cm.expand(self.p, self.r, self.v, dict(sentences=[dict(uses=["P1"], text="X.", extra=0)]))

    def test_detached_replay(self):
        before = deepcopy((self.p, self.r, self.v))
        _, data, spec = cm.review(self.p, self.r)
        data["matrix"]["M1"]["left"] = "U4:S9"
        data["paths"]["U2"]["result"].clear()
        data["sources"]["S1"]["text"] = "changed"
        spec["required"].clear()
        req, audit = cm.prepare(self.p, self.r, self.v)
        req[1]["comparison_units"]["P1"]["sides"].clear()
        req[1]["cards"][0]["source_ids"].clear()
        audit["matrix"]["M1"]["witnesses"].clear()
        audit["units"].clear()
        native, _ = cm.expand(self.p, self.r, self.v, draft("P1"))
        self.assertEqual(native["sentences"][0]["uses"], ["U1", "U2"])
        self.assertEqual((self.p, self.r, self.v), before)

    def test_wire_limits_in_bytes(self):
        for tag in ("local", "write"):
            p, r = workshops(2, 2)
            v = answers(p, r, M1=TOPICS[0], M4=TOPICS[1])
            local = tag == "local"
            ceiling = 32768 - wc.CAP[tag] - 1024
            request = cm.review(p, r) if local else cm.prepare(p, r, v)[0]
            slack = ceiling - len(wc.wire(tag, *request))
            obj = p["sources"]["S1"] if local else p["cards"][1]
            obj["text"] += "é" * (slack // 2) + "x" * (slack % 2)
            request = cm.review(p, r) if local else cm.prepare(p, r, v)[0]
            self.assertEqual(len(wc.wire(tag, *request)), ceiling)
            obj["text"] += "x"
            self.assertEqual(cm.review(p, r) is None, local)
            req, audit = cm.prepare(p, r, v)
            self.assertIsNone(req)
            self.assertEqual(audit["status"], "review_limit" if local else "writer_limit")
            self.assertEqual(audit["review_bytes" if local else "writer_bytes"], ceiling + 1)
            self.assertEqual(audit["units"], {})
            with self.assertRaises(ValueError):
                cm.expand(p, r, v, draft("P1"))
        self.p["cards"][0]["text"] += "x" * 32768
        self.assertIsNone(cm.review(self.p, self.r))

    def test_single_writer_limit_is_local(self):
        p, r = workshops(2, 2)
        v = answers(p, r, M1=TOPICS[0], M4=TOPICS[2])
        short = answers(p, r, M4=TOPICS[2])
        room = 32768 - wc.CAP["write"] - 1024 - len(wc.wire("write", *cm.prepare(p, r, short)[0]))
        p["cards"][0]["text"] += "x" * room
        req, audit = cm.prepare(p, r, v)
        self.assertEqual(req, cm.prepare(p, r, short)[0])
        self.assertEqual(audit["matrix"]["M1"]["rejected"], "single_writer_limit")
        self.assertEqual(audit["matrix"]["M4"]["unit"], "P1")
