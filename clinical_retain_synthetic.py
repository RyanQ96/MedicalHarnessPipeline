"""Isolated test runner. Run with python3 -ISB clinical_retain_synthetic.py."""
import sys

if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
    raise RuntimeError("Run the synthetic test script with python3 -ISB")


def guard(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.fork", "os.spawn", "os.posix_spawn",
                         "os.system", "os.startfile", "pty.spawn", "urllib.")):
        raise PermissionError(event)


sys.addaudithook(guard)

import importlib.machinery
import importlib.util
import json
import re
import types
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch


class SourceOnly(importlib.machinery.SourceFileLoader):
    """Only import this checkout's application sources, never cached project bytecode."""

    @classmethod
    def find_spec(cls, fullname, path, target=None):
        if fullname.split(".")[0] != "medharness":
            return None
        stem = "__init__" if fullname == "medharness" else fullname.split(".")[1]
        filename = str(Path(__file__).parent / "medharness" / (stem + ".py"))
        return importlib.util.spec_from_file_location(fullname, filename, loader=cls(fullname, filename))

    def get_code(self, fullname):
        return self.source_to_code(self.get_data(self.path), self.path)


sys.meta_path.insert(0, SourceOnly)
sys.modules["tantivy"] = types.ModuleType("tantivy")

from medharness import (adaptive, clinical_retain, expansion, focus, grounding, llm, prompts,
                        question_graph, report_reader, scope_synthesis, study_binding)
from medharness.pipeline import Harness

ORIGINAL, SECONDARY, OTHER = "990000001", "990000002", "990000003"
METHOD = "Methods: We randomly assigned adult patients to lunemab or placebo and followed them for 41 months."
RESULT = "Results: With lunemab, readmission was less frequent (hazard ratio 0.73, 93% CI 0.58 to 0.92)."
POINT = "Lunemab reduced readmission (hazard ratio 0.73)."
QUESTION = "What were the effects of lunemab on readmission in adults in the clinical trials?"
TRIAL = "Lunemab for prevention of readmission"
REWRITE = "Lunemab and readmission in a secondary analysis"
DRAFT = ("In a prespecified subgroup, lunemab reduced readmission at 41 months "
         "(hazard ratio 0.73, 93% CI 0.58 to 0.92).")
CHECKED = "At 41 months, lunemab reduced readmission (hazard ratio 0.73, 93% CI 0.58 to 0.92)."
SOURCE = ORIGINAL + "#a1"
CONTEXT = ORIGINAL + "#a0"


class SyntheticIndex:
    def __init__(self, other):
        self.other = other

    def search(self, query, limit, filters):
        if query == "initial lead":
            return [dict(pmid=ORIGINAL, title=TRIAL, abstract=METHOD + " " + RESULT,
                         year=2014, pub_types=["Randomized Controlled Trial"])]
        if query == "more reports":
            return [dict(pmid=SECONDARY, title=REWRITE, abstract=POINT, year=2014),
                    dict(pmid=OTHER, title="Independent randomized trial of " + self.other,
                         abstract="In another population, participants reported less nausea.", year=2019)]
        return []


def citation(prompt, text):
    return next(label for label, line in re.findall(r"\[(E\d+)\] (.*)", prompt) if line == text)


