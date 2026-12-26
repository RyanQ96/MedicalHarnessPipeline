"""Neutral, invented paper-craft observations. Run this file in isolation."""

import json
import unittest
from copy import deepcopy

if __package__:
    from .result_identity import propose
else:
    from result_identity import propose


NAME = "Copper Lantern Study"
EXT = NAME + " Extension"
OTHER = "Velvet Kite Trial"
DEF = f"The {NAME} (CLS) counted 91 folds."
RESULT = "In CLS, we counted 4 stars."
CLAIM = f"In the {NAME}, we counted 4 stars."


def report(*lines):
    spans = {sid: dict(id=sid, key="paper", text=line, view="abstract")
             for sid, line in zip("drxyz"[:len(lines)], lines, strict=True)}
    node = dict(key="paper", sources=list(spans), name=OTHER, edges={"identity": ["d"]},
                registrations={}, findings=[])
    return node, spans


def run_case(definition=DEF, result=RESULT, claim=CLAIM, *extra, results=None, context=None):
    node, spans = report(definition, result, *extra)
    return propose(node, spans, ["r"] if results is None else results,
                   [] if context is None else context, claim)


class IdentityTest(unittest.TestCase):
    def test_four_literal_slices(self):
        line = "🪁  The Copper Lantern Study (CLS) counted 91 folds."
        result = "★ In CLS, we counted 4 stars."
        claim = "☀ In the Copper Lantern Study, we counted 4 stars."
        edges = run_case(line, result, claim)
        self.assertEqual(edges, [dict(
            kind="identity_proposal_only", key="paper",
            claim_name=dict(sid=None, start=9, end=29, text=NAME),
            result_alias=dict(sid="r", start=5, end=8, text="CLS"),
            definition=dict(role="additional",
                            name=dict(sid="d", start=7, end=27, text=NAME),
                            alias=dict(sid="d", start=29, end=32, text="CLS")))])
        self.assertNotIn("91", json.dumps(edges))

    def test_reverse_offsets_and_context(self):
        definition = f"From CLS (  {NAME} ), 19 rings."
        edge, = run_case(definition, context=["d"])
        d = edge["definition"]
        self.assertEqual(d["role"], "context")
        self.assertEqual(d["alias"], dict(sid="d", start=5, end=8, text="CLS"))
        self.assertEqual(d["name"], dict(sid="d", start=12, end=32, text=NAME))

    def test_result_can_contain_the_definition(self):
        for line in (DEF, f"CLS ({NAME}) counted 4 stars."):
            with self.subTest(line=line):
                edge, = run_case(line, results=["d"])
                self.assertEqual(edge["definition"]["role"], "result")
                self.assertEqual(edge["definition"]["alias"], edge["result_alias"])
                for field in ("alias", "name"):
                    part = edge["definition"][field]
                    self.assertEqual(part["text"], line[part["start"]:part["end"]])

    def test_parent_extension_and_neighbor(self):
        node, spans = report(DEF, RESULT, f"CLS-E ({EXT}) used strips.",
                             "CLS-E counted 2 stars.", f"{OTHER} (VKT) colored rings.")
        node.update(name=NAME, edges={"identity": ["d"]})
        for result, name, label, source in (("r", NAME, "CLS", "d"), ("y", EXT, "CLS-E", "x")):
            with self.subTest(name=name):
                edge, = propose(node, spans, [result], [], f"In {name}, we counted stars.")
                self.assertEqual(edge["claim_name"]["text"], name)
                self.assertEqual(edge["result_alias"]["text"], label)
                self.assertEqual(edge["definition"]["name"]["sid"], source)
                for wrong in ({NAME, EXT, OTHER} - {name}):
                    self.assertEqual(propose(node, spans, [result], [], f"In {wrong}, stars."), [])

    def test_both_names_defined_on_one_line(self):
        line = f"The {NAME} (CLS) and the {EXT} (CLS-X) used paper."
        for name, label in ((NAME, "CLS"), (EXT, "CLS-X")):
            edge, = run_case(line, f"{label} had strips.", f"{name} had strips.")
            piece = edge["definition"]["name"]
            self.assertEqual(piece["text"], name)
            self.assertEqual(piece["start"], line.index(name + " ("))

    def test_substudy_and_unrelated_study_have_their_own_labels(self):
        sub = f"{NAME} Substudy"
        node, spans = report(DEF, f"{sub} (CLS-S) used string.", "CLS-S counted stars.",
                             f"{OTHER} (VKT) used paper.", "VKT counted rings.")
        node.update(name=NAME)
        for sid, name, label in (("x", sub, "CLS-S"), ("z", OTHER, "VKT")):
            edge, = propose(node, spans, [sid], [], f"{name} counted shapes.")
            self.assertEqual(edge["result_alias"]["text"], label)
            self.assertEqual(propose(node, spans, [sid], [], CLAIM), [])

    def test_distinct_versioned_studies(self):
        line = "Ink Cloud Trial II (ICT-2) used paper."
        claim = "Ink Cloud Trial II counted stars."
        old = "Ink Cloud Trial (ICT) used cloth."
        edge, = run_case(line, "ICT-2 counted stars.", claim, old)
        self.assertEqual(edge["definition"]["name"]["text"], "Ink Cloud Trial II")
        self.assertEqual(run_case(line, "ICT counted stars.", claim, old), [])

    def test_study_marker_after_parenthesis(self):
        edge, = run_case("In the Cedar Loom (CL) study, we used thread.",
                         "CL had 3 spools.", "Cedar Loom had 3 spools.")
        self.assertEqual(edge["claim_name"]["text"], "Cedar Loom")

    def test_study_of_and_trial_of_names(self):
        for name in ("Study of Paper Cranes", "Trial of Paper Cranes"):
            for line in (f"Results of the {name} (PC) included 3 shapes.", f"PC ({name}) used paper."):
                with self.subTest(line=line):
                    edge, = run_case(line, "Results: PC had 3 shapes.", f"The {name} had 3 shapes.")
                    self.assertEqual(edge["definition"]["name"]["text"], name)

    def test_native_ids_and_opaque_ids(self):
        node, spans = report(DEF, RESULT, "The title has a different topic.")
        spans = {sid: dict(spans[old], id=sid, view=view) for old, sid, view in (
            ("x", "paper#t", "title"), ("d", "paper#a0", "abstract"),
            ("r", "section-4.s2", "fulltext"))}
        node.update(sources=list(spans), edges={})
        edge, = propose(node, spans, ["section-4.s2"], ["paper#t"], CLAIM)
        self.assertEqual(edge["definition"]["alias"]["sid"], "paper#a0")
        self.assertEqual(edge["result_alias"]["sid"], "section-4.s2")

    def test_only_labelled_result_gets_an_edge(self):
        node, spans = report(DEF, RESULT, "Two strips were left.", "The group used paper.")
        spans["r"]["view"] = "fulltext"
        for ids in (["x", "r"], ["r", "x"]):
            edge, = propose(node, spans, ids, ["y"], CLAIM)
            self.assertEqual(edge["result_alias"]["sid"], "r")
        self.assertEqual(propose(node, spans, ["x"], ["r", "d"], CLAIM), [])

    def test_numeric_parenthesis_is_not_an_expansion(self):
        edge, = run_case(result="CLS (n=3) had 4 stars.")
        self.assertEqual(edge["result_alias"]["text"], "CLS")

    def test_no_result_or_definition_substitution(self):
        for definition in (NAME, "CLS appeared in a list.", f"{NAME}, also called CLS.",
                           f"{NAME} (CL)", "Registration 12345678 for CLS.", f"{NAME} [CLS]"):
            with self.subTest(definition=definition):
                self.assertEqual(run_case(definition), [])
        self.assertEqual(run_case(DEF, "Four stars.", CLAIM, RESULT, context=["x"]), [])
        self.assertEqual(run_case(DEF, RESULT, "CLS had 4 stars."), [])
        self.assertEqual(run_case(DEF, RESULT, "The study had 4 stars."), [])
        self.assertEqual(run_case(NAME, RESULT, CLAIM, "(CLS) used paper."), [])

    def test_no_metadata_or_unindexed_fallback(self):
        node, spans = report("No definition here.", RESULT, DEF)
        node.update(name=NAME, question=DEF, title=DEF, registrations={"CLS": ["d"]},
                    edges={"identity": ["x"]}, sources=["d", "r"])
        self.assertEqual(propose(node, spans, ["r"], [], CLAIM), [])
        spans["x"]["key"] = "elsewhere"
        self.assertEqual(propose(node, spans, ["r"], [], CLAIM), [])

    def test_title_cannot_supply_either_end(self):
        node, spans = report(DEF, RESULT)
        spans["d"]["view"] = "title"
        for context in ([], ["d"]):
            self.assertEqual(propose(node, spans, ["r"], context, CLAIM), [])
        spans["d"]["view"] = "abstract"
        spans["r"]["view"] = "title"
        self.assertEqual(propose(node, spans, ["r"], [], CLAIM), [])

    def test_competing_or_repeated_definitions(self):
        for rival in (DEF, f"CLS ({NAME}) appeared.", f"{OTHER} (CLS) used strips.",
                      f"CLS ({OTHER}) used strips.", "Curved Line Scale (CLS) was recorded.",
                      "CLS (curved line score) was recorded.", f"{NAME} (CCL) used strips.",
                      f"The {EXT} (CLS) used strips."):
            with self.subTest(rival=rival):
                self.assertEqual(run_case(DEF, RESULT, CLAIM, rival), [])
                self.assertEqual(run_case(DEF + " " + rival), [])

    def test_one_literal_occurrence_only(self):
        self.assertEqual(run_case(result="CLS counted rings, CLS counted stars."), [])
        self.assertEqual(run_case(DEF, RESULT, CLAIM, RESULT, results=["r", "x"]), [])
        self.assertEqual(run_case(DEF, RESULT, CLAIM, results=["d", "r"]), [])
        self.assertEqual(run_case(claim=f"{NAME} and {NAME} counted rings."), [])
        self.assertEqual(run_case(DEF + " CLS also counted rings."), [])

    def test_conflicting_observation_labels(self):
        rival = f"{OTHER} (VKT) counted rings."
        for result in ("CLS and VKT counted rings.", "In CLS, ZZZ counted stars.",
                       "CLS and A-B had rings.",
                       f"CLS and {OTHER} counted stars.", "Pooled CLS results counted stars."):
            with self.subTest(result=result):
                self.assertEqual(run_case(DEF, result, CLAIM, rival), [])
        for other in ("VKT counted rings.", rival, "CLS counted more stars."):
            self.assertEqual(run_case(DEF, RESULT, CLAIM, other, context=["x"]), [])
            self.assertEqual(run_case(DEF, RESULT, CLAIM, other, results=["r", "x"]), [])
        self.assertEqual(run_case(claim=f"{NAME} and {OTHER} counted stars."), [])
        self.assertEqual(run_case(claim=f"{NAME} and VKT counted stars."), [])

    def test_second_name_without_short_label(self):
        for name, line in (("Study of Marble Rings", "Study of Marble Rings (SMR) used paper."),
                           ("Velvet Kite", "Velvet Kite (VK) study used paper.")):
            with self.subTest(name=name):
                other = f"{name} counted rings."
                self.assertEqual(run_case(DEF, RESULT + " " + other, CLAIM, line), [])
                self.assertEqual(run_case(DEF, RESULT, CLAIM + " " + other, line), [])
                self.assertEqual(run_case(DEF, RESULT, CLAIM, line, other, context=["y"]), [])

    def test_measurements_and_registration_are_not_names(self):
        for name, label in (("Curved Line Scale", "CLS"), ("Crayon Length Score", "CLS"),
                            ("Color Light Study Index", "CLSI"), ("Curved Line", "CL"),
                            ("Color Light Score Extension", "CLSE"), ("Color Light Scale Survey", "CLSS"),
                            (NAME, "REG12345678")):
            with self.subTest(name=name):
                for line in (f"{name} ({label}) counted 4.", f"{label} ({name}) counted 4."):
                    self.assertEqual(run_case(line, f"{label} was 4.", f"{name} was 4."), [])
        for tail in ("score", "index", "measurements", "scale"):
            self.assertEqual(run_case(result=f"The CLS {tail} was 4."), [])

    def test_no_normalization_or_partial_tokens(self):
        for label in ("cls", "CL", "XCLS", "CLS2", "CLSx", "CLS_X", "CLS.2", "CLS II",
                      "CLS 2", "éCLS", "CLS\u0301", "+CLS", "CLS/OTHER", "Pre CLS"):
            with self.subTest(label=label):
                self.assertEqual(run_case(result=f"In {label}, there were stars."), [])
        for name in ("Copper lantern Study", "Copper  Lantern Study", "Red " + NAME,
                     "X" + NAME, NAME + "Two", NAME + " II", NAME + " 2", NAME + " Plus"):
            self.assertEqual(run_case(claim=f"In {name}, stars."), [])
            self.assertEqual(run_case(f"{name} (CLS) recorded marks."), [])

    def test_dash_boundaries_on_both_sides(self):
        for dash in "-‐‑‒–—−﹣－":
            for pattern in ("pre" + dash + "{}", "{}" + dash + "X",
                            "pre " + dash + " {}", "{} " + dash + " X"):
                with self.subTest(dash=dash, pattern=pattern):
                    label, name = pattern.format("CLS"), pattern.format(NAME)
                    self.assertEqual(run_case(result=f"In {label}, stars."), [])
                    self.assertEqual(run_case(claim=f"In {name}, stars."), [])
                    self.assertEqual(run_case(f"{name} (CLS) counted stars."), [])
                    self.assertEqual(run_case(f"{label} ({NAME}) counted stars."), [])

    def test_scope_cannot_be_dropped(self):
        for pattern in ("{} Extension", "{} extension", "{} (substudy)", "{} sub-study",
                        "{} v2", "{} extended", "{} subcohort", "{} trial 2", "{} / 2",
                        "extension of the {}", "substudy of {}", "{} follow-up", "{} phase 2"):
            with self.subTest(pattern=pattern):
                self.assertEqual(run_case(claim=f"In {pattern.format(NAME)}, stars."), [])
                self.assertEqual(run_case(result=f"In {pattern.format('CLS')}, stars."), [])
                self.assertEqual(run_case(f"{pattern.format(NAME)} (CLS) counted rings."), [])
        self.assertEqual(run_case(f"{NAME} (CLS) extension used paper."), [])
        self.assertEqual(run_case(f"{NAME} (CLS) study 2 used paper."), [])
        self.assertEqual(run_case(f"CLS ({NAME}) substudy used paper."), [])

    def test_no_opportunistic_second_hit(self):
        for confusing in ("CLS and CLS-X", "CLS-X and CLS", "CLS and CLS II", "CLS and CLS2",
                          "CLS and CLSx", "preCLS and CLS", "CLS and another study"):
            self.assertEqual(run_case(result=f"{confusing} had 4 stars."), [])
        self.assertEqual(run_case(DEF, RESULT, CLAIM, f"{EXT} (CLS-X) used paper.",
                                  "CLS-X had 4 stars.", results=["y", "r"]), [])

    def test_replay_no_input_or_output_aliasing(self):
        node, spans = report(DEF, RESULT, "Paper was folded.", f"{OTHER} (VKT) used paper.")
        args = (node, spans, ["r"], ["x"], CLAIM)
        before = deepcopy(args)
        first = propose(*args)
        self.assertTrue(first)
        replay = json.dumps(first, allow_nan=False)
        self.assertEqual(json.loads(replay), first)
        self.assertEqual(args, before)
        first[0]["definition"]["alias"]["text"] = "changed"
        self.assertEqual(json.dumps(propose(*args)), replay)
        self.assertEqual(args, before)
        node.update(name="", edges={}, sources=list(reversed(node["sources"])))
        self.assertEqual(json.dumps(propose(*args)), replay)


