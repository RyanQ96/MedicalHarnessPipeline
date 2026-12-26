"""Fictional workshop reports. Exercise native builders without retrieval or models."""

from collections import defaultdict
from copy import deepcopy
from itertools import product
import json
import unittest

from medharness import _writer_contract as wc, comparison_completion, full_writer, study_binding
from medharness.pipeline import Harness, State
from research.observation_store26.condition_residual import render


RESULT, CONDITION, SPARE = "pine#a0", "pine#a1", "pine#a2"
LOCAL = "The dial moved two marks."
METHOD = "We used velvet or cotton covers in winter only."
PEER = "In WINTER the other dial used cotton or velvet."
FIRST = (["U1"], LOCAL)
SECOND = (["U2"], PEER)
ALL = ["cotton", "velvet", "winter"]


def _paper(state, key, result):
    doc = state.docs[key] = dict(key=key, pmid=key, title="Dial workshop", year=2040,
                                 abstract="\n".join([result, METHOD, "The rim was silver."]))
    lines = Harness.spans_of(None, doc)
    state.spans.update({sp["id"]: sp for sp in lines})
    graph = study_binding.graph(lines, dict(conditions=3, population=4))
    node = dict(stage="study_map", error=None, **graph)
    state.events.append(node)
    return node


def _check(state, card, count=1):
    path = card["spans"]
    event = dict(stage="report_check", key=state.spans[path[0]]["key"], candidate=deepcopy(card),
                 accepted=True, flags=[], error=None, result_ids=path[:count], context_ids=path[count:])
    state.events.append(event)
    return event


def _hit(position=1, excerpt=2, sid=CONDITION, terms=ALL):
    return dict(position=position, excerpt=excerpt, sid=sid, terms=list(terms))


def _reverse(mapping):
    pairs = list(mapping.items())
    mapping.clear()
    mapping.update(reversed(pairs))


