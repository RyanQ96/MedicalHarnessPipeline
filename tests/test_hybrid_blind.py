"""Synthetic fixtures only. No requests, stored scores or live experiment inputs."""
from collections import Counter
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import hybrid_blind as hb


def trace(qid="trial", variant=False, blank=False):
    rows = [dict(text="The endpoint was response.", spans=["31#a0"])]
    if variant:
        rows.append(dict(text="The reports differed.", spans=["31#a1", "62#a0"]))
    return dict(qid=qid, question="Which endpoint?", answer=[] if blank else rows,
                spans={"31#a0": dict(key="31", text="Response was assessed."),
                       "31#a1": dict(key="31", text="30% responded."),
                       "62#a0": dict(key="62", text="40% responded.")},
                docs={"31": {"secret": "concealed"}, "62": {}})


def ref(cohort="EF1"):
    return dict(question="Which endpoint?", targets=["Response", "Comparison", "Number", "Design"],
                cohort=cohort)


def traces(qid="trial"):
    return {"A0": trace(qid), "A1": trace(qid, True),
            "C0": trace(qid, blank=True), "C1": trace(qid)}


def vote(doc):
    other = [ids[0:1] for ids in doc["answers"].values() if ids]
    pair = next(ids for ids in doc["answers"].values() if len(ids) > 1)
    return dict(targets=[dict(groups=[[n for n in group] for group in groups], why="Read")
                         for groups in (other, [pair], [], [])],
                misbound=[dict(id=pair[1], why="Wrong arm.")])


