"""Synthetic unit tests only. The six-case projection has its own round-trip checks."""
import json
import unittest
from copy import deepcopy

from outcome_bridge import GEN, ROLE, Invalid, prepare
from project_six import reconstruct

try:
    from jsonschema import Draft7Validator
except ImportError:
    Draft7Validator = None


def sentence(uses, text="Mean error was lower."):
    return dict(uses=uses, text=text)


def link(left, right=(), relation="single", outcome="Mean error"):
    return dict(outcome=outcome, left=list(left), right=list(right), relation=relation)


def response(links, sentences):
    return [dict(map=links, sentences=sentences)]


def fixture():
    def line(report, text, section="body"):
        return dict(record_id=report, title=f"Error in {report}", year=2020,
                    view="abstract", section=section, text=text)

    def card(k, *path):
        return dict(id=k, text="Fallible statement " + k, source_ids=list(path))

    sources = {
        "v": line("first", "The means were 4 and 6 units, respectively."),
        "g": line("first", "The groups were A and control, in that order."),
        "t": line("first", "Error in first.", "title"),
        "e": line("first", "Those group means measure absolute error."),
        "d": line("first", "Drift was unchanged."),
        "p": line("second", "Mean absolute error was 3 units for A and 5 for control."),
        "x": line("first", "Private inactive detail."),
    }
    cards = [card("V", "v", "g", "t"), card("X", "x"), card("E", "e", "g"),
             card("P", "p"), card("D", "d")]
    payload = dict(question="Compare absolute error and drift.", cards=cards, sources=sources)
    draft = dict(sentences=[sentence(["P"]), sentence(["E", "V"]),
                            sentence(["D", "V"], "Drift was unchanged.")])
    return payload, draft


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.payload, self.draft = fixture()
        self.req = prepare(self.payload, self.draft, variant="witness")
        self.pair = link(["V", "E"], ["P"], "parallel")
        self.one = response([link(["P"])], [sentence(["P"])])

    def decode(self, obj):
        return self.req.decode(json.dumps(obj, ensure_ascii=True))

    def test_off_is_a_true_no_op(self):
        self.assertIsNone(prepare(None, None))
        with self.assertRaises(Invalid):
            prepare(self.payload, self.draft, variant="typo")

    def test_variant_delta_order_and_active_only(self):
        base = prepare(self.payload, self.draft, variant="map")
        self.assertTrue(base.system.startswith(GEN + ROLE))
        self.assertTrue(self.req.system.startswith(base.system))
        self.assertEqual(len(self.req.system[len(base.system):].splitlines()), 1)
        self.assertNotIn("cite a second card", base.system)
        self.assertIn("cite a second card", self.req.system)
        self.assertEqual(base.user, self.req.user)
        self.assertEqual(json.dumps(base.schema), json.dumps(self.req.schema))
        case, = json.loads(base.user)["cases"]
        self.assertEqual(list(case), ["question", "cards", "draft"])
        self.assertEqual(case["draft"], self.draft["sentences"])
        self.assertEqual([c["id"] for c in case["cards"]], ["V", "E", "P", "D"])
        self.assertEqual(list(case["cards"][0]["lines"]), ["v", "g"])
        self.assertNotIn("Private inactive", base.user)
        self.assertNotIn("Fallible statement X", base.user)
        fields = base.schema["items"]["properties"]
        self.assertEqual(list(fields), ["map", "sentences"])
        self.assertEqual(list(fields["map"]["items"]["properties"]),
                         ["outcome", "left", "right", "relation"])
        row = fields["sentences"]["items"]
        self.assertEqual(row["required"], ["uses", "text"])
        self.assertEqual(list(row["properties"]), ["uses", "text"])
        self.assertEqual(row["properties"]["uses"]["items"]["enum"], ["V", "E", "P", "D"])

    def test_same_paper_two_roles_two_sides_and_independent_observation(self):
        # One outcome needs two reports. Drift is a separate result of the first.
        links = [self.pair, link(["D"], outcome="Drift")]
        sentences = [sentence(["E", "V"], "Mean absolute error was 4 vs 6 units in A vs control."),
                     sentence(["P"], "In another report, mean absolute error was 3 vs 5 units in A vs control."),
                     sentence(["D"], "Drift was unchanged.")]
        candidate, rows = self.decode(response(links, sentences))
        self.assertEqual(candidate, {"sentences": sentences})
        self.assertEqual([list(s) for s in candidate["sentences"]], [["uses", "text"]] * 3)
        self.assertEqual(rows, [dict(text=s["text"], source_ids=p) for s, p in
                                zip(sentences, [["e", "g", "v", "t"], ["p"], ["d"]])])
        self.assertEqual(self.decode(response([link(["V", "E"]), link(["P"])], sentences[:2])),
                         self.decode(response([self.pair], sentences[:2])))
        with self.assertRaises(Invalid):
            self.decode(response(links, [sentence(["V", "E", "P"])]))

    def test_two_sided_literal_union_and_role_reuse(self):
        links = [link(["E"], ["P"], "qualified", "Measure"),
                 link(["P"], ["V", "E"], "uncertain", "Direction")]
        row = sentence(["P", "E"], "Both reports measured absolute error.")
        candidate, rows = self.decode(response(links, [row]))
        self.assertEqual(candidate, dict(sentences=[row]))
        self.assertEqual(rows, [dict(text=row["text"], source_ids=["p", "e", "g"])])

    def test_missing_readable_endpoint_requires_explicit_witness(self):
        # V gives numbers but the question, title, draft and map cannot add e.
        prose = "Mean absolute error was 4 units for A and 6 for control."
        for uses, path in [(["V"], ["v", "g", "t"]),
                           (["V", "D"], ["v", "g", "t", "d"]),
                           (["V", "E"], ["v", "g", "t", "e"])]:
            _, rows = self.decode(response([self.pair], [sentence(uses, prose)]))
            self.assertEqual(rows, [dict(text=prose, source_ids=path)])
            readable = [self.payload["sources"][k]["text"] for k in path if k != "t"]
            self.assertEqual(any("absolute error" in t for t in readable), "E" in uses)

    def test_false_prose_attribution_never_changes_owner_or_gets_a_verdict(self):
        misleading = sentence(["P"], "The first report found an error of 3 units.")
        candidate, rows = self.decode(response([self.pair], [misleading]))
        self.assertEqual(candidate, dict(sentences=[misleading]))
        self.assertEqual(rows, [dict(text=misleading["text"], source_ids=["p"])])
        self.assertEqual(self.payload["sources"]["p"]["record_id"], "second")
        for injected in [dict(report="first"), dict(source_ids=["v"]), dict(verdict=True)]:
            with self.assertRaises(Invalid):
                self.decode(response([self.pair], [dict(misleading, **injected)]))

    def test_no_repair_and_frozen_request(self):
        self.payload["cards"][2]["source_ids"].reverse()
        self.payload["sources"]["p"]["record_id"] = "first"
        self.req.schema.clear()
        obj = response([self.pair], [sentence(["E", "V"], "Unchanged.  ")])
        self.assertEqual(self.decode(obj)[1], [dict(text="Unchanged.  ",
                                                  source_ids=["e", "g", "v", "t"])])
        obj[0]["sentences"].append(sentence(["X"]))
        with self.assertRaises(Invalid):
            self.decode(obj)  # no partial return of the valid first sentence

    def test_map_report_invariants(self):
        for links in [[link(["V", "P"])], [link(["V"], ["E"], "parallel")],
                      [link(["P"], ["V", "P"], "qualified")],
                      [link(["V"], ["P"])], [link(["V"], [], "opposed")],
                      [self.pair, link(["P"], ["E", "V"], "opposed", " MEAN  ERROR ")],
                      [link(["V"], outcome="  ")]]:
            with self.subTest(links=links), self.assertRaises(Invalid):
                self.decode(response(links, [sentence(["P"])]))

    def test_order_duplicates_and_raw_json(self):
        case = self.one[0]
        wrong = [[dict(reversed(list(case.items())))],
                 response([dict(reversed(list(case["map"][0].items())))], case["sentences"]),
                 response(case["map"], [dict(text="ok", uses=["P"])])]
        for obj in wrong:
            with self.assertRaises(Invalid):
                self.decode(obj)
        raw = json.dumps(self.one)
        for value in [self.one, None, raw[:-2], "prefix " + raw, raw + raw,
                      raw.replace('"text":', '"text":"fake","text":'),
                      raw.replace('"map":', '"map":[], "map":'),
                      raw.replace('"uses":', '"us\\u0065s":[], "uses":')]:
            with self.assertRaises(Invalid):
                self.req.decode(value)

    def test_limits(self):
        self.decode(response([link(["P"])], [sentence(["P"], "a " * 210)]))
        for invalid in [" ", "a\nb", "\ud800", "a " * 211]:
            with self.assertRaises(Invalid):
                self.decode(response([link(["P"])], [sentence(["P"], invalid)]))
        with self.assertRaises(Invalid):
            self.decode(response([link(["P"])], [sentence(["P"], "a " * 106)] * 2))

    def invalid_examples(self):
        yield []
        yield self.one * 2
        yield [dict(sentences=[sentence(["P"])])]
        yield [dict(self.one[0], explanation="unbound relationship")]
        for links in [[], [self.pair] * 9, [link([])], [link(["X"])], [link(["E", "E"])],
                      [link(["P"], ["V", "V"], "parallel")], [link(["P"], outcome="x"*81)],
                      [link(["V"], ["P"], "free interpretation")],
                      [link(["V"], ["Z"], "opposed")], [dict(self.pair, reason="admit")]]:
            yield response(links, [sentence(["P"])])
        for rows in [[], [sentence(["P"])] * 7, [sentence(["P", "P"])], [sentence([])],
                     [sentence(["V", "E", "P"])], [sentence(["X"])], [sentence(["missing"])],
                     [sentence("P")], [sentence([True])], [sentence(["P"], None)],
                     [sentence(["P"], "")], [dict(uses=["P"])], [dict(text="no use")]]:
            yield response([self.pair], rows)

    def test_schema_failures_rejected_by_decoder(self):
        for bad in self.invalid_examples():
            with self.subTest(value=bad), self.assertRaises(Invalid):
                self.decode(bad)

    @unittest.skipIf(Draft7Validator is None, "use /usr/bin/python3 for independent validation")
    def test_actual_returned_schema_with_draft7(self):
        schema = self.req.schema
        Draft7Validator.check_schema(schema)
        validator = Draft7Validator(schema)
        for good in [self.one, response([self.pair], [sentence(["V", "E"]), sentence(["P"])])]:
            validator.validate(good)
            self.decode(good)
        for bad in self.invalid_examples():
            with self.subTest(value=bad):
                self.assertFalse(validator.is_valid(bad))
        # Report membership and property order require additional decoder checks.
        for bad in [response([link(["V", "P"])], [sentence(["V"])]),
                    response([self.pair], [dict(text="Wrong order.", uses=["P"])])]:
            validator.validate(bad)
            with self.assertRaises(Invalid):
                self.decode(bad)

    def test_bad_payloads_and_first_drafts(self):
        for change in [
            lambda p: p["cards"].append(p["cards"][0]),
            lambda p: p["cards"][0].update(source_ids=["v", "v"]),
            lambda p: p["cards"][0].update(source_ids=["v", "g", "t", "p"]),
            lambda p: p["cards"][0].update(source_ids=["unknown"]),
            lambda p: p["cards"][0].update(source_ids=[]),
            lambda p: p["sources"]["g"].update(record_id="forged"),
            lambda p: p["sources"]["g"].update(year=1900),
            lambda p: p["sources"]["e"].pop("record_id"),
            lambda p: p["sources"].update(orphan=p["sources"]["v"]),
            lambda p: p["cards"][0].update(report="second"),
            lambda p: p["sources"]["p"].update(section="TITLE"),
            lambda p: p["sources"]["p"].update(text="Error in second."),
        ]:
            p = deepcopy(self.payload)
            change(p)
            with self.assertRaises(Invalid):
                prepare(p, self.draft, variant="map")
        for rows in [[], [sentence(["P", "P"])], [sentence(["V", "E", "D"])],
                     [sentence(["not-an-id"])], [dict(text="Wrong order.", uses=["P"])],
                     [dict(sentence(["P"]), old_verdict=True)]]:
            with self.assertRaises(Invalid):
                prepare(self.payload, dict(sentences=rows), variant="map")

    def test_proxy_reconstruction_shared_line_and_ownership(self):
        c = dict(id="A", report="q", statement="Estimate.", lines={"q#a": "Shared."},
                 publication=dict(title="Title", year=2000))
        packet = dict(question="Question?", cards=[c, dict(c, id="B")],
                      draft=[sentence(["B", "A"])])
        data = reconstruct(packet, 1)
        self.assertEqual(data["synthetic_sid_to_proxy_line"], {"P01S001": "q#a"})
        self.assertEqual(len(data["payload"]["sources"]), 1)
        for bad in [dict(c, report="r", id="B"), dict(c, id="B", lines={"q#a": "Changed."})]:
            with self.assertRaises(ValueError):
                reconstruct(dict(packet, cards=[c, bad]), 1)


if __name__ == "__main__":
    unittest.main()