class ConditionResidualTests(unittest.TestCase):
    def setUp(self):
        s = self.state = State("fiction", "Which covers in winter, velvet or COTTON?")
        self.node = _paper(s, "pine", LOCAL)
        _paper(s, "oak", PEER)
        _paper(s, "ash", "A third dial stood still.")
        s.answer = [
            dict(text="Two marks on the dial.", spans=[RESULT, CONDITION]),
            dict(text="Other workshop.", spans=["oak#a0"]),
            dict(text="A silver rim.", spans=[SPARE]),
            dict(text="Third workshop.", spans=["ash#a0"]),
        ]
        self.check = _check(s, s.answer[0])

    def inputs(self, *draft, extras=None):
        s = self.state
        payload, aliases, _ = full_writer.project(s)
        uses, sentences = [], []
        for links, text in draft or (FIRST, SECOND):
            uses.append(list(links))
            sentences.append(dict(uses=list(dict.fromkeys(links)), text=text))
        rows = full_writer.expand(payload, dict(sentences=sentences))
        inverse = {sid: label for label, sid in aliases.items()}
        for i, added in (extras or {}).items():
            rows[i - 1]["source_ids"].extend(inverse[s] for s in added)
        native = comparison_completion.request(s.question, payload["sources"], rows, explicit=True)
        return s, payload, aliases, uses, rows, native

    def check_render(self, args, *hits):
        native = args[-1]
        before = repr(args)
        out, audit = render(*args)
        self.assertEqual(repr(args), before)
        self.assertEqual(type(out), tuple)
        self.assertEqual(json.loads(json.dumps(audit)), list(hits))
        self.assertEqual(audit, list(hits))
        expected = deepcopy(native[1])
        for hit in hits:
            row = expected["positions"][hit["position"] - 1]
            row.setdefault("condition_cues", []).append(dict(excerpt=hit["excerpt"], terms=hit["terms"]))
        self.assertEqual(json.dumps(out[1:]), json.dumps((expected, native[2])))
        if hits:
            self.assertTrue(out[0].startswith(native[0]))
            self.assertTrue(out[0][len(native[0]):].strip())
        else:
            self.assertEqual(json.dumps(out), json.dumps(native))
            self.assertEqual(wc.wire("write", *out), wc.wire("write", *native))
        return out, audit

    def refused(self, args):
        before = repr(args)
        with self.assertRaises(ValueError):
            render(*args)
        self.assertEqual(repr(args), before)

    def test_exact_local_delta_and_optional_guide(self):
        args = self.inputs()
        (system, data, _), _ = self.check_render(args, _hit())
        guide = system[len(args[-1][0]):]
        for phrase in ("optional", "alternatives", "limits", "symmetry", "background",
                       "supported claim", "effect", "reference group"):
            self.assertIn(phrase, guide)
        delta = guide + json.dumps(data["positions"][0]["condition_cues"])
        for hidden in ("pine", "oak", "U1", "S1", "fiction", PEER, METHOD, "silver"):
            self.assertNotIn(hidden, delta)

    def test_first_eligible_occurrence_in_answer_order_and_overlapping_pair(self):
        s = self.state
        s.answer[2]["spans"] = [SPARE, RESULT, CONDITION]
        # U3 carries the same address, but has no role proof for its own path.
        untyped = (["U3"], "The rim was silver.")
        pair = (["U3", "U1"], LOCAL)
        self.check_render(self.inputs(untyped, SECOND, pair, FIRST), _hit(3, 3))
        self.check_render(self.inputs(FIRST, pair, SECOND, FIRST), _hit())
        self.check_render(self.inputs(untyped, SECOND))
        self.check_render(self.inputs((["U1", "U1"], LOCAL), (["U2", "U2"], PEER)), _hit())

    def test_excluded_finding_does_not_shift_card_history(self):
        self.state.answer.insert(0, dict(text="Both dials.", spans=[RESULT, "oak#a0"]))
        self.check_render(self.inputs(SECOND, FIRST), _hit(2))

    def test_verified_result_veto_is_local_and_order_independent(self):
        s = self.state
        s.answer[2]["spans"] = [CONDITION, SPARE]
        _check(s, s.answer[2])
        for links in (["U3"], ["U1", "U3"], ["U3", "U1"]):
            with self.subTest(links=links):
                conflict = (links, "One cover was used.")
                self.check_render(self.inputs(SECOND, conflict))
                self.check_render(self.inputs(conflict, FIRST, SECOND), _hit(2))
        self.check_render(self.inputs(), _hit())

    def test_two_receivers_independent_and_later_peer_sufficient(self):
        s = self.state
        s.answer[3]["spans"].append("ash#a1")
        _check(s, s.answer[3])
        third = (["U4"], "That dial stood still in winter.")
        self.check_render(self.inputs(third, FIRST, SECOND, FIRST),
                          _hit(1, 2, "ash#a1", ["cotton", "velvet"]), _hit(2))

    def test_all_two_report_mention_patterns_including_reciprocal_cues(self):
        s = self.state
        s.answer[1]["spans"].append("oak#a1")
        _check(s, s.answer[1])
        # Each term can appear in neither draft, either one, or both.
        for owners in product(("", "a", "b", "ab"), repeat=len(ALL)):
            with self.subTest(owners=owners):
                words = dict(zip(ALL, owners))
                a = {w for w in words if "a" in words[w]}
                b = {w for w in words if "b" in words[w]}
                first = (["U1"], "One dial " + " ".join(sorted(a)) + ".")
                second = (["U2"], "Next dial " + " ".join(sorted(b)) + ".")
                hits = []
                if b - a:
                    hits.append(_hit(terms=sorted(b - a)))
                if a - b:
                    hits.append(_hit(2, 2, "oak#a1", sorted(a - b)))
                self.check_render(self.inputs(first, second), *hits)

    def test_no_peer_or_same_report_or_peer_excerpt_only(self):
        self.check_render(self.inputs(FIRST))
        self.check_render(self.inputs(FIRST, (["U3"], PEER)))
        self.state.answer[1]["text"] = PEER
        self.check_render(self.inputs(FIRST, (["U2"], "The other dial moved.")))
        self.state.question = "How far did it move?"
        self.check_render(self.inputs())

    def test_cross_report_neither_receives_nor_triggers(self):
        self.check_render(self.inputs((["U1", "U4"], LOCAL), SECOND))
        self.check_render(self.inputs(FIRST, (["U2", "U4"], PEER)))
        self.check_render(self.inputs((["U1", "U4"], LOCAL), SECOND, FIRST), _hit(3))
        # A separate single-report mention suffices even with another ambiguous mention.
        self.check_render(self.inputs(FIRST, (["U2", "U4"], PEER), SECOND), _hit())

    def test_added_addresses_neither_receive_nor_trigger_even_within_report(self):
        self.check_render(self.inputs(extras={1: [SPARE]}))
        self.check_render(self.inputs(extras={2: ["ash#a0"]}))
        self.check_render(self.inputs(FIRST, SECOND, FIRST, extras={1: [SPARE, "ash#a0"]}), _hit(3))
        self.state.answer[3]["spans"] = ["oak#a1"]
        self.check_render(self.inputs(extras={2: ["oak#a1"]}))

    def test_all_mentions_veto_per_term_even_on_skipped_or_later_rows(self):
        mixed = (["U4", "U3"], "They used cotton.")
        added = (["U4"], "The rim had velvet.")
        self.check_render(self.inputs(FIRST, SECOND, mixed, added, extras={4: [SPARE]}),
                          _hit(terms=["winter"]))
        self.check_render(self.inputs(FIRST, SECOND, (["U3"], PEER)))
        self.check_render(self.inputs(FIRST, SECOND, (["U4"], PEER), extras={3: [SPARE]}))
        self.check_render(self.inputs((["U1"], "In winter the dial moved."), SECOND),
                          _hit(terms=["cotton", "velvet"]))

    def test_exact_token_rule_including_unicode_and_no_stemming(self):
        s = self.state
        text = "Quartz-quartz, during, amber, 2indigo, copper2, _silver, cerulean_, écotton, timberé."
        s.question = text + " Velvets? Winters? During?"
        doc = s.docs["pine"]
        doc["abstract"] = doc["abstract"].replace(METHOD, text + " Velvet winter.")
        s.spans.update({sp["id"]: sp for sp in Harness.spans_of(None, doc)})
        self.check_render(self.inputs(FIRST, (["U2"], text.upper() + " Velvet winters.")),
                          _hit(terms=["during", "quartz"]))

    def test_only_conditions_edge_and_only_on_the_cited_address(self):
        for role in ("identity", "population", "intervention", "comparator", "condition"):
            with self.subTest(role=role):
                self.node["edges"] = {role: [CONDITION]}
                self.check_render(self.inputs())
        self.node["edges"] = dict(conditions=[SPARE], population=[CONDITION])
        self.check_render(self.inputs())
        self.node["edges"] = dict(conditions=[CONDITION], population=[CONDITION])
        self.check_render(self.inputs(), _hit())

    def test_title_result_and_other_context_cannot_supply_the_word(self):
        s = self.state
        doc = s.docs["pine"]
        doc.update(title=METHOD, abstract="\n".join([METHOD, "The dial had a rim.", METHOD]))
        s.spans.update({sp["id"]: sp for sp in Harness.spans_of(None, doc)})
        s.answer[0]["spans"] = [RESULT, "pine#t", CONDITION, SPARE]
        s.events.remove(self.check)
        _check(s, s.answer[0])
        for sid in ("pine#t", RESULT, CONDITION):
            with self.subTest(sid=sid):
                self.node["edges"]["conditions"] = [sid]
                self.check_render(self.inputs())
        self.node["edges"]["conditions"] = [SPARE]
        self.check_render(self.inputs(), _hit(1, 4, SPARE))

    def test_ambiguous_or_failed_map_is_not_a_hint(self):
        s = self.state
        s.events.remove(self.node)
        base = list(s.events)
        for maps in ([], [self.node, self.node], [dict(self.node, error=True), self.node],
                     [self.node, dict(self.node, edges={})]):
            with self.subTest(maps=maps):
                s.events = base + maps
                self.check_render(self.inputs())
        s.events = base + [self.node, dict(self.node, key="oak")]
        self.check_render(self.inputs(), _hit())  # ambiguity elsewhere is local to that report

    def test_no_synthetic_map_source_or_indirect_link(self):
        s = self.state
        s.events.remove(self.node)
        invalid = [dict(self.node, **patch) for patch in (
            dict(stage="report_read"), dict(key="ash"), dict(error="timeout"), dict(error=0),
            dict(repair=True), dict(edges=None), dict(edges={"conditions": CONDITION}),
            dict(edges={"conditions": [CONDITION, SPARE]}), dict(edges={"conditions": [CONDITION] * 2}),
            dict(edges={"conditions": ["oak#a0"]}), dict(sources=[RESULT, SPARE]),
            dict(sources=[CONDITION, CONDITION]), dict(sources=(CONDITION,)), dict(sources=None),
        )]
        invalid.extend({k: v for k, v in self.node.items() if k != missing}
                       for missing in ("sources", "edges", "error", "key", "stage"))
        for node in invalid:
            with self.subTest(node=node):
                s.events.append(node)
                self.check_render(self.inputs())
                s.events.pop()

    def test_unknown_repaired_or_mismatched_roles_never_borrow_a_check(self):
        s = self.state
        s.events.remove(self.check)
        base = list(s.events)
        different = dict(self.check, candidate=dict(text="A different finding.", spans=[RESULT, CONDITION]))
        changes = [
            dict(accepted=False), dict(accepted=1), dict(flags=["flag"]), dict(error="failed"),
            dict(stage="study_check"), dict(stage="study_check", repair=True), dict(repair=True),
            dict(orientation="match"), dict(orientation_span=RESULT), dict(role_witness="mark"),
            dict(key="oak"), dict(result_ids=[]), dict(result_ids=[CONDITION]),
            dict(result_ids=[RESULT, CONDITION], context_ids=[]), dict(context_ids=[]),
            dict(candidate=dict(s.answer[0], spans=[CONDITION, RESULT])),
        ]
        cases = [[], [different], [self.check, deepcopy(self.check)],
                 [self.check, dict(self.check, repair=True)]]
        cases.extend([dict(self.check, **patch)] for patch in changes)
        for checks in cases:
            with self.subTest(checks=checks):
                s.events = base + checks
                self.check_render(self.inputs())

    def test_study_check_suffix_after_multiple_results_without_explicit_context(self):
        s = self.state
        s.answer[0]["spans"] = [RESULT, SPARE, CONDITION]
        self.check.update(stage="study_check", repair=False, result_ids=[RESULT, SPARE],
                          candidate=deepcopy(s.answer[0]))
        del self.check["context_ids"]
        self.check_render(self.inputs(), _hit(1, 3))

    def test_unused_card_with_same_text_or_same_path_supplies_no_roles(self):
        card = self.state.answer[2]
        card["spans"] = [RESULT, CONDITION]
        self.check_render(self.inputs((["U3"], LOCAL), SECOND))
        card.update(text=self.check["candidate"]["text"], spans=[SPARE, CONDITION])
        self.check_render(self.inputs((["U3"], LOCAL), SECOND))

    def test_fulltext_condition_validated_at_exact_passage(self):
        s = self.state
        doc = s.docs["pine"]
        passage = dict(text="A spare knob.\n" + METHOD, section="Covers")
        doc.update(pmcid="book", passages={"book:dials": passage})
        lines = Harness.spans_of(None, doc)
        sid = lines[-1]["id"]
        s.spans[sid] = lines[-1]
        self.node.update(study_binding.graph(lines, dict(conditions=len(lines))))
        s.answer[0]["spans"] = [RESULT, sid]
        _check(s, s.answer[0])
        self.check_render(self.inputs(), _hit(1, 2, sid))
        passage["text"] = METHOD  # same text now at a different sentence index
        self.refused(self.inputs())
        passage["text"] = "A spare knob.\n" + METHOD
        passage["section"] = "Other"
        self.refused(self.inputs())

    def test_no_free_text_side_channel_or_other_evidence(self):
        class Structural(dict):
            def get(self, key, default=None):
                if key in ("findings", "usage", "reason", "response", "name", "registrations"):
                    raise AssertionError("unrelated event field read")
                return super().get(key, default)

        s = self.state
        expected = render(*self.inputs())
        s.events = [Structural(e, usage=object(), response=object(), findings=object()) for e in s.events]
        s.evidence = ["unrelated"]
        s.plan = {"terms": ["unseen"]}
        s.spans["unrelated"] = object()
        self.assertEqual(render(*self.inputs()), expected)

    def test_forged_evidence_even_when_every_projection_agrees(self):
        s = self.state
        for sid, patch in [(CONDITION, dict(text="Winter was invented.")), (RESULT, dict(section="Other")),
                           ("oak#a0", dict(text="Different peer.")), (CONDITION, dict(view="title"))]:
            with self.subTest(sid=sid, patch=patch):
                prior = s.spans[sid]
                s.spans[sid] = dict(prior, **patch)
                self.refused(self.inputs())
                s.spans[sid] = prior
        s.docs["pine"]["abstract"] = LOCAL
        self.refused(self.inputs())

    def test_skipped_rows_still_require_original_sources(self):
        s = self.state
        s.spans[SPARE]["text"] = "Changed."
        self.refused(self.inputs(extras={1: [SPARE]}))
        self.refused(self.inputs(FIRST, (["U3", "U4"], PEER)))

    def test_bad_expansions_including_invalid_suffixes(self):
        for edit in ("drop", "reverse", "insert", "replace", "duplicate", "repeat_extra", "unknown", "int"):
            with self.subTest(edit=edit):
                args = self.inputs(extras={1: [SPARE]})
                _, payload, _, _, rows, native = args
                a, b, c = rows[0]["source_ids"]
                ids = {"drop": [a], "reverse": [b, a], "insert": [a, c, b], "replace": [a, c],
                       "duplicate": [a, b, b], "repeat_extra": [a, b, c, c], "unknown": [a, b, "S999"],
                       "int": [a, b, 1]}[edit]
                rows[0]["source_ids"] = ids
                if edit not in ("unknown", "int"):
                    native = comparison_completion.request(payload["question"], payload["sources"], rows,
                                                           explicit=True)
                self.refused((*args[:-1], native))

    def test_malformed_draft_or_links(self):
        for links in ([], ["U0"], ["U1", "U2", "U1"], ["U1", 1], "U1", ("U1",), ["U2"]):
            with self.subTest(links=links):
                args = self.inputs()
                args[3][0] = links
                self.refused(args)
        for patch in (dict(extra=1), dict(text=" "), dict(text=1),
                      dict(source_ids=()), dict(source_ids=[])):
            with self.subTest(patch=patch):
                args = self.inputs()
                args[4][0].update(patch)
                self.refused(args)
        s, p, a, uses, rows, native = self.inputs()
        for u, r in ((uses, []), ([], rows), (uses[:1], rows), (tuple(uses), rows),
                     (uses, tuple(rows)), (uses * 6, rows * 6)):
            self.refused((s, p, a, u, r, native))

    def test_projection_aliases_and_native_nested_key_order(self):
        for get in (lambda p, a, n: p, lambda p, a, n: p["cards"][0], lambda p, a, n: p["sources"],
                    lambda p, a, n: next(iter(p["sources"].values())), lambda p, a, n: a,
                    lambda p, a, n: n[1], lambda p, a, n: n[1]["positions"][0],
                    lambda p, a, n: n[1]["positions"][0]["excerpts"][0],
                    lambda p, a, n: n[2], lambda p, a, n: n[2]["properties"]):
            args = self.inputs()
            # Break native's shared source dicts to test each validation independently.
            native = deepcopy(args[-1])
            mapping = get(args[1], args[2], native)
            with self.subTest(keys=list(mapping)):
                _reverse(mapping)
                self.refused((*args[:-1], native))

    def test_stale_projection_and_w2_rejected_even_without_a_hit(self):
        for changed in ("card", "alias", "source", "system", "draft", "excerpt", "schema", "tuple", "row"):
            with self.subTest(changed=changed):
                args = self.inputs(FIRST)
                s, p, a, _, rows, native = args
                system, data, schema = deepcopy(native)
                if changed == "card":
                    p["cards"][-1]["text"] += " changed"
                elif changed == "alias":
                    a["S1"] = a["S2"]
                elif changed == "source":
                    p["sources"]["S1"]["year"] = 2040.0
                elif changed == "system":
                    system = comparison_completion.request(s.question, p["sources"], rows)[0]
                elif changed == "draft":
                    data["positions"][0]["draft"] = PEER
                elif changed == "excerpt":
                    data["positions"][0]["excerpts"][0]["text"] = "Forged."
                elif changed == "schema":
                    schema["properties"]["sentence1"]["minLength"] = True
                elif changed == "row":
                    rows[0]["text"] = PEER
                request = (system, data, schema)
                self.refused((*args[:-1], list(request) if changed == "tuple" else request))

    def test_missing_addresses_cannot_insert_default_values(self):
        s = self.state
        for field, missing in (("docs", "pine"), ("spans", CONDITION)):
            args = self.inputs()
            original = getattr(s, field)
            partial = defaultdict(dict, original)
            del partial[missing]
            setattr(s, field, partial)
            self.refused(args)
            self.assertNotIn(missing, partial)
            setattr(s, field, original)

    def test_projection_cannot_insert_missing_fields_on_nested_records(self):
        s = self.state
        for owner, key, field in ((s.spans, CONDITION, "text"), (s.docs, "pine", "year")):
            args = self.inputs()
            original = owner[key]
            owner[key] = defaultdict(str, original)
            del owner[key][field]
            self.refused(args)
            self.assertNotIn(field, owner[key])
            owner[key] = original

    def test_detached_on_hit_and_no_op_including_repeated_excerpts(self):
        for draft, expected in [((FIRST, FIRST, SECOND), [_hit()]), ((FIRST, FIRST), [])]:
            args = self.inputs(*draft)
            before = repr(args)
            out, audit = self.check_render(args, *expected)
            self.assertEqual((out, audit), render(*args))
            first, second = out[1]["positions"][:2]
            first["excerpts"][0].clear()
            self.assertTrue(second["excerpts"][0])
            out[2]["properties"].clear()
            if expected:
                audit[0]["terms"].clear()
                self.assertEqual(first["condition_cues"][0]["terms"], ALL)
            out[1]["positions"].clear()
            self.assertEqual(before, repr(args))
            self.check_render(args, *expected)


if __name__ == "__main__":
    unittest.main()
