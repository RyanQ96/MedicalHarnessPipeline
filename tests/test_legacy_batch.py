"""B0.2 on a generated warehouse catalog. Only resource initialization and I/O are fakes."""
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Event, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import (
    _writer_contract as contract, adaptive, claims, comparison_completion, expansion, export,
    focus, full_writer, grounding, prompts, reconsider, report_reader, result_memory,
    scope_synthesis as scope, study_binding as binding,
)
from medharness.llm import LLM
from medharness.pipeline import Harness
from scripts import legacy_batch as batch, legacy_budget


SITES = ("ashford", "benton", "clifton")
QUESTIONS = [(site, f"Where does the {site} warehouse store quartz tiles on racks?") for site in SITES]


def site_in(text):
    site, = [name for name in SITES if name in text]
    return site


def catalog(site):
    for n in range(11):
        yield dict(pmid=str(10000 + 100 * SITES.index(site) + n), year=2020,
                   title=(f"{site} warehouse workers {n}" if n < 8 else f"{site} warehouse quartz tiles on racks {n}"),
                   abstract=f"Results: The {site} warehouse stores quartz tiles on rack {n}.")


def resources(h, cfg):
    def search(query, limit, must=()):
        docs = list(catalog(site_in(query)))
        return docs if "shelves" in query else docs[:3]

    h.cfg = cfg
    h.llm = LLM(**cfg["llm"])
    h.pubmed = SimpleNamespace(search=search)
    h.pmc = SimpleNamespace(search=lambda *a: [], term=lambda *a: None, _hits=lambda *a: [])
    h.dense = SimpleNamespace(search=lambda *a: [])
    h.encoder = SimpleNamespace(score=lambda q, texts: [0.] * len(texts))


def answer(system, text, site, fault):
    if system == prompts.PLAN_SYSTEM:
        return dict(queries=[site + " quartz storage"], facets=["quartz tiles"], min_year=None)
    if system == expansion.SYSTEM:
        return dict(searches=[dict(query=site + " warehouse shelves", gap="other racks")])
    if system.startswith(prompts.COMPOSE_SYSTEM) or system == focus._WRITE:
        lines = re.findall(r"\[(E\d+)\] (Results: [^\n]+)", text)
        return dict(sentences=[dict(text=t, evidence=[i]) for i, t in lines[:2]])
    if system == focus._ROUTE:
        return dict(kind="discovery", queries=[site + s for s in (" shelves", " tiles", " quartz")])
    if system in (focus._PICK, focus._CORE):
        return dict(papers=[1, 2, 3, 4])
    d = json.loads(text)
    if system == result_memory._READ:
        return dict(results=[])
    if system == grounding._SYSTEM:
        if "rack 0." in d["sentence"]:
            return dict(status="insufficient", issue="check report", repair="")
        return dict(status="supported", issue="", repair="")
    if system.startswith(claims._SCOPE):
        return dict(anchor=1, context=[], missing="", status="supported", narrower="")
    if system == adaptive.MERGE:
        return dict(answer=list(d["sentences"]))
    if system in (report_reader._READ, binding._MAP):
        if system == report_reader._READ and fault == "empty":
            return dict(findings=[])
        result = dict(findings=[dict(result=[2], context=[], text=d["lines"]["2"])])
        if system == binding._MAP:
            result.update(name="", identity=0, **{role: 0 for role in binding._ROLES})
        return result
    if system in (report_reader._CHECK, binding._VERIFY, scope._AUDIT):
        return dict(supported=not re.search(r"rack [567]\.", text), reason="")
    if system == binding._FIX:
        return dict(result=d["original_result"], context=[], text=d["proposal"])
    if system == report_reader._SCOPE_MERGE:
        return dict(ids=list(d["facts"]))
    if system in (binding._PICK, scope._SELECT):
        return dict(ids=list(d["candidates"]))
    if system == scope._SCOPE:
        return dict(facets=[dict(part="racks", ids=list(d["options"]))])
    if system in (scope._PRUNE, scope._REVIEW):
        return dict(violations=[dict(id=next(iter(d["proposals"])), reason="check this shelf")])
    if system == scope._RELATE:
        a, b = list(d["records"])[:2]
        return dict(left=a, right=b, kind="agree", text=f"Both reports describe quartz racks at {site}.")
    if system == reconsider._SCOPE:
        return dict(line=1, request=1, reason="")
    if system == reconsider._NOVEL:
        return dict(decision="add", reason="")
    if system == reconsider._CHECK_LIMITS:
        return dict(compatible=True, reason="")
    if system == contract.WRITE:
        return dict(sentences=[dict(uses=[c["id"]], text=c["text"]) for c in d["cards"]])
    if system == comparison_completion.PRESERVE_EXPLICIT:
        return {row["position"]: row["draft"] for row in d["positions"]}
    if system == contract.ATOM:
        return dict(sentences=[dict(index=r["index"], supported=r["index"] != 1, defect="")
                               for r in d["cases"]])
    if system == contract.WHOLE:
        if any(r["index"] == 1 for r in d["answer"]):
            raise AssertionError("local rejection leaked into whole")
        return dict(reject=[], residual_safe=fault != "unsafe", defect="")
    raise AssertionError(system[:64])


