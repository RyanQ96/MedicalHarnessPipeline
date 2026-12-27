"""Offline S62 contract tests with fictional ferry logs only."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from medharness import study_binding
from . import source_rebuild as rebuild


_TITLE = "Northwind ferry study"
_FLEET = "The fleet included 48 ferries."
_SHIFT = "  The adjusted analysis covered night runs only. "
_FIRST = "With fins versus without, delay fell by 8·5 versus 3 minutes (difference 5·5, 95% CI 4 to 7)"
_LINE = _FIRST + ". In daylight, unadjusted delay fell by 12 versus 6 minutes."
_CLAIM = ("In the adjusted night analysis of 48 ferries, delay fell by 8.5 minutes with fins "
          "and 3 minutes without (difference 5.5, 95% CI 4 to 7).")
_REPLY = dict(anchor=_FIRST, claim=_CLAIM)
_FAILED = "The delay fell by 99 minutes."
_IDS = ["bay#t", "bay#a1", "bay#a2", "bay#a3", "bay#a4"]


def _case(text=_FAILED, line=_LINE, result=(4,), context=(3, 2)):
    texts = [_TITLE, _FLEET, _SHIFT, line, "A separate dock handled 81 launches."]
    spans = {sid: dict(key="bay", id=sid, view="title" if sid == "bay#t" else "abstract", text=t)
             for sid, t in zip(_IDS, texts)}
    finding = dict(text=text, result=list(result), context=list(context))
    fields = dict(name="Northwind", identity=1, population=2, conditions=3, findings=[finding])
    node = study_binding.graph(list(spans.values()), fields)
    return node, node["findings"][0], spans


class SourceRebuildTest(unittest.TestCase):
    def skipped(self, args):
        request, audit = rebuild.prepare(*args)
        self.assertIsNone(request)
        self.assertEqual(audit["status"], "skipped")
        self.assertEqual(rebuild.apply(*args, _REPLY), (None, None, audit))

    def abstained(self, args, reply):
        request, proposal, audit = rebuild.apply(*args, reply)
        self.assertIsNone(request)
        self.assertIsNone(proposal)
        self.assertEqual(audit["status"], "abstained")
        self.assertNotIn("claim_sha256", audit)
        return audit["reason"]

    def test_failed_prose_is_indistinguishable(self):
        a = _case()
        b = _case("A solar motor used 271 watts in port.")
        b[0].update(stage="study_map", usage={"note": "unrelated metadata"})
        request, audit = rebuild.prepare(*a)
        self.assertEqual((request, audit), rebuild.prepare(*b))
        _, data, schema, limit = request
        self.assertEqual(data, dict(result=_LINE, context=[_SHIFT, _FLEET]))
        self.assertEqual(limit, 1024)
        self.assertEqual(schema, dict(type="object", additionalProperties=False,
                                      properties=dict(anchor=dict(type="string"), claim=dict(type="string")),
                                      required=["anchor", "claim"]))
        for hidden in (_FAILED, b[1]["text"], "Northwind", "bay#", "unrelated metadata", "81 launches"):
            self.assertNotIn(hidden, json.dumps(request))
        raw = json.dumps([_LINE, _SHIFT, _FLEET], ensure_ascii=False, separators=(",", ":"))
        self.assertEqual(audit, dict(status="read_ready", reason="numeric_result",
                                     result_ids=["bay#a3"], context_ids=["bay#a2", "bay#a1"],
                                     source_sha256=sha256(raw.encode()).hexdigest()))
        self.assertEqual(rebuild.apply(*a, _REPLY), rebuild.apply(*b, _REPLY))

    def test_multi_estimate_native_handoff_no_mutation(self):
        args = _case()
        before = deepcopy((args, _REPLY))
        request, audit = rebuild.prepare(*args)
        check, prop, checked = rebuild.apply(*args, _REPLY)
        rs, cs, flags = study_binding.witness(*args)
        self.assertEqual(flags, ["number"])
        self.assertEqual(check, study_binding.check_request({}, _CLAIM, rs, cs))
        self.assertEqual(prop, dict(text=_CLAIM, spans=["bay#a3", "bay#a2", "bay#a1"]))
        self.assertEqual(checked, dict(audit, status="check_ready", reason="source_rebuild",
                                       claim_sha256=sha256(_CLAIM.encode()).hexdigest()))
        self.assertEqual(rebuild.apply(*args, dict(_REPLY, anchor=_LINE)), (check, prop, checked))
        request[1]["context"].clear()
        request[2]["required"].clear()
        check[2]["properties"].clear()
        prop["spans"].clear()
        audit["result_ids"].clear()
        self.assertEqual((args, _REPLY), before)
        fresh, audit = rebuild.prepare(*args)
        self.assertEqual(fresh[1]["context"], [_SHIFT, _FLEET])
        self.assertEqual(fresh[2]["required"], ["anchor", "claim"])
        self.assertEqual(audit["result_ids"], ["bay#a3"])
        self.assertTrue(study_binding.check_request({}, _CLAIM, rs, cs)[2]["properties"])

    def test_fresh_choice_is_not_tied_to_failed_endpoint(self):
        reply = dict(anchor="In daylight, unadjusted delay fell by 12 versus 6 minutes.",
                     claim="The unadjusted daylight analysis found delay reductions of 12 versus 6 minutes.")
        self.assertEqual(rebuild.apply(*_case(), reply)[2]["status"], "check_ready")

    def test_whole_line_anchor_and_contextualized_statement(self):
        line = "Delay fell by 3 minutes."
        args = _case(line=line)
        self.abstained(args, dict(anchor=line, claim=line))
        reply = dict(anchor=line, claim="During night runs of 48 ferries, delay fell by 3 minutes.")
        self.assertEqual(rebuild.apply(*args, reply)[2]["status"], "check_ready")

    def test_digest_tracks_only_ordered_raw_input(self):
        args = _case()
        before = rebuild.prepare(*args)
        args[2]["bay#a4"]["text"] = "The other dock was closed."
        self.assertEqual(before, rebuild.prepare(*args))
        args[2]["bay#a2"]["text"] = _SHIFT.strip()
        self.assertNotEqual(before[1]["source_sha256"], rebuild.prepare(*args)[1]["source_sha256"])

    def test_comparison_operators_and_native_length_boundaries(self):
        line = "Peak load was >= 0·8 tons and speed was < 6 knots."
        reply = dict(anchor=line, claim="The measured load was >= 0.8 tons and speed stayed < 6 knots.")
        self.assertEqual(rebuild.apply(*_case(line=line), reply)[2]["status"], "check_ready")
        self.abstained(_case(line=line), dict(reply, claim=reply["claim"].replace(">=", ">")))
        for length in (14, 15, 620, 621):
            claim = "Delay: 3 mins" + " " * (length - 14) + "."
            audit = rebuild.apply(*_case(), dict(_REPLY, claim=claim))[2]
            self.assertEqual(audit["status"], "check_ready" if 15 <= length <= 620 else "abstained")

    def test_exact_original_flags_and_valid_result_required(self):
        for args in (_case(_CLAIM), _case("MIRAGE study delay fell by 99 minutes."),
                     _case(line="Delay fell in both groups."), _case(line="RACK-70 passed inspection."),
                     _case(result=(4, 5)), _case(context=()), _case(line="5" * 1601)):
            with self.subTest(row=args[1]):
                self.skipped(args)

    def test_damaged_or_foreign_map(self):
        for damage in (lambda n, r, s: n.update(error="failed"),
                       lambda n, r, s: n["findings"].append(deepcopy(r)),
                       lambda n, r, s: r.update(bindings={}),
                       lambda n, r, s: r.update(result=["bay#t"]),
                       lambda n, r, s: r["context"].append("bay#a2"),
                       lambda n, r, s: r["context"].append("bay#a3"),
                       lambda n, r, s: s["bay#a1"].update(key="harbor"),
                       lambda n, r, s: s["bay#a3"].update(id="bay#a2"),
                       lambda n, r, s: s["bay#a3"].update(view="title"),
                       lambda n, r, s: s["bay#a2"].update(text=" "),
                       lambda n, r, s: s["bay#a2"].update(text=_FLEET),
                       lambda n, r, s: s.pop("bay#a1")):
            args = _case()
            damage(*args)
            self.skipped(args)
        self.skipped((None, None, None))

    def test_native_identity_attachment_must_be_stable(self):
        named = _case("In Northwind, delay fell by 99 minutes.")
        request, audit = rebuild.prepare(*named)
        self.assertEqual(request[1]["context"], [_SHIFT, _FLEET, _TITLE])
        self.assertEqual(audit["context_ids"][-1], "bay#t")
        with_name = dict(_REPLY, claim=_CLAIM.replace("adjusted", "adjusted Northwind"))
        self.assertEqual(rebuild.apply(*named, with_name)[2]["status"], "check_ready")
        self.assertEqual(self.abstained(named, _REPLY), "witness_drift")
        self.assertEqual(self.abstained(_case(), with_name), "witness_drift")
        self.abstained(_case(), dict(_REPLY, claim="In the GHOST study, " + _CLAIM))
        self.abstained(_case(), dict(_REPLY, claim="In the RACK-70 study, " + _CLAIM))

    def test_reordered_replaced_or_flagged_second_witness(self):
        args = _case()
        rs, cs, _ = original = study_binding.witness(*args)
        for changed in ((rs, cs[::-1], []), (rs, [cs[0], args[2]["bay#a4"]], []),
                        ([dict(rs[0], text=_FIRST)], cs, []), (rs, cs, ["number"])):
            with patch.object(study_binding, "witness", side_effect=[original, changed]):
                self.abstained(args, _REPLY)

    def test_malformed_and_empty(self):
        args = _case()
        self.assertEqual(self.abstained(args, dict(anchor="", claim="")), "empty_pair")
        for reply in (None, [], {}, _CLAIM, dict(claim=_CLAIM), dict(_REPLY, extra="hint"),
                      dict(_REPLY, anchor=False), dict(_REPLY, claim=3), dict(_REPLY, anchor=""),
                      dict(_REPLY, claim=""), dict(_REPLY, claim=_CLAIM + "\ud800")):
            self.abstained(args, reply)

    def test_anchor_must_be_literal_unique_and_quantitative(self):
        for anchor in (_FLEET, _FIRST.lower(), _FIRST.replace("·", "."), "delay fell by",
                       "8·5", "With fins versus without", _FIRST[:-2] + "8"):
            self.abstained(_case(), dict(_REPLY, anchor=anchor))
        self.abstained(_case(line=_LINE + " " + _FIRST), _REPLY)
        for full, excerpt in (("123", "23"), ("-23", "23"), ("23.5", "23"), ("<23", "23")):
            line = f"Shift: {full} minutes of delay. The backup had 23 stops."
            anchor = f"{excerpt} minutes of delay" if full != "23.5" else "Shift: 23"
            self.assertEqual(self.abstained(_case(line=line), dict(anchor=anchor, claim="Delay was 23 minutes.")),
                             "partial_figure")

    def test_claim_safety_and_bounds(self):
        for claim in (_LINE, _LINE.upper(), "8.5 minutes", "a" * 620 + " 3", _CLAIM + " [1]",
                      _CLAIM + " <ref>", _CLAIM + " {group}", _CLAIM + " ...", _CLAIM + " ___",
                      _CLAIM + " (3)", _CLAIM + " (ref. 3)", _CLAIM + " E3", _CLAIM + "\nSecond line."):
            self.abstained(_case(), dict(_REPLY, claim=claim))

    def test_stricter_than_full_line_guard(self):
        node, row, spans = args = _case()
        for claim in ("Delay fell by 8.5 and 12 minutes.", "Only 48 ferries were included.",
                      "Delay fell by 8.50 minutes.", "Delay fell by 8.5 minutes at pier81."):
            with self.subTest(claim=claim):
                self.assertEqual(study_binding.witness(node, dict(row, text=claim), spans)[2], [])
                self.abstained(args, dict(_REPLY, claim=claim))

    def test_number_sign_and_unit_vetoes(self):
        for claim in ("Delay fell by 8.5 and 82 minutes.", "Delay changed by -8.5 minutes.",
                      "Delay fell by 8.5% and 3 minutes.", "Delay fell by 8.5 minutes (95% CI 7 to 4)."):
            self.abstained(_case(), dict(_REPLY, claim=claim))


if __name__ == "__main__":
    unittest.main()