class AddressTest(unittest.TestCase):
    def setUp(self):
        self.node, self.spans = report(DEF, RESULT, "Spare line.")

    def test_invalid_envelope(self):
        for key, bad in (("node", None), ("node", []), ("spans", []), ("spans", None),
                         ("text", {}), ("text", ""), ("text", "  "), ("text", None)):
            args = dict(node=self.node, spans=self.spans, result_ids=["r"], context_ids=[], text=CLAIM)
            args[key] = bad
            self.assertEqual(propose(**args), [])
        for field in ("sources", "key"):
            node = self.node.copy()
            del node[field]
            self.assertEqual(propose(node, self.spans, ["r"], [], CLAIM), [])

    def test_bad_lists_even_with_good_witnesses(self):
        for field, valid in (("sources", self.node["sources"]), ("result", ["r"]), ("context", ["x"])):
            for bad in (None, valid[0], tuple(valid), set(valid), {valid[0]: True}, valid * 2,
                        valid + ["missing"], valid + [True], valid + [1], valid + [[]], valid + [{}]):
                with self.subTest(field=field, bad=bad):
                    args = dict(sources=self.node["sources"], result=["r"], context=["x"])
                    args[field] = bad
                    node = dict(self.node, sources=args["sources"])
                    self.assertEqual(propose(node, self.spans, args["result"], args["context"], CLAIM), [])
        self.assertEqual(propose(self.node, self.spans, [], [], CLAIM), [])
        self.assertEqual(propose(self.node, self.spans, ["r"], ["r"], CLAIM), [])

    def test_no_search_outside_graph(self):
        for excluded in ("d", "r", "x"):
            node = dict(self.node, sources=[s for s in self.spans if s != excluded])
            self.assertEqual(propose(node, self.spans, ["r"], ["x"], CLAIM), [])

    def test_malformed_sid_even_if_index_agrees(self):
        for sid in ("", " ", " d", "d ", "d\nx", "d x", "d\x00", "elsewhere#a0",
                    "paper#t", False, 1, None):
            with self.subTest(sid=sid):
                spans = {sid: dict(self.spans["d"], id=sid), "r": self.spans["r"]}
                self.assertEqual(propose(dict(self.node, sources=list(spans)), spans, ["r"], [], CLAIM), [])

    def test_missing_metadata_or_bad_unused_line(self):
        for sid in self.node["sources"]:
            for field in ("id", "key", "text", "view"):
                sp = self.spans[sid].copy()
                del sp[field]
                self.assertEqual(propose(self.node, dict(self.spans, **{sid: sp}), ["r"], [], CLAIM), [])
            for patch in (dict(id="other"), dict(key="other"), dict(view="question"), dict(view=[]),
                          dict(text="  "), dict(text=1), dict(view="")):
                sp = dict(self.spans[sid], **patch)
                self.assertEqual(propose(self.node, dict(self.spans, **{sid: sp}), ["r"], [], CLAIM), [])
            spans = self.spans.copy()
            del spans[sid]
            self.assertEqual(propose(self.node, spans, ["r"], [], CLAIM), [])
            spans[sid] = None
            self.assertEqual(propose(self.node, spans, ["r"], [], CLAIM), [])


if __name__ == "__main__":
    unittest.main()