class Script:
    def __init__(self, mode):
        self.mode = mode
        self.calls = []

    def chat(self, messages, schema, max_tokens):
        system, prompt = [m["content"] for m in messages]
        self.calls.append((system, prompt))
        if system.startswith(prompts.COMPOSE_SYSTEM):
            out = dict(sentences=[dict(text=DRAFT, evidence=[citation(prompt, METHOD), citation(prompt, RESULT)])])
        elif system == expansion.SYSTEM:
            out = dict(searches=[dict(gap="additional studies", query="more reports")])
        elif system == focus._ROUTE:
            out = dict(kind="clinical", queries=["other reports", "trial evidence", "clinical outcomes"])
        elif system == focus._PICK:
            papers = [int(n) for n, title in re.findall(r"^(\d+)\. \d+ (.*?) \|", prompt, re.M) if title != TRIAL]
            out = dict(papers=papers)
        elif system == focus._CORE:
            out = dict(papers=[1, 2])
        elif system == focus._WRITE:
            assert RESULT not in prompt
            out = dict(sentences=[dict(text=POINT, evidence=[citation(prompt, POINT)])])
        elif system == grounding._SYSTEM:
            status = "contradicted" if json.loads(prompt)["sentence"] == DRAFT else "supported"
            out = dict(status=status, issue="", repair="")
        elif system == adaptive.MERGE:
            out = dict(answer=["A1"])
        elif system == question_graph._LINK:
            out = dict(links=[])
        elif system.startswith(report_reader._READ):
            lines = list(json.loads(prompt)["lines"].values())
            findings = []
            if RESULT in lines:
                text = CHECKED.replace("0.73", "0.31") if self.mode == "wrong_number" else CHECKED
                findings.append(dict(text=text, result=[lines.index(RESULT)+1], context=[lines.index(METHOD)+1]))
            out = dict(findings=findings)
        elif system == report_reader._CHECK:
            out = dict(supported=self.mode != "reject", reason="synthetic verdict")
        elif system in (report_reader._MERGE, report_reader._SCOPE_MERGE):
            facts = json.loads(prompt)["facts"]
            out = dict(ids=[next((k for k, v in facts.items()
                                  if v["text"] == CHECKED and self.mode != "skip"), "S1")])
        elif system == study_binding._MAP:
            out = dict(name="", identity=0, population=0, intervention=0, comparator=0, conditions=0, findings=[])
        elif system == scope_synthesis._SCOPE:
            out = dict(facets=[dict(part="admission", ids=list(json.loads(prompt)["options"]))])
        elif system == scope_synthesis._SELECT:
            choices = json.loads(prompt)["candidates"]
            out = dict(ids=[next((k for k, v in choices.items() if v["finding"] == CHECKED), next(iter(choices)))])
        elif system in (scope_synthesis._PRUNE, scope_synthesis._REVIEW):
            out = dict(violations=[dict(id=i, reason="synthetic veto") for i, v in
                                   json.loads(prompt)["proposals"].items()
                                   if self.mode == "delete" and v["text"] == CHECKED])
        else:
            raise AssertionError(system[:80])
        return out, dict(prompt=0, completion=0, seconds=0, finish="stop")


def run(enabled=None, mode="accept", *, graph=False, relevance=False, scope=False,
        question=QUESTION, other="lunemab"):
    h = object.__new__(Harness)
    h.pubmed, h.pmc, h.llm = SyntheticIndex(other), None, Script(mode)
    h.cfg = dict(policy=dict(name="s0"), retrieval=dict(k_per_query=5, docs=3),
                 select=dict(max_per_doc=6, spans=8), compose=dict(min_sentences=1, max_sentences=4),
                 expansion=dict(spans=10), focus=dict(recent_from=0, titles=8, articles=2,
                                                      max_chars=4000, max_sentences=4),
                 report_reader=dict(workers=1, relevance=relevance), verifier=dict(base_url="", model="synthetic"),
                 study_binding=dict(workers=1, checks=4, retries=0))
    if graph:
        h.cfg["question_graph"] = dict(early_recompositions=0)
    if scope:
        h.cfg["scope_synthesis"] = dict(view="G")
    if enabled is not None:
        h.cfg["report_reader"]["retain_clinical_report"] = enabled
    with patch.object(llm.LLM, "chat", h.llm.chat):
        state = h.run("synthetic", question, plan=dict(queries=["initial lead"], facets=["lunemab readmission"]))
    return state.to_json(), h.llm.calls


def events(trace, stage):
    return [e for e in trace["events"] if e["stage"] == stage]


def prefix(trace):
    n = next(i for i, e in enumerate(trace["events"]) if e["stage"] in ("report_links", "report_read"))
    return deepcopy(dict(question=trace["question"], events=trace["events"][:n],
                         spans=trace["spans"], docs=trace["docs"]))


def plan(trace):
    return clinical_retain.plan(trace, study_binding=True)


def replace_source(trace, key, old, new):
    """Change the synthetic abstract and its verbatim lines together."""
    doc = trace["docs"][key]
    assert old in doc["abstract"]
    doc["abstract"] = doc["abstract"].replace(old, new)
    for sp in Harness.spans_of(None, doc):
        if sp["id"] in trace["spans"]:
            trace["spans"][sp["id"]] = sp