class HybridBlind(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.gold = dict(one=ref(), two=ref("EF2"))
        self.traces = {q: traces(q) for q in self.gold}
        self.batch = hb.packets(self.gold, self.traces, "nonce")["first"]

    def votes(self):
        return {pid: vote(doc) for pid, (doc, _) in self.batch.items()}

    def test_dedup_complete_answers_only_and_hold_blanks(self):
        doc, key = hb.masked(traces(), ref(), Random(2))
        self.assertEqual(len(key), 3)
        self.assertIn(["A0", "C1"], key.values())
        self.assertNotIn("concealed", str(doc))
        self.assertEqual(sorted(map(len, doc["answers"].values())), [0, 1, 2])
        self.assertEqual(len(doc["sentences"]), 3)

    def test_shuffled_repeats_and_reader_separation(self):
        batches = hb.packets(self.gold, self.traces, "nonce")
        self.assertEqual(self.batch, batches["first"])
        self.assertFalse(batches["first"].keys() & batches["second"].keys())
        self.assertEqual(Counter(m["repeat"] for d, m in self.batch.values()), {True: 2, False: 2})
        stale = hb.packets(self.gold, self.traces, "different")
        self.assertFalse(stale["first"].keys() & self.batch.keys())

    def test_inconsistent_sources(self):
        rows = traces()
        rows["A1"]["spans"]["31#a0"]["text"] = "Inconsistent"
        with self.assertRaises(ValueError):
            hb.masked(rows, ref(), Random(1))

    def test_duplicate_json(self):
        path = self.root / "votes.json"
        path.write_text('{"p1":[], "p1":[]}')
        with self.assertRaisesRegex(ValueError, "Duplicate JSON"):
            hb.read(path)

    def test_no_mixed_group_or_invalid_flags(self):
        pid, (doc, _) = next(iter(self.batch.items()))
        answers = sorted(doc["answers"].values(), key=len)
        for error in ("cross", "repeated", "unknown", "blank", "duplicate"):
            with self.subTest(error=error):
                bad = self.votes()
                row = bad[pid]
                if error == "cross":
                    row["targets"][1]["groups"] = [[answers[1][0], answers[2][0]]]
                if error == "repeated":
                    row["misbound"] *= 2
                if error == "unknown":
                    row["misbound"][0]["id"] = True
                if error == "blank":
                    row["misbound"][0]["why"] = "  "
                if error == "duplicate":
                    row["targets"][0]["groups"] = [[1, 1]]
                path = self.root / error
                hb.save(path, bad)
                with self.assertRaises(ValueError):
                    hb.votes(self.batch, [path])

    def test_missing_and_duplicate_packets(self):
        part = self.votes()
        part.pop(next(iter(part)))
        path = self.root / "partial"
        hb.save(path, part)
        self.assertEqual(len(hb.votes(self.batch, [path], partial=True)), 3)
        with self.assertRaises(ValueError):
            hb.votes(self.batch, [path])
        with self.assertRaises(ValueError):
            hb.votes(self.batch, [path, path])

    def test_each_reader_must_have_its_own_complete_group(self):
        x = dict(groups=[[[1, 2]], [[1], [2]], [[1]], []], flags={2: "Bad"})
        y = dict(groups=[[[1]], [[1]], [], []], flags={1: "Bad", 2: "Wrong"})
        verdicts = [dict(support="full", overreach=False), dict(support="partial", overreach=True)]
        payloads = [dict(excerpts={"r1": []}), dict(excerpts={"r1": [], "r2": []})]
        result = hb.measures("trial", payloads, verdicts, [x, y])
        self.assertEqual(result["credited"], ["trial.n1", "trial.n2"])
        self.assertEqual(result["grounded"], ["trial.n2"])
        self.assertEqual(result["split"], ["trial.n3"])
        self.assertEqual(result["stats"]["misbound_any"], 2)
        self.assertEqual(result["stats"]["misbound_both"], 1)
        self.assertEqual(result["stats"]["multi_supported"], 0)

    def test_same_text_with_different_citations_distinct(self):
        rows = traces()
        rows["C1"]["answer"][0]["spans"] = ["62#a0"]
        doc, key = hb.masked(rows, ref(), Random(1))
        self.assertEqual(len(key), 4)
        self.assertEqual(len(doc["sentences"]), 4)

    def make_runs(self):
        for q, cases in self.traces.items():
            for arm, t in cases.items():
                base = self.root / "run" / arm / "traces"
                base.mkdir(parents=True, exist_ok=True)
                hb.save(base / f"{q}.json", t)

    @patch.object(hb, "panel")
    def test_packets_reject_stale_traces_and_preexisting_runs(self, panel):
        panel.return_value = self.gold
        self.make_runs()
        hb.sealed(self.root, prepare=True)
        with self.assertRaises(ValueError):
            hb.sealed(self.root, prepare=True)
        f = self.root / "run/A0/traces/one.json"
        f.write_text(f.read_text() + " ")
        with self.assertRaises(ValueError):
            hb.sealed(self.root)

    @patch.object(hb, "panel")
    def test_scoring_fixture_and_no_old_support(self, panel):
        panel.return_value = self.gold
        self.make_runs()
        _, batch, packets, seal = hb.sealed(self.root, prepare=True)
        files = []
        for reader in hb.READERS:
            p = self.root / reader
            hb.save(p, {pid: vote(doc) for pid, (doc, _) in packets[reader].items()})
            files.append([p])
        cfg = hb.load_config("configs/judge_v2.toml")["llm"]
        codes, payloads = hb.requests(batch, cfg)
        self.assertEqual(len(payloads), 2)
        reviews = {k: dict(result=dict(support="full", overreach=False, reason="OK",
                                       **{r+"_contributes": True for r in v["excerpts"]}), tokens=30)
                   for k, v in payloads.items()}
        data = dict(seal=seal, model=cfg["model"], inputs=codes, reviews=reviews)
        hb.save(self.root / "support.json", data)
        summary, rows = hb.compile_score(self.root, *files)
        self.assertEqual(summary["all"]["arms"]["A1"]["grounded"], 4)
        self.assertEqual(summary["all"]["pairs"]["A1-A0"]["grounded"]["gained"], 2)
        self.assertEqual(summary["all"]["arms"]["C0"]["empty"], 2)
        self.assertEqual(summary["EF2"]["arms"]["C1"]["facts"], 4)
        self.assertEqual(summary["EF1"]["arms"]["A1"]["misbound_both"], 1)
        self.assertEqual(summary["all"]["unique_answers"], 6)
        self.assertEqual(summary["stability"]["first"]["changed"], 0)
        self.assertEqual(len(rows), 2)
        with self.assertRaises(ValueError):
            hb.compile_score(self.root, files[0], files[0])
        with self.assertRaises(ValueError):
            hb.audit_support(data, "different", cfg, codes, payloads)
        tampered = json.loads(json.dumps(data))
        tampered["inputs"]["A1"]["one"] = []
        with self.assertRaises(ValueError):
            hb.audit_support(tampered, seal, cfg, codes, payloads)
