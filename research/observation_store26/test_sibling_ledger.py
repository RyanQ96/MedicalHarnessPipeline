"""Synthetic logistics only."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest

from .sibling_ledger import project


def span(sid, text, key="depot", view="abstract"):
    return dict(id=sid, key=key, text=text, view=view)


def finding(text, result="dock", context=""):
    return dict(text=text, result=result.split(), context=context.split())


def node(*rows, key="depot", sources="label dock copy vans night"):
    return dict(stage="study_map", key=key, findings=list(rows), sources=sources.split(),
                edges={}, name="", registrations={}, error=None)


def candidate(row):
    return dict(text=row["text"], spans=row["result"] + row["context"])


def check(row, cid=None, *, accepted=False, repair=False, key="depot", error=None):
    event = dict(key=key, candidate=candidate(row), result_ids=row["result"].copy(),
                 accepted=accepted, flags=[], error=error)
    if cid is None:
        return dict(event, stage="report_check", context_ids=row["context"].copy())
    return dict(event, stage="study_check", candidate_id=cid, repair=repair)


class SiblingLedgerTest(unittest.TestCase):
    def setUp(self):
        self.spans = {s["id"]: s for s in [
            span("label", "Copper Pier dispatch", view="title"),
            span("dock", "East sent 18 crates and west sent 32 crates."),
            span("copy", "East sent 18 crates and west sent 32 crates."),
            span("vans", "Both shifts used vans."),
            span("night", "Departures were logged overnight."),
            span("island", "East sent 18 crates and west sent 32 crates.", "port"),
        ]}
        self.east = finding("East sent 18 crates.")
        self.west = finding("West sent 32 crates.")

    def ledger(self, events, raw=None):
        result = project(events, self.spans, raw if raw is not None else {})
        self.assertTrue(result["ok"], result)
        return result

    def invalid(self, events, raw=None):
        result = project(events, self.spans, raw if raw is not None else {})
        self.assertFalse(result["ok"], result)
        self.assertEqual(set(result), {"ok", "code", "event"})

    def test_shared_line_unselected_and_aliases(self):
        third = finding("The two dispatches used vans.", context="vans")
        events = [check(self.west, accepted=True), node(self.east, self.west, third),
                  check(self.east, "P1R1"), check(self.east, "U73R0", error="offline"),
                  check(third, "U73R2", accepted=True)]
        raw = {"C2": candidate(third), "C1": candidate(self.west)}
        out = self.ledger(events, raw)
        east, vans = out["observations"]
        self.assertEqual(out["counts"], dict(findings=3, checks=4, candidates=2, originals=3,
                                             observations=2, exact_accepted=1, other_result_only=1,
                                             cited_without_exact_acceptance=1))
        self.assertEqual(east["aliases"], ["P1R1", "U73R0"])
        self.assertEqual(east["initial_checks"], [2, 3])
        self.assertEqual([out["checks"][str(i)]["outcome"] for i in east["initial_checks"]],
                         ["rejected", "error"])
        self.assertEqual(east["other_finding_count"], 2)
        self.assertEqual(east["other_findings"][0], dict(finding_index=1, shared_result_ids=["dock"],
                         initial_checks=[], exact_acceptances=[0], raw_exact_ids=["C1"]))
        self.assertEqual(east["other_result_acceptances"], [0, 4])
        self.assertEqual(east["acceptance_status"], "other_result_only")
        self.assertEqual(east["raw_status"], "other_citation_only")
        self.assertEqual(east["raw_exact_ids"], [])
        self.assertEqual(east["raw_citing_ids"], ["C1", "C2"])
        self.assertEqual(vans["exact_acceptances"], [4])
        self.assertEqual(vans["raw_exact_ids"], ["C2"])

    def test_alias_acceptance_and_later_map(self):
        port = finding(self.east["text"], "island")
        events = [node(key="port", sources="island"), node(self.east),
                  check(self.east, "P2R1"), check(self.east, "U0R0", accepted=True)]
        row, = self.ledger(events, {"C7": candidate(port)})["observations"]
        self.assertEqual(row["exact_acceptances"], [3])
        self.assertEqual(row["raw_citing_ids"], [])
        self.assertEqual(row["finding_indices"], [0])
        self.invalid(events[:2] + [check(self.east, "P1R1")])
        late = [node(self.east), check(self.east, "P1R1"), check(port, key="port", accepted=True),
                node(port, key="port", sources="island"), check(port, "U16R0", key="port")]
        a, b = self.ledger(late)["observations"]
        self.assertEqual(a["acceptance_status"], "none")
        self.assertEqual(b["exact_acceptances"], [2])

    def test_same_text_distinct_context_and_report_acceptance(self):
        night = finding(self.east["text"], context="night")
        van = finding(self.east["text"], context="vans")
        events = [check(night, accepted=True), node(night, van),
                  check(night, "P1R1"), check(van, "U38R1")]
        raw = {"C3": candidate(van), "C5": candidate(van)}
        a, b = self.ledger(events, raw)["observations"]
        self.assertEqual(a["exact_acceptances"], [0])
        self.assertEqual(a["raw_exact_ids"], [])
        self.assertEqual(b["exact_acceptances"], [])
        self.assertEqual(b["other_result_acceptances"], [0])
        self.assertEqual(b["raw_exact_ids"], ["C3", "C5"])
        self.invalid([events[1], check(van, "P1R1")])

    def test_native_identity_and_order(self):
        row = finding("Copper Pier sent 18 crates east.", context="night vans")
        graph = dict(node(row), name="Copper Pier", edges={"identity": ["label"]})
        initial = check(row, "P1R1")
        self.invalid([graph, initial])
        initial["candidate"]["spans"].append("label")
        out, = self.ledger([graph, initial], {"C1": candidate(row)})["observations"]
        self.assertEqual(out["context_ids"], ["night", "vans", "label"])
        self.assertEqual(out["raw_exact_ids"], [])
        for links in ["dock label night vans", "dock vans night label", "dock night vans label copy"]:
            initial["candidate"]["spans"] = links.split()
            self.invalid([graph, initial])

    def test_identical_text_different_spans_and_paraphrase(self):
        duplicate = finding(self.east["text"], "copy")
        reworded = finding("The eastern dispatch comprised 18 crates.")
        events = [node(self.east, duplicate), check(self.east, "P1R1"),
                  check(duplicate, "U7R1", accepted=True), check(reworded, accepted=True)]
        a, b = self.ledger(events, {"C1": candidate(duplicate), "C2": candidate(reworded)})["observations"]
        self.assertEqual(a["other_result_acceptances"], [3])
        self.assertEqual(a["raw_citing_ids"], ["C2"])
        self.assertEqual(a["raw_exact_ids"], [])
        self.assertEqual(a["other_finding_count"], 0)
        self.assertEqual(b["exact_acceptances"], [2])
        self.assertEqual(b["raw_exact_ids"], ["C1"])

    def test_context_mixed_and_unattributed_raw(self):
        transport = finding("Vans handled both loads.", "vans", "dock")
        raw = {"C1": candidate(transport), "C2": candidate(finding("Two ports.", "dock island")),
               "C3": candidate(self.east)}
        events = [check(transport, accepted=True), node(self.east), check(self.east, "P1R1")]
        row, = self.ledger(events, raw)["observations"]
        self.assertEqual(row["acceptance_status"], "none")
        self.assertEqual(row["raw_exact_ids"], ["C3"])
        self.assertEqual(row["addresses"]["dock"], dict(result_acceptances=[], context_acceptances=[0],
                         raw_roles={"C1": "context", "C2": "mixed", "C3": "unknown"}))

    def test_same_surface_different_split_and_partial_result(self):
        pair = finding("Vans carried east's crates.", "vans dock")
        split = finding(pair["text"], "vans", "dock")
        reverse = finding(pair["text"], "dock vans")
        events = [node(pair, split, self.east), check(pair, "P1R1"),
                  check(split, "U1R1", accepted=True), check(reverse, accepted=True)]
        raw = {"C4": candidate(pair)}
        a, b = self.ledger(events, raw)["observations"]
        self.assertEqual(a["exact_acceptances"], [])
        self.assertEqual(a["other_result_acceptances"], [2, 3])
        self.assertEqual(a["other_findings"][1]["shared_result_ids"], ["dock"])
        self.assertEqual(b["exact_acceptances"], [2])
        self.assertNotIn("numbers", a)
        self.assertEqual(a["addresses"]["dock"]["raw_roles"], {"C4": "context"})
        out = self.ledger(events + [check(pair, accepted=True)], raw)
        self.assertEqual(out["candidates"]["C4"]["accepted_checks"], [2, 4])
        self.assertEqual(out["observations"][0]["addresses"]["dock"]["raw_roles"]["C4"], "ambiguous")

    def test_repairs_keep_parent_and_outcome(self):
        changed = finding("East shipped 18 crates overnight.", context="night")
        events = [{"stage": "other"}, check(self.west), node(self.east, self.west),
                  dict(check(self.east, "P1R1"), flags=["review"]),
                  check(changed, "P1R1", repair=True, accepted=True),
                  check(self.west, "L1", repair=True, accepted=True)]
        out = self.ledger(events, {"C1": candidate(changed)})
        row, = out["observations"]
        self.assertEqual(row["repair_checks"], [4])
        self.assertEqual(row["other_result_acceptances"], [4, 5])
        self.assertEqual(row["exact_acceptances"], [])
        self.assertEqual(out["checks"]["3"]["outcome"], "flagged")
        self.assertEqual(out["checks"]["5"]["parent"], 1)
        self.assertEqual(out["checks"]["4"]["raw_exact_ids"], ["C1"])
        for bad in [check(self.west, "L1"), check(changed, "L0", repair=True),
                    check(finding("New line", "copy"), "P1R1", repair=True)]:
            self.invalid(events[:4] + [bad])
        self.invalid([node(self.east), check(self.east, "P1R1", error="timeout"), events[4]])

    def test_repair_exact_for_distinct_sibling(self):
        events = [node(self.east, self.west), check(self.east, "P1R1"), check(self.west, "P1R2"),
                  check(self.west, "P1R1", repair=True, accepted=True)]
        a, b = self.ledger(events, {"C1": candidate(self.west)})["observations"]
        self.assertEqual(a["other_result_acceptances"], [3])
        self.assertEqual(a["repair_checks"], [3])
        self.assertEqual(b["exact_acceptances"], [3])
        self.assertEqual(b["repair_checks"], [])
        self.assertEqual(a["other_findings"][0]["exact_acceptances"], [3])
        self.invalid(events + [events[-1]])

    def test_numeric_offsets_never_assign_scope(self):
        line = "North −4·50% south -4.5 % depot +4.5% total 4.5% other -4.5"
        self.spans["dock"]["text"] = line
        row = finding("South -4.5%, depot +4·50% and total 4.5%.")
        out, = self.ledger([node(row), check(row, "P1R1")])["observations"]
        minus, plus, unsigned = out["numbers"]
        self.assertTrue(minus["repeated"])
        self.assertEqual([line[a:b] for a, b in minus["source_offsets"]], ["−4·50%", "-4.5 %"])
        for item, literal in [(plus, "+4.5%"), (unsigned, "4.5%")]:
            self.assertFalse(item["repeated"])
            (a, b), = item["source_offsets"]
            self.assertEqual(line[a:b], literal)
        self.assertEqual(out["acceptance_status"], "none")

    def test_equal_values_do_not_join_distinct_dispatches(self):
        self.spans["dock"]["text"] = "East sent 18 crates and west sent 18 crates."
        west = finding("West sent 18 crates.")
        events = [node(self.east, west), check(self.east, "P1R1"), check(west, "P1R2", accepted=True)]
        east, other = self.ledger(events, {"C1": candidate(west)})["observations"]
        for row in (east, other):
            self.assertEqual(row["numbers"][0]["source_offsets"], [[10, 12], [34, 36]])
        self.assertEqual(east["acceptance_status"], "other_result_only")
        self.assertEqual(east["raw_status"], "other_citation_only")
        self.assertEqual(other["exact_acceptances"], [2])

    def test_malformed_and_outside_prefix(self):
        graph = node(self.east, self.west)
        initial = check(self.east, "P1R1")
        for bad in [check(self.west, "P1R1"), check(self.east, "P1R0"), check(self.east, "U1R1"),
                    check(self.east, "U0R9"), check(self.east, "P01R1"), dict(initial, repair=0),
                    dict(initial, accepted=1), dict(initial, accepted=True, error="failed"),
                    dict(initial, accepted=True, flags=["blocked"]), dict(initial, result_ids=["copy"]),
                    dict(check(self.east), context_ids=["copy"]), check(finding("Mix", "dock island")),
                    dict(initial, response={}), {"stage": "scope_review"}, graph, None]:
            with self.subTest(bad=bad):
                self.invalid([graph, bad])
        for bad in [dict(graph, error=True), dict(graph, sources=["copy"]),
                    dict(graph, sources=["dock", "island"]), node(finding("Bad", "dock dock")),
                    node(finding("Bad", "label")), node(finding("Bad", "dock", "dock"))]:
            self.invalid([bad])
        self.invalid([initial, graph])
        self.invalid([graph, initial, initial])
        self.invalid([graph, initial], {"C0": candidate(self.east)})
        self.invalid([graph, initial], {"C1": dict(text="x", spans=["missing"])})

    def test_map_windows_spans_and_bindings(self):
        graph = node(dict(self.east, bindings={"conditions": ["dock"]}))
        self.invalid([graph])
        graph["edges"] = {"conditions": ["dock"]}
        self.ledger([graph])
        self.invalid([check(self.west, accepted=True), node(sources="vans")])
        self.invalid([dict(graph, registrations={"run": ["island"]})])
        self.spans["port#a0"] = span("port#a0", "Dispatch.")
        self.invalid([graph])
        self.spans["port#a0"]["key"] = "port"
        self.spans["dock"]["id"] = "copy"
        self.invalid([graph])

    def test_empty_and_failed_maps_preserve_report_positions(self):
        events = [dict(node(key="port", sources="island"), error="timeout"), node(self.east)]
        self.assertEqual(self.ledger(events)["observations"], [])
        events.append(check(self.east, "P2R1", error="timeout"))
        out = self.ledger(events)
        self.assertEqual(out["observations"][0]["acceptance_status"], "none")
        self.assertEqual(out["checks"]["2"]["outcome"], "error")

    def test_detached_deterministic_json_without_prose(self):
        events = [node(self.east), check(self.east, "P1R1", error="secret error")]
        raw = {"C2": candidate(self.west), "C1": candidate(self.east)}
        before = deepcopy((events, self.spans, raw))
        out = self.ledger(events, raw)
        encoded = json.dumps(out, allow_nan=False)
        self.assertEqual(encoded, json.dumps(self.ledger(events, dict(reversed(raw.items())))))
        self.assertEqual(out, json.loads(encoded))
        for text in (self.east["text"], self.west["text"], "secret error", self.spans["dock"]["text"]):
            self.assertNotIn(text, encoded)
        self.assertEqual(out["observations"][0]["text_sha256"],
                         sha256(self.east["text"].encode()).hexdigest())
        out["candidates"]["C1"]["spans"].clear()
        out["checks"]["1"]["result_ids"].clear()
        self.assertEqual((events, self.spans, raw), before)