def set_title(trace, key, title):
    trace["docs"][key]["title"] = title
    trace["spans"][key + "#t"]["text"] = title


class PrefixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = prefix(run(False)[0])

    def stays(self, trace):
        decision = plan(trace)
        self.assertEqual(decision["added"], [])
        self.assertEqual(decision["keys"], decision["control"])

    def test_only_prefix_addresses(self):
        trace = deepcopy(self.base)
        snapshot = deepcopy(trace)
        expected = plan(trace)
        self.assertEqual(snapshot, trace)
        self.assertEqual(expected["keys"], [SECONDARY, OTHER, ORIGINAL])
        # No final answer, later verification, or draft narrative is an input.
        for e in events(trace, "compose"):
            for row in e["answer"]:
                del row["text"]
        trace.update(answer=object(), evidence=object())
        trace["events"].extend([dict(stage="report_links"), object()])
        self.assertEqual(plan(trace), expected)
        self.assertEqual(clinical_retain.plan(trace, study_binding=False), expected)
        for window in events(snapshot, "select"):
            if ORIGINAL + "#t" in window["spans"]:
                window["spans"].remove(ORIGINAL + "#t")
        snapshot["spans"][ORIGINAL + "#t"] = object()  # first visible after the cut
        self.assertEqual(plan(snapshot), expected)

    def test_address_and_pool_failures(self):
        for label in ("missing", "stale", "key", "pmid", "moved", "outside", "selected",
                      "uncited", "removed", "not_visible", "cross_paper", "late", "no_focus"):
            with self.subTest(label=label):
                t = deepcopy(self.base)
                initial, expansion, selected = events(t, "select")
                draft = events(t, "compose")[0]["answer"][0]["spans"]
                if label == "missing":
                    del t["spans"][SOURCE]
                elif label == "stale":
                    t["spans"][SOURCE]["text"] += " Changed."
                elif label == "key":
                    t["spans"][SOURCE]["key"] = SECONDARY
                elif label == "pmid":
                    t["docs"][ORIGINAL]["pmid"] = SECONDARY
                elif label == "moved":
                    t["docs"][ORIGINAL]["abstract"] = RESULT + " " + METHOD
                elif label == "outside":
                    events(t, "focus_papers")[0]["pool"].remove(ORIGINAL)
                elif label == "selected":
                    selected["pool"].append(ORIGINAL)
                elif label == "uncited":
                    draft.remove(SOURCE)
                elif label == "removed":
                    expansion["retained"].remove(SOURCE)
                elif label == "not_visible":
                    initial["spans"].remove(SOURCE)
                elif label == "cross_paper":
                    for group in (initial["spans"], draft, expansion["retained"], selected["retained_for_verification"]):
                        group.append(SECONDARY + "#a0")
                elif label == "late":
                    selected["retained_for_verification"].remove(SOURCE)
                else:
                    t["events"].remove(events(t, "focus_papers")[0])
                self.stays(t)

    def test_invisible_or_inconsistent_window(self):
        t = deepcopy(self.base)
        replace_source(t, ORIGINAL, RESULT, RESULT[:-1] + " " + "x"*1600 + ".")
        self.stays(t)
        # The title and preceding lines spend the same 7200 characters as in read().
        t = json.loads(json.dumps(self.base).replace(SOURCE, ORIGINAL + "#a6"))
        padding = " ".join("P" + str(i) + "x"*1397 + "." for i in range(5))
        replace_source(t, ORIGINAL, RESULT, padding + " " + RESULT)
        self.assertEqual(t["spans"][ORIGINAL + "#a6"]["text"], RESULT)
        self.stays(t)
        t = deepcopy(self.base)
        t["spans"][ORIGINAL + "#t"] = dict(text="not the canonical title")
        self.stays(t)

    def test_scope_and_source_negatives(self):
        for text in ("What are the molecular effects of lunemab on readmission in patients?",
                     "What were the effects of lunemab on readmission in mice?",
                     "What were the effects of lunemab on relapse in clinical trials?",
                     "What were the effects of nordol on readmission in clinical trials?",
                     "What were the effects in trials in 2014 with HR 0.73?",
                     "What were the odds ratios for readmission with lunemab in clinical trials?",
                     QUESTION + " Only reports published in 2020.",
                     QUESTION + " In the VELT-4 trial.", QUESTION + " In NCT12345678."):
            with self.subTest(question=text):
                self.stays(dict(self.base, question=text))
        for meta in (dict(pub_types=["Review"]), dict(pub_types=["Retracted Publication"]),
                     dict(title=TRIAL + " secondary analysis"), dict(title=TRIAL + " protocol"),
                     dict(title=TRIAL + " long-term follow-up"), dict(title=TRIAL + " subgroup analysis")):
            with self.subTest(meta=meta):
                t = deepcopy(self.base)
                t["docs"][ORIGINAL].update(meta)
                if "title" in meta:
                    set_title(t, ORIGINAL, meta["title"])
                self.stays(t)
        for kind in ("mechanism", "discovery", "focused", "atlas"):
            t = deepcopy(self.base)
            events(t, "focus_papers")[0]["kind"] = kind
            self.stays(t)

    def test_no_matching_gap(self):
        for key, old, new in [
            (ORIGINAL, "adult patients", "mice"),
            (ORIGINAL, "We randomly assigned", "We observed"),
            (ORIGINAL, "readmission was", "bleeding was"),
            (ORIGINAL, RESULT, POINT),
            (ORIGINAL, RESULT, "Methods: We assumed readmission HR 0.73, 93% CI 0.58 to 0.92."),
            (ORIGINAL, "0.58 to 0.92", "0.92 to 0.58"),
            (ORIGINAL, "0.58 to 0.92", "0.11 to 0.15"),
            (ORIGINAL, "0.73,", "0.73, while bleeding was lower,"),
            (ORIGINAL, "0.73,", "0.73, while bleeding HR 0.68,"),
            (SECONDARY, POINT, RESULT),
            (SECONDARY, "0.73", "0.73 (0.58 to 0.92)"),
            (SECONDARY, POINT, "Results: In mice, readmission HR 0.73."),
            (SECONDARY, POINT, "We assumed readmission HR 0.73 for the power calculation."),
            (SECONDARY, "readmission", "bleeding"),
            (SECONDARY, "hazard ratio", "risk ratio"),
        ]:
            with self.subTest(new=new):
                t = deepcopy(self.base)
                replace_source(t, key, old, new)
                self.stays(t)
        t = deepcopy(self.base)
        set_title(t, OTHER, TRIAL)
        replace_source(t, OTHER, t["docs"][OTHER]["abstract"], RESULT)
        self.stays(t)  # another selected paper already offers limits
        t = deepcopy(self.base)
        for key in (ORIGINAL, SECONDARY):
            t["docs"][key]["doi"] = "synthetic-duplicate"
        self.assertEqual(plan(t)["reason"], "duplicate_publication")
        self.stays(t)

    def test_shared_therapy_and_distinct_endpoints(self):
        t = deepcopy(self.base)
        t["question"] = "What were the effects of lunemab on stroke in adults with diabetes?"
        for k in (ORIGINAL, SECONDARY):
            set_title(t, k, "Lunemab in diabetes")
        replace_source(t, ORIGINAL, "lunemab", "active therapy")
        replace_source(t, ORIGINAL, "readmission was less frequent", "lunemab reduced bleeding")
        replace_source(t, SECONDARY, "readmission", "stroke")
        self.stays(t)
        replace_source(t, ORIGINAL, "bleeding", "ischemic stroke")
        replace_source(t, SECONDARY, "stroke", "hemorrhagic stroke")
        self.stays(t)

    def test_shared_disease_and_different_treatment(self):
        t = deepcopy(self.base)
        t["question"] = "What are the effects of lunemab on readmission in adult patients with diabetes?"
        for k in (ORIGINAL, SECONDARY):
            set_title(t, k, "Lunemab and readmission in diabetes")
        replace_source(t, ORIGINAL, "patients", "patients with diabetes")
        replace_source(t, SECONDARY, POINT, "Results: Readmission was less frequent (hazard ratio 0.73).")
        self.assertTrue(plan(t)["added"])
        set_title(t, ORIGINAL, "Zelvar and readmission in diabetes")
        replace_source(t, ORIGINAL, "lunemab", "zelvar")
        self.stays(t)

    def test_keep_existing_slots_and_supplement(self):
        t = deepcopy(self.base)
        for i in range(6):
            k = str(880000001 + i)
            t["docs"][k] = dict(t["docs"][OTHER], key=k, pmid=k)
            events(t, "select")[-1]["pool"].append(k)
        self.assertEqual(plan(t)["reason"], "no_slot")
        self.stays(t)
        t = deepcopy(self.base)
        t["question"] += " In the VELT-4 trial."
        set_title(t, ORIGINAL, "VELT-4 trial of " + TRIAL)
        self.assertTrue(clinical_retain.plan(t, study_binding=False)["added"])
        self.assertEqual(plan(t)["reason"], "changes_study_supplement")
        self.stays(t)
        set_title(t, ORIGINAL, "VELT-5 trial of " + TRIAL)
        self.assertFalse(clinical_retain.plan(t, study_binding=False)["added"])

    def test_multiple_bound_reports_abstain(self):
        t = deepcopy(self.base)
        k = "880000007"
        t["docs"][k] = dict(t["docs"][ORIGINAL], key=k, pmid=k)
        sid = k + "#a1"
        t["spans"][sid] = dict(t["spans"][SOURCE], key=k, id=sid)
        events(t, "focus_papers")[0]["pool"].append(k)
        events(t, "compose")[0]["answer"].append(dict(spans=[sid]))
        initial, expanded, selected = events(t, "select")
        for ids in (initial["spans"], expanded["spans"], expanded["retained"], selected["retained_for_verification"]):
            ids.append(sid)
        self.assertEqual(plan(t)["reason"], "ambiguous")
        self.stays(t)

    def test_different_subject_measure_year_and_estimates(self):
        t = json.loads(json.dumps(self.base).replace("unemab", "omira").replace("readmission", "fracture")
                       .replace("hazard ratio", "risk ratio").replace("2014", "2007")
                       .replace("0.73", "1.12").replace("93%", "90%").replace("0.92", "1.43"))
        events(t, "focus_papers")[0]["kind"] = "comparison"
        replace_source(t, SECONDARY, "1.12", "1.25")
        t["docs"][SECONDARY]["year"] = 2019
        self.assertEqual(plan(t)["keys"], [SECONDARY, OTHER, ORIGINAL])


