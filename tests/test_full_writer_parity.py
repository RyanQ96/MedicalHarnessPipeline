"""CPU control-flow parity for the W15 recheck upstream, with both packages read from Git."""

from importlib import import_module
from importlib.util import spec_from_loader
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch


MAIN = "ced3a33dd861ec924f530067981a51ee8e7f9906"
CANDIDATE = "d8a4e38c1bc04acc7e85f07053a270caeb46153f"


class Frozen:
    """Load relative imports from one revision without a checkout or sys.path changes."""

    def __init__(self, rev):
        self.rev = rev

    def read(self, path):
        return subprocess.check_output(["git", "show", f"{self.rev}:{path}"],
                                       cwd=Path(__file__).resolve().parents[1])

    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] == "_upstream":
            return spec_from_loader(fullname, self, is_package=fullname == "_upstream")

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        name = module.__name__.partition(".")[2] or "__init__"
        path = f"medharness/{name}.py"
        module.__file__ = f"{self.rev}:{path}"
        exec(compile(self.read(path), module.__file__, "exec"), module.__dict__)


def exercise(rev):
    frozen = Frozen(rev)
    with patch.dict(sys.modules), patch.object(sys, "meta_path", [frozen, *sys.meta_path]):
        cli = import_module("_upstream.cli")
        with patch.object(Path, "open", lambda path, mode: BytesIO(frozen.read(path))):
            cfg = cli.load_config("configs/w15_recheck.toml")
        from _upstream import (adaptive, expansion, focus, pipeline, reconsider,
                               report_reader, scope_synthesis, study_binding)
        pipeline.LLM.chat = lambda *a, **kw: unittest.TestCase().fail("Unexpected model call")
        h = object.__new__(pipeline.Harness)
        h.cfg, h.llm = cfg, pipeline.LLM(**cfg["llm"])
        spans = [dict(id=f"1#a{i}", key="1", text=text, view="abstract") for i, text in enumerate(
            ("The original result was observed.", "The second result was observed.",
             "The duration was two months."), 1)]

        def retrieve(s, queries, tag, **kwargs):
            s.rounds.append(dict(queries=queries, tag=tag))
            s.docs["1"] = dict(key="1", title="Test report", year=2020, rounds={"0": 1, "1": 1})

        def reconcile(h, s, prior, **kwargs):
            s.log("claim_decision", 0, prior=prior, proposal=s.answer)

        def scope(h, s, view):
            row = dict(text=spans[2]["text"], spans=["1#a3"])
            s.spans["1#a3"] = spans[2]
            s.log("scope_pool", 0, candidates={"C": row}, eligible=["C"], view=view)
            for stage in ("scope_revision", "scope_appeal"):
                s.log(stage, 0, response=dict(violations=[dict(id="C", reason="test")]))
            s.log("scope_merge", 0, answer=s.answer)

        h.plan = lambda s: s.plan.update(queries=["result"], facets=["duration"])
        h.retrieve = retrieve
        h.select = lambda s: (s.spans.update({"1#a1": spans[0]}), s.evidence.append("1#a1"))
        h.llm.chat = lambda *a, **kw: (dict(sentences=[dict(text=spans[0]["text"], evidence=["E1"])]), None)
        expansion.expand = lambda *args: ([dict(query="second")], None)
        focus.prepare_window = lambda *args: ("clinical", ["1"], ["1"])
        adaptive.reconcile = reconcile
        report_reader.update = lambda h, s: s.log("report", 0)
        study_binding.update = lambda h, s: s.log("study", 0)
        scope_synthesis.update = scope
        reconsider.verify = lambda *args: dict(accept=True)
        trials = {}
        for mode in ("no_new", "empty_focus", "accept", "veto"):
            h.spans_of = lambda doc: spans[:1] if mode == "no_new" else spans[:2]
            focus.compose = lambda *args: [] if mode == "empty_focus" else [
                dict(text=spans[1]["text"], spans=["1#a2"])]
            reconsider.confirm = lambda *args: mode != "veto"
            state = h.run("synthetic", "Which result and duration were reported?")
            for event in state.events:
                event.pop("seconds")
            trials[mode] = state.to_json()
        return cfg, trials


class TestFrozenUpstream(unittest.TestCase):
    def test_recheck_paths(self):
        cfg, trials = exercise(MAIN)
        self.assertEqual((cfg, trials), exercise(CANDIDATE))
        self.assertEqual(cfg["policy"], dict(max_rounds=0, name="s0", fulltext_passages=8))
        self.assertEqual(cfg["reconsider"], dict(mode="check", confirm=True))
        self.assertFalse(set(cfg) & {"draft_ablation", "evidence_policy", "condition_graph", "question_graph"})
        self.assertNotIn("retention", cfg["expansion"])
        for mode, state in trials.items():
            with self.subTest(mode=mode):
                stages = [e["stage"] for e in state["events"]]
                self.assertEqual(stages[:5], ["compose", "intervals", "expand", "action", "select"])
                self.assertEqual(stages[-9:], ["claim_decision", "report", "study", "scope_pool",
                                              "scope_revision", "scope_appeal", "scope_merge",
                                              "reconsider_action", "reconsider_verdict"])
                self.assertEqual(state["events"][-2]["action"], "RECHECK_VERIFIER")
                self.assertEqual(stages.count("select"), 1 if mode == "no_new" else 2)
                if mode == "empty_focus":
                    self.assertTrue(state["events"][6]["kept_previous"])
                original = mode in ("no_new", "empty_focus")
                self.assertEqual(stages.count("intervals"), 1 if original else 2)
                expected = [["1#a1" if original else "1#a2"]]
                if mode != "veto":
                    expected.append(["1#a3"])
                self.assertEqual([r["spans"] for r in state["answer"]], expected)
                self.assertEqual("1#a3" in state["evidence"], mode != "veto")
