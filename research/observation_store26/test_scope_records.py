"""Fictional paper gliders. No model, retrieval, recorded runs or external data."""

from collections import defaultdict
from copy import deepcopy
import json
import unittest

from medharness import scope_synthesis as scope, study_binding
from medharness.pipeline import Harness, State
from research.observation_store26.scope_records import render


PICK, REVISION, APPEAL = "scope_pick", "scope_revision", "scope_appeal"
A, B, C, D = ("fern#a0", "fern#a1", "fern#a2", "pond#a0")


def _native(state, shared, stage, ids):
    if stage == PICK:
        return scope._pick_request(state, shared, "G", 4)
    revision = scope._revision_request(state, shared, ids)
    if stage == REVISION:
        return revision
    request = scope._appeal_request(state, *shared[:2], revision[1]["proposals"], facet_appeal=False)
    return tuple(request[k] for k in ("system", "data", "schema", "limit"))


class ScopeRecordsTests(unittest.TestCase):
    def setUp(self):
        s = self.state = State("fiction", "How far and how straight did the paper gliders fly?")
        self.nodes = {}
        for key, title, abstract in [
            ("fern", "Fern gliders", "Square wings were folded twice.\n"
             "The blue glider flew farther and turned left.\nThe striped tail cost more."),
            ("pond", "Pond gliders", "The blue glider flew a shorter distance."),
        ]:
            doc = s.docs[key] = dict(key=key, pmid=key, title=title, abstract=abstract, year=2031)
            lines = Harness.spans_of(None, doc)
            s.spans.update({sp["id"]: sp for sp in lines})
            node = study_binding.graph(lines, dict(name=title, identity=1, population=2,
                                                   conditions=3, comparator=4))
            self.nodes[key] = dict(node, stage="study_map", error=None)
        self.pool = {
            "far": dict(text="The blue glider flew farther.", spans=[B, A]),
            "fold": dict(text="The wings were folded twice.", spans=[A, B]),
            "turn": dict(text="With folded wings the blue glider turned left.", spans=[B, A]),
            "cost": dict(text="The striped tail cost more.", spans=[C]),
            "short": dict(text="The blue glider flew a shorter distance.", spans=[D]),
            "both": dict(text="Both designs used blue gliders.", spans=[B, D, A]),
        }
        self.shared = self.pool, self.nodes, [dict(part="Glider observations", ids=list(self.pool))]
        s.answer = [self.pool["fold"]]
        s.events = [
            dict(stage="study_check", key="fern", candidate=self.pool["far"], result_ids=[B],
                 accepted=True, repair=False, error=None, flags=[]),
            dict(stage="report_check", key="fern", candidate=self.pool["fold"], result_ids=[A],
                 context_ids=[B], accepted=True, error=None, flags=[]),
            dict(stage="report_check", key="fern", candidate=self.pool["turn"], result_ids=[B, A],
                 context_ids=[], accepted=True, error=None, flags=[]),
        ]

    def request(self, stage, ids=("turn", "fold", "far")):
        return _native(self.state, self.shared, stage, ids)

    def data(self, stage=APPEAL, ids=("turn", "fold", "far")):
        return render(self.state, self.shared, stage, self.request(stage, ids))[1]

    def refused(self, stage, native):
        before = repr((self.state, self.shared, native))
        with self.assertRaises(ValueError):
            render(self.state, self.shared, stage, native)
        self.assertEqual(before, repr((self.state, self.shared, native)))

    def test_native_prefix_order_status_and_identical_records(self):
        guides, records = [], {}
        for stage, ids in [(PICK, list(self.pool)), (REVISION, ["turn", "short", "fold", "far"]),
                           (APPEAL, ["fold", "far"])]:
            native = self.request(stage, ids)
            before = repr((self.state, self.shared, native))
            out = render(self.state, self.shared, stage, native)
            system, data, schema, limit = out
            self.assertEqual(out, render(self.state, self.shared, stage, native))
            self.assertTrue(system.startswith(native[0]))
            guides.append(system[len(native[0]):])
            self.assertEqual(json.dumps(schema), json.dumps(native[2]))
            self.assertEqual(limit, native[3])
            new = ["source_records"] if stage == PICK else ["lines", "source_records"]
            self.assertEqual(list(data), [*native[1], *new])
            self.assertEqual(json.dumps({k: data[k] for k in native[1]}), json.dumps(native[1]))
            self.assertEqual(list(data["source_records"]), ids)
            lines = {sid: self.state.spans[sid]["text"] for i in ids for sid in self.pool[i]["spans"]}
            self.assertEqual(list(data["lines"].items()), list(lines.items()))
            for cid, record in data["source_records"].items():
                wire = json.dumps(record)
                self.assertEqual(wire, records.setdefault(cid, wire))
            # Nothing returned aliases the input, including facets and the native shared schema.
            data["lines"].clear()
            data.get("facets", data.get("proposals")).clear()
            data["source_records"]["far"]["result_ids"].clear()
            schema.clear()
            self.assertEqual(before, repr((self.state, self.shared, native)))
        self.assertTrue(guides[0].strip())
        self.assertEqual(len(set(guides)), 1)
        self.assertEqual(self.state.evidence, [])

    def test_same_report_and_even_identical_paths_keep_separate_roles(self):
        records = self.data()["source_records"]
        for cid, results, context in [("far", [B], [A]), ("fold", [A], [B]), ("turn", [B, A], [])]:
            self.assertEqual(records[cid], dict(
                reports={"fern": dict(source_ids=results + context,
                                      unverified_hints=dict(population=[A], conditions=[B]))},
                result_ids=results, context_ids=context))
        self.assertIsNot(records["turn"]["reports"], records["far"]["reports"])

    def test_interleaved_legacy_path_and_hint_boundaries(self):
        self.state.events.append(dict(self.state.events[0], candidate=self.pool["both"]))
        record = self.data(REVISION, ["both"])["source_records"]["both"]
        self.assertEqual(record, dict(
            source_ids=[B, D, A], result_ids=None, context_ids=None,
            reports={"fern": dict(source_ids=[B, A], unverified_hints=dict(population=[A], conditions=[B])),
                     "pond": dict(source_ids=[D], unverified_hints=dict(population=[D]))}))
        self.pool["cost"]["spans"].append("fern#t")
        hints = self.data(PICK)["source_records"]["cost"]["reports"]["fern"]["unverified_hints"]
        self.assertEqual(hints, dict(identity=["fern#t"], comparator=[C]))

    def test_no_challenge_widening_or_neighbor_sources(self):
        originals = {stage: self.data(stage, ["far"]) for stage in (REVISION, APPEAL)}
        self.state.spans[C]["text"] = "Unrelated stale line."
        self.pool["cost"]["text"] = "Unrelated change."
        del self.state.docs["pond"]
        for stage, before in originals.items():
            self.assertEqual(list(before["lines"]), [B, A])
            self.assertEqual(list(before["source_records"]), ["far"])
            self.assertNotIn(C, json.dumps(before))
            self.assertNotIn("striped", json.dumps(before))
            self.assertNotIn("pond", json.dumps(before))
            self.assertEqual(before, self.data(stage, ["far"]))

    def test_unknown_roles_preserve_all_sources(self):
        check = self.state.events[0]
        for changes in [
            dict(stage="study_repair"), dict(key="pond"), dict(accepted=1), dict(accepted=False),
            dict(error="interrupted"), dict(flags=["flag"]), dict(repair=True), dict(repair=0),
            dict(orientation="match"), dict(orientation_span=B), dict(role_witness="marker"),
            dict(candidate=dict(self.pool["far"], text="The blue glider flew farther!")),
            dict(candidate=dict(self.pool["far"], spans=[A, B])),
            dict(result_ids=[]), dict(result_ids=[A]), dict(result_ids=[A, B]),
            dict(result_ids=[B, A, C]), dict(result_ids=(B,)), dict(context_ids=[]),
            dict(context_ids=[C]), dict(context_ids=None),
        ]:
            with self.subTest(changes=changes):
                self.state.events = [dict(check, **changes)]
                data = self.data(APPEAL, ["far"])
                record = data["source_records"]["far"]
                self.assertEqual((record["result_ids"], record["context_ids"]), (None, None))
                self.assertEqual(record["reports"]["fern"]["source_ids"], [B, A])
                self.assertEqual(list(data["lines"]), [B, A])

    def test_missing_or_ambiguous_check_never_resolved_by_graph_or_order(self):
        check = self.state.events[0]
        other = dict(check, stage="report_check", result_ids=[B, A])
        incomplete = [[{k: v for k, v in check.items() if k != missing}] for missing in
                      ("repair", "accepted", "flags", "error", "key", "candidate", "result_ids")]
        for events in ([], [{}], *incomplete, [check, check], [check, other], [other, check],
                       [check, dict(check, repair=True)], [dict(check, result_ids=None)]):
            self.state.events = events
            r = self.data(PICK)["source_records"]["far"]
            self.assertIsNone(r["result_ids"])
            self.assertIsNone(r["context_ids"])
        self.nodes.clear()
        self.state.events = [dict(deepcopy(check), error=False)]
        self.assertEqual(self.data()["source_records"]["far"],
                         dict(reports={"fern": dict(source_ids=[B, A])}, result_ids=[B], context_ids=[A]))

    def test_no_decision_or_free_text_side_channel(self):
        class Structural(dict):
            def get(self, key, default=None):
                if key in ("response", "reason", "notes", "usage", "answer", "selected"):
                    raise AssertionError("excluded field read")
                return super().get(key, default)

            def __getitem__(self, key):
                return self.get(key)

        expected = [self.data(stage) for stage in (PICK, REVISION, APPEAL)]
        s = self.state
        s.events = [Structural(e, response=object(), reason="ignored", notes=object(), usage=object())
                    for e in s.events]
        s.events.extend([Structural(stage=stage, selected=["cost"], response=object(), reason=object())
                         for stage in (PICK, REVISION, APPEAL, "scope_merge")])
        self.nodes["fern"].update(findings=object(), notes=object(), usage=object())
        s.evidence = ["not-a-source"]
        self.assertEqual(expected, [self.data(stage) for stage in (PICK, REVISION, APPEAL)])
        s.answer = []
        self.shared[2][0]["part"] = "Different navigation."
        pick = self.data(PICK)
        self.assertEqual(expected[0]["source_records"], pick["source_records"])
        self.assertNotEqual(expected[0]["candidates"]["fold"], pick["candidates"]["fold"])
        self.assertEqual(expected[1:], [self.data(stage) for stage in (REVISION, APPEAL)])

    def test_reject_tampering_and_wrong_view(self):
        for stage in (PICK, REVISION, APPEAL):
            system, data, schema, limit = deepcopy(self.request(stage))
            for bad in [(system + "!", data, schema, limit), (system, data, schema, float(limit)),
                        (system, data, dict(schema, extra=True), limit), (system, data, schema),
                        (system, dict(reversed(list(data.items()))), schema, limit)]:
                self.refused(stage, bad)
            if stage == PICK:
                data["candidates"]["fold"]["earlier"] = 1
            else:
                data["proposals"]["far"]["text"] = "Edited claim."
            self.refused(stage, (system, data, schema, limit))
        self.refused(PICK, scope._pick_request(self.state, self.shared, "T", 4))
        self.refused("scope_merge", self.request(PICK))
        request = scope._appeal_request(self.state, self.pool, self.nodes,
                                        self.request(REVISION)[1]["proposals"], facet_appeal=True)
        self.refused(APPEAL, tuple(request.values()))

    def test_reject_reordered_edges_lines_candidates_metadata_and_stale_data(self):
        for field in ("edges", "lines", "candidates"):
            native = deepcopy(self.request(PICK))
            values = native[1][field]
            native[1][field] = list(reversed(values)) if field == "edges" else dict(reversed(list(values.items())))
            self.refused(PICK, native)
        for stage in (REVISION, APPEAL):
            native = deepcopy(self.request(stage))
            row = native[1]["proposals"]["far"]
            row["reports"][0] = dict(reversed(list(row["reports"][0].items())))
            self.refused(stage, native)
            native = deepcopy(self.request(stage))
            native[1]["proposals"]["outside"] = {}
            self.refused(stage, native)
        originals = [(stage, self.request(stage)) for stage in (PICK, REVISION, APPEAL)]
        self.state.docs["fern"]["year"] += 1
        for stage, original in originals:
            self.refused(stage, original)

    def test_missing_sources_never_insert_defaults_on_failure(self):
        for stage in (PICK, REVISION, APPEAL):
            native = self.request(stage)
            for field, missing in [("spans", B), ("docs", "fern")]:
                original = getattr(self.state, field)
                incomplete = defaultdict(dict, original)
                del incomplete[missing]
                setattr(self.state, field, incomplete)
                self.refused(stage, native)
                self.assertNotIn(missing, incomplete)
                setattr(self.state, field, original)

    def test_reject_malformed_sources_even_when_native_agrees(self):
        for obj, patch in [
            (self.pool["far"], dict(spans=[])), (self.pool["far"], dict(spans=[A, A])),
            (self.pool["far"], dict(text=" ")), (self.state.spans[B], dict(id=A)),
            (self.state.spans[B], dict(text="Different line.")), (self.state.spans[B], dict(key="pond")),
            (self.state.docs["fern"], dict(abstract="Different line.")),
            (self.state.docs["fern"], dict(pmid="pond")), (self.nodes["fern"], dict(key="pond")),
            (self.nodes["fern"], dict(sources=[A])), (self.nodes["fern"], dict(sources=[A, B, B])),
            (self.nodes["fern"], dict(edges={"unknown": [B]})),
        ]:
            with self.subTest(patch=patch):
                original = obj.copy()
                obj.update(patch)
                self.refused(APPEAL, self.request(APPEAL, ["far"]))
                obj.update(original)
        self.nodes["fern"]["edges"]["conditions"] = [D]
        self.refused(PICK, self.request(PICK))
        self.refused(REVISION, self.request(REVISION, ["both"]))

    def test_full_passage_without_truncation_and_wrong_owner(self):
        s = self.state
        text = "Long folded tail " * 500 + "ended here."
        doc = s.docs["book"] = dict(key="book", pmcid="book", pmid=None, title="",
                                    passages={"book:wing": dict(text=text, section="Wings")})
        span, = Harness.spans_of(None, doc)
        sid = span["id"]
        s.spans[sid] = span
        self.pool["tail"] = dict(text="The folded tail was long.", spans=[sid])
        native = self.request(APPEAL, ["tail"])
        self.assertEqual(self.data(APPEAL, ["tail"])["lines"], {sid: text})
        doc.update(pmid="book", pmcid="elsewhere")
        self.refused(APPEAL, native)


if __name__ == "__main__":
    unittest.main()
