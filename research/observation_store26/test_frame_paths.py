"""Offline, invented signal-bench fixtures for S44."""

from copy import deepcopy
from itertools import combinations
import json
import unittest

from medharness import _writer_contract as wc
from research.observation_store26 import frame_paths as rf, result_frame as control


def source(text, view="abstract", report="A"):
    return dict(record_id=report, title="Bench log", year=2030,
                view=view, section="Notes", text=text)


def card(u, *ids):
    return dict(id=u, text="HIDDEN_CARD", source_ids=list(ids))


def payload():
    return dict(
        question="How did the shutters affect output at dusk and dawn?",
        cards=[card("U9", "S1", "S2", "S3", "S4"), card("U4", "S2", "S3", "S1"),
               card("U8", "S3"), card("U5", "S5")],
        sources={
            "S3": source(
                "🧭 At dusk in complete logs, output rose with amber (8.25 lm) versus blue (5 lm). "
                "Difference +3.25 lm (95% interval 1–5, p=0.02). "
                "At dawn in all logs, output showed no clear change.", "fulltext"),
            "S1": source("Lantern and Relay surveys", "title"),
            "S4": source("Relay tracked inland lamps at noon."),
            "S2": source("Lantern tracked 32 coastal lamps. Blue was the reference."),
            "S5": source("Output fell in the harbor. Green was the reference.", report="B"),
        },
    )


def field(role, q, s="S3"):
    return dict(role=role, s=s, q=q)


def row(q="output rose", *fields, s="S3"):
    return dict(anchor=dict(s=s, q=q), fields=list(fields))


