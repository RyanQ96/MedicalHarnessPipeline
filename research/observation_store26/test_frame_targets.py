"""CPU-only checks. All excerpts, cards, rows and replies here are invented."""

from copy import deepcopy
from itertools import product
import json
import unittest

from medharness import _writer_contract as wc, full_writer
from . import _anchor_spans, frame_access, frame_targets as targets


def source(text, report="Mill", view="fulltext"):
    return dict(record_id=report, title="Log 48", year=2004, section="Run 42",
                view=view, text=text, vote="PRIVATE")


def writer(*sources, paths=None):
    raw = {f"S{i}": src for i, src in enumerate(sources, 1)}
    cards = [dict(id=f"U{i}", text="UNTRUSTED", source_ids=list(path))
             for i, path in enumerate(paths or [[s] for s in raw], 1)]
    return dict(question="How did the machines perform?", sources=raw, cards=cards, answer="CACHED")


def observation(anchor, s="S1", **fields):
    return dict(anchor=dict(s=s, q=anchor),
                fields=[dict(role=k, s=s, q=v) if isinstance(v, str) else dict(role=k, s=v[0], q=v[1])
                        for k, v in fields.items()])


def accepted(payload, *rows):
    out, audit = frame_access.apply(payload, dict(rows=list(rows)))
    assert audit["rows_out"] == len(rows) and not audit["field_rejections"], audit
    return out["result_frames"]


