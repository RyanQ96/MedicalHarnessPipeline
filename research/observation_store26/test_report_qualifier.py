"""Fictional switching trials. No reader, index, model, or external data."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from medharness import study_binding
from research.observation_store26 import report_qualifier


_BODY = "at 6 hours the small relays passed 8 of 12 pulses (66.7%) with 2 resets."
_LEAD = "In the 2073 Amber trial"


def _case(lead=_LEAD, body=_BODY, *, name="", title="Amber switch array"):
    lines = [
        dict(id="rig#t", key="rig", view="title", section="Title", text=title),
        dict(id="rig#a0", key="rig", view="abstract", section="Abstract",
             text="Methods: Small relays ran for 6 hours in the Amber array."),
        dict(id="rig#a1", key="rig", view="abstract", section="Abstract",
             text="  The small relays passed 8 of 12 pulses (66.7%).  "),
        dict(id="rig#a2", key="rig", view="abstract", section="Abstract",
             text="The small relays logged 2 resets — mode «quiet»."),
    ]
    item = dict(text=f"{lead}, {body}", result=[4, 3], context=[2])
    node = study_binding.graph(lines, dict(name=name, identity=1, conditions=2,
                                           intervention=4, findings=[item]))
    node.update(stage="study_map", error=None)
    spans = {sp["id"]: sp for sp in lines}
    # State may contain unrelated reports. Never use them as evidence or metadata.
    spans["other#a0"] = dict(lines[1], key="other", id="other#a0", text="2073")
    return node, node["findings"][0], spans, dict(year=2073, key="rig")


class ReportQualifierTest(unittest.TestCase):
    def prepare(self, *args):
        before = deepcopy(args)
        with patch.object(study_binding, "ask", side_effect=AssertionError("unexpected call")):
            output = report_qualifier.prepare(*args)
        self.assertEqual(args, before)
        json.dumps(output[2], allow_nan=False)
        return output

    def reject(self, *args, reason=None):
        request, proposal, audit = self.prepare(*args)
        self.assertIsNone(request)
        self.assertIsNone(proposal)
        self.assertEqual(audit, dict(status="skipped", reason=reason or audit["reason"]))
        self.assertRegex(audit["reason"], r"^[a-z_]+$")

    def test_native_request_and_reversal(self):
        for lead in (_LEAD, "In the split analysis of the 2073 Region, District, and City trial",
                     "In the 2073 trial of quiet switches", "In the 2073 study",
                     "In the 2073 report", "In the subgroup analysis of the 2073 Amber study"):
            with self.subTest(lead=lead):
                node, row, spans, doc = _case(lead)
                request, proposal, audit = self.prepare(node, deepcopy(row), spans, doc)
                original = row["text"]
                changed = original.replace("2073 ", "")
                results, context, flags = study_binding.witness(node, row, spans)
                self.assertEqual(flags, ["number"])
                self.assertEqual(study_binding.witness(node, dict(row, text=changed), spans),
                                 (results, context, []))
                expected = study_binding.check_request({}, changed, results, context)
                self.assertIs(type(request), tuple)
                self.assertEqual(request, expected)
                self.assertEqual(json.dumps(request, ensure_ascii=False),
                                 json.dumps(expected, ensure_ascii=False))
                self.assertEqual(request[1], dict(claim=changed, evidence=[
                    spans[i]["text"] for i in ("rig#a0", "rig#a2", "rig#a1")]))
                self.assertEqual(proposal, dict(text=changed, spans=["rig#a2", "rig#a1", "rig#a0"]))
                self.assertEqual(audit, dict(
                    status="ready", reason="report_year", year="2073", offset=original.index("2073"),
                    original_sha256=sha256(original.encode()).hexdigest(),
                    changed_sha256=sha256(changed.encode()).hexdigest(),
                    result_ids=["rig#a2", "rig#a1"], context_ids=["rig#a0"]))
                k = audit["offset"]
                self.assertEqual(changed[:k] + audit["year"] + " " + changed[k:], original)

    def test_only_delete_the_qualifier(self):
        body = "in the narrow subset,  drift was 0.0008 ± 0.01 at 6 hours."
        args = _case("In the 2073 trial of relays", body)
        args[2]["rig#a1"]["text"] = "In the narrow subset drift was 0.0008 ± 0.01."
        request, proposal, _ = self.prepare(*args)
        self.assertEqual(proposal["text"], "In the trial of relays, " + body)
        self.assertEqual(request[1]["claim"], proposal["text"])

    def test_automatic_identity_and_isolation(self):
        args = _case("In the 2068 Amber trial", name="Amber")
        node, row, spans, doc = args
        doc.clear()
        doc["year"] = "2068"
        request, proposal, audit = self.prepare(*args)
        self.assertEqual(audit["context_ids"], ["rig#a0", "rig#t"])
        self.assertEqual(proposal["spans"], ["rig#a2", "rig#a1", "rig#a0", "rig#t"])
        self.assertEqual(request[1]["evidence"][1], spans["rig#t"]["text"])
        copy = deepcopy((request, proposal, audit))
        request[2]["required"].clear()
        request[1]["evidence"].clear()
        proposal["spans"].clear()
        audit["result_ids"].clear()
        self.assertEqual(self.prepare(*args), copy)

    def test_context_would_change(self):
        args = _case(name="the Amber", title="Tests of the Amber array")
        node, row, spans, _ = args
        old = study_binding.witness(node, row, spans)
        new = study_binding.witness(node, dict(row, text=row["text"].replace("2073 ", "")), spans)
        self.assertEqual((old[2], new[2]), (["number"], []))
        self.assertEqual(new[1], old[1] + [spans["rig#t"]])
        self.reject(*args, reason="witness_drift")

    def test_unsafe_or_missing_label(self):
        for lead in (
            "In 2073", "In the same 2073 trial", "In the 2073 Same study",
            "In the 2073-04-05 trial", "In the April 2073 trial", "In the 2073 April study",
            "In the 2073–74 trial", "In the 2073 to 2074 trial", "In the 2073 Winter trial",
            "In the 2073 season trial", "In the 2073 mg trial", "In the 2073-hour trial",
            "In the 2073 years old study", "In the 2073 Follow Up study",
            "In the 2073 Cohort study", "In the 2073 Observation trial",
            "In the BEAM 2073 study", "In the BEAM-2073 trial", "In the 2073 BEAM trial",
            "In trial number 2073", "In the 2073 trial and the other report",
            "In the 2073  Amber trial", "In the 2073\ttrial", "In the ２０７３ trial",
            "In the 2073.0 trial", "In the 2073 unrelated lengthy narrative about a trial",
            "In the pooled analysis of the 2073 study", "During the 2073 study",
            "In the 2073 experiment", "In the Amber study", "In the 2072 trial",
        ):
            with self.subTest(lead=lead):
                self.reject(*_case(lead))

    def test_outside_intro_and_multiple(self):
        for lead, body in (
            ("In the Amber trial", "in 2073 " + _BODY),
            ("In the Amber trial", "after 2073 hours " + _BODY),
            ("In the Amber trial", "the 2073 study found that " + _BODY),
            (_LEAD, "in 2072 " + _BODY), (_LEAD, "in 2073 " + _BODY),
            (_LEAD, "in the same array " + _BODY), (_LEAD, "in the Blue trial " + _BODY),
            (_LEAD, "in the 2073 Blue trial " + _BODY),
        ):
            with self.subTest(lead=lead, body=body):
                self.reject(*_case(lead, body))

    def test_second_numeric_blocker_and_missing_condition(self):
        for body in (_BODY.replace("8 of", "9 of"), _BODY.replace("6 hours", "7 hours")):
            args = _case(body=body)
            self.assertEqual(study_binding.witness(*args[:3])[2], ["number"])
            self.reject(*args, reason="edited_flags")
        args = _case()
        args[2]["rig#a0"]["text"] = "Methods: Quiet mode was enabled."
        self.reject(*args, reason="edited_flags")
        args = _case(body=_BODY.replace("66.7%", "96.7%"))
        self.reject(*args, reason="original_flags")

    def test_literal_year_even_inside_a_code(self):
        for sid in ("rig#a1", "rig#a0", "rig#t"):
            args = _case(name="Amber")
            args[2][sid]["text"] += " Part x2073b."
            self.assertEqual(study_binding.witness(*args[:3])[2], ["number"])
            self.reject(*args, reason="linked_year")
        args = _case()
        args[2]["rig#a0"]["text"] += " Published in 2073."
        self.reject(*args, reason="original_flags")

    def test_multiple_studies_and_year_in_name(self):
        self.reject(*_case(title="Combined analysis of two trials"))
        self.reject(*_case(title="BEAM-2073 design"))
        self.reject(*_case(title="BEAM trial and GLOW study"))
        self.reject(*_case(title="Amber 2073 array", name="Amber 2073"))

    def test_invalid_document(self):
        first = _case()[:3]
        for value in (True, None, 2073.0, " 2073", "2073\n", "２０７３", 73, "", [], "2073-01"):
            self.reject(*first, dict(year=value), reason="invalid_document")
        for doc in (None, {}, [], dict(year=2073, key="other"), dict(year=2073, key=None),
                    dict(year=2073, pmid="other")):
            self.reject(*first, doc, reason="invalid_document")

    def test_membership_and_bindings(self):
        node, row, spans, doc = _case()
        for change in (dict(text=row["text"] + " "), dict(result=row["result"][::-1]),
                       dict(context=[]), dict(bindings={}), dict(accepted=True)):
            self.reject(node, dict(row, **change), spans, doc)
        node["findings"].append(deepcopy(row))
        self.reject(node, row, spans, doc)
        for change in (dict(bindings={}), dict(context=["rig#a2"]), dict(result=[]),
                       dict(result=["rig#t"]), dict(result=["rig#a2"] * 2),
                       dict(context=["absent"]), dict(text=" " + row["text"]), dict(flags=[])):
            args = _case()
            args[1].update(change)
            self.reject(*args)

    def test_graph_or_span_tampering(self):
        for change in (dict(repair=True), dict(stage="study_repair"), dict(error="error"), dict(edges={}),
                       dict(registrations={"bogus": []}), dict(name="unknown"),
                       dict(sources=["rig#a2", "rig#a2", "rig#a0", "rig#a1"]),
                       dict(edges={"conditions": ["other#a0"]})):
            args = _case()
            args[0].update(change)
            self.reject(*args)
        for sid in ("rig#t", "rig#a0", "rig#a2"):
            for change in (dict(key="other"), dict(id="other#a0"), dict(text=" "),
                           dict(text=None), dict(view="unknown")):
                args = _case()
                args[2][sid].update(change)
                self.reject(*args)
        args = _case()
        args[2]["rig#t"]["view"] = "abstract"
        self.reject(*args)
        args = _case()
        args[2]["rig#a0"], args[2]["other#a0"] = args[2]["other#a0"], args[2]["rig#a0"]
        self.reject(*args)
        for i in range(4):
            args = list(_case())
            args[i] = None
            self.reject(*args)

    def test_one_selected_row_in_a_larger_graph(self):
        node, row, spans, doc = _case()
        node.pop("stage")
        node.pop("error")
        node["findings"].insert(0, dict(row, text="Small relays logged 2 resets."))
        _, proposal, audit = self.prepare(node, row, spans, doc)
        self.assertEqual(audit["status"], "ready")
        self.assertEqual(proposal["text"], row["text"].replace("2073 ", ""))
        self.reject(node, node["findings"][0], spans, doc, reason="original_flags")

    def test_witness_order_drift(self):
        args = _case(name="Amber")
        results, context, flags = study_binding.witness(*args[:3])
        self.assertEqual((len(results), len(context)), (2, 2))
        for changed in ((results[::-1], context, []), (results, context[::-1], [])):
            replies = [(results, context, flags), changed]
            with patch.object(study_binding, "witness", side_effect=replies):
                self.reject(*args, reason="witness_drift")


if __name__ == "__main__":
    unittest.main()
