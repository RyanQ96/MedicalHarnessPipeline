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

# Optional second control from local Git. Only accept the exact parent Writer.
ancestor = None
if sys.argv[1:] == ["--ancestor"]:
    sys.argv.pop()
    source = sys.stdin.buffer.read(65536)
    if sha256(source).hexdigest() != "110598b28fcbe069f5a3ad1c0f6c5137b28f136d00d934f7309aaafa44b2213d":
        raise RuntimeError("expected full_writer.py from 105d398")
    ancestor = ModuleType("medharness.full_writer_105")
    ancestor.__package__ = "medharness"
    exec(compile(source, "105d398:medharness/full_writer.py", "exec"), ancestor.__dict__)


PLAIN = dict(enabled=True, order="uses_first", revision="preserve_explicit",
             relation_completion=True, outcome_map="off")
LEAD = "Admissions were 2.1 with therapy versus 3.4 with usual care."
RESULT = ("Mean number of recurrent admissions was 2.1 (95% CI 1.8–2.4) with therapy "
          "versus 3.4 (95% CI 3.0–3.8) with usual care.")
OTHER = "Median recovery was 6 days with therapy versus 9 days with usual care."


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
        self.assertEqual({(uid, aliases[sid]): cues for k, cues in checks.items()
                          for uid, sid in [k.split(":")]}, expected)
        for label, cues in checks.items():
            uid, sid = label.split(":")
            self.assertIn(sid, next(c["source_ids"] for c in payload["cards"] if c["id"] == uid))
            text = payload["sources"][sid]["text"]
            for cue in cues:
                self.assertIn(cue, text)
        # Undo only the two pieces of the index. Re-serialize and compare the entire wire.
        self.assertTrue(new["messages"][0]["content"].startswith(p.WRITE + "\n"))
        new["messages"][0]["content"] = p.WRITE
        new["messages"][1]["content"] = p.line(payload)
        self.assertEqual(json.dumps(new, ensure_ascii=False, separators=(",", ":")).encode(), off)
        Draft202012Validator.check_schema(new["response_format"]["json_schema"]["schema"])
        self.assertEqual(list(new["response_format"]["json_schema"]["schema"]["properties"]
                              ["sentences"]["items"]["properties"]), ["uses", "text"])

    def test_literal_role_statistic_and_scale(self):
        for lead, result, cues in [
            (LEAD, RESULT, ["Mean", "number of", "recurrent"]),
            ("Recovery was 6 days with therapy vs. 9 days with usual care.", OTHER, ["Median"]),
            ("Time to infection was 7 days.", "Median time to first infection was 7 days.", ["Median", "first"]),
            ("Admissions affected 8% of adults.", "First admissions affected 8% of adults.", ["First"]),
            ("Adults with infection comprised 12%.", "Adults with any infection comprised 12%.", ["any"]),
            ("8% of adults had a fall.", "8% of adults had at least one fall.", ["at least one"]),
            ("12% of participants experienced a relapse.", "12% of participants experienced at least 1 relapse.",
             ["at least 1"]),
            ("The rate of infection was 3 vs 5.",
             "The rate of recurrent infection was 3 vs 5 per 1,000 patient-months.",
             ["recurrent", "per 1,000 patient-months"]),
            ("Admissions were 19.", "Crude count of admissions was 19.", ["Crude count"]),
            ("Readmissions were 3.2 vs 4.8.",
             "Recurrent readmissions were 3.2 vs 4.8 per 100 person-years.",
             ["Recurrent", "per 100 person-years"]),
            ("Readmissions were 2 with therapy versus 4 with usual care.",
             "Recurrent readmissions were 2 per 100 person-years with therapy "
             "versus 4 per 100 person-years with usual care.", ["Recurrent", "per 100 person-years"]),
            ("Infection was 9% versus 12%.", "Cumulative risk of infection was 9% versus 12%.",
             ["Cumulative risk"]),
            ("Recovery was 5 days.", "Median recovery was 5 days (IQR 3 to 8).", ["Median"]),
        ]:
            with self.subTest(result=result):
                self.check_pair(human(lead, result), {("U1", "fiction1#a0"): cues})

    def test_never_join_results_or_reports(self):
        s = human(LEAD, OTHER, RESULT)
        add(s, "Recovery was 6 days with therapy versus 9 days with usual care.", OTHER)
        s.answer.append(dict(text=LEAD, spans=["fiction1#a1", "fiction2#a0"]))  # excluded
        expected = {("U1", "fiction1#a1"): ["Mean", "number of", "recurrent"],
                    ("U2", "fiction2#a0"): ["Median"]}
        self.check_pair(s, expected)
        s.question = "Were these cumulative risks or medians per 100 person-years?"
        s.docs["fiction1"]["title"] = "Cumulative incidence in adults"
        s.events.append(dict(stage="study_map", text="first admissions"))
        self.check_pair(s, expected)
        s.answer[0]["spans"] = ["fiction1#a0"]
        self.check_pair(s, {("U2", "fiction2#a0"): ["Median"]})
        s.answer[1]["spans"] = ["fiction1#a1"]
        self.check_pair(s, {})

    def test_no_local_anchor(self):
        for lead, sources in [
            (LEAD, [LEAD]), ("Median " + LEAD, [LEAD]), ("Median " + LEAD, [RESULT]),
            (LEAD, [RESULT, RESULT.replace("Mean", "Median")]),
            (LEAD, ["The endpoint was recurrent admissions.", LEAD]),
            (LEAD, [RESULT.replace("admissions", "infections")]),
            (LEAD, [RESULT.replace("therapy", "usual care")]),
            (LEAD, [RESULT.replace("2.1", "3.4").replace("3.4 (95% CI 3", "2.1 (95% CI 3")]),
            (LEAD, [RESULT.replace("2.1", "12.1")]),
            (LEAD, [RESULT.replace("2.1", "-2.1")]),
            ("Admissions were 2.4 with therapy.", [RESULT]),
            ("Admissions were 95%.", ["Mean admissions (95% CI 2 to 3)."]),
            ("Admissions were 2.", ["Mean admissions were 3 (95% CI 2 to 4)."]),
            ("Admissions were 2.", ["Mean admissions were 2–4."]),
            ("Admissions were 100.", ["Recurrent admissions per 100 person-years."]),
            ("Admissions were 7.", ["Median follow-up was short; admissions were 7."]),
            ("Admissions were 7.", ["Mean age was high. Admissions were 7."]),
            ("Admissions were 7.", ["Mean age was high and admissions were 7."]),
            ("Admissions were 7.", ["Mean admissions were not 7."]),
            ("Admissions were 7.", ["Mean admissions were expected to be 7."]),
            ("Admissions were frequent.", ["Mean admissions were frequent."]),
            ("Admissions in the week were 7.", ["Admissions in the first week were 7."]),
            ("Admissions were 7 vs 8.", ["Mean admissions were 7 vs median admissions of 8."]),
            ("Recovery at 7 days was faster.", ["Mean recovery at 7 days was faster."]),
            ("Recovery was 7 days vs 8 weeks.", ["Median recovery was 7 days vs 8 weeks."]),
            ("Admissions were 2 vs 3 infections.", ["Mean admissions were 2 vs 3 infections."]),
            ("Infection was 2% vs 3.", ["Cumulative risk of infection was 2% vs 3."]),
            ("Admissions were 2 vs 4.", ["Admissions were 2 per 100 person-years vs 4 per 10 person-years."]),
            ("Admissions were 7.", ["First and recurrent admissions were 7."]),
            ("After a stroke adults had 3 admissions.", ["After a first stroke adults had 3 admissions."]),
            ("Adults receiving therapy had 7 admissions.", ["Adults receiving any therapy had 7 admissions."]),
            ("Adults had 7 admissions.", ["Adults had first 7 admissions."]),
            ("5 days.", ["Median 5 days."]),
            ("Adults had 7.", ["Mean adults had 7."]),
            ("Readmissions were 7%.", ["Cumulative risk of readmissions was 7% per 100 person-years."]),
            ("Admissions were 7.", ["Mean admissions were 7 per 100 person-years per 50 patient-days."]),
            ("Admissions were 7 vs 8.", ["Mean admissions were 7 vs median 8."]),
            ("Admissions were 7 with arm A vs 8 with arm B.",
             ["Mean admissions were 7 with arm B vs 8 with arm A."]),
            ("Admissions were 7 vs 8.", ["Mean admissions were 7 days vs 8 days."]),
        ]:
            with self.subTest(sources=sources):
                s = human(lead, *sources)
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
        self.check_pair(s, {("U1", sid): ["Mean", "number of", "recurrent"]})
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
        s = human()
        for i in range(9):
            add(s, LEAD, RESULT)
        self.assertEqual(len(data(measure.reconstruct(s, enabled=True))["measure_checks"]), 8)
        for sp in s.spans.values():
            sp["text"] = RESULT[:-1] + " per 100 person-years."
        payload = writer.project(s)[0]
        checks = dict(measure._check(card, payload["sources"]) for card in payload["cards"][:8])
        oversized = p.wire("write", p.WRITE + measure._NOTE, dict(payload, measure_checks=checks),
                           p.schema(payload, "B"))
        self.assertLess(len(oversized), 30720)
        self.assertGreater(len(oversized) - len(control(s)), 1024)
        self.check_pair(s, {})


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
