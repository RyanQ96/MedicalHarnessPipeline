import copy
import json
import unittest

from medharness.study_memory import SCOPE, build


def finding(fid, key, study="NCT00001001", **kwargs):
    row = dict(id=fid, key=key, study=study, claim="Pressure fell by 3 mmHg.",
               population="adults", intervention="X", comparator="placebo",
               outcome="pressure", direction="decrease", magnitude="-3 mmHg",
               design="parallel RCT", follow_up="12 months", spans=[key + "." + fid])
    row.update(kwargs)
    return row


def controlled_bank():
    up = dict(claim="Pressure rose by 3 mmHg.", direction="increase", magnitude="+3 mmHg")
    return [
        finding("a", "101", "ORBIT trial (NCT00001001)"),
        finding("b", "102", "ORBIT (nct 00001001)"),
        finding("c", "101", "NCT00001002", **up),
        finding("d", "103", follow_up="24 months", **up),
        finding("e", "104", "unknown", comparator="unknown", **up),
        finding("f", "105", "unknown", direction="no_difference", magnitude="0 mmHg",
                claim="No difference was detected."),
    ]


def pairs(memory, relation):
    return {(e["source"], e["target"]) for e in memory["edges"] if e["relation"] == relation}


class StudyMemoryTest(unittest.TestCase):
    def test_same_records_as_table_and_graph(self):
        raw = controlled_bank()
        graph = build(raw)
        rows = graph["findings"]
        a, others = rows[0], rows[1:]
        # Each query starts from a. A source-only grouping and a direction-only
        # screen are controls for a table join using the graph's actual fields.
        self.assertEqual([r["id"] for r in others if r["key"] == a["key"]], ["c"])
        rising = [r for r in others if r["direction"] == "increase"]
        self.assertEqual([r["id"] for r in rising], ["c", "d", "e"])
        registered = {r["id"] for r in others if r["study_id"] == a["study_id"] != "unknown"}
        opposing = {r["id"] for r in rising if all(r[k] == a[k] != "unknown" for k in SCOPE)}
        self.assertEqual(registered, {"b", "d"})
        self.assertEqual(opposing, {"c"})
        self.assertEqual(registered, {y for x, y in pairs(graph, "same_study") if x == "a"})
        self.assertEqual(opposing, {y for x, y in pairs(graph, "possible_conflict") if x == "a"})
        self.assertEqual(pairs(graph, "duplicate_of"), {("b", "a")})
        self.assertEqual(pairs(graph, "same_document"), {("a", "c")})
        self.assertEqual(pairs(graph, "scope_mismatch"), {("a", "d")})
        self.assertEqual(pairs(graph, "insufficient_scope"), {("a", "e")})
        self.assertEqual(pairs(graph, "possible_conflict"), {("a", "c")})
        by_relation = {e["relation"]: e for e in graph["edges"]}
        self.assertEqual(by_relation["scope_mismatch"]["fields"], ["follow_up"])
        self.assertEqual(by_relation["insufficient_scope"]["missing"], ["comparator"])
        self.assertEqual(rows[1]["spans"], raw[1]["spans"])
        self.assertEqual(rows[1]["duplicate_of"], "a")

    def test_ambiguous_or_malformed_study_has_no_id(self):
        rows = [finding(str(i), str(i), s) for i, s in enumerate((
            "ORBIT NCT00001001 and ISRCTN00001001", "unknown", "NCT000010010",
            "fooNCT00001001", "NCT00001001a", "randomized controlled trial"))]
        graph = build(rows)
        self.assertTrue(all(r["study_id"] == "unknown" for r in graph["findings"]))
        self.assertEqual(graph["edges"], [])
        self.assertEqual(graph["summary"]["multiple_registrations"], 1)

    def test_claim_can_veto_but_cannot_assign_registration(self):
        a = finding("a", "a", claim="This analysis includes NCT00001002.")
        b = finding("b", "b", "unknown", claim="Outcome reported by NCT00001001.")
        graph = build([a, b])
        self.assertEqual(graph["summary"]["multiple_registrations"], 1)
        self.assertEqual(graph["summary"]["registered_findings"], 0)

    def test_named_registration_requires_single_unambiguous_sentence(self):
        a = finding("a", "a", "ARTESiA", registration="NCT00001001",
                    registration_sentence="The ARTESiA trial (ClinicalTrials.gov NCT00001001) enrolled adults.")
        b = finding("b", "b")
        c = finding("c", "c", "ARTESiA")
        graph = build([a, b, c])
        self.assertEqual(pairs(graph, "same_study"), {("a", "b")})
        self.assertEqual(pairs(graph, "possible_same_study"), {("a", "c")})
        self.assertEqual(graph["findings"][2]["study_id"], "unknown")
        for text in ("", "The trial (NCT00001001) enrolled adults.",
                     "ARTESiA-2 (NCT00001001)", "ARTESiA II (NCT00001001)",
                     "ARTESiA (NCT00001002)", "ARTESiA (NCT00001001 and NCT00001002)",
                     "ARTESiA (NCT00001001) was registered as NCT00001001.",
                     "ARTESiA and NOAH-AFNET 6 (NCT00001001)",
                     "A pooled analysis of ARTESiA (NCT00001001)",
                     "We assessed ARTESiA. The second trial was NCT00001001."):
            with self.subTest(text=text):
                graph = build([dict(a, registration_sentence=text), b])
                self.assertEqual(graph["findings"][0]["study_id"], "unknown")
                self.assertFalse(pairs(graph, "same_study"))

    def test_numbered_trial_in_structured_abstract(self):
        a = finding("a", "a", "ORBIT II", registration="NCT00001001",
                    registration_sentence="DESIGN: Adults enrolled in ORBIT II (NCT00001001).")
        b = finding("b", "b", "ORBIT II", registration="NCT00001002",
                    registration_sentence="RESULTS: In ORBIT II (NCT00001002) pressure decreased.")
        self.assertEqual(pairs(build([a, b]), "name_registration_mismatch"), {("a", "b")})

    def test_normalized_names_with_and_without_registrations(self):
        for label in ("ARTESiA", "NOAH-AFNET 6"):
            with self.subTest(label=label):
                a = finding("a", "a", f"{label} trial (NCT00001001)")
                b = finding("b", "b", f"{label.upper()} (NCT00001001)")
                c = finding("c", "c", label)
                graph = build([a, b, c])
                same = [e for e in graph["edges"] if e["relation"] == "same_study"]
                self.assertEqual([e["name"] for e in same], [label.upper()])
                self.assertEqual(pairs(graph, "possible_same_study"), {("a", "c"), ("b", "c")})
                self.assertNotIn("duplicate_of", graph["findings"][2])

    def test_names_are_leads_only_and_cannot_bridge_registrations(self):
        a = finding("a", "101", "The ORBIT trial")
        b = finding("b", "102", "ORBIT (ISRCTN 00001001)")
        c = finding("c", "103", "ORBIT study (NCT00001001)")
        graph = build([a, b])
        self.assertEqual(pairs(graph, "possible_same_study"), {("a", "b")})
        self.assertEqual(graph["findings"][0]["study_id"], "unknown")
        graph = build([a, b, c])
        self.assertEqual(pairs(graph, "name_registration_mismatch"), {("b", "c")})
        self.assertEqual(len(graph["edges"]), 1)
        self.assertEqual(graph["summary"]["registrations"], 2)

    def test_registration_not_an_alias_or_deduplication_by_itself(self):
        a = finding("a", "101", "ORBIT ISRCTN-00001001")
        b = finding("b", "102", "ISRCTN00001001 (ISRCTN00001001)", magnitude="-4 mmHg")
        c = finding("c", "103", "ISRCTN00001001", claim="Pressure fell.")
        graph = build([a, b, c])
        self.assertEqual(len(pairs(graph, "same_study")), 3)
        self.assertFalse(pairs(graph, "duplicate_of"))

    def test_incomplete_scope_is_never_a_cross_document_duplicate(self):
        for field in (*SCOPE, "magnitude", "direction", "claim"):
            with self.subTest(field=field):
                rows = [finding(i, i, **{field: "unknown"}) for i in ("a", "b")]
                self.assertFalse(pairs(build(rows), "duplicate_of"))

    def test_same_extraction_preserves_provenance_without_assigning_a_study(self):
        a = finding("a", "12", "unknown", spans=["s1", "s2"], population="unknown")
        b = dict(a, id="b", spans=["s2", "s1"])
        c = dict(a, id="c", spans=["s2", "s3"])
        d = dict(a, id="d", key="13")
        graph = build([a, b, c, d])
        self.assertEqual(pairs(graph, "duplicate_of"), {("b", "a")})
        self.assertFalse(pairs(graph, "same_study"))
        self.assertEqual(graph["summary"]["registered_findings"], 0)
        self.assertEqual(graph["findings"][1]["spans"], ["s2", "s1"])

    def test_duplicate_points_to_first_and_input_is_unchanged(self):
        a, b = controlled_bank()[:2]
        rows = [a, b, dict(b, id="c")]
        original = copy.deepcopy(rows)
        graph = build(rows)
        self.assertEqual(pairs(graph, "duplicate_of"), {("b", "a"), ("c", "a")})
        self.assertEqual(graph, build(graph["findings"]))
        self.assertEqual(graph, json.loads(json.dumps(graph)))
        graph["findings"][0]["spans"].clear()
        self.assertEqual(rows, original)

    def test_no_conflict_from_non_opposite_or_unrelated_records(self):
        a = finding("a", "1", "unknown")
        for change in (dict(outcome="glucose"), dict(intervention="x"),
                       dict(outcome="unknown"), dict(intervention="unknown"),
                       *(dict(direction=d) for d in ("no_difference", "mixed", "unknown"))):
            b = finding("b", "2", "unknown", direction="increase")
            b.update(change)
            self.assertEqual(build([a, b])["edges"], [])

    def test_ids_must_identify_nodes(self):
        self.assertEqual(build([])["edges"], [])
        for rows in ([{}], [{"id": " "}], [{"id": "a"}, {"id": "a"}]):
            with self.assertRaises(ValueError):
                build(rows)


if __name__ == "__main__":
    unittest.main()
