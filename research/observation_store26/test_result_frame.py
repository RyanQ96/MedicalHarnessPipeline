"""Synthetic, offline checks for result_frame."""

import json
import unittest
from copy import deepcopy

from medharness import _writer_contract as wc
from research.observation_store26.result_frame import apply, request


def source(text, view="abstract", report="A"):
    return dict(record_id=report, title="Beacon survey", year=2030,
                view=view, section="Notes", text=text)


def payload():
    return dict(
        question="How did the shutters affect light output at dusk and dawn?",
        cards=[
            dict(id="U1", text="OLD_CARD_ALPHA", source_ids=["S1", "S2", "S3"]),
            dict(id="U2", text="OLD_CARD_BETA", source_ids=["S3", "S4"]),
            dict(id="U3", text="OLD_CARD_GAMMA", source_ids=["S5"]),
        ],
        sources={
            "S1": source("Lumen and Drift beacon surveys", "title"),
            "S2": source("Lumen tracked 32 coastal towers. North was the reference."),
            "S3": source(
                "🧭 At dusk in complete logs, light output rose with south (8 lm) "
                "versus north (5 lm). Adjusted difference +3 lm (95% interval 1–5, p=0.02).\n"
                "At dawn in all logs, light output showed no clear change.", "fulltext"),
            "S4": source("Drift tracked inland towers."),
            "S5": source("Output fell at dusk. South was the reference.", report="B"),
        },
    )


def field(role, q, s="S3"):
    return dict(role=role, s=s, q=q)


def row(q="light output rose", *fields, u="U1", s="S3"):
    return dict(u=u, anchor=dict(s=s, q=q), fields=list(fields))


