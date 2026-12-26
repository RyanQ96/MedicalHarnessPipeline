"""Offline S25 controls. All reports, registrations and choices are fictional."""

from copy import deepcopy
from itertools import product
import unittest

from .test_store import Harness, State, add_report, aliases
from . import choices, pairs
from medharness import _writer_contract as wc, full_writer, study_binding


def loom(state, key, result, code="", *, extra=False, name="", supported=True):
    lines = [result, "Brass looms ran at dawn.", "The spindles were blue.",
             "Ribbon tilt was 19%."]
    if code:
        lines.append(f"{name or 'The loom'} registration was {code}.")
    add_report(state, key, *lines)
    state.answer.pop()
    spans = Harness.spans_of(None, state.docs[key])
    state.events.append(dict(stage="report_read", key=key, error=None,
                             sources=[s["id"] for s in spans]))
    findings = []
    for indices in ([(1, 2), (1, 3), (4, 1)] if extra else [(1, 2)]):
        i, j = indices
        path = [spans[k]["id"] for k in indices]
        card = dict(text=spans[i]["text"], spans=path)
        state.answer.append(card)
        state.events.append(dict(stage="report_check", key=key, error=None, candidate=card,
                                 accepted=supported, flags=[], result_ids=path[:1],
                                 context_ids=path[1:], response=dict(supported=supported, reason="")))
        findings.append(dict(text=card["text"], result=[i+1], context=[j+1]))
    node = study_binding.graph(spans, dict(name=name, identity=len(spans), findings=findings))
    state.events.append(dict(stage="study_map", error=None, **node))


def fixture(code="NCT00000002", second="Dusk sparkle was 8%.", **options):
    state = State("loom", "Compare sparkle in the two looms.")
    loom(state, "spool", "Dawn sparkle was 14% and mist sparkle was 14%.",
         "NCT00000001", extra=True, name="Spindle")
    loom(state, "shuttle", second, code, **options)
    return state


def inputs(state):
    native = full_writer.project(state)
    offer = choices.offer(state, native)
    reply = dict(decisions={v["id"]: v["cards"][0] for v in offer.data["menu"]}, labels=[])
    return state, native, offer.wire, reply