class PathTests(unittest.TestCase):
    def test_no_extra_calls_outside_scope_or_for_truthy_strings(self):
        for question in ("What molecular effects of lunemab affect readmission in patients?",
                         "What are the effects of lunemab on bleeding in clinical trials?", QUESTION):
            with self.subTest(question=question):
                _, calls = run(False, question=question)
                trace, on_calls = run("false" if question == QUESTION else True, question=question)
                self.assertEqual(calls, on_calls)
                self.assertEqual([e["key"] for e in events(trace, "report_read")], [SECONDARY, OTHER])

    def test_replay_matches_numbered_inputs(self):
        for graph in (False, True):
            with self.subTest(graph=graph):
                original, off_calls = run(False, graph=graph)
                live, on_calls = run(True, graph=graph)
                cut = prefix(original)
                # Drop all spans that could be first introduced by a future reader.
                seen = {sid for e in events(cut, "select") for sid in e["spans"]}
                cut["spans"] = {k: v for k, v in cut["spans"].items() if k in seen}
                replay = clinical_retain.replay(cut, study_binding=True)
                for arm, calls, trace in [("control", off_calls, original), ("treatment", on_calls, live)]:
                    actual = [json.loads(p) for s, p in calls if s.startswith(report_reader._READ)]
                    windows = replay[arm]
                    self.assertEqual(list(windows), [e["key"] for e in events(trace, "report_read")])
                    self.assertEqual([r["lines"] for r in actual], [
                        {str(i): sp["text"] for i, sp in enumerate(lines, 1)} for lines in windows.values()])
                    self.assertTrue(all(r["question"] == replay["question"] for r in actual))
                    self.assertFalse(any(DRAFT in str(r) for r in actual))

    def test_upstream_to_reader(self):
        control, calls = run()
        off, off_calls = run(False)
        self.assertEqual(off_calls, calls)
        self.assertFalse(events(off, "clinical_retain"))
        self.assertEqual(off["answer"], control["answer"])
        self.assertEqual([r["text"] for r in control["answer"]], [POINT])
        self.assertIn(ORIGINAL, events(control, "focus_papers")[0]["pool"])
        selected = events(control, "select")[-1]
        self.assertNotIn(ORIGINAL, selected["pool"])
        self.assertIn(SOURCE, selected["retained_for_verification"])
        self.assertNotIn(SOURCE, selected["spans"])
        self.assertIn(SOURCE, control["evidence"])
        self.assertEqual([e["key"] for e in events(control, "report_read")], [SECONDARY, OTHER])

        live, treatment_calls = run(True)
        decision, = events(live, "clinical_retain")
        replay = plan(prefix(control))
        self.assertEqual({k: decision[k] for k in replay}, replay)
        self.assertEqual(replay["control"], events(control, "report_merge")[0]["papers"])
        self.assertEqual(replay["keys"], [SECONDARY, OTHER, ORIGINAL])
        self.assertEqual([e["key"] for e in events(live, "report_read")], replay["keys"])
        read = events(live, "report_read")[-1]
        self.assertEqual(read["sources"], [ORIGINAL + "#t", CONTEXT, SOURCE])
        self.assertEqual(read["sources"], replay["added"][0]["sources"])
        self.assertEqual(events(live, "study_map")[-1]["sources"], read["sources"])
        check, = events(live, "report_check")
        self.assertEqual((check["result_ids"], check["context_ids"], check["accepted"]), ([SOURCE], [CONTEXT], True))
        self.assertEqual(live["answer"], [dict(text=CHECKED, spans=[SOURCE, CONTEXT])])
        payload, = [json.loads(p) for system, p in treatment_calls if system == report_reader._CHECK]
        self.assertEqual(payload, dict(sentence=CHECKED, result=[RESULT], context=[METHOD]))
        self.assertEqual(len(treatment_calls)-len(calls), 3)  # read, check, study map
        self.assertEqual([p for s, p in treatment_calls if s == report_reader._READ][:2],
                         [p for s, p in calls if s == report_reader._READ])

    def test_vetoes(self):
        for mode in ("reject", "wrong_number", "skip"):
            with self.subTest(mode=mode):
                trace, _ = run(True, mode)
                check, = events(trace, "report_check")
                self.assertEqual(check["accepted"], mode == "skip")
                self.assertEqual(bool(check["flags"]), mode == "wrong_number")
                self.assertEqual([r["text"] for r in trace["answer"]], [POINT])
                self.assertEqual(len(events(trace, "report_merge")[0]["options"]), 2 if mode == "skip" else 1)
        trace, _ = run(True, mode="delete", scope=True)
        self.assertEqual(events(trace, "report_merge")[0]["answer"][0]["text"], CHECKED)
        self.assertTrue(events(trace, "scope_appeal"))
        self.assertNotIn(CHECKED, [r["text"] for r in trace["answer"]])

    def test_existing_routes_and_one_uncovered_case(self):
        base, calls = run(False, relevance=True)
        trace, new_calls = run(True, relevance=True)
        self.assertEqual(calls, new_calls)
        self.assertEqual(plan(prefix(base))["control"], [SECONDARY, ORIGINAL])
        self.assertEqual(events(trace, "clinical_retain")[0]["reason"], "no_omission")

        # Even without relevance, scope's later pass can independently read it.
        later, _ = run(False, scope=True)
        self.assertIn(ORIGINAL, events(later, "scope_selection")[0]["added"])
        self.assertEqual(later["answer"][0]["text"], CHECKED)

        # A different study in the second slot and a multi-intervention question.
        args = dict(question="What were the effects on readmission of lunemab and zelvar in clinical trials?",
                    other="zelvar", graph=True, relevance=True, scope=True)
        before, calls = run(False, **args)
        after, new_calls = run(True, **args)
        for trace, expected in ((before, [SECONDARY, OTHER]), (after, [SECONDARY, OTHER, ORIGINAL])):
            self.assertEqual([e["key"] for e in events(trace, "report_read")], expected)
            self.assertEqual(events(trace, "report_merge")[0]["papers"], expected)
        self.assertEqual(plan(prefix(before))["keys"], events(after, "clinical_retain")[0]["keys"])
        self.assertEqual(len(new_calls) - len(calls), 4)  # graph link, read, check, map
        self.assertEqual(before["answer"][0]["text"], POINT)
        self.assertEqual(after["answer"][0]["text"], CHECKED)
        self.assertEqual(events(after, "report_links")[-1]["sources"], events(after, "report_read")[-1]["sources"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