class Wire:
    def __init__(self, hook=None, fault=None):
        self.lock = Lock()
        self.requests = []
        self.hook, self.fault = hook, fault

    def send(self, raw):
        body = json.loads(raw)
        system, text = [m["content"] for m in body["messages"]]
        site = site_in(text)
        with self.lock:
            self.requests.append((site, raw))
        if self.hook:
            self.hook(system, site)
        value = answer(system, text, site, self.fault)
        if system == contract.WHOLE and self.fault == "lost":
            raise TimeoutError("unknown")
        finish = "length" if self.fault == "length" and system == binding._MAP else "stop"
        reply = dict(model=body["model"], usage=dict(prompt_tokens=33, completion_tokens=5),
                     choices=[dict(finish_reason=finish, message=dict(role="assistant", content=json.dumps(value)))])
        response = BytesIO(json.dumps(reply).encode())
        response.status = 200
        return response

    @contextmanager
    def install(self):
        class Connection:
            def __init__(self, *args, **kwargs):
                pass

            def request(conn, method, path, raw, headers):
                conn.response = self.send(raw)

            def getresponse(conn):
                return conn.response

            def close(conn):
                pass

        def upstream(req, timeout):
            return self.send(req.data)

        with (patch("socket.socket.connect", side_effect=AssertionError("network forbidden")),
              patch.object(Harness, "__init__", resources),
              patch("urllib.request.urlopen", upstream), patch.object(batch.meter, "_open", upstream),
              patch.object(full_writer, "HTTPConnection", Connection)):
            yield


def without_clocks(value):
    if isinstance(value, dict):
        return {k: without_clocks(v) for k, v in value.items() if k not in ("seconds", "elapsed")}
    if isinstance(value, list):
        return [without_clocks(v) for v in value]
    return value