class Pairs(unittest.TestCase):
    def fallback(self, args, reason):
        info = pairs.audit(*args)
        self.assertEqual(info["status"], "no_op")
        self.assertEqual(info["reason"], reason, info)
        self.assertEqual(pairs.render(*args), choices.render(*args))
        return info

    def test_exact_addition_shared_line_and_dual_role(self):
        args = inputs(fixture())
        before = deepcopy(args)
        _, native, sent, _ = args
        old = choices.render(*args)
        new = pairs.render(*args)
        info = pairs.audit(*args)
        self.assertEqual(info["status"], "proposed")
        self.assertEqual(info["independence"], "unknown")
        self.assertEqual(new.schema, old.schema)
        self.assertEqual(new.system, old.system + pairs._GUIDE)
        self.assertEqual(new.wire, wc.wire("write", new.system, new.data, old.schema))
        routes = new.data.pop("routes")
        self.assertEqual(new.data, old.data)
        self.assertEqual(wc.wire("write", old.system, new.data, new.schema), old.wire)
        self.assertEqual(list(new.data), list(old.data))
        a, b, c, d = [aliases(native)[f"spool#a{i}"] for i in range(4)]
        e, f = [aliases(native)[f"shuttle#a{i}"] for i in range(2)]
        self.assertEqual(routes, dict(across={
            "PMID: spool": {
                a: dict(result_pointer=[[1, "U1"], [2, "U1"]], context_by_U={"U1": [b], "U2": [c]}),
                d: dict(result_pointer=[[1, "U3"]], context_by_U={"U3": [a]})},
            "PMID: shuttle": {
                e: dict(result_pointer=[[1, "U4"]], context_by_U={"U4": [f]})}}))
        self.assertEqual(info["dual_role"], [a])
        self.assertEqual(info["shared_lines"], [a])
        self.assertEqual(info["alternatives"], [a])
        self.assertNotIn(b"NCT", new.wire + sent)
        self.assertNotIn(b"Spindle", new.wire + sent)
        routes["across"]["PMID: spool"][a]["context_by_U"]["U1"].clear()
        new.data["anchors"].clear()
        info["alternatives"].clear()
        self.assertEqual(pairs.render(*args).wire, new.wire)
        self.assertEqual(args, before)
        self.assertEqual(choices.offer(*args[:2]).wire, sent)

    def test_all_bare_decisions(self):
        state, native, sent, _ = inputs(fixture())
        review = choices.offer(state, native)
        spec = review.schema["properties"]["decisions"]["properties"]
        for decisions in product(*(item["enum"] for item in spec.values())):
            reply = dict(decisions=dict(zip(spec, decisions)), labels=[])
            args = state, native, sent, reply
            old, new = choices.render(*args), pairs.render(*args)
            if decisions[-1] != "U4" or not any(u.startswith("U") for u in decisions[:-1]):
                self.assertEqual(old, new)
                continue
            groups = new.data.pop("routes")["across"]
            self.assertEqual(new.data, old.data)
            got = {(s, i, u) for lines in groups.values() for s, row in lines.items()
                   for i, u in row["result_pointer"]}
            want = {(v["result"], v["estimate"], u) for v, u in zip(review.data["menu"], decisions)
                    if u.startswith("U")}
            self.assertEqual(got, want)

    def test_selected_origin_and_alternative_paths(self):
        state = fixture()
        state.answer.append(dict(text="Untrusted spindle lead.", spans=["spool#a0"]))
        args = inputs(state)
        args[3]["decisions"].update(V1="U5", V2="U2", V3="skip")
        sid = aliases(args[1])["spool#a0"]
        line = pairs.render(*args).data["routes"]["across"]["PMID: spool"][sid]
        self.assertEqual(line["lead"], [[1, "U5"]])
        self.assertEqual(line["result_pointer"], [[2, "U2"]])
        self.assertEqual(list(line["context_by_U"]), ["U1", "U2"])
        args[3]["decisions"]["V2"] = "uncertain"
        info = self.fallback(args, "no_bilateral_route")
        self.assertEqual(info["leads"], [[sid, 1, "U5"]])
        self.assertEqual(info["checked_reports"], 1)

    def test_unknown_ambiguous_or_duplicate_identity(self):
        for code in ("", "NCT00000002 and NCT00000003"):
            info = self.fallback(inputs(fixture(code)), "no_bilateral_route")
            self.assertEqual(info["unknown_identity"], ["PMID: shuttle"])
        same_doi = fixture()
        same_doi.docs["spool"]["doi"] = "loom/Blue"
        same_doi.docs["shuttle"]["doi"] = "LOOM/blue"
        for state in (fixture("NCT00000001"), fixture(name="Spindle"), same_doi):
            info = self.fallback(inputs(state), "no_bilateral_route")
            self.assertEqual(info["conflicts"], [["PMID: spool", "PMID: shuttle"]])

    def test_repeated_evidence_and_unsupported_check(self):
        args = inputs(fixture(second="Ribbon tilt was 19%."))
        args[3]["decisions"].update(V1="skip", V2="skip")
        self.assertTrue(self.fallback(args, "no_bilateral_route")["repeated_results"])
        args = inputs(fixture(supported=False))
        self.assertEqual(self.fallback(args, "no_bilateral_route")["leads"][0][-1], "U4")

    def test_conflict_is_pair_specific_and_unknown_stays_separate(self):
        state = fixture("NCT00000001")
        loom(state, "reel", "Loom sparkle reached 5%.", "NCT00000003")
        loom(state, "bobbin", "Twisted ribbon sparkle was 6%.")
        args = inputs(state)
        routes = pairs.render(*args).data["routes"]
        self.assertEqual(len(routes["across"]), 3)
        self.assertEqual(routes["except_pairs"], [["PMID: spool", "PMID: shuttle"]])
        self.assertEqual(list(routes["separate"]), ["PMID: bobbin"])

    def test_stale_swapped_malformed_and_abstain(self):
        args = inputs(fixture())
        state, native, sent, reply = args
        other = inputs(fixture(second="Dusk sparkle was 3%."))
        for bad in (other[2], sent+b" ", bytearray(sent), None):
            self.fallback((state, native, bad, reply), "unavailable_or_stale")
        self.fallback((*args[:3], {"observations": []}), "invalid_reply")
        swapped = deepcopy(reply)
        swapped["decisions"].update(V1="U4", V4="U1")
        self.fallback((*args[:3], swapped), "invalid_rows")
        reply["decisions"]["V1"] = "U3"  # context-only on this path
        self.assertEqual(len(choices.validate(*args)["bindings"]), 3)
        self.assertIn("anchors", choices.render(*args).data)
        self.fallback(args, "invalid_rows")
        for word in ("skip", "uncertain"):
            reply["decisions"] = dict.fromkeys(reply["decisions"], word)
            info = self.fallback(args, "abstain")
            self.assertEqual(info["selected"], 0)
            self.assertEqual(info["offered_checked"], 4)
            self.assertEqual(len(info["offered_reports"]), 2)

    def test_actual_decoded_labels_and_foreign_reply(self):
        args = inputs(fixture())
        cue = dict(candidate="V4", endpoint="sparkle", arms=["Dusk"], measure="", analysis="", time="")
        args[3]["labels"].append(cue)
        old = choices.render(*args)
        new = pairs.render(*args)
        self.assertIn("routes", new.data)
        self.assertEqual(old.data["anchors"], new.data["anchors"])
        self.assertEqual(new.data["anchors"][-1]["unverified"]["arms"], ["Dusk"])
        other = inputs(fixture(second="Dawn sparkle was 6%."))
        self.fallback((*other[:3], args[3]), "invalid_rows")
        state = fixture()
        state.answer.reverse()
        info = self.fallback((*inputs(state)[:3], args[3]), "invalid_rows")
        self.assertEqual([e["row"] for e in info["invalid"]], [2, 4])

    def test_no_request_and_no_checked_result(self):
        state = State("loom", "Compare loom sparkle.")
        args = state, full_writer.project(state), None, None
        self.fallback(args, "unavailable_or_stale")
        self.assertIsNone(pairs.render(*args))
        add_report(state, "spool", "Sparkle was 14%.")
        add_report(state, "shuttle", "Sparkle was 16%.")
        info = self.fallback(inputs(state), "no_bilateral_route")
        self.assertEqual(info["offered_checked"], 0)
        self.assertEqual(len(info["leads"]), 2)

    def test_invalid_projection_and_prior_writer(self):
        state, native, sent, reply = inputs(fixture())
        for i in range(3):
            stale = deepcopy(native)
            if i == 2:
                stale[i].append(1)
            else:
                stale[i].clear()
            args = state, stale, sent, reply
            self.fallback(args, "invalid_input")
            self.assertIsNone(pairs.render(*args))
        state.events.append(dict(stage="full_writer_write"))
        self.fallback((state, native, sent, reply), "invalid_input")

    def test_exact_byte_boundary(self):
        state = fixture()
        size = len(pairs.render(*inputs(state)).wire)
        limit = 32768 - wc.CAP["write"] - 1024
        state.question += "x" * (limit-size)
        self.assertEqual(len(pairs.render(*inputs(state)).wire), limit)
        state.question += "x"
        args = inputs(state)
        self.assertIn("anchors", choices.render(*args).data)
        info = self.fallback(args, "route_budget")
        self.assertEqual(info["proposed_bytes"], limit+1)
        self.assertEqual(info["routable_reports"], 2)
