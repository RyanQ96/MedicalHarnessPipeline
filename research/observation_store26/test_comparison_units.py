"""Synthetic sorting studies only. No backend, admission or stored inputs."""

from copy import deepcopy
import json
from types import SimpleNamespace
import unittest

from medharness import _writer_contract as wc, full_writer

from . import comparison_units as cu


def fixture():
    question = ("How did the updated scanner compare with the original for sorting time and "
                "error rate at six weeks across the two warehouses? Include design and aisle width.")
    docs, spans, paths = {}, {}, []
    for site, method, time, errors in (
        ("North", "North randomized lanes with wide aisles to updated or original scanners.",
         "At six weeks the update significantly reduced mean sorting time by 3 s (95% CI 1 to 5 s).",
         "At six weeks the error rate was 2% with updated versus 4% with original scanners."),
        ("South", "South switched narrow aisles from original to updated scanners in a before-after study.",
         "At six weeks mean sorting time fell by 1 s (95% CI −1 to 3 s), a nonsignificant change.",
         "At six weeks the error rate was 5% with updated versus 3% with original scanners."),
    ):
        title = site + " warehouse scanner evaluation"
        docs[site] = dict(key=site, pmid=site, pmcid="PMC" + site, title=title, year=2024)
        ids = [site + "#a1", "PMC" + site + ":p2", site + "#a3", site + "#t"]
        for sid, text, view in zip(ids, [time, errors, method, title],
                                   ["abstract", "fulltext", "abstract", "title"]):
            spans[sid] = dict(id=sid, key=site, view=view, text=text, section=None)
        paths.append(ids)
    # One line has different roles on two U paths. The last U has no role proof.
    spans["South#a4"] = dict(id="South#a4", key="South", view="abstract",
                             text="Only the South depot logged energy use.", section=None)
    paths.extend([paths[0][1::-1], ["South#a4"]])
    answer = [dict(text=f"Untrusted lead {i}.", spans=ids) for i, ids in enumerate(paths)]
    payload, _, _ = full_writer.project(SimpleNamespace(question=question, docs=docs,
                                                        spans=spans, answer=answer))
    roles = {}
    for card, n in zip(payload["cards"], [2, 2, 1]):
        ids = card["source_ids"]
        roles[card["id"]] = dict(result=ids[:n], context=ids[n:])
    return payload, roles


def row(roles, i=0):
    return dict(outcome=["sorting time", "error rate"][i],
                left="U1:" + roles["U1"]["result"][i], right="U2:" + roles["U2"]["result"][i],
                comparison=["qualified_contrast", "discordant_points"][i])


