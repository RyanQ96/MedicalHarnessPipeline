"""Fictional switch rigs only. All role decisions are hand-supplied controls."""

from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
import unittest
from unittest.mock import patch

from medharness import study_binding
from . import report_qualifier, role_adjudication as role


_RESULT = "the narrow switches carried 8 of 12 pulses after 6 hours with 2 resets."
_TEXT = "According to the 2073 publication on Jasper, " + _RESULT
_YES = dict(role="publication_label", context_preserved=True, source_consistent=True)
_ROLES = ["publication_label", "observation_time", "study_identifier", "measurement", "uncertain"]


def _case(text=_TEXT, *, name="Jasper", title="Jasper switch rig"):
    lines = [
        dict(id="rig#t", key="rig", view="title", text=title),
        dict(id="rig#a0", key="rig", view="abstract",
             text="Methods: The narrow switches in Jasper ran for 6 hours."),
        dict(id="rig#a1", key="rig", view="abstract",
             text="  The narrow switches carried 8 of 12 pulses.  "),
        dict(id="rig#a2", key="rig", view="abstract",
             text="The narrow switches logged 2 resets — «quiet»."),
    ]
    finding = dict(text=text, result=[4, 3], context=[2])
    node = study_binding.graph(lines, dict(name=name, identity=1, conditions=2,
                                           intervention=4, findings=[finding]))
    node.update(stage="study_map", error=None, usage=dict(history="HIDDEN"))
    spans = {sp["id"]: sp for sp in lines}
    spans["extra"] = dict(id="extra", key="other", view="abstract", text="2073 HIDDEN")
    document = dict(year=2073, key="rig", pmid="rig", title="HIDDEN", question="HIDDEN")
    return node, node["findings"][0], spans, document