class FrameTargets(unittest.TestCase):
    def unchanged(self, p, f, value, status):
        out, audit = targets.apply(p, f, value)
        self.assertEqual(out, dict(p, result_frames=f))
        self.assertIs(out["result_frames"], f)
        self.assertEqual(audit["status"], status)
        self.assertEqual((audit["changed_rows"], audit["occurrences"], audit["trace"]), (0, 0, []))
        self.assertNotIn("INJECT", wc.line(audit))
        return audit

    def test_narrow_projection_and_original_writer(self):
        p = writer(source("Output improved by 6%."),
                   source("At noon, two belts ran at 35 rpm.", view="abstract"),
                   source("Auxiliary speed was 17 rpm."), source("Spare fell 7%.", "Shed"),
                   paths=[["S1", "S2"], ["S2", "S1"], ["S1", "S2", "S3"], ["S4"]])
        f = accepted(p, observation("Spare fell", "S4", estimate="7%"),
                     observation("Output improved", time=("S2", "At noon"), outcome="Output"))
        self.assertEqual(f["rows"][1]["via"], ["U1", "U2", "U3"])
        before = deepcopy((p, f))
        triple = targets.request(p, f)
        _, body, schema = triple
        raw = wc.wire("local", *triple)
        self.assertEqual(json.loads(raw)["max_tokens"], 3072)
        for hidden in ("UNTRUSTED", "PRIVATE", "CACHED", "U1", "U2", "U3", "S4", "Spare", "via"):
            self.assertNotIn(hidden, raw.decode())
        self.assertEqual(set(body), {"question", "rows", "sources"})
        self.assertEqual(body["question"], p["question"])
        self.assertEqual(set(body["sources"]), {"S1", "S2", "S3"})
        for s, src in body["sources"].items():
            self.assertEqual(src, {k: v for k, v in p["sources"][s].items() if k != "vote"})
        row = body["rows"]["R2"]
        self.assertEqual(row["paths"], [["S1", "S2"], ["S1", "S2", "S3"]])
        self.assertEqual(row["fields"], {k: v for k, v in f["rows"][1].items() if k != "via"})
        self.assertEqual(schema, wc.obj(R2=dict(type="string", enum=["abstain", "uncertain", "R2S1V1"])))
        row["fields"]["anchor"].clear()
        row["menu"]["R2S1V1"][0]["at"].clear()
        self.assertEqual(wc.wire("local", *targets.request(p, f)), raw)

        out, audit = targets.apply(p, f, {"R2": "R2S1V1"})
        self.assertEqual(set(out) - p.keys(), {"result_frames", "frame_targets"})
        for k in p:
            self.assertIs(out[k], p[k])
        self.assertIs(out["result_frames"], f)
        self.assertEqual(audit["trace"], [dict(row=2, s="S1", effects=[dict(at=[19, 21])])])
        self.assertEqual((audit["rows_in"], audit["missing"], audit["offered"]), (2, 1, 1))
        self.assertEqual((audit["changed_rows"], audit["occurrences"]), (1, 1))
        self.assertEqual(out["frame_targets"]["rows"], audit["trace"])
        self.assertIn("never evidence", out["frame_targets"]["guide"])
        audit["trace"].clear()
        self.assertTrue(out["frame_targets"]["rows"])
        for arm in ("A", "B"):
            self.assertEqual(wc.schema(out, arm), wc.schema(p, arm))
            req = json.loads(wc.wire("write", wc.WRITE, out, wc.schema(p, arm)))
            self.assertEqual(req["max_tokens"], 2048)
            self.assertEqual(req["messages"][0]["content"], wc.WRITE)
        for card in p["cards"]:
            draft = dict(sentences=[dict(uses=[card["id"]], text="A belt ran.")])
            self.assertEqual(full_writer.expand(p, draft), full_writer.expand(out, draft))
        self.assertEqual((p, f), before)
        self.assertIsNone(targets.request(out, f))
        self.assertIs(targets.apply(out, f, {})[0], out)

    def test_two_results_same_line_same_value_wrong_occurrence(self):
        for join in ("; ", " and ", ", ", " while ", ". "):
            text = "North gained 4%" + join + "South lost 4%."
            p = writer(source(text))
            f = accepted(p, observation("North gained"), observation("South lost"))
            rows = targets.request(p, f)[1]["rows"]
            self.assertEqual(list(rows["R1"]["menu"]), ["R1S1V1"])
            self.assertEqual(list(rows["R2"]["menu"]), ["R2S1V2"])
            self.unchanged(p, f, dict(R1="R1S1V2", R2="R2S1V1"), "malformed")
            out, audit = targets.apply(p, f, dict(R2="R2S1V2", R1="R1S1V1"))
            self.assertEqual(audit["changed_rows"], 2)
            starts = [r["effects"][0]["at"][0] for r in out["frame_targets"]["rows"]]
            self.assertEqual(starts, [text.index("4%"), text.rindex("4%")])

    def test_alternatives_and_preexisting_statistic(self):
        text = "Yield rose 5% (p=.04) unadjusted, 5% (p=.02) adjusted."
        p = writer(source(text))
        f = accepted(p, observation("Yield rose", analysis=" adjusted"))
        rows = targets.request(p, f)[1]["rows"]
        self.assertEqual(list(rows["R1"]["menu"]), ["R1S1V1", "R1S1V2"])
        out, audit = targets.apply(p, f, dict(R1="R1S1V2"))
        effect = out["frame_targets"]["rows"][0]["effects"][0]
        self.assertEqual(effect["at"][0], text.rindex("5%"))
        self.assertEqual(text[slice(*effect["adjacent"]["p"])], "p=.02")
        self.assertNotIn("5%", wc.line(audit))
        self.unchanged(p, f, dict(R1="R1S1V1+2"), "malformed")
        f = accepted(p, observation("Yield rose", statistic="p=.02"))
        self.assertEqual(list(targets.request(p, f)[1]["rows"]["R1"]["menu"]), ["R1S1V2"])
        f = accepted(p, observation("Yield rose 5%", statistic="p=.02"))
        self.assertIsNone(targets.request(p, f))

    def test_pair_atomic_automatic_offsets_and_no_splicing(self):
        text = "⚙ Yield −2.5% (95% CI −3 to −2; p=.03) vs. +4.0% (p=.05)."
        p = writer(source(text))
        f = accepted(p, observation("Yield"))
        pick = dict(R1="R1S1V1+2")
        out, audit = targets.apply(p, f, pick)
        self.assertEqual((audit["changed_rows"], audit["occurrences"]), (1, 2))
        items = out["frame_targets"]["rows"][0]["effects"]
        self.assertEqual(items, [dict(at=list(v.at), adjacent={k: [a, b] for k, a, b in v.adjacent})
                                 for v in _anchor_spans.occurrences(text)])
        self.assertEqual([text[slice(*item["at"])] for item in items], ["−2.5%", "+4.0%"])
        for invalid in ("R1S1V2+1", "R1S1V1+1", "R1S1V1+3", ["R1S1V1", "R1S1V2"],
                        dict(at=[0, 4], adjacent={"p": [3, 5]})):
            self.unchanged(p, f, dict(R1=invalid), "malformed")
        self.unchanged(p, f, dict(pick, p="INJECT"), "malformed")
        p = writer(source("Rate was 7% with noise (p=.06)."))
        f = accepted(p, observation("Rate was"))
        self.assertNotIn("adjacent", targets.apply(p, f, dict(R1="R1S1V1"))[1]["trace"][0]["effects"][0])

    def test_explicit_pair_forms_only(self):
        for body, roles, pair in [
            ("Gold 6% vs Blue 8%", {}, True),
            ("Gold 6% vs Dark Blue 8%", dict(intervention="Dark Blue", comparator="Gold"), True),
            ("Gold and Blue had 6% and 8%, respectively", {}, True),
            ("6% and a separate loss of 8%", {}, False),
            ("6% or 8%", {}, False),
            ("6% and 8%", {}, False),
        ]:
            p = writer(source("Output: " + body + "."))
            f = accepted(p, observation("Output", **roles))
            menu = targets.request(p, f)[1]["rows"]["R1"]["menu"]
            self.assertEqual("R1S1V1+2" in menu, pair)
            if pair:
                self.assertEqual([x["text"] for x in menu["R1S1V1+2"]], ["6%", "8%"])

    def test_ambiguous_reuse_drops_whole_links_keeps_unrelated_s(self):
        p = writer(source("Output 4% versus 8%."), source("Output 4% versus 8%.", "Shed"))
        f = accepted(p, observation("Output"), observation("Output"), observation("Output", "S2"))
        self.unchanged(p, f, dict(R1="R2S1V1", R2="R1S1V2", R3="abstain"), "malformed")
        for a, b in product(("1", "2", "1+2"), repeat=2):
            value = dict(R1="R1S1V" + a, R2="R2S1V" + b, R3="R3S2V1")
            out, audit = targets.apply(p, f, value)
            conflict = bool(set(a.split("+")) & set(b.split("+")))
            self.assertEqual(audit["conflicts"], 2 if conflict else 0)
            self.assertEqual(audit["changed_rows"], 1 if conflict else 3)
            self.assertEqual([x["row"] for x in out["frame_targets"]["rows"]],
                             [3] if conflict else [1, 2, 3])
        self.unchanged(p, f, dict(R1="R1S1V1", R2="R2S1V1", R3="uncertain"), "no_change")

    def test_exact_enums_aliases_and_abstention(self):
        p = writer(source("Output 4%."), source("Output 4%."))
        f = accepted(p, observation("Output"), observation("Output", "S2"))
        for bad in (None, True, 1, [], {}, "R1S2V1", "R2S2V1", "R1S1V01", "INJECT", "R1S1V1 "):
            self.unchanged(p, f, dict(R1=bad, R2="R2S2V1"), "malformed")
        for bad in (None, [], {}, dict(R1="abstain"), dict(R1="abstain", R2="abstain", R3="INJECT")):
            self.unchanged(p, f, bad, "malformed")
        audit = self.unchanged(p, f, dict(R1="abstain", R2="uncertain"), "no_change")
        self.assertEqual((audit["abstained"], audit["uncertain"]), (1, 1))
        flagged = dict(p, result_frames=f)
        self.assertIs(targets.apply(flagged, f, None)[0], flagged)
        one = targets.apply(p, f, dict(R1="uncertain", R2="R2S2V1"))
        self.assertEqual(one[1]["changed_rows"], 1)
        self.assertEqual(one, targets.apply(p, f, dict(R2="R2S2V1", R1="uncertain")))

    def test_units_time_and_clipping(self):
        text = "At 3 min power fell −2.50 kWh, at 6 days speed reached 7 m/s."
        p = writer(source(text))
        f = accepted(p, observation("power fell", time="At 3 min"), observation("speed reached"))
        menu = targets.request(p, f)[1]["rows"]
        for row, expected in (("R1", "−2.50 kWh"), ("R2", "7 m/s")):
            for items in menu[row]["menu"].values():
                item, = items
                self.assertEqual(item["text"], expected)
                self.assertEqual(text[item["at"][0]:item["unit"][1]], expected)
        p = writer(source("Mean duration was 5 days versus 8 days."))
        f = accepted(p, observation("Mean duration"))
        self.assertIn("R1S1V1+2", targets.request(p, f)[1]["rows"]["R1"]["menu"])
        for fragment in ("at 8 days", "at 5 min", "1 234 W", "n=31", "±5.8", "at week 3", "in 2004",
                         "9kg", "p=.03", "95% CI 2 to 4", "unchanged"):
            p = writer(source("Power " + fragment + "."), source("Rate 9%."), paths=[["S1", "S2"]])
            f = accepted(p, observation("Power"))
            self.assertIsNone(targets.request(p, f), fragment)
            self.unchanged(p, f, dict(R1="R1S2V1"), "no_opportunity")

    def test_no_retry_filled_rows_or_reserved_occurrence(self):
        p = writer(source("Yield increased 5%."))
        self.assertIsNone(targets.request(p, None))
        self.assertIs(targets.apply(p, None, None)[0], p)
        full = observation("Yield increased", estimate="5%")
        for rows in ((full,), (full, observation("Yield"))):
            f = accepted(p, *rows)
            self.assertIsNone(targets.request(p, f))
            self.unchanged(p, f, dict(R1="R1S1V1"), "no_opportunity")

    def test_bare_quantity_and_unavailable_anchor(self):
        p = writer(source("Power fell −3.25 W and torque rose 9%."))
        f = accepted(p, observation("−3.25 W"))
        self.assertIsNone(targets.request(p, f))
        self.unchanged(p, f, dict(R1="R1S1V1"), "no_opportunity")
        p = writer(source("Power was constant."), source("Speed reached 8 m/s."),
                   paths=[["S1", "S2"]])
        f = accepted(p, observation("Power was constant"), observation("Speed reached", "S2"))
        self.assertEqual(targets.request(p, f)[2]["required"], ["R2"])
        self.unchanged(p, f, dict(R1="R1S2V1", R2="uncertain"), "malformed")

    def test_bad_frames_and_paths(self):
        p = writer(source("Rate dropped −3.25 W."), source("Extra notes."),
                   paths=[["S1", "S2"], ["S1", "S2"]])
        f = accepted(p, observation("Rate dropped"))
        for edit in (dict(anchor=["S1", "3.25"]), dict(anchor=["S1", "−3.25"]),
                     dict(anchor=["S1", "Run 42"]), dict(anchor=["S1", "Log 48"]),
                     dict(anchor=["S2", "Rate dropped"]), dict(estimate=None), dict(via=["U1"]),
                     dict(via=["U2", "U1"]), dict(via=["U1", "U1"]), dict(extra=["S1", "Rate"])):
            broken = dict(f, rows=[dict(f["rows"][0], **edit)])
            self.assertIsNone(targets.request(p, broken))
            self.assertIs(targets.apply(p, broken, {})[0], p)
        for edit in (lambda d: d["cards"][1].update(id="U1"),
                     lambda d: d["cards"][0].update(source_ids=["S1", "S1"]),
                     lambda d: d["sources"]["S2"].update(record_id="Shed"),
                     lambda d: d["sources"]["S1"].update(section=dict(answer="INJECT")),
                     lambda d: d["sources"]["S1"].update(view="title"),
                     lambda d: d["sources"]["S1"].update(text="Rate dropped 5%. Rate dropped 7%.")):
            broken = deepcopy(p)
            edit(broken)
            self.assertIsNone(targets.request(broken, f))
            self.assertEqual(targets.apply(broken, f, {})[1]["status"], "invalid_input")

    def test_eight_original_rows_and_wire_capacity(self):
        p = writer(*(source(f"Output gained {i}%.") for i in range(1, 9)))
        f = accepted(p, *(observation("Output gained", s) for s in p["sources"]))
        schema = targets.request(p, f)[2]
        self.assertEqual(len(schema["required"]), 8)
        self.assertIsNone(targets.request(p, dict(f, rows=f["rows"] + f["rows"][:1])))
        picks = {k: spec["enum"][-1] for k, spec in schema["properties"].items()}
        out, audit = targets.apply(p, f, picks)
        self.assertEqual(audit["changed_rows"], 8)
        # Pad a card invisible to the local pass so a single link just fits W1.
        out["frame_targets"]["rows"] = out["frame_targets"]["rows"][:1]
        raw = wc.wire("write", wc.WRITE, out, wc.schema(p, "B"))
        p["cards"][0]["text"] += "x" * (32768 - 1024 - 2048 - len(raw))
        self.assertIsNotNone(targets.request(p, f))
        self.unchanged(p, f, picks, "capacity")
        p["cards"][0]["text"] += "x"
        self.assertIsNone(targets.request(p, f))
        p = writer(source("Load " + " ".join(["7%"] * 500)))
        f = accepted(p, observation("Load"))
        self.assertIsNone(targets.request(p, f))
        self.unchanged(p, f, {}, "capacity")


if __name__ == "__main__":
    unittest.main()