class FramePathsTest(unittest.TestCase):
    def setUp(self):
        self.p = payload()

    def bind(self, *rows):
        value = dict(rows=list(rows))
        before = deepcopy((self.p, value))
        out, audit = rf.apply(self.p, value)
        self.assertEqual(before, (self.p, value))
        self.assertEqual((out, audit), rf.apply(self.p, value))
        self.assertEqual(wc.line(json.loads(wc.line(audit))), wc.line(audit))
        self.assertFalse(audit["malformed"])
        self.assertEqual(audit["rows_in"], len(rows))
        self.assertEqual(audit["fields_in"], sum(len(r["fields"]) for r in rows))
        for kind in ("row", "field"):
            self.assertEqual(audit[kind + "s_in"], audit[kind + "s_out"]
                             + sum(audit[kind + "_rejections"].values()))
        self.assertEqual([t["index"] for t in audit["trace"]], list(range(len(rows))))
        kept = []
        for trace in audit["trace"]:
            if "rejected" in trace:
                self.assertEqual(set(trace), {"index", "rejected"})
            else:
                self.assertEqual(set(trace), {"index", "u", "spans", "omitted"})
                kept.append(trace)
        self.assertEqual(len(kept), audit["rows_out"])
        if not kept:
            self.assertIs(out, self.p)
            return [], audit
        self.assertEqual(set(out), set(self.p) | {"result_frames"})
        for key in self.p:
            self.assertIs(out[key], self.p[key])
        self.assertEqual(set(out["result_frames"]), {"guide", "rows"})
        self.assertEqual(out["result_frames"]["guide"], control._GUIDE)
        frames = out["result_frames"]["rows"]
        self.assertEqual(len(frames), len(kept))
        self.assertEqual(sum(len(f) - 2 for f in frames), audit["fields_out"])
        for frame, trace in zip(frames, kept):
            self.assertEqual(frame["u"], trace["u"])
            path = control._paths(self.p)[frame["u"]]
            self.assertEqual(set(frame), {"u"} | set(trace["spans"]))
            self.assertIn("anchor", frame)
            for role, span in trace["spans"].items():
                self.assertIsInstance(span, tuple)
                sid, start, end = span
                self.assertIn(sid, path)
                self.assertEqual(frame[role], [sid, self.p["sources"][sid]["text"][start:end]])
        return frames, audit

    def test_reader_is_independent_of_cards_and_hidden_data(self):
        expected = dict(question=self.p["question"], sources=deepcopy(self.p["sources"]))
        self.p["answer"] = "HIDDEN_ANSWER"
        self.p["sources"]["S2"]["extra"] = "HIDDEN_METADATA"
        before = deepcopy(self.p)
        args = rf.request(self.p)
        self.assertEqual(before, self.p)
        instruction, body, schema = args
        self.assertEqual(body, expected)
        self.assertEqual(list(body["sources"]), list(self.p["sources"]))
        wire = wc.wire("local", *args)
        self.assertNotIn(b"HIDDEN", wire)
        self.assertNotIn("paths", instruction)
        for c in self.p["cards"]:
            self.assertNotIn(c["id"].encode(), wire)
        message = json.loads(wire)
        self.assertEqual(message["model"], wc.GPT)
        self.assertEqual((message["reasoning_effort"], message["max_tokens"]), ("low", 3072))
        self.assertEqual(json.loads(message["messages"][1]["content"]), expected)
        self.assertEqual(wire, wc.wire("local", *rf.request(expected)))
        self.p["cards"] = []
        self.assertEqual(wire, wc.wire("local", *rf.request(self.p)))
        self.p["question"] = "What happened at noon?"
        self.assertNotEqual(wire, wc.wire("local", *rf.request(self.p)))

    def test_exact_control_schema_without_path_choice(self):
        _, _, expected = control.request(self.p)
        item = expected["properties"]["rows"]["items"]
        del item["properties"]["u"]
        item["required"].remove("u")
        schema = rf.request(self.p)[2]
        self.assertEqual(schema, expected)
        self.assertEqual(schema["properties"]["rows"]["maxItems"], 8)
        self.assertNotIn('"u"', wc.line(schema))
        self.assertEqual(rf.request(dict(question="", sources={}))[2]["properties"]["rows"]["maxItems"], 0)

    def test_full_control_parity_and_separate_null_and_contrary_rows(self):
        details = [
            field("study", "Lantern", "S1"), field("population", "32 coastal lamps", "S2"),
            field("analysis", "complete logs"), field("intervention", "amber (8.25 lm)"),
            field("comparator", "blue (5 lm)"), field("outcome", "output rose"),
            field("time", "At dusk"), field("estimand", "Difference"),
            field("reference", "Blue was the reference", "S2"), field("estimate", "+3.25 lm"),
            field("uncertainty", "95% interval 1–5"), field("statistic", "p=0.02"),
        ]
        rows = [row("output rose with amber", *details),
                row("output showed no clear change", field("time", "At dawn")),
                row("Output fell", s="S5")]
        frames, audit = self.bind(*rows)
        old_rows = [dict(r, u=u) for r, u in zip(rows, ("U4", "U8", "U5"))]
        old, old_audit = control.apply(self.p, dict(rows=old_rows))
        self.assertEqual(frames, old["result_frames"]["rows"])
        self.assertEqual({k: audit[k] for k in old_audit}, old_audit)
        self.assertEqual(audit["fields_out"], 13)

    def test_alias_tie_uses_first_input_even_with_reversed_sources(self):
        self.p["cards"].insert(1, card("U7", "S1", "S3", "S2"))
        r = row("output rose", field("study", "Lantern", "S1"))
        frames, audit = self.bind(r)
        self.assertEqual(frames[0]["u"], "U7")
        self.assertEqual(audit["alias_ties"], 1)
        self.p["cards"].reverse()
        frames, audit = self.bind(r)
        self.assertEqual(frames[0]["u"], "U4")
        self.assertEqual(audit["alias_ties"], 1)

    def test_no_common_path_keeps_only_intersection_even_with_more_fields_on_one_side(self):
        self.p["cards"] = [card("U1", "S3", "S1", "S2"), card("U2", "S4", "S3"),
                           card("U3", "S3")]
        r = row("output rose", field("population", "32 coastal lamps", "S2"),
                field("study", "Lantern", "S1"), field("time", "noon", "S4"),
                field("estimate", "+3.25 lm"))
        frames, audit = self.bind(r)
        self.assertEqual(frames, [dict(u="U3", anchor=["S3", "output rose"],
                                       estimate=["S3", "+3.25 lm"])])
        self.assertEqual(audit["fallback_rows"], 1)
        self.assertEqual(audit["field_rejections"], {"off_path": 3})
        self.assertEqual(audit["trace"][0]["omitted"],
                         {"study": "off_path", "time": "off_path", "population": "off_path"})
        self.p["cards"].pop()
        frames, audit = self.bind(r, row(), row("output rose", field("study", "Lantern", "S1")))
        self.assertEqual(audit["row_rejections"], {"incomparable_paths": 2})
        self.assertEqual(frames, [dict(u="U1", anchor=["S3", "output rose"], study=["S1", "Lantern"])])

    def test_incomparable_covering_sets_fail_even_with_duplicate_aliases(self):
        self.p["cards"] = [card("U1", "S3", "S2"), card("U2", "S3", "S4"),
                           card("U3", "S2", "S3"), card("U4", "S3", "S4", "S2")]
        frames, audit = self.bind(row(), row("output rose", field("time", "At dusk")))
        self.assertFalse(frames)
        self.assertEqual(audit["row_rejections"], {"incomparable_paths": 2})
        self.assertEqual(audit["alias_ties"], 0)

    def test_all_small_path_families_against_pairwise_minima(self):
        # Three optional sources give eight paths and 256 possible families.
        # Check every field subset with both card orders. Compute minima by
        # strict pairwise inclusion independently of the implementation.
        def subsets(items):
            for size in range(len(items) + 1):
                yield from combinations(items, size)

        paths = [("S3", *ids) for ids in subsets(["S1", "S2", "S4"])]
        optional = [field("study", "Lantern", "S1"), field("population", "32 coastal lamps", "S2"),
                    field("time", "at noon", "S4")]
        for family in subsets(paths):
            for order in (family, family[::-1]):
                self.p["cards"] = [card(f"U{i}", *ids) for i, ids in enumerate(order, 1)]
                for fields in subsets(optional):
                    out, audit = rf.apply(self.p, dict(rows=[row("output rose", *fields)]))
                    covering = [p for p in order if all(f["s"] in p for f in fields)]
                    candidates = covering or order
                    minima = [p for p in candidates if not any(set(q) < set(p) for q in candidates)]
                    if len(minima) != 1:
                        self.assertIs(out, self.p)
                        self.assertEqual(audit["rows_out"], 0)
                        continue
                    frame, = out["result_frames"]["rows"]
                    self.assertEqual(frame["u"], f"U{order.index(minima[0]) + 1}")
                    expected = {f["role"] for f in fields if covering or all(f["s"] in p for p in order)}
                    self.assertEqual(set(frame), {"u", "anchor"} | expected)

    def test_disjoint_sources_and_foreign_report_never_fuse(self):
        self.p["cards"] = [card("U1", "S3", "S5"), card("U2", "S3", "S2"),
                           card("U3", "S4"), card("U4", "S5")]
        frames, audit = self.bind(
            row("output rose", field("reference", "Green", "S5"),
                field("time", "noon", "S4"), field("population", "32 coastal lamps", "S2")),
            row("At dawn", s="S4"),
            row("Output fell", field("analysis", "all logs"), s="S5"))
        self.assertEqual(frames[0], dict(u="U2", anchor=["S3", "output rose"],
                                         population=["S2", "32 coastal lamps"]))
        self.assertEqual(frames[1], dict(u="U4", anchor=["S5", "Output fell"]))
        self.assertEqual(audit["field_rejections"], {"off_path": 3})
        self.assertEqual(audit["row_rejections"], {"absent": 1})
        self.p["cards"] = [card("U1", "S3", "S5"), card("U2", "S3", "S99")]
        self.assertEqual(self.bind(row())[1]["row_rejections"], {"off_path": 1})

    def test_invalid_fields_cannot_steer_linkage(self):
        self.p["cards"] = [card("U1", "S3", "S2"), card("U2", "S4", "S3", "S1")]
        self.p["sources"]["S4"]["text"] += " Relay rose by −6.2%."
        frames, audit = self.bind(row(
            "output rose", field("population", "32 coastal lamps", "S2"),
            field("analysis", "Relay", "S4"), field("outcome", "inland bulbs", "S4"),
            field("intervention", "Lantern", "S1"), field("study", "X", "S77"),
            field("time", "noon", "S4"), field("time", "At dusk"),
            field("estimate", "−6", "S4")))
        self.assertEqual(frames, [dict(u="U1", anchor=["S3", "output rose"],
                                       population=["S2", "32 coastal lamps"])])
        self.assertEqual(audit["field_rejections"], dict(ambiguous=1, absent=1, title=1,
                                                         off_path=1, duplicate_role=2, clipped=1))
        self.assertEqual(audit["fallback_rows"], 0)

    def test_bad_anchor_never_rebinds_to_other_text_or_metadata(self):
        frames, audit = self.bind(row("Lantern", s="S1"), row("Bench log"), row("shutters"),
                                  row("HIDDEN_CARD"), row("Output fell"), row(s="S99"),
                                  row("output", field("time", "At dusk")), row())
        self.assertEqual(frames, [dict(u="U8", anchor=["S3", "output rose"])])
        self.assertEqual(audit["row_rejections"], dict(title=1, absent=4, off_path=1, ambiguous=1))
        self.assertEqual(audit["field_rejections"], dict(row_rejected=1))
        self.assertEqual(audit["trace"][-1]["index"], 7)

    def test_same_line_repetitions_need_exact_context_even_if_one_number_is_whole(self):
        self.p["sources"]["S3"]["text"] = (
            "At noon output fell by 4, at dusk output fell by 4.6, at dawn output fell by 4.")
        frames, audit = self.bind(
            row("output fell by 4"), row("At noon output fell", field("estimate", "4")),
            row("at dusk output fell by 4.6"), row("at dawn output fell by 4"))
        self.assertEqual(audit["row_rejections"], dict(ambiguous=1))
        self.assertEqual(audit["field_rejections"], dict(ambiguous=1))
        self.assertEqual([f["anchor"][1] for f in frames],
                         ["At noon output fell", "at dusk output fell by 4.6", "at dawn output fell by 4"])
        self.p["sources"]["S3"]["text"] = "East gained 7.2 and west gained 7."
        self.assertEqual(self.bind(row("gained 7"))[1]["row_rejections"], dict(ambiguous=1))

    def test_shared_anchor_keeps_separate_observations(self):
        self.p["sources"]["S3"]["text"] = "At noon and dusk, output stayed flat."
        frames, _ = self.bind(row("output stayed flat", field("time", "At noon")),
                              row("output stayed flat", field("time", "dusk")))
        self.assertEqual([f["time"] for f in frames], [["S3", "At noon"], ["S3", "dusk"]])

    def test_identical_arm_witness_drops_both_but_reference_may_repeat_comparator(self):
        ref = field("reference", "blue")
        comp = field("comparator", "blue")
        frames, audit = self.bind(row("output rose", ref, comp, field("intervention", "blue")),
                                  row("output rose", field("intervention", "amber"), comp, ref))
        self.assertEqual(frames[0], dict(u="U8", anchor=["S3", "output rose"], reference=["S3", "blue"]))
        self.assertEqual(audit["field_rejections"], {"same_arm": 2})
        self.assertEqual(frames[1]["intervention"], ["S3", "amber"])
        self.assertEqual(frames[1]["comparator"], frames[1]["reference"])

    def test_control_accepts_clipped_decimal_new_reader_never_repairs_it(self):
        self.p["sources"]["S3"]["text"] = "Output fell from 18.92 to 15.37 units."
        bad = row("Output fell from 18.9")
        old, _ = control.apply(self.p, dict(rows=[dict(bad, u="U8")]))
        self.assertEqual(old["result_frames"]["rows"][0]["anchor"], ["S3", bad["anchor"]["q"]])
        frames, audit = self.bind(bad, row("Output fell from 18."), row("Output fell from 19"),
                                  row("Output fell", field("estimate", "15.3")),
                                  row("Output fell from 18.92 to 15.37 units"))
        self.assertEqual(audit["row_rejections"], {"clipped": 2, "absent": 1})
        self.assertEqual(audit["field_rejections"], {"clipped": 1})
        self.assertEqual(frames[0], dict(u="U8", anchor=["S3", "Output fell"]))
        self.assertEqual(frames[1]["anchor"], ["S3", "Output fell from 18.92 to 15.37 units"])

    def test_all_interior_quantity_cuts_reject_both_anchors_and_fields(self):
        for quantity in ("12.75", ".37", "+8", "-3.5", "−.24", "− 23.8 %", "±4.7%",
                         "15 percent", "46‰", "12453", "1,278.03", "23\u202f456", "1 234",
                         "4·71", "2.5e−03", "<0.08", "12/35", "5.7ms", "9.1 lm", "14 km/h",
                         "23°C", "34.2μm", "1.2/3.45", "15 units", "9.5 m²", "1.3 m·s⁻²"):
            self.p["sources"]["S3"]["text"] = f"Output reached {quantity} on the bench."
            full = row("Output reached", field("estimate", quantity))
            frames, _ = self.bind(full, row(f"Output reached {quantity}"))
            self.assertEqual(frames[0]["estimate"], ["S3", quantity])
            self.assertEqual(frames[1]["anchor"], ["S3", f"Output reached {quantity}"])
            for i in range(1, len(quantity)):
                with self.subTest(quantity=quantity, cut=i):
                    left, right = "Output reached " + quantity[:i], quantity[i:] + " on the bench"
                    frames, audit = self.bind(row(left), row(right), row(
                        "Output reached", field("statistic", left), field("estimate", right)))
                    self.assertEqual(frames, [dict(u="U8", anchor=["S3", "Output reached"])])
                    self.assertEqual(audit["row_rejections"], {"clipped": 2})
                    self.assertEqual(audit["field_rejections"], {"clipped": 2})

    def test_attached_label_cannot_hide_the_next_decimal(self):
        self.p["sources"]["S3"]["text"] = "Pattern reached 4x12.75 tiles."
        frames, audit = self.bind(row("Pattern reached 4x12"), row("Pattern reached 4x12.75 tiles"))
        self.assertEqual(audit["row_rejections"], {"clipped": 1})
        self.assertEqual(frames[0]["anchor"], ["S3", "Pattern reached 4x12.75 tiles"])

    def test_unfamiliar_unit_cannot_be_split_and_following_prose_is_separate(self):
        self.p["sources"]["S3"]["text"] = "Output reached 75 glimmers at gate 4 and stayed flat."
        frames, audit = self.bind(row("Output reached 75 glim"), row("mers at gate"),
                                  row("Output reached 75 glimmers", field("time", "at gate 4")))
        self.assertEqual(audit["row_rejections"], {"clipped": 2})
        self.assertEqual(frames[0]["time"], ["S3", "at gate 4"])

    def test_exact_unicode_overlap_and_length(self):
        self.p["sources"]["S3"]["text"] = "🕰 e\u0301\r\n Δ光 −2\tℓ ABABA"
        frames, audit = self.bind(
            row(" Δ光 −2\tℓ", field("study", "e\u0301"), field("time", "é")),
            row("Δ光 -2\tℓ"), row("e\u0301\n Δ光"), row("ABA"))
        self.assertEqual(frames[0]["anchor"], ["S3", " Δ光 −2\tℓ"])
        self.assertEqual(audit["trace"][0]["spans"], {"anchor": ("S3", 6, 14), "study": ("S3", 2, 4)})
        self.assertEqual(audit["row_rejections"], {"absent": 2, "ambiguous": 1})
        self.assertEqual(audit["field_rejections"], {"absent": 1})
        q = "x" * 128
        self.p["sources"]["S3"]["text"] = q + "! "
        frames, audit = self.bind(row(q, field("time", q + "!")), row(q + "!"), row(" "), row(""))
        self.assertEqual(len(frames), 1)
        self.assertEqual(audit["row_rejections"], {"length": 3})
        self.assertEqual(audit["field_rejections"], {"length": 1})

    def test_zero_and_eight_and_missing_paths(self):
        self.bind()
        self.p["sources"]["S3"]["text"] = " ".join(f"Output at {i} rose." for i in range(8))
        frames, _ = self.bind(*(row(f"Output at {i} rose") for i in range(8)))
        self.assertEqual(len(frames), 8)
        self.p["cards"] = []
        self.assertEqual(self.bind(row("Output at 2 rose"))[1]["row_rejections"], {"off_path": 1})
        self.p["sources"] = {}
        self.bind()

    def test_malformed_response_rejects_even_valid_siblings(self):
        valid = row("output rose", field("time", "At dusk"))
        bad_rows = [
            None, [], {}, dict(row(), u="U8"), dict(row(), extra="answer"), {"anchor": row()["anchor"]},
            dict(row(), anchor={"s": "S3", "q": 1}), dict(row(), anchor=None),
            dict(row(), fields={}), dict(row(), fields=[False]),
            dict(row(), fields=[field("opinion", "x")]),
            dict(row(), fields=[dict(field("time", "At dusk"), extra="x")]),
            dict(row(), fields=[field("time", "At dusk")] * 13),
        ]
        replies = [None, "", [], {}, {"rows": None}, {"rows": {}}, {"rows": [valid] * 9},
                   {"rows": [valid], "answer": "extra"}]
        replies.extend({"rows": [valid, bad]} for bad in bad_rows)
        for value in replies:
            with self.subTest(value=value):
                before = deepcopy((self.p, value))
                out, audit = rf.apply(self.p, value)
                self.assertIs(out, self.p)
                self.assertEqual(before, (self.p, value))
                self.assertTrue(audit["malformed"])
                self.assertEqual(audit["trace"], [])
                self.assertEqual((audit["rows_out"], audit["fields_out"]), (0, 0))
                self.assertEqual(audit["rows_in"], sum(audit["row_rejections"].values()))
                self.assertEqual(audit["fields_in"], sum(audit["field_rejections"].values()))
                self.assertEqual(json.loads(wc.line(audit)), audit)


if __name__ == "__main__":
    unittest.main()
