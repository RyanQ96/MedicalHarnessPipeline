"""S55 CPU controls. Fictional parcel sorters, no models or admission decisions."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from medharness import _writer_contract as wc, comparison_completion as cc, full_writer

from . import completion_patch as cp, completion_witness as cw


OLD = "The sorter flagged 8 faults versus 5 for the belt."
NEW = "At hour 4, the sorter flagged 8 distinct parcels versus 5 for the belt."
QUOTE = "At hour 4, counts were of distinct parcels"
SOURCE = f"📦 Dépôt\n{QUOTE}, even after repeated alerts. The sorter flagged 8 and the belt 5."
DETAIL = "Of 30 allocated bins, 18 were analyzed."
SORTER = (["U1"], OLD)
SHED = (["U3"], "The shed stored crates.")
TITLE = "Parcel log"
KEYS = {"status", "rows", "prior_complete_sha256", "prior_complete_bytes", "frozen_sha256",
        "witness_sha256", "witness_bytes", "changed", "rejected", "actions"}


def native(payload, first, **options):
    return wc.wire("write", *cc.request(payload["question"], payload["sources"], first, **options))


def pin(payload, first):
    return sha256(native(payload, first, explicit=True)).hexdigest()


def inputs(*cases, source=SOURCE, detail=DETAIL):
    def excerpt(text, view="abstract", record="Depot", title=TITLE):
        return dict(record_id=record, title=title, year=2041, view=view,
                    section="Sorting notes", text=text)

    sources = dict(S1=excerpt(source, "fulltext"), S2=excerpt(detail),
                   S3=excerpt("The next run used a brass tray."),
                   S4=excerpt("The shed stored 42 crates.", record="Barn", title="Inventory"),
                   S5=excerpt(TITLE, "title"))
    paths = [["S2", "S1"], ["S1", "S3"], ["S4"], ["S5"]]
    cards = [dict(id=f"U{i}", text="Concealed lead.", source_ids=path)
             for i, path in enumerate(paths, 1)]
    payload = dict(question="Which device flagged more parcels?", cards=cards, sources=sources)
    cases = cases or (SORTER,)
    uses = [path.copy() for path, _ in cases]
    first = full_writer.expand(payload, dict(sentences=[
        dict(uses=path, text=text) for path, text in cases]))
    return payload, uses, first, pin(payload, first)


def edit(witness=QUOTE, text=NEW):
    return dict(witness=witness, text=text)


class String(str):
    pass


class CompletionWitness(unittest.TestCase):
    def closed(self, args, status="invalid_input"):
        offer, audit = cw.prepare(*args)
        self.assertIsNone(offer)
        self.assertEqual(set(audit), KEYS)
        self.assertEqual(audit["status"], status)
        for key in ("changed", "rejected", "actions"):
            self.assertEqual(audit[key], [])
        with self.assertRaises(ValueError):
            cw.apply(*args, dict(sentence1=edit()))

    def rejected(self, field, reason, args=None):
        args = args or inputs()
        rows, audit = cw.apply(*args, dict(sentence1=field))
        self.assertEqual(rows, args[2])
        self.assertEqual(audit["status"], "unchanged")
        self.assertEqual(audit["changed"], [])
        self.assertEqual(audit["rejected"], [1])
        self.assertEqual(audit["actions"], [dict(index=1, reason=reason)])

    def test_wire_is_native_except_output_instructions_and_schema(self):
        args = inputs((["U2", "U1"], OLD), *([SORTER] * 9))
        p, uses, first, digest = args
        self.assertEqual(first[0]["source_ids"], ["S1", "S3", "S2"])
        saved = deepcopy(args)
        old = native(p, first, explicit=True)
        with patch.object(wc, "wire", wraps=wc.wire) as wire:
            triple, audit = cw.prepare(*args)
        self.assertEqual([call.args[0] for call in wire.call_args_list], ["write", "write"])
        self.assertEqual(wire.call_args_list[0].args[1:], cc.request(
            p["question"], p["sources"], first, explicit=True))
        system, data, schema = triple
        raw = wc.wire("write", *triple)
        self.assertEqual(system, cc.PRESERVE_EXPLICIT.replace(cp._NATIVE_OUTPUT, cw._OUTPUT))
        self.assertNotIn(cp._NATIVE_OUTPUT, system)
        for term in ("outcome definition", "unit counted", "allocation", "nominal",
                     "reference", "FIRST", "verbatim", "incidental"):
            self.assertIn(term, system)
        self.assertEqual(list(data), ["question", "positions"])
        control, offer = json.loads(old), json.loads(raw)
        self.assertEqual(offer["model"], wc.QWEN)
        self.assertEqual(offer["max_tokens"], wc.CAP["write"])
        self.assertEqual(offer["messages"][1], control["messages"][1])
        control["messages"][0]["content"] = system
        control["response_format"]["json_schema"]["schema"] = schema
        self.assertEqual(offer, control)
        for hidden in ("Concealed lead", "42 crates", digest):
            self.assertNotIn(hidden, raw.decode())
        keys = [f"sentence{i}" for i in range(1, 11)]
        self.assertEqual(schema["required"], keys)
        self.assertEqual(list(schema["properties"]), keys)
        self.assertFalse(schema["additionalProperties"])
        for spec in schema["properties"].values():
            self.assertEqual(list(spec["properties"]), ["witness", "text"])
            self.assertEqual(spec, wc.obj(witness=dict(type="string", maxLength=180),
                                         text=dict(type="string", maxLength=650)))
        self.assertEqual(audit, dict(status="ready", rows=10, prior_complete_sha256=digest,
                                     prior_complete_bytes=len(old), witness_bytes=len(raw),
                                     witness_sha256=sha256(raw).hexdigest(),
                                     frozen_sha256=sha256(wc.line([p, uses, first]).encode()).hexdigest(),
                                     changed=[], rejected=[], actions=[]))
        reply = {key: edit() if key == "sentence10" else edit("", "") for key in reversed(keys)}
        rows, log = cw.apply(*args, reply)
        self.assertEqual(log["changed"], [10])
        self.assertEqual(rows[:-1], first[:-1])
        self.assertEqual(rows[-1]["text"], NEW)
        self.assertEqual(args, saved)

    def test_pin_precedes_new_wire_and_covers_native_input(self):
        p, uses, first, digest = inputs()
        _, audit = cw.prepare(p, uses, first, digest)
        for bad in (digest.upper(), digest + " ", audit["witness_sha256"],
                    sha256(native(p, first)).hexdigest(),
                    sha256(native(p, first, preserve=True)).hexdigest()):
            with patch.object(wc, "wire", wraps=wc.wire) as wire:
                self.closed((p, uses, first, bad), "pin_mismatch")
                self.assertEqual([c.args[1] for c in wire.call_args_list], [cc.PRESERVE_EXPLICIT] * 2)
        for bad in (String(digest), None, digest.encode()):
            self.closed((p, uses, first, bad))
        p["sources"]["S1"]["section"] += " "
        self.closed((p, uses, first, digest), "pin_mismatch")
        with patch.object(cp, "_NATIVE_OUTPUT", "absent"):
            self.closed(inputs())

    def test_projection_replay_and_frozen_hash_include_unused_inventory(self):
        p, uses, first, digest = args = inputs()
        for bad in ([], tuple(uses), [["U1", "U1"]], [["U1", "U2", "U3"]], [["U4"]], [[1]]):
            self.closed((p, bad, first, digest))
        self.closed((p, uses * 11, first * 11, digest))
        for ids in (["S1", "S2"], ["S2"], ["S2", "S1", "S4"]):
            drift = [dict(first[0], source_ids=ids)]
            self.closed((p, uses, drift, pin(p, drift)))
        for bad in ([], tuple(first), [dict(first[0], extra=True)], [dict(first[0], text="\udfff")]):
            self.closed((p, uses, bad, digest))
        self.closed((dict(p, other=0), uses, first, digest))
        offer, original = cw.prepare(*args)
        p["cards"][2]["text"] = "Different unused lead."
        same, fresh = cw.prepare(*args)
        self.assertEqual(same, offer)
        self.assertNotEqual(fresh["frozen_sha256"], original["frozen_sha256"])
        p["sources"]["S4"]["year"] = True
        self.closed(args)

    def test_budget_stops_whole_offer_without_truncation(self):
        self.closed(inputs(SORTER, SHED, source="λ" * 16000), "over_budget")

    def test_outer_drift_and_duplicate_raw_keys_are_fatal(self):
        args = inputs(SORTER, SHED)
        good = dict(sentence1=edit(), sentence2=edit("", ""))
        raw = json.dumps(good)
        expected = cw.apply(*args, good)
        self.assertEqual(expected[1]["changed"], [1])
        for value in (raw, raw.encode()):
            self.assertEqual(cw.apply(*args, value), expected)
        for bad in (None, [], {}, {1: edit(), 2: edit()}, dict(sentence1=edit()),
                    dict(good, sentence3=edit()), {String("sentence1"): edit(), "sentence2": {}},
                    raw[:-1], raw + raw, b"\xff", "null", raw[:-1] + ',"sentence2":{}}',
                    raw.replace('"text":', '"te\\u0078t":"hidden","text":', 1),
                    raw.replace('"witness":', '"witness":"","witness":', 1),
                    raw.replace('"sentence2":', '"sentence2":NaN,"other":'),
                    raw.replace('"sentence2": {', '"sentence2": {"bad":{"x":1,"x":2},')):
            with self.assertRaises(ValueError) as error:
                cw.apply(*args, bad)
            self.assertNotIn("hidden", str(error.exception))

    def test_exact_original_offsets_digests_and_audit_allowlist(self):
        witness = 'Dépot “mélange”\n  (A+B) \\ tray'
        source = f"🧺📦 {witness} held 8 parcels versus 5."
        args = inputs(source=source)
        text = "The tray held 8 parcels versus 5."
        _, ready = cw.prepare(*args)
        rows, audit = cw.apply(*args, dict(sentence1=edit(witness, text)))
        self.assertEqual(rows, [dict(text=text, source_ids=["S2", "S1"])])
        start = source.index(witness)
        self.assertEqual(start, 3)
        location = dict(source_id="S1", start=start, end=start + len(witness),
                        sha256=sha256(witness.encode()).hexdigest())
        action = dict(index=1, reason="applied", witness=location,
                      sentence_sha256=sha256(text.encode()).hexdigest())
        self.assertEqual(audit, dict(ready, status="changed", changed=[1], actions=[action]))
        for wrong in (witness.lower(), witness.replace("é", "e\u0301"), witness.replace("  ", " "),
                      witness.replace("“", '"'), witness.replace("\n", " "), "  " + witness):
            self.rejected(edit(wrong, text), "missing", args)

    def test_only_assigned_original_text_can_witness(self):
        args = inputs()
        for wrong in ("brass tray", "shed stored", "flagged 8 faults", TITLE, "Sorting notes",
                      "Which device", "Concealed lead", "analyzed. 📦 Dépôt", "At hour distinct parcels"):
            self.rejected(edit(wrong), "missing", args)
        self.rejected(edit(TITLE), "missing", inputs((["U1", "U4"], OLD)))
        # S4 belongs to the other position. Its valid witness cannot repair position 1.
        shed = edit("stored 42 crates", "The shed stored 42 crates.")
        rows, audit = cw.apply(*inputs(SORTER, SHED), dict(sentence1=shed, sentence2=shed))
        self.assertEqual([row["text"] for row in rows], [OLD, shed["text"]])
        self.assertEqual(audit["rejected"], [1])
        self.assertEqual(audit["actions"][1]["witness"]["source_id"], "S4")

    def test_ambiguity_counts_overlaps_and_only_assigned_excerpts(self):
        self.rejected(edit(), "ambiguous", inputs(source=SOURCE + " " + QUOTE))
        self.rejected(edit(), "ambiguous", inputs(detail=QUOTE))
        self.rejected(edit("red red"), "ambiguous", inputs(source=SOURCE + " red red red"))
        # Identical text at unassigned S4 does not make S1 ambiguous.
        args = inputs((["U1"], SHED[1]), source="The shed stored 42 crates.")
        field = edit("stored 42 crates", "The shed stored 42 crates.")
        _, audit = cw.apply(*args, dict(sentence1=field))
        self.assertEqual(audit["changed"], [1])

    def test_length_limits_and_two_lexical_words(self):
        witness = "é " + "λ" * 178
        text = " held 8 and 5.".rjust(650, "A")
        args = inputs(source=f"{witness}. 8 and 5.")
        rows, audit = cw.apply(*args, dict(sentence1=edit(witness, text)))
        self.assertEqual(audit["changed"], [1])
        self.assertEqual(len(rows[0]["text"]), 650)
        self.rejected(edit(witness + ".", text), "witness", args)
        self.rejected(edit(witness, "A" + text), "length", args)
        for bad in ("📦 Dépôt", "hour 4", " ", "42 42", "----", "only _ 5"):
            self.rejected(edit(bad), "witness")

    def test_malformed_fields_do_not_leak_or_block_neighbors(self):
        marker = "HIDDEN_DECOY"
        args = inputs(SORTER, SORTER, SORTER, SHED)
        for bad in (None, 1, [], "wrong", {}, dict(witness=QUOTE), dict(text=NEW),
                    edit(String(QUOTE)), edit(QUOTE, String(NEW)), edit(False), edit(QUOTE, None),
                    edit([marker]), edit(QUOTE, {}), dict(edit(), extra=marker),
                    {String("witness"): QUOTE, "text": NEW}):
            self.rejected(bad, "field")
        for bad in (edit("", NEW), edit(QUOTE, "")):
            self.rejected(bad, "incomplete")
        reply = dict(sentence1=edit(), sentence2=edit(QUOTE, marker + " S1."),
                     sentence3=edit(marker + " hidden text"), sentence4=edit("", ""))
        saved = deepcopy((args, reply))
        rows, audit = cw.apply(*args, reply)
        self.assertEqual([r["text"] for r in rows], [NEW, OLD, OLD, SHED[1]])
        self.assertEqual(audit["changed"], [1])
        self.assertEqual(audit["rejected"], [2, 3])
        self.assertEqual(audit["actions"][1:], [dict(index=2, reason="identifier"),
                                                dict(index=3, reason="missing"),
                                                dict(index=4, reason="unchanged")])
        for secret in (marker, OLD, NEW, QUOTE, SOURCE, args[0]["question"], "crates",
                       sha256(reply["sentence2"]["text"].encode()).hexdigest()):
            self.assertNotIn(secret, wc.line(audit))
        self.assertEqual((args, reply), saved)

    def test_exact_retention_on_empty_no_op_and_rejection(self):
        dirty = (["U1"], "  Rattled.\n  Stopped. ")
        args = inputs(dirty, SORTER, SORTER, dirty)
        with patch.object(wc, "admit", side_effect=AssertionError("caller only")):
            rows, audit = cw.apply(*args, dict(
                sentence1=edit("", ""), sentence2=edit(QUOTE, OLD),
                sentence3=edit(QUOTE, OLD.upper().replace(" ", "  ")), sentence4=edit("", NEW)))
        self.assertEqual(rows, args[2])
        self.assertEqual(audit["status"], "unchanged")
        self.assertEqual(audit["rejected"], [4])
        self.assertEqual([a["reason"] for a in audit["actions"]],
                         ["unchanged", "no_op", "no_op", "incomplete"])
        self.assertTrue(all(set(a) == {"index", "reason"} for a in audit["actions"]))

    def test_reuses_complete_sentence_checks(self):
        with patch.object(cp, "_sentence_error", wraps=cp._sentence_error) as check:
            cw.apply(*inputs(), dict(sentence1=edit()))
            check.assert_called_once()
        for text in (NEW[:-1], NEW + " Another.", NEW + " more.", NEW + "!", " " + NEW,
                     NEW[:-1] + " .", "Line\n" + NEW, "\udfff" + NEW):
            self.rejected(edit(QUOTE, text), "format")
        for label in ("Answer: ", "Ｓ１ ", "[4] ", "X99 ", "Draft — ", "<think> "):
            self.rejected(edit(QUOTE, label + NEW), "identifier")
        self.rejected(edit(QUOTE, NEW.replace("8", "5")), "lost_number")
        self.rejected(edit(QUOTE, NEW.replace("hour 4", "hour 99")), "static")

    def test_parentheses_check_prefix_balance_and_adjacent_duplicates(self):
        for bad in ("(hour 4", "hour 4)", ")hour 4(", "((hour 4))", "( (hour 4) alone)",
                    "(time (hour 4) )", "（（hour 4））"):
            self.rejected(edit(QUOTE, NEW.replace("hour 4", bad)), "parentheses")
        good = NEW.replace("hour 4", "the nominal time (hour 4)")
        args = inputs((["U1"], OLD.replace("faults", "(faults")))
        rows, audit = cw.apply(*args, dict(sentence1=edit(QUOTE, good)))
        self.assertEqual(rows[0]["text"], good)
        self.assertEqual(audit["changed"], [1])

    def test_local_number_elsewhere_or_in_metadata_is_insufficient(self):
        for value in ("4", "18", "2041"):
            self.rejected(edit("distinct parcels", NEW.replace("hour 4", "hour " + value)),
                          "unwitnessed_number")
        self.rejected(edit("Of 30 allocated bins", NEW.replace("hour 4", "hour 18")),
                      "unwitnessed_number")

    def test_clipped_number_cannot_borrow_a_separate_full_occurrence(self):
        for larger, witness in (("42", "fixed at 4"), ("14", "4 hours elapsed"),
                                ("4.25", "fixed at 4"), ("0.4", "4 hours elapsed"),
                                ("4,000", "fixed at 4"), ("20,004", "004 hours elapsed"),
                                ("４２", "fixed at ４"), ("4·5%", "fixed at 4"),
                                ("4e-6", "fixed at 4"), ("9e-4", "4 hours elapsed")):
            with self.subTest(larger=larger):
                number = "004" if "004" in larger else "4"
                source = f"Speed fixed at {larger} hours elapsed. Elsewhere {number} of 8 versus 5."
                args = inputs(source=source)
                text = NEW.replace("hour 4", "hour " + number)
                self.assertEqual(wc.issues(dict(args[2][0], text=text), args[0]["sources"]), [])
                self.rejected(edit(witness, text), "unwitnessed_number", args)

    def test_supported_new_numbers_and_preserved_numeric_groups(self):
        for witness, value in (("at hour 4", "4"), ("at hour ４.０", "4"),
                               ("at hour 1,200.50", "1200.5"), ("by 2·5% overall", "2.5%"),
                               ("by 1e-4 overall", "1e-4")):
            args = inputs(source=f"🔧 ℓﬂ {witness}, the sorter flagged 8 versus 5.")
            text = NEW.replace("hour 4", "the check (" + value + ")")
            rows, audit = cw.apply(*args, dict(sentence1=edit(witness, text)))
            self.assertEqual(rows[0]["text"], text)
            self.assertEqual(audit["changed"], [1])
        old = "The rate was １,２００.５０ per hour."
        args = inputs((["U1"], old), source="The rate at hour 4 was 1200.5 per hour.")
        new = "At hour 4, the rate was 1200.5 per hour."
        rows, _ = cw.apply(*args, dict(sentence1=edit("at hour 4", new)))
        self.assertEqual(rows[0]["text"], new)

    def test_mantissa_and_exponent_cannot_be_split_or_recombined(self):
        source = "At hour 4, the error was 1e-4, with 1 reset."
        old = "The error was 1e-4."
        new = "At hour 4, the error was 1."
        self.assertEqual(wc.numbers(old), wc.numbers(new))
        self.rejected(edit(source, new), "lost_number", inputs((["U1"], old), source=source))
        # The same digit groups occur in this shorter quote as separate numbers.
        source = "The clock showed 4 with 1 reset. The error was 1e-4."
        self.rejected(edit("showed 4 with 1 reset", old), "unwitnessed_number",
                      inputs((["U1"], "An error appeared."), source=source))

    def test_requests_results_and_audits_are_detached(self):
        args = inputs(SORTER, SORTER)
        saved = deepcopy(args)
        triple, log = cw.prepare(*args)
        expected = deepcopy((triple, log))
        triple[1]["positions"][0]["excerpts"][1]["text"] = "changed"
        self.assertEqual(triple[1]["positions"][1]["excerpts"][1]["text"], SOURCE)
        triple[2]["properties"]["sentence1"]["required"].clear()
        self.assertTrue(triple[2]["properties"]["sentence2"]["required"])
        log["changed"].append(3)
        self.assertEqual(cw.prepare(*args), expected)
        reply = dict(sentence1=edit(), sentence2=edit("", ""))
        rows, audit = cw.apply(*args, reply)
        pristine = deepcopy((rows, audit))
        rows[0]["source_ids"].clear()
        rows[1]["source_ids"].reverse()
        audit["actions"][0]["witness"].clear()
        self.assertEqual(cw.apply(*args, reply), pristine)
        self.assertEqual(args, saved)

    def test_lexical_success_does_not_prove_a_qualifier_or_binding(self):
        # Neither the adjective nor interpreting allocation as analysis is justified.
        args = inputs(SORTER, SORTER)
        invented = NEW.replace("distinct", "waterproof")
        wrong = "Among 30 analyzed bins, the sorter flagged 8 faults versus 5 for the belt."
        rows, log = cw.apply(*args, dict(sentence1=edit(QUOTE, invented),
                                         sentence2=edit("Of 30 allocated bins", wrong)))
        self.assertEqual(log["changed"], [1, 2])
        self.assertEqual([r["text"] for r in rows], [invented, wrong])
        self.assertEqual([wc.issues(r, args[0]["sources"]) for r in rows], [[], []])