def read_rows(path):
    return [json.loads(b) for b in path.read_bytes().splitlines()]


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "batch"
        self.cfg = batch.b02_config()

    def run_new(self, **overrides):
        kwargs = dict(questions=QUESTIONS, guard=lambda: None, permit=lambda raw: None,
                      workers=2, qwen=2, gpt=1, map_workers=2)
        return batch.run_batch(self.cfg, out=self.out, **{**kwargs, **overrides})

    def test_equivalence(self):
        serial = Wire()
        with serial.install():
            states = [Harness(self.cfg).run(*pair) for pair in QUESTIONS]
        expected = [export.render(s, self.cfg["team_id"], self.cfg["submission_id"]) for s in states]
        # Independently captured from 105d398ffe2c's unmodified Harness.run on this fixture.
        digests = sorted((q, sha256(raw).hexdigest()) for q, raw in serial.requests)
        self.assertEqual(sha256(contract.line(digests).encode()).hexdigest(),
                         "41825111ded668fbf9340983147373ca02d0bb2eebc0d0d97422b93e57619798")
        parallel = Wire()
        with parallel.install():
            summary = self.run_new()
        self.assertEqual(self.cfg, batch.b02_config())
        self.assertEqual(Counter(serial.requests), Counter(parallel.requests))
        self.assertEqual(read_rows(self.out / "answers.jsonl"), expected)
        ledger = read_rows(self.out / "ledger.jsonl")
        self.assertEqual(Counter((r["qid"], r["request"]) for r in ledger),
                         Counter((q, sha256(b).hexdigest()) for q, b in serial.requests))
        for state, result in zip(states, summary["questions"], strict=True):
            self.assertEqual(result["qid"], state.qid)
            self.assertEqual(result["writer"], "delivered")
            trace = json.loads((self.out / "traces" / f"{state.qid}.json").read_bytes())
            old = json.loads(json.dumps(state.to_json()))
            self.assertEqual(without_clocks(old), without_clocks({k: trace[k] for k in old}))
            events = [r for r in ledger if r["qid"] == state.qid]
            self.assertEqual([r["step"] for r in events[-4:]], list(batch.STEPS))
            self.assertEqual(len(events), result["attempts"])
            self.assertEqual(sum(r["stage"] == "study_map" for r in events), 11)
            self.assertEqual(sum(e["stage"] == "readback" for e in state.events), 1)
            self.assertEqual(next(e["added"] for e in state.events if e["stage"] == "scope_selection"),
                             list(state.docs)[8:11])
            self.assertTrue({"plan", "expand", "focus_write", "result_memory", "check_sentence",
                             "report_read", "report_check", "study_repair", "study_check", "locate_result",
                             "scope_revision", "scope_appeal", "recheck_source", "recheck_limits"}
                            <= {r["stage"] for r in events})
            self.assertEqual([e["tag"] for e in state.events if e["stage"] == "retrieve"],
                             ["initial", "SEARCH_EXPANDED", "SEARCH_FOCUS"])

    def test_paired_owner_settings_and_pre_merge_capture(self):
        checkpoints = {}
        finish = scope.finish

        def capture(h, s, shared, view):
            pool, nodes, _ = shared
            record = dict(events=len(s.events), answer=s.answer, evidence=s.evidence, done=s.done,
                          pool=list(pool), nodes=list(nodes), view=view)
            checkpoints[s.qid] = sha256(contract.line(record).encode()).hexdigest()
            return finish(h, s, shared, view)

        serial = Wire()
        with serial.install(), patch.object(scope, "finish", capture):
            for pair in QUESTIONS:
                Harness(self.cfg).run(*pair)
        for workers, maps in ((1, 0), (2, 2)):
            self.out = self.out.parent / f"paired-{workers}"
            wire = Wire()
            with self.subTest(workers=workers), wire.install():
                summary = self.run_new(workers=workers, qwen=3, gpt=3, map_workers=maps)
                self.assertEqual(Counter(serial.requests), Counter(wire.requests))
                for question in summary["questions"]:
                    qid = question["qid"]
                    self.assertEqual(question["pre_merge"], checkpoints[qid])
                    self.assertEqual([r["tag"] for r in question["rounds"]], ["initial", "SEARCH_EXPANDED"])
                    trace = (self.out / "traces" / f"{qid}.json").read_bytes()
                    self.assertEqual(question["trace_sha256"], sha256(trace).hexdigest())

    def test_owner_can_stop_before_retrieval(self):
        wire = Wire()

        def stop_after_plan():
            if wire.requests:
                raise RuntimeError("expired")

        with (wire.install(), patch.object(Harness, "retrieve", side_effect=AssertionError("past guard")),
              self.assertRaisesRegex(RuntimeError, "expired")):
            self.run_new(guard=stop_after_plan, questions=QUESTIONS[:1])
        self.assertEqual(len(wire.requests), 1)
        self.assertFalse((self.out / "manifest.json").exists())

    def test_refill_caps_and_overlapping_checks(self):
        third, mapping, checking = Event(), Event(), Event()

        def hook(system, site):
            if system == prompts.PLAN_SYSTEM:
                if site == "ashford":
                    self.assertTrue(third.wait(10))
                if site == "clifton":
                    third.set()
            if site == "benton":
                if system == binding._MAP:
                    mapping.set()
                    self.assertTrue(checking.wait(10))
                if system == report_reader._CHECK:
                    checking.set()
                    self.assertTrue(mapping.wait(10))

        seen = []
        with Wire(hook).install():
            summary = self.run_new(permit=lambda raw: seen.append(sha256(raw).hexdigest()))
        rows = read_rows(self.out / "ledger.jsonl")
        self.assertEqual(Counter(seen), Counter(r["request"] for r in rows))
        self.assertEqual([r["qid"] for r in summary["questions"]], list(SITES))
        first, second, last = summary["questions"]
        self.assertLessEqual(second["end_ns"], last["start_ns"])
        self.assertLess(last["start_ns"], first["end_ns"])
        self.assertTrue(mapping.is_set() and checking.is_set())
        profile = summary["client"]
        self.assertGreater(profile["overlap_ns"], 0)
        self.assertEqual(profile["total"]["attempts"], len(rows))
        self.assertEqual(profile["total"]["prompt"], 33 * len(rows))
        self.assertEqual(profile["total"]["completion"], 5 * len(rows))
        for model, cap in summary["limits"].items():
            events = []
            for r in rows:
                if r["model"] == model:
                    self.assertTrue(r["queued_ns"] <= r["admitted_ns"] <= r["sent_ns"] <= r["end_ns"])
                    events.extend([(r["sent_ns"], 1), (r["end_ns"], -1)])
            active = peak = 0
            for _, change in sorted(events):
                active += change
                peak = max(active, peak)
            self.assertEqual((active, peak), (0, cap))
            self.assertEqual(peak, profile["models"][model]["peak"])
        journal = read_rows(self.out / "attempts.jsonl")
        self.assertEqual(Counter((r["event"], r["qid"], r["ticket"], r["request"]) for r in journal),
                         Counter((op, r["qid"], r["ticket"], r["request"])
                                 for op in ("start", "finish") for r in rows))

    def test_unsafe_whole_preserves_original(self):
        with Wire(fault="unsafe").install():
            original = Harness(self.cfg).run(*QUESTIONS[0])
            summary = self.run_new(questions=QUESTIONS[:1], map_workers=0)
        self.assertEqual(summary["questions"][0]["writer"], "empty_after_admission")
        self.assertEqual(original.answer, original.events[-1]["original"])
        self.assertEqual(read_rows(self.out / "answers.jsonl"),
                         [export.render(original, self.cfg["team_id"], self.cfg["submission_id"])])

    def test_lost_whole_cannot_be_published_as_fallback(self):
        with Wire(fault="lost").install(), self.assertRaises(ValueError):
            self.run_new(questions=QUESTIONS[:1])
        records = read_rows(self.out / "attempts.jsonl")
        starts = [r for r in records if r["event"] == "start" and r["step"] == "whole"]
        self.assertEqual(len(starts), 1)
        self.assertEqual(records[-1]["error"], "TimeoutError")
        self.assertIsNone(records[-1]["completion"])
        self.assertFalse((self.out / "answers.jsonl").exists())
        self.assertFalse((self.out / "manifest.json").exists())

    def test_zero_report_proposals_still_mapped(self):
        serial = Wire(fault="empty")
        with serial.install():
            state = Harness(self.cfg).run(*QUESTIONS[0])
        parallel = Wire(fault="empty")
        with parallel.install():
            self.run_new(questions=QUESTIONS[:1])
        stages = Counter(e["stage"] for e in state.events)
        self.assertEqual(stages["report_check"], 0)
        self.assertGreater(stages["study_map"], 0)
        self.assertEqual(stages["study_map"], stages["report_read"])
        self.assertEqual(Counter(serial.requests), Counter(parallel.requests))

    def test_equal_bodies_are_billed_separately_and_tampering_is_detected(self):
        pairs = [("first", QUESTIONS[0][1]), ("second", QUESTIONS[0][1])]
        with Wire().install():
            self.run_new(questions=pairs)
        rows = read_rows(self.out / "ledger.jsonl")
        ledgers = [[r for r in rows if r["qid"] == q] for q, _ in pairs]
        self.assertEqual(*[[(r["stage"], r["request"]) for r in ledger] for ledger in ledgers])
        self.assertEqual([r["metadata"]["info_need_id"] for r in read_rows(self.out / "answers.jsonl")],
                         ["first", "second"])
        ledgers[1][0]["completion"] += 1
        with self.assertRaisesRegex(ValueError, "receipt drift"):
            batch.reconcile(self.out / "attempts.jsonl", ledgers)

    def test_reject_changed_map_lines(self):
        lines = [dict(key="doc", id="doc#a0", text="old")]
        with batch.ThreadPoolExecutor(1) as pool, patch.object(binding, "map_report"):
            prefetch = batch.StudyMaps(pool, None)
            prefetch.submit(lines)
            lines[0]["text"] = "new"
            with self.assertRaisesRegex(ValueError, "inputs changed"):
                prefetch.take(lines)

    def test_client_intervals_include_idle_before_and_after(self):
        def record(model, sent, end):
            return dict(model=model, queued_ns=sent - 2, guard_ns=sent - 1, admitted_ns=sent,
                        sent_ns=sent, end_ns=end, prompt=1, completion=2)
        profile = batch.client_profile([[record("Q", 2, 8), record("G", 4, 6), record("Q", 5, 9)]],
                                       0, 10, {"Q": 2, "G": 1})
        self.assertEqual(profile["overlap_ns"], 2)
        self.assertEqual(profile["total"]["idle_ns"], 3)
        self.assertEqual(profile["total"]["mean"], 1.2)
        self.assertEqual(profile["total"]["peak"], 3)
        self.assertEqual(profile["models"]["G"]["idle_ns"], 8)
        timing = legacy_budget.timeline([dict(start=0, sent=1, end=5), dict(start=2, sent=2, end=4),
                                         dict(start=6, sent=7, end=9)])
        self.assertEqual((timing["peak"], timing["mean"], timing["idle_s"], timing["one_s"],
                          timing["sum_queue_s"]), (2, 1, 2, 4, 2))

    def test_bad_map_stops_queued_work(self):
        wire = Wire(fault="length")
        with wire.install(), self.assertRaises(ValueError):
            self.run_new(qwen=1)
        journal = read_rows(self.out / "attempts.jsonl")
        starts = [r for r in journal if r["event"] == "start"]
        finishes = [r for r in journal if r["event"] == "finish"]
        self.assertEqual(len(starts), len(finishes))
        self.assertEqual(len(starts), len(wire.requests))
        failure, = [r for r in finishes if r["finish"] == "length"]
        self.assertTrue(all(r["admitted_ns"] <= failure["end_ns"] for r in starts))
        self.assertFalse((self.out / "manifest.json").exists())

    def test_guard_and_limits_before_post(self):
        wire = Wire()
        with wire.install():
            for kwargs in (dict(workers=0), dict(qwen=True), dict(gpt=-1),
                           dict(map_workers=9), dict(questions=[QUESTIONS[0]] * 2)):
                with self.assertRaises(ValueError):
                    self.run_new(**kwargs)
            self.cfg["study_binding"]["checks"] -= 1
            with self.assertRaises(ValueError):
                self.run_new()
            self.cfg = batch.b02_config()
            self.assertFalse(self.out.exists())

            def deny(raw):
                raise ValueError("excluded")

            with self.assertRaises(ValueError):
                self.run_new(permit=deny)
            self.assertEqual([], wire.requests)
            self.assertEqual([], read_rows(self.out / "attempts.jsonl"))

    def test_per_question_budget(self):
        wire = Wire()
        with (wire.install(), patch.object(batch.meter, "_PER_QUESTION", 1),
              self.assertRaisesRegex(ValueError, "upstream budget")):
            self.run_new(questions=QUESTIONS[:1])
        self.assertEqual(len(wire.requests), 1)
        self.assertFalse((self.out / "manifest.json").exists())
