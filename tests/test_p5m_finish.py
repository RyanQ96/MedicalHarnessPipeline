"""End-to-end mock replay with no model, production packets or historical samples."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import p5m_run as r, p5m_finish as f, p5_blind as b


class Replay(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(redirect_stdout(StringIO()))
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for mod in (f, r):
            stack.enter_context(patch.multiple(mod, BASE=root, RUN=root / "runs", PLAN=root / "plan"))
        stack.enter_context(patch.object(f, "MASK", root / "test"))
        stack.enter_context(patch.object(f, "validate_freeze"))
        stack.enter_context(patch.object(b, "panel", return_value=[b.qhash(f"Test {i}") for i in (1, 2, 3)]))
        _, w, v = r.modules()
        self.writer, self.verifier = w, v
        for i in (1, 2, 3):
            for bundle in r.BUNDLES:
                loc = r.PLAN / str(i) / bundle
                link = f"{i}#a0"
                title = "Synthetic"
                src = dict(view="abstract", section="Abstract", title=title, year=2025,
                           text="Oxygen was measured.", record_id=f"PMID: {i}")
                row = dict(qid=f"test{i}", question=f"Test {i}",
                           docs={str(i): dict(key=str(i), pmid=str(i), title=title, year=2025)},
                           spans={link: dict(id=link, key=str(i), text=src["text"])})
                b.seal(loc / "render.json", dict(row=row, aliases={"S1": link}))
                data = dict(question=row["question"], sources={"S1": src}, findings=[])
                body = r.request_body(w, "write", w.WRITE, data, w.PROSE)
                for setting in r.SETTINGS:
                    b.write(loc / (setting + ".json"), b.line(body).encode())

        def fake(owner, setting, body, path, admission=False):
            result = dict(sentences=[dict(text="Oxygen was measured.", source_ids=["S1"])])
            if admission:
                if path.stem == "local":
                    result = dict(sentences=[dict(index=1, supported=True, defect="")])
                else:
                    result = dict(reject=[], residual_safe=True, defect="")
            meta = dict(elapsed=1, prompt=1, completion=1, ok=True, error=None, request=b.signature(body))
            doc = dict(meta=meta, result=result)
            b.seal(path.with_suffix(".start"), dict(request=meta["request"]))
            b.seal(path, doc)
            return doc

        stack.enter_context(patch.object(r, "issue", side_effect=fake))
        for wave in ("first", "repeat"):
            r.generate(None, r.SETTINGS, wave, w, v)
        b.seal(r.RUN / "qwen.json", r.SETTINGS[:2])
        b.seal(r.RUN / "gpt.json", r.SETTINGS[2:])

    def test_no_admission(self):
        items, costs = f.audit()
        self.assertEqual(len(items[0]["arms"]), 6)
        self.assertFalse(costs["admitted"])
        self.assertEqual(costs["totals"]["first"]["calls"], 18)

    def test_full_replay_and_tamper(self):
        r.admit_all(None, r.SETTINGS, self.writer, self.verifier)
        f.finish(False)
        f.finish(True)
        costs = b.load(f.BASE / "accounting.json")
        self.assertEqual(costs["totals"]["logical_admission"]["calls"], 36)
        self.assertEqual(costs["totals"]["physical_admission"]["calls"], 12)
        self.assertEqual(costs["arms"]["E_qwen_off"]["both_valid"], 3)
        self.assertEqual(len(b.load(f.MASK / "commitments.json")["arms"]), 12)
        path = next((f.RUN / "admit").glob("*/decision.json"))
        path.write_text("{}")
        with self.assertRaisesRegex(ValueError, "Decision drift"):
            f.audit()
