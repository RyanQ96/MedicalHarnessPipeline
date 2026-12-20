"""Synthetic P6 plan contract checks."""

import copy
import unittest

from scripts.p6_plan import schema, validate


def source(text, section="Results", report="A"):
    return dict(text=text, record_id=report, title="Trial", year=2020, section=section, view="abstract")


class TestPlan(unittest.TestCase):
    def setUp(self):
        self.payload = dict(question="Effect in adults?", selected=["F1", "F2"],
                            findings=[dict(id="F1", text="Rate fell.", source_ids=["S1", "S2", "S3"]),
                                      dict(id="F2", text="Other study", source_ids=["S4"])],
                            sources={"S1": source("At week 4 rate fell by 10%."),
                                     "S2": source("Enrolled adults.", "Methods"),
                                     "S3": source("Trial", "Title"),
                                     "S4": source("No change.", report="B"),
                                     "S5": source("Again adults.", "Methods")})
        self.row = dict(id="F1", action="correct",
                        result=dict(source="S1", quote="week 4 rate fell by 10%"),
                        context=[dict(role="population", source="S5", quote="adults")],
                        unknown=[], conflict=[])
        self.omit = dict(id="F2", action="omit", result=None, context=[], unknown=[], conflict=[])
        self.plan = dict(rows=[self.omit, self.row])

    def test_schema_and_order(self):
        root = schema(self.payload)
        self.assertFalse(root["additionalProperties"])
        rows = root["properties"]["rows"]
        self.assertEqual(rows["minItems"], rows["maxItems"])
        fields = rows["items"]["properties"]
        self.assertEqual(fields["id"]["enum"], ["F1", "F2"])
        self.assertEqual(fields["context"]["items"]["properties"]["source"]["enum"],
                         list(self.payload["sources"]))
        saved = copy.deepcopy(self.plan)
        self.assertEqual(validate(self.payload, self.plan)["rows"], [self.row, self.omit])
        self.assertEqual(self.plan, saved)

    def test_identity_and_schema(self):
        for rows in ([self.row], [self.row, self.row], [dict(self.row, invented=True), self.omit],
                     [dict(self.row, id="F3"), self.omit]):
            with self.assertRaises(ValueError):
                validate(self.payload, dict(rows=rows))
        for sid in ("S5", "S4", "missing"):
            self.row["result"]["source"] = sid
            with self.assertRaises(ValueError):
                validate(self.payload, self.plan)

    def test_context_other_report(self):
        self.row["context"] = [dict(role="endpoint", source="S4", quote="No change")]
        with self.assertRaises(ValueError):
            validate(self.payload, self.plan)

    def test_unsupported_result(self):
        for sid, quote in (("S1", "10.0%"), ("S1", "2020"), ("S1", " "),
                           ("S2", "adults"), ("S3", "Trial")):
            self.row["result"] = dict(source=sid, quote=quote)
            row = validate(self.payload, self.plan)["rows"][0]
            self.assertEqual(row["action"], "unknown")
            self.assertIsNone(row["result"])
            self.assertFalse(row["context"])

    def test_context_and_conflict(self):
        self.row["context"][0]["quote"] = "children"
        out = validate(self.payload, self.plan)
        self.assertEqual(out["rows"][0]["unknown"], ["population"])
        self.assertEqual(out["rows"][0]["action"], "unknown")
        self.assertNotIn("children", str(out))
        self.assertEqual(out, validate(self.payload, out))
        self.row.update(context=[], conflict=["time"])
        self.assertEqual(validate(self.payload, self.plan)["rows"][0]["action"], "conflict")

    def test_empty(self):
        self.payload.update(selected=[], findings=[], sources={})
        self.assertEqual(validate(self.payload, {"rows": []}), {"rows": []})
        self.assertEqual(schema(self.payload)["properties"]["rows"]["maxItems"], 0)
