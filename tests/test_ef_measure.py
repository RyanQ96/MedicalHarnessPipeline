"""Synthetic A/B/C traces. No historical labels or inference."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from medharness import export
from medharness.cli import load_config
from medharness.evaluate import digest
from scripts.ef_measure import compile_report, trace_path
from scripts.w7_eval import LABELS, SUPPORT
from scripts.w8_blind import build
from scripts.w9_support import material


def trace(arm):
    old = dict(text="Adults had higher rates.", spans=["1#a0"])
    new = dict(text="Both studies reported improvement.", spans=["1#a0", "2#a1"])
    drafts = [old] if arm != "C" else []
    retained = old["spans"] if drafts else []
    events = [dict(stage="plan"), dict(stage="retrieve"), dict(stage="select", spans=["1#a0"])]
    if drafts:
        events.append(dict(stage="compose", answer=drafts, usage=dict(prompt=3, completion=2, seconds=2)))
    events.extend([dict(stage="expand", leads=[]), dict(stage="select", retained=retained,
                   acquired=["2#a1"], revisited=[], spans=retained + ["2#a1"])])
    if arm != "A":
        events.append(dict(stage="draft_ablation", arm=arm, retained=retained, draft_sentences=len(drafts)))
    events.extend([dict(stage="route", kind="focused"), dict(stage="compose", answer=[new],
                   usage=dict(prompt=10, completion=2, seconds=0, replayed=True))])
    if arm == "A":
        events.extend([dict(stage="check_sentence", sentence_id="D1", usage=dict(prompt=6, completion=1, seconds=1)),
                       dict(stage="claim_decision", sentence_id="D1", result=old)])
    events.append(dict(stage="claim_decision", sentence_id="A1", result=new))
    usage = [e["usage"] for e in events if "usage" in e]
    return dict(qid="S_01", question="Compare the findings.", events=events, answer=dict(A=[old, new], B=[new], C=[])[arm],
                spans={"1#a0": dict(key="1", text="Adults had higher rates."),
                       "2#a1": dict(key="2", text="The rates improved.")},
                docs={"1": dict(pmid="1", title="Study one", abstract="Adults had higher rates."),
                      "2": dict(pmid="2", title="Study two", abstract="The rates improved.")},
                cost=dict(llm_calls=len(usage), prompt_tokens=sum(u["prompt"] for u in usage),
                          completion_tokens=sum(u["completion"] for u in usage)))


def fixture(root):
    def save(path, obj):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj))

    gold = [dict(qid="S_01", question="Compare the findings.", nuggets=[
        dict(id="n1", text="Higher rates in adults.", source_span_ids=["1#a0"], source_pmid="1"),
        dict(id="n2", text="Improvement.", source_span_ids=["2#a1"], source_pmid="2")])]
    save(root / "gold.jsonl", gold[0])
    runs = {k: root / "run" / k for k in "ABC"}
    cfg = load_config("configs/judge_v2.toml")["llm"]
    inputs, reviews = {}, {}
    for arm, run in runs.items():
        t = trace(arm)
        save(run / "traces/S_01.json", t)
        save(run / "answers.jsonl", export.render(SimpleNamespace(**t), "team", "submission"))
        inputs[arm] = {"S_01": []}
        for row in t["answer"]:
            code = digest([cfg, SUPPORT, LABELS, material(t, row)])
            inputs[arm]["S_01"].append(code)
            label = "partial" if len(row["spans"]) > 1 else "full"
            reviews[code] = dict(result=dict(support=label, reason="Synthetic", overreach=False))
    save(root / "support.json", dict(model=cfg["model"], inputs=inputs, reviews=reviews))
    doc, key = build(gold, runs, 781342, allow_empty=True)["1"]
    save(root / "masked/q1.json", doc)
    save(root / "key.json", {"1": key})
    one, two = doc["answers"][next(k for k, names in key.items() if "A" in names)]
    for reader in ("first", "second"):
        save(root / f"{reader}.json", {"1": [dict(groups=[[one]], why="First report"),
                                            dict(groups=[[two]], why="Two reports")]})


class MeasurementTests(unittest.TestCase):
    def test_per_target_credit_and_paired_deltas(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root)
            files = compile_report(root, root / "gold.jsonl")
        totals = files["summary"]["totals"]
        self.assertEqual((totals["A"]["both"], totals["A"]["grounded"]), (2, 1))
        self.assertEqual((totals["A"]["single_supported"], totals["A"]["multi_supported"]), (1, 0))
        self.assertEqual(totals["A"]["draft_check_tokens"], 7)
        self.assertEqual(totals["A"]["draft_only_final"], 1)
        self.assertEqual(totals["A"]["downstream_request_seconds"], 1)
        self.assertEqual(totals["B"]["tokens"], 17)
        self.assertEqual(totals["C"]["tokens"], 12)
        self.assertEqual(totals["C"]["empty"], 1)
        pair = files["summary"]["pairs"]["C-A"]
        self.assertEqual((pair["lost"], pair["grounded"]["lost"]), (2, 1))
        self.assertEqual(pair["narrow"]["writer_spans_changed"], 1)
        targets = files["notebook"]["questions"][0]["arms"]["A"]["targets"]
        self.assertEqual(targets["1.2"]["groups"], [[[2]], [[2]]])
        self.assertFalse(targets["1.2"]["grounded"])
        self.assertIn("final", targets["1.2"]["cited_at"])

    def test_cannot_reuse_stale_masked_packets(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root)
            (root / "masked/q1.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "stale"):
                compile_report(root, root / "gold.jsonl")

    def test_draft_leak_and_duplicate_lineage(self):
        b = trace("B")
        b["events"].append(dict(stage="check_sentence", sentence_id="D3"))
        with self.assertRaisesRegex(ValueError, "draft leaked"):
            trace_path(b, "B")
        lineage = [[dict(origins=["D1", "A2"], checked="D1", spans=["1#a0"]),
                    dict(origins=["A1"], checked="A1", spans=["1#a0", "2#a1"])]]
        _, stats = trace_path(trace("A"), "A", lineage)
        self.assertEqual((stats["draft_final"], stats["draft_only_final"], stats["shared_origins"]), (1, 0, 1))
        lineage[0].reverse()
        with self.assertRaisesRegex(ValueError, "Lineage"):
            trace_path(trace("A"), "A", lineage)

    def test_fallback_is_a_late_write(self):
        t = trace("C")
        t["events"][6:7] = [dict(stage="draft_fallback", spans=["1#a0"], reason="no expansion evidence")]
        path, stats = trace_path(t, "C")
        self.assertEqual((stats["drafts"], stats["fallback"], path["route"]), (0, 1, "no_route"))
        self.assertEqual(path["writer_spans"], ["1#a0"])
