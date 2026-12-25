"""Standalone synthetic delivery checks. Use CPython 3.14 -I -S -B on Linux."""
import ctypes
import os
import sys


def isolate():
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("run with -I -S -B")
    os.environ.update(CUDA_VISIBLE_DEVICES="", HIP_VISIBLE_DEVICES="", ROCR_VISIBLE_DEVICES="",
                      NVIDIA_VISIBLE_DEVICES="void", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    # No native sockets, process creation or escape through async I/O, even in dependencies.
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
                or event == "import" and args[0].split(".")[0] in {"torch", "cupy", "cuda", "jax"}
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
import zipfile

# Extract just the installed validator and its imports into a fresh private directory.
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
sys.modules["tantivy"] = ModuleType("tantivy")  # No index implementation.
from jsonschema import Draft202012Validator
from medharness import _writer_contract as p, clinical_measure as measure, export, full_writer as writer
from medharness.pipeline import State


def pinned_source(flag, name, digest):
    """Optional offline comparisons. Accept only the exact specified local Git source."""
    if sys.argv[1:] != [flag]:
        return None
    sys.argv.pop()
    source = sys.stdin.buffer.read(65536)
    if sha256(source).hexdigest() != digest:
        raise RuntimeError("unexpected source for " + name)
    module = ModuleType("medharness." + name)
    module.__package__ = "medharness"
    exec(compile(source, name, "exec"), module.__dict__)
    return module


ancestor = pinned_source("--ancestor", "full_writer_105d398",
                         "110598b28fcbe069f5a3ad1c0f6c5137b28f136d00d934f7309aaafa44b2213d")
previous = pinned_source("--previous", "clinical_measure_7fbcf70",
                         "5b753bdb164e74c8b9516d1a407b8c7e8391c0f0cd022db924ecb553ea9bcde8")

PLAIN = dict(enabled=True, order="uses_first", revision="preserve_explicit",
             relation_completion=True, outcome_map="off")
LEAD = "Admissions were 2.1 with therapy versus 3.4 with usual care."
RESULT = ("Mean number of recurrent admissions was 2.1 (95% CI 1.8–2.4) with therapy "
          "versus 3.4 (95% CI 3.0–3.8) with usual care.")
OTHER = "Median recovery was 6 days with therapy versus 9 days with usual care."


COMPLEX = [
    ("How often did adults fall across the three exercise groups?",
     "Adults fell less often in the supervised group.",
     "The mean number of recurrent falls was 1.6 with supervision; 2.2 with home exercise; "
     "and 2.9 with usual care over 18 months.",
     ["mean number of", "recurrent falls"]),
    ("Did the intervention delay relapse in adults?",
     "There were fewer relapses with counseling.",
     "A first relapse occurred in 23 adults (11.5%) receiving counseling and 36 (18.0%) "
     "receiving usual care (HR 0.64, 95% CI 0.39–1.07).",
     ["first relapse", "HR", "95% CI"]),
    ("How many adults experienced symptoms and how often?",
     "Symptoms occurred in 28 adults.",
     "Of 160 adults, 28 (17.5%) had at least one episode; 51 total events were recorded, "
     "including 23 recurrent events.",
     ["at least one episode", "total events", "recurrent events"]),
]
RESULT_MARKS = ["Mean number of", "recurrent admissions", "95% CI", "95% CI"]


def human(lead=LEAD, *sources):
    s = State("fiction", "What outcomes were observed in adults?")
    add(s, lead, *(sources or [RESULT]))
    return s


def add(s, lead, *sources):
    key = f"fiction{len(s.docs) + 1}"
    s.docs[key] = dict(key=key, pmid=key, title="Fictional adult cohort",
                       year="2025", abstract=" ".join(sources))
    path = []
    for i, text in enumerate(sources):
        sid = f"{key}#a{i}"
        s.spans[sid] = dict(key=key, id=sid, text=text, view="abstract", section="Abstract")
        path.append(sid)
    s.answer.append(dict(text=lead, spans=path))
    return path


def data(raw):
    return json.loads(json.loads(raw)["messages"][1]["content"])


def control(s):
    payload, _, _ = writer.project(s)
    return p.wire("write", p.WRITE, payload, p.schema(payload, "B"))


class Addresses(unittest.TestCase):
    def check_pair(self, s, expected):
        snapshot = deepcopy(s)
        off = control(s)
        on = measure.reconstruct(s, enabled=True)
        self.assertEqual(measure.reconstruct(s, enabled=False), off)
        self.assertEqual(on, measure.reconstruct(deepcopy(s), enabled=True))
        self.assertEqual(snapshot, s)
        if not expected:
            self.assertEqual(on, off)
            return
        self.assertLessEqual(len(on), 32768 - 2048)
        self.assertTrue(0 < len(on) - len(off) <= 1024)
        new = json.loads(on)
        payload = data(on)
        checks = payload.pop("measure_checks")
        _, aliases, _ = writer.project(s)
        self.assertEqual({aliases[sid]: cues for sid, cues in checks.items()}, expected)
        bound = {sid for card in payload["cards"] for sid in card["source_ids"]}
        self.assertLessEqual(len(checks), 8)
        for sid, cues in checks.items():
            self.assertRegex(sid, r"^S[1-9]\d*$")
            self.assertIn(sid, bound)
            text = payload["sources"][sid]["text"]
            self.assertTrue(0 < len(cues) <= 6)
            start = 0
            for cue in cues:
                self.assertIsInstance(cue, str)
                # Each literal occurrence must exist in order, including repeated labels.
                start = text.index(cue, start) + len(cue)
        # Undo only the two pieces of the index. Re-serialize and compare the entire wire.
        self.assertTrue(new["messages"][0]["content"].startswith(p.WRITE + "\n"))
        new["messages"][0]["content"] = p.WRITE
        new["messages"][1]["content"] = p.line(payload)
        self.assertEqual(json.dumps(new, ensure_ascii=False, separators=(",", ":")).encode(), off)
        Draft202012Validator.check_schema(new["response_format"]["json_schema"]["schema"])
        self.assertEqual(list(new["response_format"]["json_schema"]["schema"]["properties"]
                              ["sentences"]["items"]["properties"]), ["uses", "text"])

    def test_complex_results_and_fallible_leads(self):
        for question, lead, result, cues in COMPLEX:
            with self.subTest(question=question):
                s = human(lead, result)
                s.question = question
                self.check_pair(s, {"fiction1#a0": cues})
                raw = measure.reconstruct(s, enabled=True)
                if previous is not None:
                    # Also eliminate paraphrase as the explanation for a missed trigger.
                    exact = deepcopy(s)
                    exact.answer[0]["text"] = result
                    for state in (s, exact):
                        self.assertEqual(previous.reconstruct(state, enabled=True), control(state))
                        self.assertNotEqual(measure.reconstruct(state, enabled=True), control(state))
                print("Synthetic pointer", data(raw)["measure_checks"], "delta", len(raw) - len(control(s)))
                # Changing the lead, including to a wrong statistic, must assign nothing.
                s.answer[0]["text"] = "Median recovery was 99 days in both groups."
                s.question = "Was cumulative risk lower per 100 person-years?"
                s.docs["fiction1"]["title"] = "Time to first infection"
                s.events.append(dict(stage="study_map", text="Crude count of infections"))
                self.check_pair(s, {"fiction1#a0": cues})
                other = measure.reconstruct(s, enabled=True)
                self.assertEqual(json.loads(raw)["messages"][0], json.loads(other)["messages"][0])

    def test_literal_role_statistic_and_scale(self):
        for result, cues in [
            (RESULT, RESULT_MARKS), (OTHER, ["Median"]),
            ("Median time to first infection was 7 days.", ["Median", "first infection"]),
            ("First admissions affected 8% of adults.", ["First admissions"]),
            ("Adults with any infection comprised 12%.", ["any infection"]),
            ("8% of adults had at least one fall.", ["at least one fall"]),
            ("12% of participants experienced at least 1 relapse.", ["at least 1 relapse"]),
            ("The rate of recurrent infection was 3 vs 5 per 1,000 patient-months.",
             ["recurrent infection", "per 1,000 patient-months"]),
            ("Crude count of admissions was 19.", ["Crude count"]),
            ("Recurrent readmissions were 2 per 100 person-years with therapy "
             "versus 4 per 100 person-years with usual care.",
             ["Recurrent readmissions", "per 100 person-years", "per 100 person-years"]),
            ("Cumulative risk of infection was 9% versus 12%.", ["Cumulative risk"]),
            ("Median recovery was 5 days (IQR 3 to 8).", ["Median", "IQR"]),
        ]:
            with self.subTest(result=result):
                self.check_pair(human("Outcomes were reported.", result), {"fiction1#a0": cues})

    def test_no_assignment_across_outcomes_or_reports(self):
        mixed = ("Mean recovery was 12 days with home care; median pain scores were 4 and 7, "
                 "respectively; cumulative risk of infection was 6%.")
        s = human("Pain scores differed.", mixed, RESULT)
        add(s, "Adults took longer to recover.", OTHER)
        s.answer.append(deepcopy(s.answer[0]))  # duplicate S paths, just one entry per S
        expected = {"fiction1#a0": ["Mean", "median", "cumulative risk"],
                    "fiction1#a1": RESULT_MARKS, "fiction2#a0": ["Median"]}
        self.check_pair(s, expected)
        # Only the excluded cross-report card and an unused span mention those sources.
        s.answer = [dict(text="Different reports.", spans=["fiction1#a1", "fiction2#a0"]),
                    dict(text="Recovery took longer.", spans=["fiction1#a0"])]
        s.evidence = ["fiction1#a1", "fiction2#a0"]
        self.check_pair(s, {"fiction1#a0": expected["fiction1#a0"]})
        s.answer = s.answer[:1]
        self.assertIsNone(measure.reconstruct(s, enabled=True))
        s = human("Admissions were 2.4 with therapy.", RESULT, RESULT.replace("Mean", "Median"))
        self.check_pair(s, {"fiction1#a0": RESULT_MARKS,
                            "fiction1#a1": ["Median number of", *RESULT_MARKS[1:]]})

    def test_card_disagreement_cannot_create_or_reassign_cues(self):
        for lead in [LEAD.replace("2.1", "12.1"), LEAD.replace("2.1", "-2.1"),
                     LEAD.replace("Admissions", "Infections"),
                     LEAD.replace("therapy", "usual care"), "Admissions were 95%.",
                     "Admissions were 2.4 with therapy.", "Median " + LEAD,
                     "Admissions were 3.4 with therapy versus 2.1 with usual care."]:
            with self.subTest(lead=lead):
                self.check_pair(human(lead, RESULT), {"fiction1#a0": RESULT_MARKS})
                self.check_pair(human(lead, LEAD), {})

    def test_no_eligible_text(self):
        for source in [
            LEAD, "The endpoint was recurrent admissions.", "Mean admissions were frequent.",
            "Mean admissions (95% CI 2 to 3).", "Recurrent admissions per 100 person-years.",
            "Adults with at least 1 episode.", "Admissions were 7 in the first week.",
            "Adults receiving any treatment had 7 admissions.", "Admissions occurred in 9% (95% CI 6–12).",
            "Mean admissions were expected to be 7.", "Mean admissions will be measured at 6 months.",
            "The protocol required a median of 6 visits.", "The first event was defined at week 4.",
            "Methods: Mean number of visits was assessed at 5 weeks.", "Baseline mean age was 49.",
            "The planned sample size was 120 for the mean difference.",
        ]:
            with self.subTest(source=source):
                s = human("Median recovery was 7 days.", source)
                s.question = "What was the mean number of recurrent admissions?"
                s.docs["fiction1"]["title"] = RESULT
                self.check_pair(s, {})

    def test_title_method_and_empty(self):
        s = human()
        sp = s.spans["fiction1#a0"]
        sp.update(view="title", section="Title")
        self.check_pair(s, {})
        sp.update(view="abstract", section="Methods")
        self.check_pair(s, {})
        sid = "PMCfiction:passage.s1"
        s.spans[sid] = s.spans.pop("fiction1#a0")
        s.docs["fiction1"]["pmcid"] = "PMCfiction"
        s.answer[0]["spans"] = [sid]
        sp.update(id=sid, view="fulltext", section="Study design and methods")
        self.check_pair(s, {})
        sp["section"] = "Results"
        self.check_pair(s, {sid: RESULT_MARKS})
        s.answer.clear()
        self.assertIsNone(measure.reconstruct(s, enabled=True))

    def test_envelope(self):
        s = human()
        on = measure.reconstruct(s, enabled=True)
        print("Synthetic write bytes, control and enabled", len(control(s)), len(on),
              "delta", len(on) - len(control(s)))
        print("Local index", data(on)["measure_checks"])
        abstain = human(LEAD, LEAD)
        before = control(abstain)
        after = measure.reconstruct(abstain, enabled=True)
        self.assertEqual(before, after)
        print("No explicit label, control and enabled", len(before), len(after), "delta", len(after) - len(before))
        s.question += "a" * (30720 - len(on))
        self.assertEqual(len(measure.reconstruct(s, enabled=True)), 30720)
        s.question += "é"
        self.check_pair(s, {})
        s = human(OTHER, OTHER)
        for _ in range(9):
            add(s, OTHER, OTHER)
        self.check_pair(s, {f"fiction{i}#a0": ["Median"] for i in range(1, 9)})
        # A dense index crosses the delta cap. Keep a fitting prefix of whole S entries.
        s = human()
        for _ in range(9):
            add(s, LEAD, RESULT)
        wire = measure.reconstruct(s, enabled=True)
        n = len(data(wire)["measure_checks"])
        self.assertTrue(0 < n < 8)
        self.check_pair(s, {f"fiction{i}#a0": RESULT_MARKS for i in range(1, n + 1)})
        payload = writer.project(s)[0]
        extra = {c["source_ids"][0]: RESULT_MARKS for c in payload["cards"][:n + 1]}
        oversized = p.wire("write", p.WRITE + measure._NOTE, dict(payload, measure_checks=extra),
                           p.schema(payload, "B"))
        self.assertLess(len(oversized), 30720)
        self.assertGreater(len(oversized) - len(control(s)), 1024)


def votes(*indices):
    return dict(sentences=[dict(index=i, supported=True, defect="") for i in indices])


def simulate(original, *, options=None, replies=None, usage=None, shared=None, module=writer):
    """Only transport is scripted. Decode the actual serialized input to each call."""
    state = deepcopy(original)
    harness = SimpleNamespace(cfg=dict(full_writer={**PLAIN, **(options or {})}))
    calls = []

    def backend(tag, raw):
        calls.append((tag, raw))
        body = data(raw)
        if tag in (replies or {}):
            value = replies[tag]
        elif tag == "write":
            value = dict(sentences=[dict(uses=["U1"], text=RESULT)])
        elif tag == "complete" and "comparisons" in body:
            value = dict(decision="bind_lower", witnesses=[
                dict(result=row["result"], direction="lower") for row in body["comparisons"]])
        elif tag == "complete":
            value = {row["position"]: row["draft"] for row in body["positions"]}
        elif tag == "local":
            value = votes(*(row["index"] for row in body["cases"]))
        elif tag == "whole":
            value = dict(reject=[], residual_safe=True, defect="")
        else:
            raise AssertionError(tag)
        reply = dict(prompt=90, completion=20, finish="stop", value=deepcopy(value))
        reply.update((usage or {}).get(tag, {}))
        return reply

    module.deliver(harness, state, backend=backend, shared_write=shared)
    row = export.render(state, "fictional", "synthetic")
    return state, calls, row


class Delivery(unittest.TestCase):
    def paired(self, s, *, inject=True, **kwargs):
        start = deepcopy(s)
        a, baseline, first = simulate(s, **kwargs)
        if ancestor is not None:
            old, wires, rendered = simulate(s, module=ancestor, **kwargs)
            self.assertEqual((wires, rendered, old.answer, old.evidence), (baseline, first, a.answer, a.evidence))
            for field in ("reason", "status", "fallback", "admitted", "final_indices", "flags"):
                self.assertEqual(old.events[-1].get(field), a.events[-1].get(field))
        b, treated, second = simulate(s, options=dict(clinical_measure=True), **kwargs)
        self.assertEqual(s, start)
        self.assertEqual(baseline[0], ("write", control(s)))
        self.assertEqual(treated[0], ("write", measure.reconstruct(s, enabled=True)))
        self.assertEqual(baseline[0] != treated[0], inject)
        self.assertEqual(baseline[1:], treated[1:])
        self.assertEqual((a.answer, a.evidence, first), (b.answer, b.evidence, second))
        self.assertEqual(export.verbatim_issues(b), [])
        self.assertEqual(export.audit([second])["warnings"], [])
        for state, calls in ((a, baseline), (b, treated)):
            events = state.events[len(s.events):]
            self.assertEqual(events[-1]["stage"], "full_writer")
            self.assertEqual(events[-1]["attempts"], len(calls))
            self.assertEqual([(e["stage"], e["request_sha256"]) for e in events[:-1]],
                             [("full_writer_" + t, sha256(raw).hexdigest()) for t, raw in calls])
        return b, treated, second

    def test_complex_source_through_delivery(self):
        for question, lead, result, cues in COMPLEX:
            with self.subTest(question=question):
                s = human(lead, result)
                s.question = question
                draft = dict(sentences=[dict(uses=["U1"], text=result)])
                b, calls, row = self.paired(s, replies=dict(write=draft))
                self.assertEqual([t for t, _ in calls], ["write", "complete", "local", "whole"])
                self.assertEqual(data(calls[0][1])["measure_checks"], {"S1": cues})
                self.assertEqual(b.events[-1]["reason"], "delivered")
                self.assertEqual(row["sentences"][0]["sentence1"]["text"], result)
                self.assertEqual(row["references"][0]["ref_excerpt"], result)

    def test_duplicate_and_export(self):
        s = human()
        add(s, OTHER, OTHER)
        write = dict(sentences=[dict(uses=["U1", "U1"], text=RESULT)])
        b, calls, row = self.paired(s, replies=dict(write=write))
        self.assertEqual([t for t, _ in calls], ["write", "complete", "local", "whole"])
        self.assertEqual(data(calls[1][1])["positions"][0]["draft"], RESULT)
        self.assertEqual(len(data(calls[1][1])["positions"][0]["excerpts"]), 1)
        summary = b.events[-1]
        self.assertEqual(summary["collapsed_uses_positions"], [1])
        self.assertEqual(summary["uses"], [["U1"]])
        self.assertEqual(summary["relation_completion"]["status"], "off_path")
        self.assertEqual(summary["reason"], "delivered")
        self.assertEqual(summary["first_draft"], b.answer)
        self.assertEqual(b.evidence, ["fiction1#a0"])
        self.assertEqual(row["sentences"], [{"sentence1": dict(text=RESULT, supported_citations=["1"])}])
        self.assertEqual(row["references"], [dict(reference_id="1", record_id="PMID: fiction1",
                                                  ref_excerpt=RESULT)])
        off = simulate(s, options=dict(clinical_measure=False), replies=dict(write=write))
        self.assertEqual(off[1][0][1], control(s))
        self.assertEqual(off[1][1:], calls[1:])
        self.assertEqual(off[2], row)

    def test_real_relation_offer_and_bind(self):
        s = State("fiction", "What did the adult trials find?")
        summary = "All three trials reported fewer admissions with therapy than with usual care."
        sentences = [dict(uses=["U1"], text=summary)]
        results = []
        for i, letter in enumerate("ABC"):
            lead = f"Admissions were {i + 2} with therapy versus {i + 4} with usual care."
            result = "Mean " + lead.lower()
            code = "FICTION-" + letter
            sid, anchor = add(s, lead, result, code)
            s.answer[-1]["spans"] = [sid]
            results.append(sid)
            key = s.spans[sid]["key"]
            s.events.append(dict(stage="study_map", key=key, registrations={code: [anchor]},
                                 sources=[sid, anchor], findings=[dict(result=[sid])], edges={}))
            sentences.append(dict(uses=[f"U{i + 2}"], text=result))
        s.answer.insert(0, dict(text=summary, spans=results[:1]))
        b, calls, row = self.paired(s, replies=dict(write=dict(sentences=sentences)))
        self.assertEqual([t for t, _ in calls], ["write", "complete", "local", "whole"])
        self.assertEqual(len(data(calls[1][1])["comparisons"]), 3)
        self.assertEqual(b.events[-1]["relation_completion"]["status"], "proposed")
        self.assertEqual(b.answer[0], dict(text=summary, spans=results))
        self.assertEqual(row["sentences"][0]["sentence1"]["supported_citations"], ["1", "2", "3"])
        self.assertEqual(len(row["references"]), 3)

    def test_abstain_and_guard(self):
        s = human(LEAD, LEAD)
        b, _, _ = self.paired(s, inject=False, replies=dict(write=dict(sentences=[dict(uses=["U1"], text=LEAD)])))
        self.assertFalse(b.events[-1]["fallback"])
        for options in [
            dict(clinical_measure="yes"), dict(clinical_measure=1), dict(order="text_first"),
            dict(revision="original"), dict(relation_completion=False), dict(outcome_map="direct"),
            dict(relation_witnesses=True), dict(inline=True), dict(inline_card_evidence=True),
            dict(evidence_menu=True), dict(evidence_rebind=True), dict(reminder=True),
        ]:
            with self.subTest(options=options):
                state, calls, _ = simulate(human(), options={"clinical_measure": True, **options})
                self.assertEqual(calls, [])
                self.assertTrue(state.events[-1]["fallback"])
        for options, shared in [(dict(enabled=False), None), ({}, object())]:
            _, calls, _ = simulate(human(), options=dict(clinical_measure=True, **options), shared=shared)
            self.assertEqual(calls, [])

    def test_static_contract_including_unreachable_bad_bindings(self):
        sources = writer.project(human())[0]["sources"]
        sources["S2"] = dict(sources["S1"], view="title")
        for text, ids, flag in [
            (RESULT, [], "no_ids"), (RESULT, ["S1", "S1"], "repeated_id"),
            (RESULT, ["U1"], "illegal_id"), (RESULT, ["S8"], "out_of_bounds"),
            (" ", ["S1"], "text_format"), ("Admissions\nfell.", ["S1"], "text_format"),
            ("Admissions [1].", ["S1"], "text_format"), ("In S1.", ["S1"], "text_format"),
            ("Admissions fell. Adults improved.", ["S1"], "multiple_sentences"),
            ("Admissions were 999.", ["S1"], "unlocated_number"), (RESULT, ["S2"], "only_title"),
        ]:
            with self.subTest(flag=flag):
                checks = p.admit(sources, [dict(text=text, source_ids=ids)], "", self.fail)
                self.assertIn(flag, checks["flags"][0])
                self.assertEqual(checks["final_indices"], [])
        rows = [dict(text=RESULT, source_ids=["S1"])] * 11
        self.assertEqual(p.admit(sources, rows, "", self.fail)["status"], "no_valid_input")

    def test_vetoes_restore_original(self):
        s = human()
        s.evidence = ["fiction1#a0"]
        for replies, reason, status, attempts in [
            (dict(write=dict(sentences=[dict(uses=["U9"], text=RESULT)])), "write_failure", None, 1),
            (dict(write=dict(sentences=[dict(uses=["U1"], text=RESULT, cue="Mean")])),
             "write_failure", None, 1),
            (dict(complete={}), "complete_failure", None, 2),
            (dict(complete=dict(sentence1="Adults had 999 admissions.")), "empty_after_admission",
             "no_valid_input", 2),
            (dict(local=dict(sentences=[dict(index=1, supported=False, defect="wrong endpoint")])),
             "empty_after_admission", "local_checked", 3),
            (dict(local=votes()), "empty_after_admission", "local_unresolved", 3),
            (dict(local=votes(1, 1)), "empty_after_admission", "local_unresolved", 3),
            (dict(local=votes(2)), "empty_after_admission", "local_unresolved", 3),
            (dict(local={}), "local_failure", None, 3),
            (dict(whole=dict(reject=[1], residual_safe=True, defect="unsupported")),
             "empty_after_admission", "global_checked", 4),
            (dict(whole=dict(reject=[], residual_safe=False, defect="unsafe")),
             "empty_after_admission", "residual_unresolved", 4),
            (dict(whole=dict(reject=[1, 1], residual_safe=True, defect="")),
             "empty_after_admission", "bad_indices", 4),
            (dict(whole=dict(reject=[2], residual_safe=True, defect="")),
             "empty_after_admission", "bad_indices", 4),
            (dict(whole={}), "whole_failure", None, 4),
        ]:
            with self.subTest(replies=replies):
                b, calls, _ = self.paired(s, replies=replies)
                out = b.events[-1]
                self.assertTrue(out["fallback"])
                self.assertEqual((out["reason"], out.get("status"), len(calls)), (reason, status, attempts))
                self.assertEqual((b.answer, b.evidence), (s.answer, s.evidence))

    def test_residual_indices_remain_original(self):
        s = human()
        add(s, OTHER, OTHER)
        draft = dict(sentences=[dict(uses=["U1"], text="Admissions were 800."),
                                dict(uses=["U2"], text=OTHER), dict(uses=["U1"], text=RESULT)])
        for local, reject in [(votes(2, 3), [2]),
                              (dict(sentences=[dict(index=2, supported=False, defect="statistic"),
                                               *votes(3)["sentences"]]), [])]:
            b, calls, row = self.paired(s, replies=dict(write=draft, local=local,
                                                       whole=dict(reject=reject, residual_safe=True, defect="")))
            self.assertEqual([c["index"] for c in data(calls[2][1])["cases"]], [3, 2])
            self.assertEqual([c["index"] for c in data(calls[3][1])["answer"]], [2, 3] if reject else [3])
            self.assertEqual(b.events[-1]["final_indices"], [3])
            self.assertEqual([r["ref_excerpt"] for r in row["references"]], [RESULT])

    def test_usage_limits(self):
        for i, tag in enumerate(("write", "complete", "local", "whole"), 1):
            cap = 2048 if i <= 2 else 3072
            good = dict(prompt=32768 - cap, completion=cap)
            b, _, _ = self.paired(human(), usage={tag: good})
            self.assertFalse(b.events[-1]["fallback"])
            for invalid in [dict(prompt=32769 - cap), dict(completion=cap + 1),
                            dict(completion=0), dict(finish="length"), dict(prompt=True)]:
                with self.subTest(tag=tag, invalid=invalid):
                    b, calls, _ = self.paired(human(), usage={tag: invalid})
                    self.assertEqual(len(calls), i)
                    self.assertFalse(b.events[-2]["valid"])
                    self.assertTrue(b.events[-1]["fallback"])
                    self.assertEqual(b.events[-1]["reason"], tag + "_failure")


unittest.main(verbosity=2)
