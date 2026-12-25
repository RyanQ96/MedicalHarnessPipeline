"""Standalone CPU checks with the pinned full_writer.py supplied on stdin."""
import ctypes
import os
import sys


def isolate():
    # Adapted from the clinical_measure_cpu sandbox. Fail closed before repo imports.
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("run with -I -S -B")
    os.environ.update(CUDA_VISIBLE_DEVICES="", HIP_VISIBLE_DEVICES="", ROCR_VISIBLE_DEVICES="",
                      NVIDIA_VISIBLE_DEVICES="void", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    lib = ctypes.CDLL("/lib64/libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.seccomp_init(0x7fff0000))
    if not ctx:
        raise RuntimeError("seccomp_init")
    for name in ("socket socketpair connect bind listen accept accept4 sendto sendmsg sendmmsg "
                 "clone clone3 fork vfork execve execveat io_uring_setup").split():
        nr = lib.seccomp_syscall_resolve_name(name.encode())
        if nr < 0 or lib.seccomp_rule_add(ctx, ctypes.c_uint32(0x80000000), nr, 0):
            raise RuntimeError(name)
    if lib.seccomp_load(ctx):
        raise RuntimeError("seccomp_load")
    lib.seccomp_release(ctx)

    def guard(event, args):
        if (event.startswith(("socket.", "subprocess.")) or event in ("os.system", "os.exec")
                or event == "import" and args[0].split(".")[0] in {"torch", "cupy", "cuda", "jax", "tantivy"}
                or event == "open" and str(args[0]).startswith(("/dev/nvidia", "/dev/kfd", "/dev/dri"))):
            raise SystemExit("forbidden operation " + event)
    sys.addaudithook(guard)


if __name__ != "__main__":
    raise RuntimeError("standalone test only")
isolate()

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

# Use only the installed JSON Schema validator and its dependencies.
deps = tempfile.TemporaryDirectory(dir="/tmp")
unittest.addModuleCleanup(deps.cleanup)
packages = {"attr", "attrs", "jsonschema", "jsonschema_specifications",
            "referencing", "rpds", "typing_extensions.py"}
with zipfile.ZipFile("/usr/local/bin/bento-watchdog") as archive:
    for name in archive.namelist():
        if name.split("/")[0] in packages:
            archive.extract(name, deps.name)
sys.path.append(deps.name)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Scope's import-time stopword tables need a tokenizer. No index or loader.
index = ModuleType("medharness.index")
index.terms = str.split
sys.modules[index.__name__] = index

from jsonschema import Draft202012Validator
from medharness import _writer_contract as p, export, full_writer as writer, scope_synthesis as scope
from medharness.pipeline import Harness, State


def pinned_writer():
    """Only execute the exact local full_writer.py from 105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d."""
    source = sys.stdin.buffer.read(65536)
    if sha256(source).hexdigest() != "110598b28fcbe069f5a3ad1c0f6c5137b28f136d00d934f7309aaafa44b2213d":
        raise RuntimeError("pipe the pinned medharness/full_writer.py from local git show")
    module = ModuleType("medharness._pinned_full_writer")
    module.__package__ = "medharness"
    exec(compile(source, "<pinned full_writer.py>", "exec"), module.__dict__)
    return module


pinned = pinned_writer()

from medharness import pair_guide


P1 = dict(enabled=True, order="uses_first", revision="preserve_explicit",
          relation_completion=True, outcome_map="off")
ON = dict(P1, pair_guide=True)
A, B = "90000000001", "90000000002"
FIRST = "In Azure, M versus N gave 12 versus 18 arcs in group K at cycle 4."
SECOND = "In Birch, M versus N gave 16 versus 17 arcs in group K at cycle 4."
LOOKALIKE = "Both trials established fewer arcs with M than with N."
RELATION = "Azure recorded fewer arcs with M while Birch did not demonstrate a difference."
LINK = "For group K at cycle 4, Azure found fewer arcs with M than N while Birch was inconclusive."


def event(state, stage):
    result, = [e for e in state.events if e["stage"] == stage]
    return result


def synthetic(order=("C3", "C2", "C1"), pair=("C1", "C2"), kind="mixed",
              challenged=(), confirmed=(), fill=False, extra_multi=False):
    """Invented scope pool. Use the actual selection, guard, contrast, check and merge code."""
    state = State("fiction", "Compare group K arc counts for M versus N in Azure and Birch at cycle 4.")
    pid = "PMC90000000002:p0"
    state.docs = {
        A: dict(key=A, pmid=A, pmcid="PMC90000000001", title="Azure trial", year=2020,
                doi="10.synthetic/azure", abstract="Azure compared M and N in group K at cycle 4.\n"
                "Azure found significantly fewer arcs with M (12) than with N (18)."),
        B: dict(key=B, pmid=B, pmcid="PMC90000000002", title="Birch trial", year=2021,
                doi="10.synthetic/birch", abstract="Birch compared M and N in group K at cycle 4.",
                passages={pid: dict(section="Observations", text="Arc counts were recorded.\n"
                                    "Birch found no significant difference in arcs with M (16) versus N (17).")}),
    }
    for doc in state.docs.values():
        state.spans.update({sp["id"]: sp for sp in Harness.spans_of(None, doc)})
    left = [A + "#a1", A + "#a0"]
    right = [pid + ".s1", B + "#a0"]
    candidates = dict(C1=dict(text=FIRST, spans=left), C2=dict(text=SECOND, spans=right),
                      C3=dict(text=LOOKALIKE, spans=list(left)))
    if extra_multi:
        candidates["C4"] = dict(text="Two panels described their assignments.", spans=[left[1], right[1]])
        order = ("C4", *order)
    facets = [dict(part="Arc counts " + cid, ids=[cid]) for cid in order]
    state.events.extend([
        dict(stage="scope_review", response=dict(facets=facets), error=None),
        dict(stage="scope_pool", candidates=candidates, eligible=list(candidates), facets=facets),
    ])
    ids = [cid for cid in order if not fill or cid != "C3"]

    def violations(cids):
        return dict(violations=[dict(id=cid, reason="synthetic objection") for cid in cids])

    answers = [dict(ids=ids), violations(challenged)]
    if challenged:
        answers.append(violations(confirmed))
    answers.extend([dict(left=pair[0], right=pair[1], kind=kind, text=RELATION),
                    dict(supported=True, reason="private audit marker")])

    def scripted(model, system, data, schema, limit):
        reply = answers.pop(0)
        Draft202012Validator(schema).validate(reply)
        return reply, dict(finish="stop"), None

    h = SimpleNamespace(llm=object(), cfg=dict(focus=dict(max_sentences=8), verifier={},
                                              scope_synthesis=dict(guard_challenged_fills=True)))
    with patch.object(scope, "LLM", return_value=object()), patch.object(scope.study_binding, "ask", scripted):
        scope.finish(h, state, (candidates, {}, facets), "G")
    if answers or state.answer[-1]["text"] != RELATION:
        raise AssertionError("fixture did not reach verified scope merge")
    # Detach equal rows so stale trace edits do not also edit the current answer.
    return State(**state.to_json())


def draft(pair=("U3", "U2"), link=LINK, duplicate=False):
    a, b = pair
    rows = [dict(uses=[a], text=FIRST), dict(uses=[b, b] if duplicate else [b], text=SECOND)]
    if link:
        rows.append(dict(uses=list(pair), text=link))
    return dict(sentences=rows)


def deliver(module, initial, options, reply=None, *, local_no=(), whole_no=(), safe=True, shared=None):
    """Only the backend is scripted. Exercise real wire, schema, binding, admission and export."""
    state = deepcopy(initial)
    old_answer, old_evidence = state.answer, state.evidence
    calls = []
    if reply is None:
        reply = draft()
    original = deepcopy((options, reply))

    def backend(tag, raw):
        calls.append((tag, raw))
        data = json.loads(json.loads(raw)["messages"][1]["content"])
        if tag == "write":
            value = reply
        elif tag == "complete":
            if "positions" in data:
                value = {row["position"]: row["draft"] for row in data["positions"]}
            else:
                value = dict(decision="keep", witnesses=[])
        elif tag == "local":
            value = dict(sentences=[dict(index=r["index"], supported=r["index"] not in local_no,
                                         defect="unsupported" if r["index"] in local_no else "")
                                    for r in data["cases"]])
        elif tag == "whole":
            value = dict(reject=list(whole_no), residual_safe=safe, defect="context" if whole_no else "")
        else:
            raise AssertionError(tag)
        return dict(value=value, finish="stop", prompt=100, completion=30)

    harness = SimpleNamespace(cfg=dict(full_writer=options))
    with patch.object(module, "_local", side_effect=AssertionError("unexpected transport")):
        module.deliver(harness, state, backend=backend, shared_write=shared)
    if (old_answer, old_evidence) != (initial.answer, initial.evidence) or (options, reply) != original:
        raise AssertionError("mutated original bindings, options or scripted reply")
    before = initial.to_json()
    after = state.to_json()
    after.update(answer=old_answer, evidence=old_evidence, events=state.events[:len(initial.events)])
    if before != after:
        raise AssertionError("mutated pre-Writer inputs")
    return SimpleNamespace(calls=calls, state=state, summary=state.events[-1],
                           row=export.render(state, "synthetic", "offline"))


def message(raw):
    return json.loads(json.loads(raw)["messages"][1]["content"])


class PairGuideTest(unittest.TestCase):
    def abstains(self, state, *, has_wire=True):
        before = state.to_json()
        check = pair_guide.reconstruct(state)
        self.assertFalse(check["eligible"], check)
        self.assertEqual(check["pair"], [])
        self.assertEqual(check["original_w1_sha256"], check["guided_w1_sha256"])
        control = deliver(pinned, state, P1)
        guided = deliver(writer, state, ON)
        self.assertEqual(guided.calls, control.calls)
        self.assertEqual(guided.row, control.row)
        self.assertEqual(bool(control.calls), has_wire)
        if has_wire:
            self.assertEqual(check["original_w1_sha256"], sha256(control.calls[0][1]).hexdigest())
        else:
            self.assertIsNone(check["original_w1_sha256"])
        self.assertEqual(state.to_json(), before)

    def test_pinned_default_and_only_system_changes(self):
        s = synthetic()
        before = s.to_json()
        control = deliver(pinned, s, P1)
        for opt in (P1, dict(P1, pair_guide=False), dict(P1, pair_guide=1), dict(P1, pair_guide="true")):
            default = deliver(writer, s, opt)
            self.assertEqual(default.calls, control.calls)
            self.assertEqual(default.row, control.row)
        guided = deliver(writer, s, ON)
        self.assertEqual([tag for tag, _ in guided.calls], ["write", "complete", "local", "whole"])
        self.assertEqual(guided.calls[1:], control.calls[1:])
        self.assertEqual(guided.row, control.row)
        w0, w1 = control.calls[0][1], guided.calls[0][1]
        raw0, raw1 = json.loads(w0), json.loads(w1)
        system = raw1["messages"][0]["content"]
        self.assertTrue(system.startswith(p.WRITE))
        suffix = system[len(p.WRITE):]
        self.assertIn("U3 and U2", suffix)
        for term in ("fallible", "same outcome", "population", "both IDs", "opposite effects",
                     "heterogeneity", "interaction", "mechanism", "equivalence", "single-trial",
                     "omit the link", "Do not repeat estimates", "one report"):
            self.assertIn(term, suffix)
        for secret in (RELATION, "private audit marker", "C1", "C2", "mixed", "scope_merge", "contrast_check"):
            self.assertNotIn(secret, w1.decode())
        raw1["messages"][0] = raw0["messages"][0]
        self.assertEqual(raw0, raw1)
        self.assertEqual(message(w1), pinned.project(s)[0])
        self.assertEqual(message(w1)["cards"][0]["text"], LOOKALIKE)
        self.assertEqual(guided.summary["excluded_positions"], [4])
        check = pair_guide.reconstruct(s)
        self.assertEqual(check, pair_guide.reconstruct(json.loads(json.dumps(before))))
        self.assertEqual(check["original_w1_sha256"], sha256(w0).hexdigest())
        self.assertEqual(check["guided_w1_sha256"], sha256(w1).hexdigest())
        self.assertEqual(event(guided.state, "full_writer_write")["request_sha256"], check["guided_w1_sha256"])
        self.assertEqual(s.to_json(), before)
        with self.assertRaises(ValueError):
            pair_guide.reconstruct(guided.state)

    def test_same_paths_different_claims_and_both_orders(self):
        for order in (("C3", "C2", "C1"), ("C1", "C2", "C3")):
            for pair in (("C1", "C2"), ("C2", "C1")):
                with self.subTest(order=order, pair=pair):
                    s = synthetic(order, pair, extra_multi=True)
                    expected = [f"U{order.index(cid) + 1}" for cid in pair]
                    self.assertEqual(pair_guide.reconstruct(s)["pair"], expected)
                    result = deliver(writer, s, ON, dict(sentences=[dict(uses=expected, text=LINK)]))
                    self.assertIn(" and ".join(expected), json.loads(result.calls[0][1])["messages"][0]["content"])
                    self.assertEqual(result.summary["excluded_positions"], [1, 5])
                    self.assertEqual(result.summary["first_draft"][0]["spans"], s.answer[-1]["spans"])

    def test_pair_discloses_neither_interpretation_nor_prose(self):
        original = deliver(writer, synthetic(), ON).calls[0]
        for kind in ("scope", "agree"):
            s = synthetic(kind=kind)
            changed = "Another permitted relationship with different private wording."
            event(s, "contrast")["response"]["text"] = changed
            merge = event(s, "scope_merge")
            for row in (merge["relation"], merge["answer"][-1], s.answer[-1]):
                row["text"] = changed
            self.assertEqual(deliver(writer, s, ON).calls[0], original)

    def test_two_sided_binding_independent_estimates_and_export(self):
        s = synthetic()
        result = deliver(writer, s, ON, draft(duplicate=True))
        summary = result.summary
        self.assertEqual(summary["reason"], "delivered")
        self.assertEqual(summary["collapsed_uses_positions"], [2])
        self.assertEqual(summary["uses"], [["U3"], ["U2"], ["U3", "U2"]])
        self.assertEqual(summary["relation_completion"]["status"], "off_path")
        self.assertEqual(summary["status"], "global_checked")
        self.assertEqual(summary["final_indices"], [1, 2, 3])
        self.assertEqual(summary["first_draft"], result.state.answer)
        self.assertEqual([r["spans"] for r in result.state.answer], [s.answer[i]["spans"] for i in (2, 1, 3)])
        self.assertEqual([r["text"] for r in result.state.answer], [FIRST, SECOND, LINK])
        local, whole = (message(raw) for _, raw in result.calls[2:])
        self.assertEqual(local["cases"][::-1], whole["answer"])
        for item, row in zip(whole["answer"], result.state.answer, strict=True):
            bound = {summary["aliases"][k]: v["text"] for k, v in item["excerpts"].items()}
            self.assertEqual(bound, {sid: s.spans[sid]["text"] for sid in row["spans"]})
        self.assertEqual(export.verbatim_issues(result.state), [])
        self.assertEqual(len(result.row["references"]), 2)
        self.assertEqual([r["ref_excerpt"] for r in result.row["references"]],
                         [" ... ".join(s.spans[sid]["text"] for sid in row["spans"]) for row in result.state.answer[:2]])
        self.assertEqual([next(iter(r.values()))["supported_citations"] for r in result.row["sentences"]],
                         [["1"], ["2"], ["1", "2"]])
        self.assertIn(LINK[:-1] + " [1, 2].", result.row["response_str"])
        self.assertNotIn(LOOKALIKE, result.row["response_str"])

    def test_optional_link_can_be_absent_or_vetoed(self):
        s = synthetic()
        single = draft(link=None)
        single["sentences"].append(dict(uses=["U1"], text=LOOKALIKE))
        for proposal, votes in [(draft(link=None), {}), (draft(), dict(local_no=[3])),
                                (draft(), dict(whole_no=[3])), (single, dict(local_no=[3]))]:
            with self.subTest(votes=votes, link=proposal["sentences"][-1]):
                result = deliver(writer, s, ON, proposal, **votes)
                control = deliver(pinned, s, P1, proposal, **votes)
                self.assertEqual(result.calls[1:], control.calls[1:])
                self.assertEqual(result.row, control.row)
                self.assertEqual(result.state.answer, [s.answer[2], s.answer[1]])
                self.assertEqual(result.summary["final_indices"], [1, 2])
                self.assertNotIn(LOOKALIKE, result.row["response_str"])
                self.assertNotIn(LINK, result.row["response_str"])
                if proposal is single:
                    self.assertEqual(result.summary["uses"][-1], ["U1"])
                    self.assertEqual(result.summary["first_draft"][-1]["spans"], s.answer[0]["spans"])
                    self.assertEqual([x["index"] for x in message(result.calls[-1][1])["answer"]], [1, 2])

    def test_contextual_residual_veto_falls_back_without_repairs(self):
        s = synthetic()
        for votes in (dict(whole_no=[3], safe=False), dict(whole_no=[7]), dict(local_no=[1, 2, 3])):
            result = deliver(writer, s, ON, **votes)
            self.assertTrue(result.summary["fallback"])
            self.assertEqual(result.summary["reason"], "empty_after_admission")
            self.assertEqual(result.state.answer, s.answer)
            self.assertEqual(result.state.evidence, s.evidence)
            self.assertEqual(result.row, export.render(s, "synthetic", "offline"))
            self.assertEqual(result.calls[1:], deliver(pinned, s, P1, **votes).calls[1:])

    def test_other_modes_and_existing_guard_are_unchanged(self):
        s = synthetic()
        for changes in [dict(enabled=False), dict(relation_completion=False), dict(relation_completion=1),
                        dict(order="text_first"), dict(revision="original"), dict(relation_witnesses=True),
                        dict(outcome_map="direct"), dict(outcome_map="map"), dict(inline=True),
                        dict(inline_card_evidence=True), dict(evidence_menu=True), dict(evidence_rebind=True),
                        dict(reminder=True), dict(relation_completion=False, order="text_first", revision="original")]:
            with self.subTest(changes=changes):
                control = deliver(pinned, s, dict(P1, **changes))
                test = deliver(writer, s, dict(ON, **changes))
                self.assertEqual(test.calls, control.calls)
                self.assertEqual(test.row, control.row)
                self.assertEqual(test.summary.get("reason"), control.summary.get("reason"))
        self.assertEqual(deliver(writer, s, ON, shared=object()).summary["reason"], "relation_requires_plain_p1")
        implicit = ON.copy()
        del implicit["outcome_map"]
        self.assertEqual(deliver(writer, s, implicit).calls, deliver(writer, s, ON).calls)

    def test_missing_stale_or_unverified_history(self):
        for stage in ("scope_pool", "scope_pick", "scope_revision", "contrast", "contrast_check", "scope_merge"):
            for mode in ("missing", "repeated"):
                with self.subTest(stage=stage, mode=mode):
                    s = synthetic()
                    e = event(s, stage)
                    if mode == "missing":
                        s.events.remove(e)
                    else:
                        s.events.append(deepcopy(e))
                    self.abstains(s)
        for change in [
            lambda s: s.events.clear(),
            lambda s: s.events.reverse(),
            lambda s: s.events.append(dict(stage="contrast_veto")),
            lambda s: s.events.append(dict(stage="scope_review")),
            lambda s: event(s, "scope_pick")["response"].update(ids=["C1", "C2", "C3"]),
            lambda s: event(s, "scope_pool")["eligible"].remove("C1"),
            lambda s: event(s, "scope_pool")["candidates"].pop("C2"),
            lambda s: event(s, "scope_pool")["candidates"]["C1"].update(text=LOOKALIKE),
            lambda s: event(s, "scope_pool")["candidates"]["C2"]["spans"].reverse(),
            lambda s: event(s, "contrast").update(error="incomplete"),
            lambda s: event(s, "contrast")["response"].update(text=LOOKALIKE),
            lambda s: event(s, "contrast")["response"].update(kind="none"),
            lambda s: event(s, "contrast")["response"].update(left="C8"),
            lambda s: event(s, "contrast")["response"].update(left="C2"),
            lambda s: event(s, "contrast")["response"].update(left="C2", right="C1"),
            lambda s: event(s, "contrast_check")["response"].update(supported=False),
            lambda s: event(s, "contrast_check")["response"].update(supported=1),
            lambda s: event(s, "contrast_check").update(error="incomplete"),
            lambda s: event(s, "contrast_check")["usage"].update(finish="length"),
            lambda s: event(s, "scope_merge").update(fallback=True),
            lambda s: event(s, "scope_merge").update(relation=None),
            lambda s: event(s, "scope_merge")["answer"].pop(),
            lambda s: event(s, "scope_merge")["selected"].reverse(),
            lambda s: event(s, "scope_merge")["selected"].append("C1"),
            lambda s: event(s, "scope_merge").update(withheld_fills=["C1"]),
            lambda s: s.answer.pop(),
            lambda s: s.answer[2].update(text=LOOKALIKE),
            lambda s: s.answer[1]["spans"].reverse(),
            lambda s: s.answer[-1].update(text=RELATION + " "),
            lambda s: s.answer[-1]["spans"].reverse(),
            lambda s: s.answer.append(deepcopy(s.answer[-1])),
            lambda s: s.answer.append(deepcopy(s.answer[2])),
            lambda s: s.answer.append(deepcopy(s.answer[1])),
            lambda s: s.evidence.remove(A + "#a1"),
            lambda s: s.evidence.append(A + "#a1"),
            lambda s: s.events.append(dict(stage="dependency_decision", index=4, removed=True)),
        ]:
            with self.subTest(line=change.__code__.co_firstlineno):
                s = synthetic()
                change(s)
                self.abstains(s)

    def test_actual_scope_guard_keeps_only_allowed_sides(self):
        # First facet witness C3 is a fill. A cleared challenge still withholds it.
        s = synthetic(challenged=["C3"], fill=True)
        self.assertEqual(event(s, "scope_merge")["withheld_fills"], ["C3"])
        self.assertEqual(pair_guide.reconstruct(s)["pair"], ["U2", "U1"])
        self.assertNotIn(LOOKALIKE, deliver(writer, s, ON, draft(("U2", "U1"))).calls[0][1].decode())
        # A direct pick survives the same cleared challenge. A double veto cannot be ignored.
        s = synthetic(challenged=["C1"])
        self.assertEqual(pair_guide.reconstruct(s)["pair"], ["U3", "U2"])
        event(s, "scope_appeal")["response"]["violations"] = [dict(id="C1", reason="veto")]
        self.abstains(s)
        s = synthetic(challenged=["C1"])
        event(s, "scope_pick")["response"]["ids"].remove("C1")
        self.abstains(s)
        s = synthetic()
        event(s, "scope_pick")["response"]["ids"].remove("C1")
        event(s, "scope_pool")["facets"][-1]["ids"] = ["C2", "C1"]
        self.abstains(s)

    def test_broken_boundaries_even_when_union_survives(self):
        for edit in ("interleave", "reorder", "short", "mixed_side", "title_only", "same_report"):
            with self.subTest(edit=edit):
                s = synthetic()
                merge = event(s, "scope_merge")
                candidates = event(s, "scope_pool")["candidates"]
                left, right = candidates["C1"]["spans"], candidates["C2"]["spans"]
                path = merge["relation"]["spans"]
                if edit == "interleave":
                    path[1], path[2] = path[2], path[1]
                elif edit == "reorder":
                    path[:2] = reversed(path[:2])
                elif edit == "short":
                    path.pop()
                elif edit == "mixed_side":
                    right.insert(0, left.pop())
                elif edit == "title_only":
                    left[:] = [A + "#t"]
                    path[:] = left + right
                    s.evidence.append(A + "#t")
                elif edit == "same_report":
                    right[:] = [left.pop()]
                merge["answer"] = [candidates[i] for i in merge["selected"]] + [merge["relation"]]
                s.answer = deepcopy(merge["answer"])
                self.abstains(s)

    def test_address_resolution_and_collisions(self):
        for change in [
            lambda s: s.docs[A].update(doi="  HTTPS://doi.org/10.SYNTHETIC/BIRCH "),
            lambda s: s.docs[A].update(pmcid="pmc90000000002.1"),
            lambda s: s.docs[A].update(abstract="\n".join(reversed(s.docs[A]["abstract"].splitlines()))),
            lambda s: s.spans[A + "#a1"].update(section="Title"),
            lambda s: s.spans[A + "#a1"].update(view="other"),
            lambda s: s.spans[A + "#a1"].update(text=s.spans[A + "#a0"]["text"]),
            lambda s: s.spans["PMC90000000002:p0.s1"].update(text="Arc counts were recorded."),
            lambda s: s.docs[B]["passages"].clear(),
            lambda s: s.docs[B]["passages"]["PMC90000000002:p0"].update(section="other"),
            lambda s: s.docs[B].update(year=2029) or setattr(s, "question", "Compare reports before 2025."),
        ]:
            with self.subTest(line=change.__code__.co_firstlineno):
                s = synthetic()
                change(s)
                self.abstains(s)
        s = synthetic()
        s.docs[A]["abstract"] += "\nNCT99999999."
        s.docs[B]["passages"]["PMC90000000002:p0"]["text"] += "\nnct99999999."
        self.abstains(s)
        for name, registration in (("Azure", {}), ("", {"ISRCTN99999999": []})):
            s = synthetic()
            for key in (A, B):
                s.events.insert(0, dict(stage="study_map", key=key, name=name.lower() if key == B else name,
                                        registrations=registration))
            self.abstains(s)
        for change in [lambda s: s.docs[A].update(pmid=B), lambda s: s.spans[A + "#a1"].update(id=A + "#a0"),
                       lambda s: s.answer[2]["spans"].append(A + "#a0"), lambda s: s.answer.clear()]:
            s = synthetic()
            change(s)
            self.abstains(s, has_wire=False)

    def test_stale_projection_never_relabels_cards(self):
        s = synthetic()
        for change in [
            lambda data, aliases, excluded: data["cards"][2].update(id="U5"),
            lambda data, aliases, excluded: data["cards"][1]["source_ids"].reverse(),
            lambda data, aliases, excluded: data["cards"][2].update(text="Replacement lead."),
            lambda data, aliases, excluded: data["sources"]["S1"].update(text="Replacement excerpt."),
            lambda data, aliases, excluded: aliases.update(S1=aliases["S2"]),
            lambda data, aliases, excluded: excluded.clear(),
        ]:
            with self.subTest(line=change.__code__.co_firstlineno):
                projection = writer.project(s)
                change(*projection)
                before = deepcopy(projection)
                system, pair, _ = pair_guide.instruction(p.WRITE, s, *projection)
                self.assertEqual((system, pair), (p.WRITE, []))
                self.assertEqual(before, projection)

    def test_optional_policy_audit_requires_both_sides_and_joint_acceptance(self):
        from medharness import evidence_policy, pair_grounding
        s = synthetic()
        scripted = [dict(left=FIRST, right=SECOND), dict(supported=True, reason="left"),
                    dict(supported=True, reason="right"),
                    dict(faithful=True, compatible=True, kind="mixed", basis="benefit_vs_null", reason="ok")]
        with patch.object(pair_grounding, "LLM", return_value=object()), patch.object(
                scope.study_binding, "ask", side_effect=[(x, dict(finish="stop"), None) for x in scripted]):
            evidence_policy.audit(SimpleNamespace(llm=object(), cfg=dict(verifier={})), s)
        self.assertEqual(pair_guide.reconstruct(s)["pair"], ["U3", "U2"])
        for change in [
            lambda t: t.events.pop(),
            lambda t: event(t, "policy_audit").update(removed=True),
            lambda t: event(t, "policy_audit").update(supported=False),
            lambda t: event(t, "policy_audit")["sides"].reverse(),
            lambda t: event(t, "pair_split")["spans"].reverse(),
            lambda t: t.events[-4]["response"].update(supported=False),
            lambda t: t.events[-3].update(key=A),
            lambda t: event(t, "pair_relation")["response"].update(compatible=False),
            lambda t: event(t, "pair_relation")["response"].update(basis="unclear"),
        ]:
            with self.subTest(line=change.__code__.co_firstlineno):
                corrupt = State(**s.to_json())
                change(corrupt)
                self.abstains(corrupt)

    def test_later_addition_and_original_relation_completion_offer(self):
        # The Writer may ignore the guide and copy a one-card summary. Exercise
        # the original completion branch and let local admission discard it.
        s = synthetic()
        third = "90000000003"
        estimate = "In Cedar, M versus N gave 15 versus 19 arcs in group K at cycle 4."
        s.docs[third] = dict(key=third, pmid=third, title="Cedar trial", year=2022, abstract=estimate)
        s.answer.append(dict(text=estimate, spans=[third + "#a0"]))
        s.evidence.append(third + "#a0")
        for i, (key, row) in enumerate(zip((A, B, third), [s.answer[2], s.answer[1], s.answer[-1]])):
            doc = s.docs[key]
            code = f"NCT9999999{i}"
            doc["abstract"] += "\n" + code
            lines = Harness.spans_of(None, doc)
            s.spans.update({sp["id"]: sp for sp in lines})
            reg, = [sp["id"] for sp in lines if sp["text"] == code]
            s.events.insert(0, dict(stage="study_map", error=None, key=key, sources=[sp["id"] for sp in lines],
                                    name=doc["title"], registrations={code: [reg]}, edges={},
                                    findings=[dict(result=row["spans"][:1])]))
        self.assertEqual(pair_guide.reconstruct(s)["pair"], ["U3", "U2"])
        proposal = draft(link=None)
        proposal["sentences"][0]["text"] = FIRST.replace("In Azure,", "For Azure,")
        proposal["sentences"].insert(0, dict(uses=["U1"], text=LOOKALIKE))
        proposal["sentences"].append(dict(uses=["U4"], text=estimate))
        control = deliver(pinned, s, P1, proposal, local_no=[1])
        result = deliver(writer, s, ON, proposal, local_no=[1])
        self.assertEqual(result.calls[1:], control.calls[1:])
        self.assertEqual(result.summary["relation_completion"]["status"], "keep")
        self.assertEqual(result.summary["final_indices"], [2, 3, 4])
        self.assertEqual(result.row, control.row)
        self.assertEqual(len(result.row["references"]), 3)
        self.assertNotIn(LOOKALIKE, result.row["response_str"])


def reconstruction_demo():
    """Only invented pre-Writer snapshots. No trace loader or dispatch to deliver."""
    good = synthetic()
    veto = deepcopy(good)
    event(veto, "contrast_check")["response"]["supported"] = False
    stale = deepcopy(good)
    stale.answer[2]["text"] = "Changed claim on the original lines."
    duplicate = deepcopy(good)
    duplicate.answer.append(deepcopy(duplicate.answer[2]))
    for name, state in [("shared_path", good), ("veto_same_cards", veto),
                        ("stale_claim", stale), ("duplicate_claim", duplicate)]:
        report = pair_guide.reconstruct(state.to_json())
        payload, _, _ = pinned.project(state)
        raw = p.wire("write", pinned.instruction(P1), payload, p.schema(payload, "B"))
        if sha256(raw).hexdigest() != report["original_w1_sha256"]:
            raise AssertionError("pinned W1 digest mismatch")
        print(json.dumps(dict(case=name, **report), sort_keys=True))


if sys.argv[1:] == ["--reconstruct"]:
    try:
        reconstruction_demo()
    finally:
        unittest.doModuleCleanups()
else:
    unittest.main()
