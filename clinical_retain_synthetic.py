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

from medharness import (adaptive, claims, clinical_retain, expansion, focus, grounding, llm,
                        prompts, question_graph, report_reader, report_scope, result_memory,
                        scope_synthesis, study_binding)
from medharness.pipeline import Harness

FIRST, SECOND, NAMED = "990000001", "990000002", "990000003"
BASE = [str(991000000 + i) for i in range(8)]
QUESTION = "In adult clinical trials including NIMORA, how did lunemab affect readmission and mobility?"
METHOD = "Methods: We randomly assigned patients to lunemab or placebo and followed them for 41 months."
METHOD2 = METHOD.replace("patients", "adult patients")
CLAUSE1 = "Lunemab reduced dizziness by 31 percent (92 percent confidence interval, 18 to 43 percent)"
CLAUSE2 = "lunemab reduced readmission by 64 percent (94 percent confidence interval, 52 to 76 percent)"
RESULT = "Results: " + CLAUSE1 + "; " + CLAUSE2 + "."
RESULT2 = "Results: Lunemab improved mobility by 32% (97% CI 23% to 46%)."
POINT = "Lunemab reduced any readmission by 64 percent and severe readmission by 79 percent."
DRAFT = "In a prespecified subgroup, " + CLAUSE2 + "."
DRAFT2 = "Only in a restricted subgroup, lunemab improved mobility by 32%."
CHECKED = "At 41 months, " + CLAUSE2 + "."
OTHER = "Lunemab improved mobility by 32% (97% CI 23% to 46%)."
SOURCE = FIRST + "#a1"
CONTEXT = FIRST + "#a0"


def trial(key, title, text):
    return dict(pmid=key, title=title, abstract=text, year=2014, pub_types=["Randomized Controlled Trial"])


class SyntheticIndex:
    def search(self, query, limit, filters):
        if query == "initial lead":
            return [trial(FIRST, "Lunemab for prevention of readmission", METHOD + " " + RESULT),
                    trial(SECOND, "Lunemab and mobility in adults", METHOD2 + " " + RESULT2)]
        if query == "more reports":
            selected = [dict(pmid=k, title=f"Secondary analysis from independent cohort {i}",
                             abstract=POINT if not i else f"Other population {i} reported fewer symptoms.",
                             year=2014) for i, k in enumerate(BASE)]
            return selected + [trial(NAMED, "NIMORA trial of lunemab",
                                     METHOD + " Results: Lunemab decreased nausea by 28 percent.")]
        return []


def citation(prompt, text):
    return next(label for label, line in re.findall(r"\[(E\d+)\] (.*)", prompt) if line == text)


def extraction(lines):
    rows = []
    for i, text in enumerate(lines, 1):
        if text == RESULT:
            for quote, outcome, effect in ((CLAUSE1, "dizziness", "31 percent"),
                                           (CLAUSE2, "readmission", "64 percent")):
                rows.append(dict(line=i, quote=quote, outcome=outcome, effect=effect))
        if text == RESULT2:
            rows.append(dict(line=i, quote=text, outcome="mobility", effect="32%"))
    return dict(results=[{**dict.fromkeys(result_memory.FIELDS, ""), **r} for r in rows])


