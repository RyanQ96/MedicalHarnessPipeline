"""Replay and live preservation share the same eligibility checks."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from medharness import adaptive, export, preserve
from medharness.pipeline import State
from scripts.replay_preservation import replay, run


def checked(text):
    s = State("pond", "How does temperature affect tadpole development?")
    for key, words in [("1", "Warmer water shortened the larval stage in frogs."),
                       ("2", "The larvae left the pond in July."), ("3", text)]:
        s.spans[key] = dict(id=key, key=key, view="abstract", text=words)
        s.docs[key] = dict(pmid=key, title="Pond experiment", abstract=words)
        s.evidence.append(key)
    a, b, d = [dict(text=s.spans[k]["text"], spans=[k]) for k in s.spans]
    s.answer = [a, b]
    s.events = [dict(stage="compose", answer=[d]), dict(stage="route", kind="discovery"),
                dict(stage="check_sentence", sentence_id="D1", action="original", candidate=d,
                     verdict=dict(status="supported", flags=[]), usage=dict(finish="stop", model="verifier")),
                dict(stage="compose", answer=s.answer, decisions={"D1": "supported"},
                     changes=[dict(op="omit", source="D1")], selected=["A1", "A2"])]
    return s


class PreserveTests(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(team_id="t", submission_id="s", export=dict(citation_field="record_id"),
                        verifier=dict(model="verifier", base_url="unused"), focus=dict(max_sentences=3),
                        compose=dict(max_sentences=3), preserve=dict(max_overlap=0.5))
        self.text = "Higher temperature increased tadpole tail length at the northern site."
        self.s = checked(self.text)
        self.raw = export.render(self.s, "t", "s")

    def test_live_and_replay_preserve_order_and_citations(self):
        d = self.s.events[0]["answer"]
        live = copy.deepcopy(self.s)
        live.events = live.events[:2]
        usage = dict(seconds=0, finish="stop", model="verifier")
        with patch("medharness.grounding.verify", return_value=(dict(status="supported", flags=[]), usage)):
            adaptive.reconcile(SimpleNamespace(cfg=self.cfg), live, d, preserve_order=True)
        row = replay(self.s, self.raw, self.cfg)
        self.assertEqual(row, export.render(live, "t", "s"))
        self.assertEqual(row["sentences"][:-1], self.raw["sentences"])
        self.assertEqual(row["references"][:-1], self.raw["references"])
        self.assertEqual(live.events[-1]["selected"], ["A1", "A2", "D1"])
        self.assertIn(dict(op="keep", source="D1"), live.events[-1]["changes"])
        self.assertEqual(live.answer[-1], d[0])
        self.assertEqual(live.answer, self.s.answer)

    def test_off_by_default_and_respects_explicit_limit(self):
        cfg = dict(self.cfg)
        del cfg["preserve"]
        for config, limit in [(cfg, 3), (self.cfg, 2)]:
            s = copy.deepcopy(self.s)
            usage = dict(seconds=0, finish="stop", model="verifier")
            with patch("medharness.grounding.verify", return_value=(dict(status="supported", flags=[]), usage)):
                adaptive.reconcile(SimpleNamespace(cfg=config), s, s.events[0]["answer"],
                                   preserve_order=True, limit=limit)
            self.assertEqual(s.answer, self.s.answer)

    def test_only_clean_original_checks_survive(self):
        for changes in [dict(action="narrow"), dict(action="context"), dict(usage=None),
                        dict(usage=dict(model="wrong", finish="stop")),
                        dict(verdict=dict(status="partial", flags=[])),
                        dict(verdict=dict(status="supported", flags=["negation_drift"])),
                        dict(candidate=dict(text="Altered text.", spans=["3"]))]:
            s = copy.deepcopy(self.s)
            s.events[-2].update(changes)
            self.assertEqual(replay(s, self.raw, self.cfg), self.raw)
        for changes in [dict(verifier_unavailable=True), dict(kept_previous=True),
                        dict(selected=["A1", "D2"]), dict(usage=dict(seconds=1))]:
            s = copy.deepcopy(self.s)
            s.events[-1].update(changes)
            self.assertEqual(replay(s, self.raw, self.cfg), self.raw)

    def test_missing_duplicate_or_unrelated_evidence(self):
        for change in [lambda s: s.evidence.remove("3"),
                       lambda s: s.spans["3"].update(view="title"),
                       lambda s: s.docs["3"].update(abstract="different"),
                       lambda s: s.spans["3"].update(key="2"),
                       lambda s: s.spans.pop("3"),
                       lambda s: s.events[0]["answer"][0].update(spans=["2", "3"]),
                       lambda s: s.events[0]["answer"][0].update(text="Temperature increased tadpole girth."),
                       lambda s: s.answer[1].update(text="Tail length decreased in the age-matched cohort."),
                       lambda s: s.answer[1].update(text="Tadpole tail length increased with temperature."),
                       lambda s: setattr(s, "question", "How do birds navigate?")]:
            s = copy.deepcopy(self.s)
            change(s)
            before = copy.deepcopy(s.answer)
            preserve.restore(s, s.events[0]["answer"], self.cfg)
            self.assertEqual(s.answer, before)

    def test_stale_baseline_and_file_replay(self):
        changed = dict(self.raw, response_str="changed")
        with self.assertRaisesRegex(ValueError, "Stale"):
            replay(self.s, changed, self.cfg)
        with tempfile.TemporaryDirectory() as base:
            folder = Path(base)
            (folder / "traces").mkdir()
            (folder / "answers.jsonl").write_text(json.dumps(self.raw))
            cfg = {k: v for k, v in self.cfg.items() if k != "preserve"}
            (folder / "manifest.json").write_text(json.dumps(dict(n=1, config=cfg)))
            path = folder / "traces/pond.json"
            path.write_text(json.dumps(self.s.to_json()))
            self.assertEqual(run(folder, folder / "new", self.cfg), {"pond": "D1"})
            self.assertEqual(json.loads(path.read_text()), self.s.to_json())
            self.s.events[1]["kind"] = "focused"
            path.write_text(json.dumps(self.s.to_json()))
            self.assertEqual(run(folder, folder / "same", self.cfg), {})
            link = folder / "same/traces/pond.json"
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.read_bytes(), path.read_bytes())
