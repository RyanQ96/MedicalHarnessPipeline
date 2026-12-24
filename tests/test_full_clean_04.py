"""Fictional inventory tests; no Harness init, model, retrieval or real data."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
import json
import unittest
from unittest.mock import patch

from medharness import grounding, report_reader, study_binding, pipeline
from medharness.pipeline import Harness, State
from scripts import full_clean_04 as audit
from scripts.full_span_cache_04 import CachedHarness, _ACTIVE


def stock(key="A"):
    return dict(
        key=key,
        title="Warehouse " + key,
        rounds={"0": 1},
        abstract="Shelf 7 has compact green shipping cartons.\nShelf 9 has empty boxes.",
        passages={
            key + ":9": dict(section="West", text="Two cartons moved to the western loading dock."),
            key + ":2": dict(section="East", text="Boxes on rack A. New cartons on aisle 3."),
        },
    )


def bare(cls=CachedHarness):
    h = cls.__new__(cls)
    h.cfg = dict(select=dict(spans=9, max_per_doc=4), retrieval=dict(docs=2))
    return h


def within(fn):
    h = bare()
    with patch.object(Harness, "run", lambda self, *a, **kw: fn(self)):
        return h.run("stock", "cartons on shelf")


def inventory_benchmark():
    """Microbenchmark only: median ms for one fresh 24-item cache lifetime."""
    from statistics import median
    from time import perf_counter_ns

    for length in (1, 12):
        docs = [stock(str(i)) for i in range(24)]
        for doc in docs:
            doc["abstract"] = (doc["abstract"] + "\n") * length
        for repeats in (1, 2, 4):

            def initial(self, *args):
                count = 0
                for _ in range(repeats):
                    for doc in docs:
                        count += len(self.spans_of(doc))
                return count, False

            with (
                patch.object(Harness, "initial", initial),
                patch.object(Harness, "finish_initial", lambda self, count, _: count),
            ):
                a, b = bare(Harness), bare(CachedHarness)
                if a.run("a", "stock") != b.run("a", "stock"):
                    raise ValueError("span count")
                stats = {a: [], b: []}
                for j in range(31):
                    for obj in ((a, b) if j % 2 == 0 else (b, a)):
                        t0 = perf_counter_ns()
                        for _ in range(10):
                            obj.run("a", "stock")
                        stats[obj].append((perf_counter_ns() - t0) / 1e7)
                yield dict(
                    size=length,
                    passes=repeats,
                    original_ms=round(median(stats[a]), 4),
                    opt_in_ms=round(median(stats[b]), 4),
                )


class SpanReuse(unittest.TestCase):
    def test_original_select_state_and_evidence_bytes(self):
        def initial(self, qid, question, plan):
            s = State(qid, question, plan=plan, rounds=[{}], docs={k: stock(k) for k in "AB"})
            for rep in range(4):
                if rep == 2:
                    s.docs["A"]["passages"]["A:2"]["text"] += " Green cartons on the lower warehouse shelf."
                self.select(s)
                s.done.append(self.evidence_block(s))
            return s, False

        with (
            patch.object(Harness, "initial", initial),
            patch.object(pipeline.time, "time", return_value=100),
        ):
            outputs = []
            for cls in (Harness, CachedHarness):
                s = bare(cls).run("stock", "cartons on shelf", dict(queries=["cartons"], facets=["green"]))
                self.assertTrue(s.evidence)
                self.assertNotEqual(s.done[0], s.done[2])
                outputs.append(json.dumps(s.to_json(), ensure_ascii=False).encode())
            self.assertEqual(*outputs)
        self.assertIsNone(_ACTIVE.get())

    def test_hits_are_never_mutable_aliases(self):
        def run(h):
            doc = stock()
            original = Harness.spans_of(h, doc)
            with patch.object(pipeline, "sentences", wraps=pipeline.sentences) as split:
                first = h.spans_of(doc)
                first[0]["text"] = "crossed out"
                first.pop()
                doc["rounds"]["1"] = 2
                second = h.spans_of(deepcopy(doc))
                self.assertEqual(original, second)
                second[1].clear()
                self.assertEqual(original, h.spans_of(doc))
                self.assertEqual(3, split.call_count)

        within(run)

    def test_order_text_section_and_identity_are_not_interchangeable(self):
        def run(h):
            d = stock()
            changed = [
                d,
                dict(d, key="B"),
                dict(d, title="warehouse A"),
                dict(d, abstract=d["abstract"] + "\nNew box."),
                dict(d, passages={}),
                dict(d, passages=dict(reversed(list(d["passages"].items())))),
            ]
            for field in ("section", "text"):
                x = deepcopy(d)
                x["passages"]["A:2"][field] += " 追加"
                changed.append(x)
            x = deepcopy(d)
            x["passages"]["A:3"] = x["passages"].pop("A:2")
            changed.append(x)
            for doc in changed + changed[::-1]:
                self.assertEqual(json.dumps(Harness.spans_of(h, doc)), json.dumps(h.spans_of(doc)))
            self.assertEqual(len(changed), len(_ACTIVE.get()[2]))

        within(run)

    def test_caps_and_failure_behavior(self):
        def run(h):
            for d in (
                dict(key="k", abstract="x" * 32769),
                dict(key="k", abstract="box\n" * 520),
                dict(key="a", passages={str(i): dict(text="box", section="") for i in range(97)}),
            ):
                self.assertEqual(Harness.spans_of(h, d), h.spans_of(d))
            self.assertFalse(_ACTIVE.get()[2])
            for i in range(70):
                h.spans_of(stock(str(i)))
            self.assertEqual(64, len(_ACTIVE.get()[2]))
            h.spans_of(dict(key="k", passages={"rack": dict(text="box")}))

        with self.assertRaisesRegex(KeyError, "section"):
            within(run)
        self.assertIsNone(_ACTIVE.get())

    def test_two_overlapping_runs_on_same_harness(self):
        barrier = Barrier(2, timeout=5)
        h = bare()

        def body(self, qid, *args, **kw):
            self.spans_of(stock(qid))
            barrier.wait()
            return [k[0] for k in _ACTIVE.get()[2]]

        with patch.object(Harness, "run", body), ThreadPoolExecutor(2) as pool:
            self.assertEqual([["A"], ["B"]], list(pool.map(lambda q: h.run(q, "stock"), "AB")))
        self.assertIsNone(_ACTIVE.get())

    def test_no_reuse_outside_run(self):
        h = bare()
        with patch.object(pipeline, "sentences", wraps=pipeline.sentences) as split:
            for _ in range(2):
                h.spans_of(stock())
            self.assertEqual(6, split.call_count)


class TraceAccounting(unittest.TestCase):
    def test_protocol_pins(self):
        for stage, system, schema in (
            ("check_sentence", grounding._SYSTEM, grounding._SCHEMA),
            ("report_check", report_reader._CHECK, report_reader._CHECK_SCHEMA),
            ("study_check", study_binding._VERIFY, report_reader._CHECK_SCHEMA),
        ):
            self.assertEqual(audit.PROTOCOL[stage], audit.pin([system, schema, 1536]))

    def test_repeated_arguments_do_not_imply_equal_result(self):
        sp = {"a": dict(text="Red carton"), "b": dict(text="Shelf 4")}
        a = dict(
            stage="study_check",
            result_ids=["a"],
            candidate=dict(text="Carton", spans=["a", "b"]),
            usage=dict(model="inventory", prompt=4, completion=2, seconds=1),
            accepted=True,
            response={"note": "checked"},
        )
        b = dict(a, response={"note": "looked up"})
        obj = dict(claim="Carton", evidence=["Shelf 4", "Red carton"])
        self.assertEqual(
            audit._check_arg(a, sp),
            audit.pin(
                [
                    "study_check",
                    "inventory",
                    audit.PROTOCOL["study_check"],
                    json.dumps(obj, ensure_ascii=False),
                ]
            ),
        )
        (group,) = audit.repeated_checks([a, dict(a, usage=None), b], sp)
        self.assertFalse(group["public_result_equal"])
        self.assertTrue(group["decisions_equal"])
        self.assertEqual(group["positions"], [1, 3])
        self.assertNotIn("Carton", json.dumps(group))
        self.assertFalse(audit.repeated_checks([a, dict(a, usage=dict(a["usage"], model="other"))], sp))
        with self.assertRaises(ValueError):
            audit._check_arg(dict(a, result_ids=["b"]), sp)

    def test_wave_requires_ordered_pairs_and_retains_checks(self):
        def event(stage, key, seconds):
            return dict(
                stage=stage,
                key=key,
                sources=[key + "1", key + "2"],
                usage=dict(prompt=0, completion=0, seconds=seconds),
            )

        es = [
            event("report_read", "a", 1),
            event("report_check", "a", 2),
            event("report_read", "b", 1),
            event("study_map", "a", 1),
            event("study_map", "b", 4),
        ]
        wave = audit.wave(es)
        self.assertEqual((wave["pairs"], wave["lines"], wave["check_calls"]), (2, 4, 1))
        self.assertEqual(wave["sensitivity"][0]["proxy_saved_s"], 2)
        es[-1]["sources"].reverse()
        with self.assertRaises(ValueError):
            audit.wave(es)

    def test_zero_time_is_still_a_usage_event(self):
        u = dict(prompt=8, completion=4, seconds=0)
        self.assertEqual(audit.usage([{}, dict(usage=None), dict(usage=u)]), dict(n=1, p=8, c=4, s=0))