class Script:
    def __init__(self, mode):
        self.mode, self.calls = mode, []

    def chat(self, messages, schema, max_tokens):
        system, prompt = [m["content"] for m in messages]
        self.calls.append((system, prompt))
        if system.startswith(prompts.COMPOSE_SYSTEM):
            out = dict(sentences=[
                dict(text=DRAFT, evidence=[citation(prompt, METHOD), citation(prompt, RESULT)]),
                dict(text=DRAFT2, evidence=[citation(prompt, METHOD2), citation(prompt, RESULT2)])])
        elif system == expansion.SYSTEM:
            out = dict(searches=[dict(gap="additional studies", query="more reports")])
        elif system == focus._ROUTE:
            out = dict(kind="clinical", queries=["other reports", "trial evidence", "clinical outcomes"])
        elif system == focus._PICK:
            out = dict(papers=[int(n) for n in re.findall(r"^(\d+)\. \d+ Secondary analysis", prompt, re.M)])
        elif system == focus._CORE:
            out = dict(papers=[1, 2])
        elif system == focus._WRITE:
            assert RESULT not in prompt and RESULT2 not in prompt
            out = dict(sentences=[dict(text=POINT, evidence=[citation(prompt, POINT)])])
        elif system == result_memory._READ:
            out = extraction(json.loads(prompt)["lines"].values())
        elif system.startswith(claims._SCOPE):
            # Failed draft assertions force a real readback, then omission.
            out = dict(anchor=0, context=[], status="missing", missing="subgroup", narrower="")
        elif system == grounding._SYSTEM:
            out = dict(status="supported", issue="", repair="")
        elif system == adaptive.MERGE:
            out = dict(answer=["A1"])
        elif system == question_graph._LINK:
            out = dict(links=[])
        elif system.startswith(report_reader._READ):
            lines = list(json.loads(prompt)["lines"].values())
            findings = []
            if RESULT in lines and self.mode != "empty":
                text = CHECKED.replace("64 percent", "11 percent") if self.mode == "wrong_number" else CHECKED
                findings.append(dict(text=text, result=[lines.index(RESULT)+1], context=[lines.index(METHOD)+1]))
                if self.mode == "full":
                    findings *= report_reader._SCHEMA["properties"]["findings"]["maxItems"]
            out = dict(findings=findings)
        elif system == report_reader._CHECK:
            out = dict(supported=self.mode != "reject", reason="synthetic verdict")
        elif system in (report_reader._MERGE, report_reader._SCOPE_MERGE):
            out = dict(ids=["S1"])
        elif system == study_binding._MAP:
            lines = list(json.loads(prompt)["lines"].values())
            findings = []
            if RESULT2 in lines:
                findings.append(dict(result=[lines.index(RESULT2)+1], context=[], text=OTHER))
            out = dict(name="", identity=0, population=0, intervention=0, comparator=0, conditions=0,
                       findings=findings)
        elif system == study_binding._PICK:
            out = dict(ids=list(json.loads(prompt)["candidates"]))
        elif system == study_binding._VERIFY:
            out = dict(supported=True, reason="")
        elif system == scope_synthesis._SCOPE:
            options = json.loads(prompt)["options"]
            ids = [k for k, v in options.items() if self.mode != "exclude" or v["finding"] != CHECKED]
            out = dict(facets=[dict(part="clinical effects", ids=ids)])
        elif system == scope_synthesis._SELECT:
            choices = json.loads(prompt)["candidates"]
            out = dict(ids=[next((k for k, v in choices.items()
                                  if v["finding"] == CHECKED and self.mode != "skip"), next(iter(choices)))])
        elif system in (scope_synthesis._PRUNE, scope_synthesis._REVIEW):
            out = dict(violations=[dict(id=i, reason="synthetic veto") for i, v in
                                   json.loads(prompt)["proposals"].items()
                                   if self.mode == "delete" and v["text"] == CHECKED])
        else:
            raise AssertionError(system[:80])
        return out, dict(prompt=0, completion=0, seconds=0, finish="stop")