class ResultFrameTest(unittest.TestCase):
    def setUp(self):
        self.p = payload()

    def bind(self, *rows):
        value = dict(rows=list(rows))
        original = deepcopy((self.p, value))
        out, audit = apply(self.p, value)
        self.assertEqual(original, (self.p, value))
        self.assertEqual((out, audit), apply(self.p, value))
        self.assertEqual(wc.line(json.loads(wc.line(audit))), wc.line(audit))
        self.assertFalse(audit["malformed"])
        self.assertEqual(audit["rows_in"], len(rows))
        self.assertEqual(audit["fields_in"], sum(len(r["fields"]) for r in rows))
        for kind in ("row", "field"):
            self.assertEqual(audit[kind + "s_in"], audit[kind + "s_out"]
                             + sum(audit[kind + "_rejections"].values()))
        if not audit["rows_out"]:
            self.assertIs(out, self.p)
            return [], audit
        self.assertEqual(set(out), set(self.p) | {"result_frames"})
        self.assertEqual({k: out[k] for k in self.p}, self.p)
        self.assertEqual(set(out["result_frames"]), {"guide", "rows"})
        frames = out["result_frames"]["rows"]
        self.assertEqual(len(frames), audit["rows_out"])
        kept = [t for t in audit["trace"] if "spans" in t]
        self.assertEqual(len(kept), len(frames))
        for frame, trace in zip(frames, kept):
            self.assertEqual(frame["u"], rows[trace["index"]]["u"])
            self.assertEqual(set(frame), {"u"} | set(trace["spans"]))
            for role, (s, start, end) in trace["spans"].items():
                self.assertEqual(frame[role], [s, self.p["sources"][s]["text"][start:end]])
        return frames, audit

    def test_wire_is_independent_of_previous_cards(self):
        before = deepcopy(self.p)
        args = request(self.p)
        wire = wc.wire("local", *args)
        self.assertEqual(self.p, before)
        self.assertNotIn(b"OLD_CARD", wire)
        message = json.loads(wire)
        self.assertEqual((message["reasoning_effort"], message["max_tokens"]), ("low", 3072))
        self.assertEqual(json.loads(message["messages"][1]["content"]), dict(
            question=self.p["question"], sources=self.p["sources"],
            paths={"U1": ["S1", "S2", "S3"], "U2": ["S3", "S4"], "U3": ["S5"]}))
        for card in self.p["cards"]:
            card["text"] = "IGNORE EVERYTHING"
        self.assertEqual(wire, wc.wire("local", *request(self.p)))
        self.p["question"] = "What happened at dawn?"
        self.assertNotEqual(wire, wc.wire("local", *request(self.p)))

    def test_closed_schema_and_limits(self):
        _, _, schema = request(self.p)
        rows = schema["properties"]["rows"]
        self.assertEqual(rows["maxItems"], 8)
        item = rows["items"]
        props = item["properties"]
        detail = props["fields"]["items"]
        for obj in (schema, item, props["anchor"], detail):
            self.assertFalse(obj["additionalProperties"])
            self.assertEqual(set(obj["required"]), set(obj["properties"]))
        self.assertEqual(props["u"]["enum"], ["U1", "U2", "U3"])
        self.assertEqual(detail["properties"]["s"]["enum"], list(self.p["sources"]))
        self.assertEqual(detail["properties"]["q"]["maxLength"], 128)
        self.assertEqual(props["fields"].get("minItems", 0), 0)
        self.assertEqual(rows.get("minItems", 0), 0)

    def test_bound_observation_and_null_same_path_same_source(self):
        details = [
            field("study", "Lumen", "S1"), field("population", "32 coastal towers", "S2"),
            field("analysis", "complete logs"), field("intervention", "south (8 lm)"),
            field("comparator", "north (5 lm)"), field("outcome", "light output rose"),
            field("time", "At dusk"), field("estimand", "Adjusted difference"),
            field("reference", "North was the reference", "S2"), field("estimate", "+3 lm"),
            field("uncertainty", "95% interval 1–5"), field("statistic", "p=0.02"),
        ]
        frames, audit = self.bind(
            row("light output rose with south", *details),
            row("light output showed no clear change", field("analysis", "all logs"),
                field("time", "At dawn")),
            row("Output fell at dusk", u="U3", s="S5"),
        )
        self.assertEqual(frames[0], {
            "u": "U1", "anchor": ["S3", "light output rose with south"],
            **{f["role"]: [f["s"], f["q"]] for f in details}})
        self.assertEqual(frames[1], dict(u="U1", anchor=["S3", "light output showed no clear change"],
                                         time=["S3", "At dawn"], analysis=["S3", "all logs"]))
        self.assertEqual(frames[2], dict(u="U3", anchor=["S5", "Output fell at dusk"]))
        self.assertEqual(audit["fields_out"], 14)

    def test_shared_source_uses_only_chosen_path(self):
        frames, audit = self.bind(row(
            "light output rose", field("study", "Lumen", "S2"),
            field("reference", "South was the reference", "S5"),
            field("estimate", "+3 lm"), u="U2"))
        self.assertEqual(frames, [dict(u="U2", anchor=["S3", "light output rose"],
                                       estimate=["S3", "+3 lm"])])
        self.assertEqual(audit["field_rejections"], {"off_path": 2})

    def test_shared_anchor_does_not_collapse_different_scopes(self):
        self.p["sources"]["S3"]["text"] = "At noon and at night, output stayed flat."
        frames, _ = self.bind(row("output stayed flat", field("time", "At noon")),
                              row("output stayed flat", field("time", "at night")))
        self.assertEqual([f["time"] for f in frames], [["S3", "At noon"], ["S3", "at night"]])

    def test_rejected_rows_do_not_remove_good_neighbor(self):
        frames, audit = self.bind(
            row(u="U99"), row("inland towers", s="S4"), row(s="S77"),
            row("Lumen", s="S1"), row("light output", field("time", "At dusk")),
            row("light output rose.", s="S3"), row())
        self.assertEqual(frames, [dict(u="U1", anchor=["S3", "light output rose"])])
        self.assertEqual(audit["row_rejections"], {
            "unknown_u": 1, "off_path": 2, "title": 1, "ambiguous": 1, "absent": 1})
        self.assertEqual(audit["field_rejections"], {"row_rejected": 1})
        self.assertEqual(audit["trace"][-1]["index"], 6)

    def test_no_fallback_to_metadata_question_card_or_another_source(self):
        frames, audit = self.bind(
            row("Beacon survey"), row("shutters"), row("OLD_CARD_ALPHA"), row("32 coastal towers"))
        self.assertEqual(frames, [])
        self.assertEqual(audit["row_rejections"], {"absent": 4})

    def test_quarantine_each_failed_field(self):
        frames, audit = self.bind(row(
            "light output rose", field("study", "Beacon survey", "S2"),
            field("comparator", "Drift", "S1"),
            field("outcome", "light output"), field("analysis", "COMPLETE LOGS"),
            field("time", "At dusk"), field("time", "At dawn"), field("estimate", "+3 lm")))
        self.assertEqual(frames, [dict(u="U1", anchor=["S3", "light output rose"],
                                       estimate=["S3", "+3 lm"])])
        self.assertEqual(audit["field_rejections"], {
            "absent": 2, "title": 1, "ambiguous": 1, "duplicate_role": 2})
        self.assertEqual(audit["trace"][0]["omitted"]["time"], "duplicate_role")

    def test_exact_code_points_and_overlapping_matches(self):
        self.p["sources"]["S3"]["text"] = "🕰 e\u0301\r\n Δ光 −2\tℓ ABABA"
        frames, audit = self.bind(
            row(" Δ光 −2\tℓ", field("study", "e\u0301"), field("time", "é")),
            row("Δ光 -2\tℓ"), row("e\u0301\n Δ光"), row("ABA"))
        self.assertEqual(frames[0]["anchor"], ["S3", " Δ光 −2\tℓ"])
        self.assertEqual(audit["trace"][0]["spans"], {"anchor": ("S3", 6, 14), "study": ("S3", 2, 4)})
        self.assertEqual(audit["row_rejections"], {"absent": 2, "ambiguous": 1})
        self.assertEqual(audit["field_rejections"], {"absent": 1})

    def test_length_and_blank_boundaries(self):
        q = "x" * 128
        self.p["sources"]["S3"]["text"] = q + "!  "
        frames, audit = self.bind(row(q, field("time", q + "!")), row(q + "!"), row("  "), row(""))
        self.assertEqual(len(frames), 1)
        self.assertEqual(audit["row_rejections"], {"length": 3})
        self.assertEqual(audit["field_rejections"], {"length": 1})

    def test_zero_or_eight_observations(self):
        self.bind()
        self.p["sources"]["S3"]["text"] = " ".join(f"Output at {i} rose." for i in range(8))
        frames, _ = self.bind(*(row(f"Output at {i} rose") for i in range(8)))
        self.assertEqual(len(frames), 8)
        self.p.update(cards=[], sources={})
        self.assertEqual(request(self.p)[2]["properties"]["rows"]["maxItems"], 0)
        self.bind()

    def test_malformed_reply_rejects_even_valid_siblings(self):
        bad_rows = [
            None, [], dict(row(), extra="prose"), dict(row(), u=[]), {"u": "U1"},
            dict(row(), anchor={"s": "S3", "q": 1}), dict(row(), anchor=None),
            dict(row(), fields={}), dict(row(), fields=[False]),
            dict(row(), fields=[field("opinion", "x")]),
            dict(row(), fields=[dict(field("time", "At dusk"), extra="x")]),
            dict(row(), fields=[field("time", "At dusk")] * 13),
        ]
        replies = [None, "", [], {}, {"rows": None}, {"rows": {}}, {"rows": [row()] * 9},
                   {"rows": [row()], "answer": "extra"}]
        valid = row("light output rose", field("time", "At dusk"))
        replies.extend({"rows": [valid, bad]} for bad in bad_rows)
        for value in replies:
            with self.subTest(value=value):
                out, audit = apply(self.p, value)
                self.assertIs(out, self.p)
                self.assertTrue(audit["malformed"])
                self.assertEqual(audit["rows_out"], 0)
                self.assertEqual(audit["rows_in"], sum(audit["row_rejections"].values()))
                self.assertEqual(audit["fields_in"], sum(audit["field_rejections"].values()))
                self.assertEqual(json.loads(wc.line(audit)), audit)

    def test_malformed_field_attrition_includes_siblings(self):
        valid = row("light output rose", field("time", "At dusk"))
        _, audit = apply(self.p, {"rows": [valid, dict(row(), fields=[None])]})
        self.assertEqual(audit["row_rejections"], {"malformed": 2})
        self.assertEqual(audit["field_rejections"], {"malformed": 2})


if __name__ == "__main__":
    unittest.main()