class ComparisonUnits(unittest.TestCase):
    def setUp(self):
        self.p, self.r = fixture()
        self.a, self.b = row(self.r), row(self.r, 1)
        self.v = dict(units=[self.a, self.b])
        self.cards = self.p["cards"]

    def test_review_is_filtered_and_closed(self):
        p = deepcopy(self.p)
        p["prior_frames"] = p["cards"][0]["answer"] = "Excluded"
        p["sources"][self.r["U1"]["result"][0]]["notes"] = "Excluded"
        request = cu.review(p, self.r)
        system, data, spec = request
        wire = json.loads(wc.wire("local", *request))
        self.assertEqual((wire["model"], wire["max_tokens"]), (wc.GPT, 3072))
        self.assertEqual(data["question"], self.p["question"])
        self.assertEqual(data["paths"], self.r)
        expected = {s: self.p["sources"][s] for c in self.cards[:3] for s in c["source_ids"]}
        self.assertEqual(data["sources"], expected)
        self.assertNotIn("Untrusted lead", wc.line(wire))
        self.assertNotIn("energy use", wc.line(wire))
        self.assertNotIn("Excluded", wc.line(wire))
        self.assertEqual(cu.prepare(p, self.r, self.v), cu.prepare(self.p, self.r, self.v))
        units = spec["properties"]["units"]
        self.assertEqual(units["maxItems"], 4)
        self.assertFalse(spec["additionalProperties"] or units["items"]["additionalProperties"])
        choices = [f"{u}:{s}" for u, path in self.r.items() for s in path["result"]]
        for side in ("left", "right"):
            self.assertEqual(units["items"]["properties"][side]["enum"], choices)
        self.assertIn("interaction", system)
        self.assertIn("independence", system)

    def test_optional_writer_and_native_expansion(self):
        before = deepcopy((self.p, self.r, self.v))
        baseline = wc.wire("write", wc.WRITE, self.p, wc.schema(self.p, "B"))
        req, audit = cu.prepare(self.p, self.r, self.v)
        system, data, schema = req
        self.assertTrue(system.startswith(wc.WRITE))
        self.assertEqual({k: data[k] for k in self.p}, self.p)
        expected = wc.schema(self.p, "B")
        fields = expected["properties"]["sentences"]["items"]["properties"]
        fields["uses"]["items"]["enum"] += ["P1", "P2"]
        self.assertEqual(schema, expected)
        self.assertEqual(list(schema["properties"]["sentences"]["items"]["properties"]), ["uses", "text"])
        self.assertEqual(audit["writer_bytes"], len(wc.wire("write", *req)))
        for pid, proposal in zip(["P1", "P2"], [self.a, self.b]):
            pair = data["comparison_units"][pid]
            start, end = audit["units"][pid]["at"]
            self.assertEqual(pair["outcome"], self.p["question"][start:end])
            self.assertEqual(pair["comparison"], proposal["comparison"])
            self.assertEqual([s["card"] + ":" + s["result"] for s in pair["sides"]],
                             [proposal["left"], proposal["right"]])
        text = ("At six weeks the update significantly reduced sorting time in North's randomized "
                "wide-aisle study, while South's narrow-aisle before-after study found no significant change.")
        draft = dict(sentences=[dict(uses=["P1"], text=text),
                                dict(text="South also logged energy use.", uses=["U4"])])
        saved = deepcopy(draft)
        with self.assertRaises(ValueError):
            full_writer.expand(self.p, draft)
        native, log = cu.expand(self.p, self.r, self.v, draft)
        self.assertEqual(log, dict(audit, selected=[dict(position=1, unit="P1")]))
        self.assertNotIn("sorting time", wc.line(log))
        self.assertNotIn("qualified_contrast", wc.line(log))
        self.assertEqual(native["sentences"][0], dict(text=text, uses=["U1", "U2"]))
        self.assertEqual(full_writer.expand(self.p, native),
                         [dict(text=text, source_ids=self.cards[0]["source_ids"] + self.cards[1]["source_ids"]),
                          dict(text=draft["sentences"][1]["text"], source_ids=self.cards[3]["source_ids"])])
        self.assertEqual(draft, saved)
        self.assertEqual((self.p, self.r, self.v), before)
        self.assertEqual(wc.wire("write", full_writer.instruction({"order": "uses_first"}),
                                 self.p, wc.schema(self.p, "B")), baseline)

    def test_detached_replay_and_ordinary_drafts(self):
        original = deepcopy((self.p, self.r, self.v))
        request = cu.review(self.p, self.r)
        request[1]["paths"]["U1"]["result"].clear()
        request[1]["sources"][self.r["U1"]["result"][0]]["text"] = "tampered"
        req, log = cu.prepare(self.p, self.r, self.v)
        req[1]["comparison_units"]["P1"]["sides"].clear()
        req[1]["cards"][0]["source_ids"].clear()
        log["units"].clear()
        self.assertEqual((self.p, self.r, self.v), original)
        draft = dict(sentences=[dict(uses=["P1"], text="Unedited.")])
        decoded, _ = cu.expand(self.p, self.r, self.v, draft)
        self.assertEqual(decoded["sentences"][0]["uses"], ["U1", "U2"])
        draft = dict(sentences=[dict(text=" Unedited. ", uses=["U3", "U1"]), dict(uses=["U4"], text="X.")])
        for value in (None, dict(units=[]), self.v):
            result, audit = cu.expand(self.p, self.r, value, draft)
            self.assertEqual(json.dumps(result), json.dumps(draft))
            self.assertEqual(audit["selected"], [])
            self.assertEqual(full_writer.expand(self.p, result), full_writer.expand(self.p, draft))

    def test_only_exact_roles(self):
        ids = self.cards[1]["source_ids"]
        for role in (None, {}, dict(result=[], context=ids), dict(result=ids[1:], context=ids[:1]),
                     dict(result=ids, context=[]), dict(result=ids[:1], context=ids[2:]),
                     dict(result=ids[:2], context=tuple(ids[2:]))):
            self.assertIsNone(cu.review(self.p, dict(self.r, U2=role)))
        self.assertIsNone(cu.review(self.p, {}))
        self.assertIsNone(cu.review(self.p, {"U1": self.r["U1"], "U3": self.r["U3"]}))
        self.p["sources"][ids[2]]["record_id"] = "another"
        self.assertIsNone(cu.review(self.p, self.r))

    def test_identity_collisions(self):
        for field in ("title", "record_id", "text"):
            p = deepcopy(self.p)
            north = p["sources"][self.r["U1"]["result"][0]]
            for sid in self.cards[1]["source_ids"] + self.cards[3]["source_ids"]:
                src = p["sources"][sid]
                if field == "title":
                    src["title"] = "  " + north["title"].swapcase() + "  "
                    if src["view"] == "title":
                        src["text"] = src["title"]
                elif field == "record_id":
                    src[field] = "PMID: South, pmcid: pmcnorth"
                elif sid == self.r["U2"]["result"][0]:
                    src[field] = "  " + north["text"].upper()
            self.assertIsNone(cu.review(p, self.r))
            self.assertIsNone(cu.prepare(p, self.r, self.v)[0])

    def test_abstention_and_mixed_decisions(self):
        self.assertIsNone(cu.prepare(self.p, self.r, dict(units=[]))[0])
        for decision in ("skip", "uncertain", "non_comparable"):
            skipped = dict(self.a, comparison=decision)
            for rows in ([skipped], [skipped, self.a], [self.a, skipped]):
                self.assertIsNone(cu.prepare(self.p, self.r, dict(units=rows))[0])
            for mode in ("co_direction", "descriptive_only"):
                v = dict(units=[skipped, dict(self.b, comparison=mode)])
                request, audit = cu.prepare(self.p, self.r, v)
                self.assertEqual(audit["skipped"], 1)
                self.assertEqual(list(audit["units"]), ["P1"])
                self.assertEqual(request[1]["comparison_units"]["P1"]["comparison"], mode)

    def test_malformed_off_path_and_duplicate_proposals(self):
        a = self.a
        bad = [None, {}, dict(units=(), extra=True), dict(units=[a] * 5), dict(units=[None]),
               dict(units=[a, a]), dict(units=[a, dict(a, left=a["right"], right=a["left"])]),
               dict(units=[self.b, dict(self.b, left="U3:" + self.r["U3"]["result"][0])]),
               dict(units=[a, dict(self.b, outcome=a["outcome"])])]
        edits = [dict(extra="prose"), dict(comparison="proven"), dict(left=[]),
                 dict(left="U1:" + self.r["U1"]["context"][0]), dict(left=a["right"]),
                 dict(left="U3:" + self.r["U3"]["context"][0]), dict(left="U4:" + self.cards[3]["source_ids"][0]),
                 dict(left="U1:" + self.r["U2"]["result"][0]),
                 dict(right="U3:" + self.r["U3"]["result"][0])]
        edits += [dict(outcome=x) for x in ("", " ", "?", "sort", "orting time", "sorting tim",
                                          "Sorting time", "th", " aisle", "energy use", self.p["question"], 1)]
        for value in bad + [dict(units=[dict(a, **edit)]) for edit in edits]:
            with self.subTest(value=value):
                first = cu.prepare(self.p, self.r, value)
                self.assertIsNone(first[0])
                self.assertEqual(first, cu.prepare(self.p, self.r, value))
                self.assertEqual(first[1]["units"], {})
        self.p["question"] += " Repeat sorting time."
        self.assertIsNone(cu.prepare(self.p, self.r, self.v)[0])

    def test_reject_invalid_drafts_atomically(self):
        valid = dict(uses=["P1"], text="Unchanged.")
        bad = [None, {}, dict(sentences=[]), dict(sentences=[valid] * 11),
               dict(sentences=[dict(valid, text=" ")]), dict(sentences=[dict(valid, extra=1)])]
        for uses in ([], "P1", ["P3"], ["P1", "P1"], ["U4", "P2"], ["P1", "P2"],
                     ["U1", "U1"], ["U9"], ["U2", "U1", "U4"], [True], [{}]):
            bad.append(dict(sentences=[valid, dict(valid, uses=uses)]))
        for draft in bad:
            with self.assertRaises(ValueError):
                cu.expand(self.p, self.r, self.v, draft)
        for v in (None, dict(units=[]), dict(units=[dict(self.a, comparison="uncertain")])):
            with self.assertRaises(ValueError):
                cu.expand(self.p, self.r, v, dict(sentences=[valid]))

    def test_full_wire_boundaries(self):
        for tag in ("local", "write"):
            p = deepcopy(self.p)
            local = tag == "local"
            request = cu.review(p, self.r) if local else cu.prepare(p, self.r, self.v)[0]
            ceiling = 32768 - wc.CAP[tag] - 1024
            free = ceiling - len(wc.wire(tag, *request))
            # One UTF-8 multibyte character consumes two bytes. A lead affects only W1.
            target = p["sources"][self.r["U1"]["result"][0]] if local else p["cards"][-1]
            target["text"] += "é" * (free // 2) + "x" * (free % 2)
            request = cu.review(p, self.r) if local else cu.prepare(p, self.r, self.v)[0]
            self.assertEqual(len(wc.wire(tag, *request)), ceiling)
            target["text"] += "x"
            self.assertEqual(cu.review(p, self.r) is None, local)
            req, audit = cu.prepare(p, self.r, self.v)
            self.assertIsNone(req)
            self.assertEqual(audit["units"], {})
            self.assertEqual(audit["review_bytes" if local else "writer_bytes"], ceiling + 1)
            with self.assertRaises(ValueError):
                cu.expand(p, self.r, self.v, dict(sentences=[dict(uses=["P1"], text="X.")]))
        self.cards[0]["text"] += "x" * 32768
        self.assertIsNone(cu.review(self.p, self.r))

    def test_recheck_pair_even_when_other_reports_qualify(self):
        # Supply a third checked report. Only the colliding pair must fail.
        s = self.cards[3]["source_ids"][0]
        self.p["sources"][s].update(record_id="West", title="West sorting study",
                                    text="Sorting time was unchanged at six weeks.")
        self.r["U4"] = dict(result=[s], context=[])
        west = "U4:" + s
        third = dict(self.a, left=west, comparison="descriptive_only")
        fourth = dict(third, right=self.a["left"])
        four = dict(units=[self.a, self.b, third, fourth])
        self.assertEqual(list(cu.prepare(self.p, self.r, four)[1]["units"]), ["P1", "P2", "P3", "P4"])
        self.p["sources"][self.r["U2"]["result"][0]]["text"] = (
            self.p["sources"][self.r["U1"]["result"][0]]["text"])
        self.assertIsNotNone(cu.review(self.p, self.r))
        self.assertIsNone(cu.prepare(self.p, self.r, self.v)[0])
        v = dict(units=[fourth])
        decoded, _ = cu.expand(self.p, self.r, v, dict(sentences=[dict(uses=["P1"], text="X.")]))
        self.assertEqual(decoded["sentences"][0]["uses"], ["U4", "U1"])
        self.assertEqual(full_writer.expand(self.p, decoded)[0]["source_ids"],
                         [s] + self.cards[0]["source_ids"])