def run(enabled=None, mode="accept", *, graph=True, scope=True, question=QUESTION):
    h = object.__new__(Harness)
    h.pubmed, h.pmc, h.llm = SyntheticIndex(), None, Script(mode)
    h.cfg = dict(policy=dict(name="s0"), retrieval=dict(k_per_query=16, docs=8),
                 select=dict(max_per_doc=6, spans=12), compose=dict(min_sentences=1, max_sentences=4),
                 expansion=dict(spans=18), focus=dict(recent_from=0, titles=24, articles=8,
                                                      max_chars=6000, max_sentences=4),
                 allocation=dict(policy="C"), claim_verification=dict(workers=1),
                 report_reader=dict(workers=1, relevance=True), verifier=dict(base_url="", model="synthetic"),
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


def prefix(trace, stage="scope_review"):
    n = next(i for i, e in enumerate(trace["events"]) if e["stage"] == stage)
    return deepcopy(dict(question=trace["question"], events=trace["events"][:n],
                         spans=trace["spans"], docs=trace["docs"]))


def plan(trace):
    return clinical_retain.plan(trace)


def memory(trace):
    return next(e for e in events(trace, "result_memory") if e["key"] == FIRST)


def replace_result(t, text, *, effect="64 percent", quote=None):
    """Regenerate authentic offsets even for an adversarial extraction."""
    t["docs"][FIRST]["abstract"] = METHOD + " " + text
    sp = t["spans"][SOURCE] = Harness.spans_of(None, t["docs"][FIRST])[-1]
    rows = [dict(line=1, quote=quote or text, outcome="readmission", effect=effect)]
    memory(t)["results"] = result_memory.validate(rows, [sp])
    assert memory(t)["results"]


class PrefixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        trace, _ = run(False)
        cls.base = prefix(trace)

    def stays(self, t):
        decision = plan(t)
        self.assertFalse(decision["added"])
        self.assertEqual(decision["keys"], decision["control"])

    def test_no_future_events_or_top_level_answer(self):
        t = deepcopy(self.base)
        before = deepcopy(t)
        expected = plan(t)
        self.assertEqual(expected["added"], [FIRST])
        self.assertEqual(before, t)
        t.update(answer=object(), evidence=object())
        for row in events(t, "compose")[0]["answer"]:
            del row["text"]
        t["events"].extend([dict(stage="scope_review"), object()])
        self.assertEqual(plan(t), expected)

    def test_chronology_and_two_cuts(self):
        t = self.base
        stages = [e["stage"] for e in t["events"]]
        self.assertLess(stages.index("focus_write"), stages.index("result_memory"))
        self.assertLess(stages.index("result_memory"), stages.index("readback"))
        self.assertLess(stages.index("readback"), stages.index("report_links"))
        self.assertLess(stages.index("scope_selection"), stages.index("study_check"))
        early = plan(prefix(t, "report_links"))
        self.assertEqual(early["control"], BASE)
        self.assertEqual(set(early["nominations"]), {FIRST, SECOND})
        self.assertEqual(early["reason"], "await_scope")
        self.assertFalse(early["added"])
        self.assertEqual(plan(t)["nominations"], early["nominations"])
        partial = dict(t, events=t["events"][:stages.index("scope_selection")+1])
        self.assertEqual(plan(partial)["reason"], "incomplete_control")

    def test_readback_or_late_memory_cannot_nominate(self):
        for stage in (None, "report_read", "scope_selection"):
            t = deepcopy(self.base)
            event = memory(t)
            t["events"].remove(event)
            self.assertTrue(events(t, "readback"))
            if stage:
                n = next(i for i, e in enumerate(t["events"]) if e["stage"] == stage)
                t["events"].insert(n+1, event)
            self.stays(t)

    def test_interval_belongs_to_requested_clause(self):
        t = deepcopy(self.base)
        self.assertFalse(report_scope.measures(RESULT))
        self.assertFalse(report_scope.measures(POINT))
        address, = plan(t)["nominations"][FIRST]
        self.assertEqual(address["span"], SOURCE)
        self.assertEqual(RESULT[slice(*address["outcome"])], "readmission")
        self.assertEqual(RESULT[slice(*address["interval"])], "94 percent confidence interval, 52 to 76 percent")
        self.assertEqual(RESULT[slice(*address["quote"])], CLAUSE2)
        self.assertEqual(t["events"][address["event"]-1], memory(t))
        # The extraction may end before the CI. The raw clause still has it.
        replace_result(t, RESULT, quote=CLAUSE2.split(" (")[0])
        self.assertEqual(plan(t)["added"], [FIRST])
        replace_result(t, RESULT, effect="31 percent")
        self.stays(t)  # real but crossed effect from before the semicolon
        replace_result(t, RESULT.split(" (94")[0] + ".")
        self.stays(t)  # only the wrong endpoint has limits
        replace_result(t, RESULT.replace("52 to 76", "76 to 52"))
        self.stays(t)
        replace_result(t, RESULT.replace("; ", ", "))
        self.stays(t)  # two unresolved intervals in one clause

    def test_other_phrasing_and_no_numeric_pairing(self):
        # Equal-length substitutions preserve the frozen offsets.
        t = json.loads(json.dumps(self.base).replace("unemab", "omiran").replace("readmission", "recurrences")
                       .replace("2014", "2019").replace("64 percent (94", "53 percent (94"))
        memory(t)["results"][-1]["fields"]["effect"]["text"] = "53 percent"
        events(t, "focus_papers")[0]["kind"] = "comparison"
        self.assertEqual(plan(t)["added"], [FIRST])
        t = deepcopy(self.base)
        text = "Results: Lunemab reduced readmission (hazard ratio 0.63, 91% CI 0.32 to 0.89)."
        replace_result(t, text, effect="hazard ratio 0.63")
        self.assertEqual(plan(t)["added"], [FIRST])

    def test_no_interval_borrowing_within_clause(self):
        t = deepcopy(self.base)
        quote = "Lunemab reduced readmission by 64 percent"
        text = "Results: " + quote + ", whereas dizziness fell by 28 percent (94% CI 18 to 37)."
        for extract in (quote, text):
            replace_result(t, text, quote=extract)
            self.stays(t)

    def test_stale_or_missing_memory(self):
        for failure in ("error", "sources", "key", "span", "quote", "field", "outcome", "text"):
            with self.subTest(failure=failure):
                t = deepcopy(self.base)
                event = memory(t)
                row = event["results"][-1]
                if failure == "error":
                    event["error"] = "incomplete"
                elif failure == "sources":
                    event["sources"].remove(SOURCE)
                elif failure == "key":
                    event["key"] = SECOND
                elif failure == "span":
                    row["span"] = CONTEXT
                elif failure == "quote":
                    row["start"] += 1
                elif failure == "field":
                    row["fields"]["outcome"]["end"] -= 1
                elif failure == "outcome":
                    del row["fields"]["outcome"]
                else:
                    t["spans"][SOURCE]["text"] += " Drift."
                self.stays(t)

    def test_broken_binding_or_pool(self):
        for failure in ("pmid", "initial", "draft", "expansion", "retained", "mixed", "outside", "duplicate"):
            with self.subTest(failure=failure):
                t = deepcopy(self.base)
                initial, expansion, selected = events(t, "select")
                ids = events(t, "compose")[0]["answer"][0]["spans"]
                if failure == "pmid":
                    t["docs"][FIRST]["pmid"] = SECOND
                elif failure == "initial":
                    initial["spans"].remove(SOURCE)
                elif failure == "draft":
                    ids.remove(SOURCE)
                elif failure == "expansion":
                    expansion["retained"].remove(SOURCE)
                elif failure == "retained":
                    selected["retained_for_verification"].remove(SOURCE)
                elif failure == "mixed":
                    ids.append(SECOND + "#a1")
                elif failure == "outside":
                    events(t, "focus_papers")[0]["pool"].remove(FIRST)
                else:
                    t["docs"][FIRST]["doi"] = t["docs"][BASE[0]]["doi"] = "duplicate"
                self.stays(t)

    def test_hidden_by_reader_budget(self):
        t = deepcopy(self.base)
        replace_result(t, RESULT[:-1] + " " + "x"*1600 + ".")
        self.stays(t)
        t = json.loads(json.dumps(self.base).replace(SOURCE, FIRST + "#a6"))
        padding = " ".join("P" + str(i) + "x"*1397 + "." for i in range(5))
        t["docs"][FIRST]["abstract"] = METHOD + " " + padding + " " + RESULT
        self.assertEqual(Harness.spans_of(None, t["docs"][FIRST])[-1], t["spans"][FIRST + "#a6"])
        self.stays(t)

    def test_not_original_or_not_requested(self):
        for types in (["Review"], ["Retracted Publication"], ["Clinical Trial Protocol"]):
            t = deepcopy(self.base)
            t["docs"][FIRST]["pub_types"] = types
            self.stays(t)
        for label in ("subgroup analysis", "secondary analysis", "long-term follow-up"):
            t = deepcopy(self.base)
            title = t["docs"][FIRST]["title"] + " " + label
            t["docs"][FIRST]["title"] = t["spans"][FIRST + "#t"]["text"] = title
            self.stays(t)
        for question in (QUESTION.replace("readmission", "sickness"), QUESTION.replace("lunemab", "other"),
                         QUESTION.replace("adult", "murine"), QUESTION + " Published in 2022.",
                         QUESTION + " In the VENT-4 trial.", "What effects were seen in trials in 2014 at 64 percent?"):
            self.stays(dict(self.base, question=question))

    def test_candidate_capacity_and_same_paper_deduplication(self):
        t = deepcopy(self.base)
        memory(t)["results"].append(deepcopy(memory(t)["results"][-1]))
        self.assertEqual(plan(t)["added"], [FIRST])
        for n in range(scope_synthesis.CANDIDATE_LIMIT):
            row = dict(text=f"Independent checked statement {n}.", spans=[BASE[0] + "#a0"])
            t["events"].append(dict(stage="report_check", key=BASE[0], accepted=True, candidate=row))
        self.assertEqual(plan(t)["reason"], "candidate_limit")
        self.stays(t)


class PathTests(unittest.TestCase):
    def test_preserve_all_existing_reads_and_checks(self):
        base, off_calls = run()
        off, false_calls = run(False)
        self.assertEqual(off_calls, false_calls)
        self.assertEqual(base["answer"], off["answer"])
        self.assertFalse(events(off, "clinical_retain"))
        live, on_calls = run(True)
        self.assertEqual(report_reader.PAPER_LIMIT, 8)
        self.assertEqual(events(base, "select")[-1]["pool"], BASE)
        self.assertIn(FIRST, events(base, "focus_papers")[0]["pool"])
        self.assertIn(SECOND, events(base, "focus_papers")[0]["pool"])
        self.assertIn(SOURCE, events(base, "select")[-1]["retained_for_verification"])
        self.assertNotIn(SOURCE, events(base, "select")[-1]["spans"])
        self.assertEqual([e["action"] for e in events(base, "claim_decision")], ["omit", "omit", "accept"])
        before = prefix(base)
        after = prefix(live, "clinical_retain")
        for trace in (before, after):
            for event in trace["events"]:
                event.pop("seconds")
        self.assertEqual(before["events"], after["events"])
        cutoff = next(i for i, (s, _) in enumerate(off_calls) if s == scope_synthesis._SCOPE)
        self.assertEqual(off_calls[:cutoff], on_calls[:cutoff])
        self.assertEqual([e["key"] for e in events(base, "report_read")], BASE + [NAMED, SECOND])
        self.assertEqual([e["key"] for e in events(live, "report_read")], BASE + [NAMED, SECOND, FIRST])
        self.assertEqual(events(live, "report_merge")[0]["papers"], BASE)
        self.assertEqual([e["key"] for e in events(live, "study_check")], [SECOND])
        d, = events(live, "clinical_retain")
        self.assertEqual((d["initial"], d["study"], d["scope"], d["added"]), (BASE, [NAMED], [SECOND], [FIRST]))
        self.assertEqual(d["extra_limit"], 1)
        replay = plan(prefix(base))
        self.assertEqual({k: d[k] for k in replay}, replay)
        self.assertEqual(plan(live), replay)
        self.assertEqual(events(live, "report_read")[-1]["sources"], [FIRST + "#t", CONTEXT, SOURCE])
        check, = events(live, "report_check")
        self.assertEqual((check["result_ids"], check["context_ids"], check["accepted"]), ([SOURCE], [CONTEXT], True))
        payload, = [json.loads(p) for s, p in on_calls if s == report_reader._CHECK]
        self.assertEqual(payload, dict(sentence=CHECKED, result=[RESULT], context=[METHOD]))
        self.assertEqual(events(live, "study_map")[-1]["key"], FIRST)
        self.assertEqual(base["answer"][0]["text"], POINT)
        self.assertEqual(live["answer"], [dict(text=CHECKED, spans=[SOURCE, CONTEXT])])
        self.assertEqual(events(live, "scope_merge")[0]["answer"], live["answer"])
        self.assertEqual(events(live, "scope_pool")[0]["candidates"]["C3"], live["answer"][0])

    def test_replay_actual_inputs_and_incremental_cost(self):
        for graph in (False, True):
            with self.subTest(graph=graph):
                base, off_calls = run(False, graph=graph)
                live, on_calls = run(True, graph=graph)
                replay = clinical_retain.replay(prefix(base))
                for arm, calls, trace in [("control", off_calls, base), ("treatment", on_calls, live)]:
                    payloads = [json.loads(p) for s, p in calls if s.startswith(report_reader._READ)]
                    windows = replay[arm]
                    self.assertEqual(list(windows), [e["key"] for e in events(trace, "report_read")])
                    self.assertEqual([p["lines"] for p in payloads], [
                        {str(i): sp["text"] for i, sp in enumerate(lines, 1)} for lines in windows.values()])
                    self.assertFalse(any(DRAFT in str(p) for p in payloads))
                cutoff = next(i for i, (s, _) in enumerate(off_calls) if s == scope_synthesis._SCOPE)
                extra = [s for s, _ in on_calls[cutoff:cutoff+3+graph]]
                self.assertEqual(extra, ([question_graph._LINK] if graph else []) +
                                 [report_reader._READ + (question_graph._WRITE if graph else ""),
                                  report_reader._CHECK, study_binding._MAP])
                self.assertEqual(len(on_calls)-len(off_calls), 3+graph)
                downstream = on_calls[cutoff+len(extra):]
                self.assertEqual([s for s, _ in downstream], [s for s, _ in off_calls[cutoff:]])
                delta = sum(len(p) for _, p in downstream) - sum(len(p) for _, p in off_calls[cutoff:])
                print(f"graph={graph} calls={len(off_calls)}->{len(on_calls)} "
                      f"link={int(graph)} read=1 check=1 map=1 downstream calls=+0 user characters={delta:+}")

    def test_full_check_budget_still_reads_one_extra_report(self):
        base, off = run(False, "full")
        live, on = run(True, "full")
        self.assertEqual(len(events(live, "report_read")) - len(events(base, "report_read")), 1)
        self.assertEqual(len(events(live, "report_check")), 5)
        self.assertEqual(len(on) - len(off), 8)  # link, read, five checks and one map
        self.assertEqual(len(events(live, "scope_pool")[0]["candidates"]), 3)  # duplicates collapse

    def test_ambiguous_already_covered_unrelated_and_disabled(self):
        for q, reason in ((QUESTION.replace("adult ", ""), "ambiguous"),
                          (QUESTION.replace("adult", "adult prevention"), "already_covered"),
                          (QUESTION.replace("lunemab", "unrelated"), "no_address"),
                          (QUESTION.replace("adult", "molecular"), None)):
            with self.subTest(q=q):
                _, off = run(False, question=q)
                trace, on = run(True, question=q)
                self.assertEqual(off, on)
                self.assertEqual([e["reason"] for e in events(trace, "clinical_retain")], [reason] if reason else [])
        self.assertEqual(run(False, scope=False)[1], run(True, scope=False)[1])
        self.assertEqual(run(False)[1], run("false")[1])

    def test_rejection_selection_and_removal(self):
        for mode in ("empty", "reject", "wrong_number", "exclude", "skip", "delete"):
            with self.subTest(mode=mode):
                t, calls = run(True, mode)
                self.assertNotIn(CHECKED, [r["text"] for r in t["answer"]])
                pool, = events(t, "scope_pool")
                self.assertEqual(len(pool["candidates"]), 3 if mode in ("exclude", "skip", "delete") else 2)
                self.assertEqual(len(pool["eligible"]), 3 if mode in ("skip", "delete") else 2)
                if mode == "wrong_number":
                    self.assertTrue(events(t, "report_check")[0]["flags"])
                if mode == "delete":
                    self.assertTrue(events(t, "scope_appeal"))
                    self.assertEqual(len(calls)-len(run(False, mode)[1]), 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