class RoleTest(unittest.TestCase):
    def setUp(self):
        ask = patch.object(study_binding, "ask", side_effect=AssertionError("unexpected call"))
        ask.start()
        self.addCleanup(ask.stop)

    def prepare(self, args):
        before = deepcopy(args)
        with patch.object(study_binding, "check_request", side_effect=AssertionError("early check")):
            request, audit = role.prepare(*args)
        self.assertEqual(args, before)
        self.assertNotIn("HIDDEN", json.dumps([request, audit], allow_nan=False))
        return request, audit

    def no_check(self, args, reply):
        before = deepcopy((args, reply))
        with patch.object(study_binding, "check_request", side_effect=AssertionError("unexpected check")):
            request, proposal, audit = role.apply(*args, reply)
        self.assertEqual((args, reply), before)
        self.assertIsNone(request)
        self.assertIsNone(proposal)
        self.assertNotIn("HIDDEN", json.dumps(audit, allow_nan=False))
        return audit

    def skip(self, args, reason=None):
        request, audit = self.prepare(args)
        self.assertIsNone(request)
        self.assertEqual(audit, dict(status="skipped", reason=reason or audit["reason"]))
        self.assertEqual(self.no_check(args, _YES), audit)

    def test_role_wire_and_audit(self):
        args = _case()
        args[3]["year"] = "2073"
        spans = args[2]
        request, audit = self.prepare(args)
        self.assertIs(type(request), tuple)
        system, data, schema, limit = request
        for term in _ROLES + ["metadata", "analysis", "population", "timing", "arms", "scope"]:
            self.assertIn(term, system)
        self.assertEqual(limit, 768)
        changed = _TEXT.replace("2073 ", "")
        self.assertEqual(data, dict(
            original=_TEXT, alternative=changed, metadata=dict(publication_year=2073),
            results=[spans[i]["text"] for i in ("rig#a2", "rig#a1")],
            contexts=[spans[i]["text"] for i in ("rig#a0", "rig#t")]))
        self.assertIs(type(data["metadata"]["publication_year"]), int)
        self.assertEqual(schema, dict(type="object", required=list(_YES), additionalProperties=False,
                                      properties=dict(role=dict(type="string", enum=_ROLES),
                                                      context_preserved=dict(type="boolean"),
                                                      source_consistent=dict(type="boolean"))))
        self.assertEqual(audit, dict(
            status="role_ready", reason="year_candidate", year="2073", offset=_TEXT.index("2073"),
            original_sha256=sha256(_TEXT.encode()).hexdigest(),
            changed_sha256=sha256(changed.encode()).hexdigest(),
            result_ids=["rig#a2", "rig#a1"], context_ids=["rig#a0", "rig#t"]))

    def test_native_wire_and_reversal(self):
        for text in (
            _TEXT, "In the 2073 Jasper trial, " + _RESULT,
            "A 2073 dispatch from Jasper says " + _RESULT,
            "2073 notes on Jasper state that " + _RESULT,
            "Within the matched split of the 2073 east-west reanalysis, " + _RESULT,
            "Résumé — Jasper’s 2073 technical appendix says  " + _RESULT,
            "As detailed across Vale, East Isle & Ridge in a 2073 memo, " + _RESULT,
            "At 6 hours, according to the 2073 dispatch, " + _RESULT,
        ):
            with self.subTest(text=text):
                args = _case(text)
                node, row, spans, _ = args
                before = deepcopy(args)
                results, contexts, flags = study_binding.witness(node, row, spans)
                self.assertEqual(flags, ["number"])
                changed = text.replace("2073 ", "")
                self.assertEqual(study_binding.witness(node, dict(row, text=changed), spans),
                                 (results, contexts, []))
                draft, first = self.prepare(args)
                self.assertEqual(draft[1]["alternative"], changed)
                expected = study_binding.check_request({}, changed, results, contexts)
                with patch.object(study_binding, "check_request", wraps=study_binding.check_request) as check:
                    request, proposal, audit = role.apply(*args, deepcopy(_YES))
                    check.assert_called_once_with({}, changed, results, contexts)
                self.assertIs(type(request), tuple)
                self.assertEqual(request, expected)
                self.assertEqual(json.dumps(request, ensure_ascii=False), json.dumps(expected, ensure_ascii=False))
                self.assertEqual(proposal, dict(text=changed, spans=[sp["id"] for sp in results + contexts]))
                self.assertEqual(audit, dict(first, status="check_ready", reason="publication_label"))
                at = audit["offset"]
                self.assertEqual(changed[:at] + audit["year"] + " " + changed[at:], text)
                self.assertEqual(args, before)

    def test_no_context_or_identity_to_add(self):
        args = _case("The 2073 appendix describes 2 resets.", name="")
        node, row, spans, document = args
        row.update(context=[], result=["rig#a2"], bindings={"intervention": ["rig#a2"]})
        document.clear()
        document["year"] = "2073"
        node.pop("stage")
        args = node, deepcopy(row), spans, document
        request, audit = self.prepare(args)
        self.assertEqual(request[1]["contexts"], [])
        self.assertEqual(audit["context_ids"], [])
        self.assertEqual(request[1]["results"], [spans["rig#a2"]["text"]])
        native, proposal, _ = role.apply(*args, _YES)
        self.assertEqual(proposal["spans"], ["rig#a2"])
        self.assertEqual(native, study_binding.check_request({}, proposal["text"], [spans["rig#a2"]], []))

    def test_no_s60_lead_gate(self):
        with patch.object(report_qualifier, "_offset", side_effect=AssertionError("lead regex")):
            args = _case()
            self.assertIsNotNone(self.prepare(args)[0])
            self.assertIsNotNone(role.apply(*args, _YES)[0])

    def test_only_one_positive_decision(self):
        args = _case()
        audit = self.prepare(args)[1]
        for kind, kept, same in product(_ROLES, (True, False), (True, False)):
            reply = dict(role=kind, context_preserved=kept, source_consistent=same)
            if reply == _YES:
                continue
            with self.subTest(reply=reply):
                reason = kind if kind != "publication_label" else (
                    "context_unconfirmed" if not kept else "source_unconfirmed")
                self.assertEqual(self.no_check(args, reply), dict(audit, status="abstained", reason=reason))

    def test_semantic_controls_same_surface(self):
        # The same year phrase can label a publication, a run window or a rig edition.
        args = _case("In the 2073 Jasper release, " + _RESULT)
        for context, reply in (
            ("The release describes one run.", _YES),
            ("The release denotes when switches were tested.", dict(_YES, role="observation_time")),
            ("Each release is a distinct Jasper model.", dict(_YES, role="study_identifier")),
            ("The release selects only the narrowest arm.", dict(_YES, context_preserved=False)),
            ("This release combines two switch populations.", dict(_YES, source_consistent=False)),
            ("The release is undefined.", dict(_YES, role="uncertain")),
        ):
            with self.subTest(context=context):
                args[2]["rig#a0"]["text"] = "The narrow switches ran for 6 hours. " + context
                request, _ = self.prepare(args)
                self.assertTrue(request[1]["contexts"][0].endswith(context))
                if reply == _YES:
                    self.assertIsNotNone(role.apply(*args, reply)[0])
                else:
                    self.assertEqual(self.no_check(args, reply)["status"], "abstained")

    def test_malformed_or_injected_reply(self):
        class Derived(dict):
            pass

        class Label(str):
            pass

        args = _case()
        bad = [None, False, 1, "publication_label", json.dumps(_YES), [], [_YES], {}, Derived(_YES),
               dict(_YES, text="HIDDEN"), dict(_YES, token=1), dict(_YES, accepted=True),
               dict(_YES, role=Label("publication_label"))]
        for key in _YES:
            bad.append({k: v for k, v in _YES.items() if k != key})
            for value in (None, 0, 1, 1.0, "true", "yes", [], {}, "HIDDEN", "publication_label "):
                bad.append(dict(_YES, **{key: value}))
        for reply in bad:
            with self.subTest(reply=reply):
                audit = self.no_check(args, reply)
                self.assertEqual((audit["status"], audit["reason"]), ("abstained", "invalid_reply"))

    def test_token_tampering_and_dates(self):
        for variant in (
            "2072 ", "２０７３ ", "2073\t", "2073\n", "2073\u00a0", "2073  ", "2073\u200b ",
            "B2073 ", "B-2073 ", "2073b ", "12073 ", "20730 ", "2073.0 ", "+2073 ", "−2073 ",
            "2073/74 ", "2073–74 ", "2073 - 74 ", "2073 to 74 ", "2073 and 72 ", "2073-02-03 ",
            "2073 May ", "Apr 2073 ", "2073 fall ", "Winter 2073 ", "winter of 2073 ", "2073 season ", "2073 Q2 ",
            "2073 calendar ", "late 2073 ", "2073 2073 ", "2073 fiscal ", "2073 days ",
            "in 2073 ", "since 2073 ", "2073 follow-up ", "version 2073 ", "ID 2073 ",
            "code 2073 ", "trial number 2073 ", "2073 baseline ", "2073 weeks ", "2073-year ",
        ):
            with self.subTest(variant=variant):
                self.skip(_case(_TEXT.replace("2073 ", variant)))
        for extra in (" During 2072.", " During 2073.", " Part x2073."):
            args = _case(_TEXT + extra)
            args[2]["rig#a0"]["text"] += " During 2072."
            self.skip(args)

    def test_numeric_neighbors(self):
        for variant in ("2073 %", "2073 per", "2073 of 12", "8 of 2073", "2073 ± 2", "n = 2073",
                        "2073 mg", "2073 μg", "2073 mm", "2073 kg", "2073 volts", "2073 units",
                        "2073 seconds", "2073 hours", "2073 samples", "among 2073", "at least 2073",
                        "total of 2073", "value of 2073", "2073 fold", "2073 ×", "2073 participants", "2073 events",
                        "2073 : 8", "2073 cycles", "2073 percent", "2073 / 12", "≥ 2073"):
            with self.subTest(variant=variant):
                self.skip(_case(_TEXT.replace("2073", variant)))

    def test_linked_year_and_conflicting_dates(self):
        for sid in ("rig#a0", "rig#a1", "rig#t"):
            args = _case()
            args[2][sid]["text"] += " Part x2073b."
            self.skip(args, "linked_year")
            args = _case()
            args[2][sid]["text"] += " Published in 2072."
            self.skip(args, "conflicting_year")
        args = _case()
        args[2]["rig#a0"]["text"] += " Published in 2073."
        self.skip(args, "original_flags")

    def test_checked_count_decompositions_are_not_dates(self):
        for line in ("METHODS: 4100 devices were split between rigs (n=2050) and (n=2050).",
                     "A total of 3250 samples went to bins (n=750), (n=1000), (n=1500).",
                     "3700 participants tried a switch (N = 1900) or lever (n=1800)."):
            args = _case()
            args[2]["rig#a0"]["text"] = line + " The narrow switches ran for 6 hours."
            request, audit = self.prepare(args)
            self.assertEqual(audit["status"], "role_ready")
            self.assertIn(line, request[1]["contexts"][0])
            self.no_check(args, dict(_YES, role="uncertain"))
            native, prop, _ = role.apply(*args, _YES)
            self.assertIn(line, native[1]["evidence"][0])
            self.assertEqual(prop["text"], _TEXT.replace("2073 ", ""))

    def test_count_does_not_license_conflicting_time_or_ambiguous_total(self):
        for line in ("During 2060 participants used two rigs (n=1050) or (n=1010).",
                     "4060 samples were split (n=2050) or (n=2011).",
                     "4060 devices in 2018 used rigs (n=2050) or (n=2010).",
                     "4060 samples were split (n=2050) or (n=2010). Reported in 2041.",
                     "4060 samples. Other runs were (n=2050) or (n=2010).",
                     "4060 samples: (n=2050), (n=2010), n=3.",
                     "4060 samples were split (n=4060).",
                     "4050 samples were split (n=1977) and (n=2073)."):
            args = _case()
            args[2]["rig#a0"]["text"] = line + " The narrow switches ran for 6 hours."
            self.skip(args)

    def test_ambiguity_and_identifiers(self):
        for title in ("Jasper pooled analysis", "Jasper combined analysis of two trials",
                      "Jasper ZEST-2073", "Jasper ZEST study and DUSK study"):
            self.skip(_case(title=title), "ambiguous_source")
        self.skip(_case(name="Jasper 2073", title="Jasper 2073 rig"), "ambiguous_source")
        args = _case("The ZEST 2073 trial says " + _RESULT)
        args[2]["rig#a0"]["text"] += " ZEST trial."
        self.skip(args, "original_flags")
        args = _case("The ZEST 2073 release says " + _RESULT)
        args[2]["rig#a0"]["text"] += " ZEST trial."
        self.skip(args, "unsafe_year")

    def test_remaining_numeric_error(self):
        for old, new in (("8 of", "9 of"), ("12 pulses", "11 pulses"), ("6 hours", "7 hours")):
            args = _case(_TEXT.replace(old, new))
            self.assertEqual(study_binding.witness(*args[:3])[2], ["number"])
            self.skip(args, "edited_flags")
        self.skip(_case(_TEXT.replace("8 of", "97% of")), "original_flags")

    def test_preserve_scientific_tokens(self):
        extra = "  Drift was 0.0008 ± 0.01."
        args = _case(_TEXT + extra)
        args[2]["rig#a1"]["text"] += extra
        draft = self.prepare(args)[0]
        self.assertEqual(draft[1]["alternative"], _TEXT.replace("2073 ", "") + extra)
        self.assertEqual(role.apply(*args, _YES)[1]["text"], draft[1]["alternative"])

    def test_document_and_graph(self):
        for year in (True, None, 73, 999, 10000, 2073.0, "0203", " 2073", "2073\n", "２０７３", []):
            self.skip((*_case()[:3], dict(year=year)), "invalid_document")
        for doc in (None, {}, [], dict(year=2073, key="extra"), dict(year=2073, pmid="extra")):
            self.skip((*_case()[:3], doc), "invalid_document")
        for i in range(4):
            args = list(_case())
            args[i] = None
            self.skip(args)
        for change in (dict(stage="study_repair"), dict(repair=True), dict(edges={}), dict(error="x")):
            args = _case()
            args[0].update(change)
            self.skip(args)
        args = _case()
        args[0]["findings"].append(deepcopy(args[1]))
        self.skip(args)
        args = _case()
        args[2]["rig#a0"]["key"] = "extra"
        self.skip(args)

    def test_rebuild_after_prepare(self):
        for change in ("token", "number", "binding", "span", "document"):
            args = _case()
            self.assertIsNotNone(self.prepare(args)[0])
            node, row, spans, doc = args
            if change == "token":
                row["text"] = row["text"].replace("2073 ", "2073\t")
            elif change == "number":
                row["text"] = row["text"].replace("8 of", "9 of")
            elif change == "binding":
                row["bindings"].clear()
            elif change == "span":
                spans["rig#a2"]["text"] = "The switches logged 3 resets."
            else:
                doc["year"] = 2072
            self.assertEqual(self.no_check(args, _YES)["status"], "skipped")

    def test_identity_attachment_drift(self):
        args = _case(name="the publication", title="Testing the publication on Jasper")
        self.skip(args, "witness_drift")

    def test_order_and_excerpt_drift_before_role(self):
        args = _case()
        results, contexts, flags = study_binding.witness(*args[:3])
        for after in ((results[::-1], contexts, []), (results, contexts[::-1], []),
                      ([dict(results[0], text="other"), results[1]], contexts, [])):
            with patch.object(study_binding, "witness", side_effect=[(results, contexts, flags), after] * 2):
                self.skip(args, "witness_drift")

    def test_detached_outputs(self):
        args = _case()
        before = deepcopy(args)
        request, audit = self.prepare(args)
        first = deepcopy((request, audit))
        request[1]["alternative"] = "HIDDEN"
        request[1]["results"].clear()
        request[2]["properties"]["role"]["enum"].append("HIDDEN")
        audit["context_ids"].clear()
        self.assertEqual(self.prepare(args), first)
        request, proposal, audit = role.apply(*args, _YES)
        second = deepcopy((request, proposal, audit))
        self.assertEqual(proposal["text"], first[0][1]["alternative"])
        request[1]["evidence"].clear()
        request[2]["required"].clear()
        proposal["spans"].clear()
        audit["result_ids"].clear()
        self.assertEqual(role.apply(*args, _YES), second)
        self.assertEqual(args, before)


if __name__ == "__main__":
    unittest.main()
