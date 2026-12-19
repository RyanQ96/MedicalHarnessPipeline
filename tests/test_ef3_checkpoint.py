"""The first selection can include a few PMC excerpts and many PubMed abstracts."""
from hashlib import sha256
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from medharness import export
from scripts.ef3_run import checkpoint


class CheckpointTest(TestCase):
    def load(self, passage):
        sid = "PMC111:2.s1"
        doc = dict(key="1", pmid="1", pmcid="PMC111", abstract="Abstract.",
                   passages={"PMC111:2": {"text": passage}, "PMC111:3": {"text": "Future read."}})
        events = [dict(stage="plan", plan={}), dict(stage="retrieve"),
                  dict(stage="select", pool=["1"], spans=[sid]), dict(stage="compose")]
        line = dict(id=sid, key="1", text="A result.", view="fulltext")
        trace = dict(question="Which result?", docs={"1": doc}, events=events,
                     spans={sid: line, "other": {"text": "Future read."}}, answer=["Draft"])
        raw = json.dumps(trace).encode()
        digest = sha256(raw).hexdigest() + "  data/ef/run/C/traces/W17_TEST.json"
        with patch.object(Path, "read_bytes", return_value=raw), patch.object(Path, "read_text", return_value=digest):
            return checkpoint("W17_TEST")

    def test_passage_is_verified_without_exposing_adjacent_text(self):
        state = self.load("Not selected. A result. Adjacent text.")
        self.assertEqual(len(state.events), 3)
        self.assertFalse(state.answer)
        self.assertEqual(set(state.spans), {"PMC111:2.s1"})
        self.assertEqual(state.docs["1"]["passages"], {"PMC111:2.s1": {"text": "A result."}})
        state.answer = [dict(spans=state.evidence)]
        self.assertFalse(export.verbatim_issues(state))

    def test_modified_passage_fails_before_reading(self):
        with self.assertRaisesRegex(ValueError, "Missing original passage"):
            self.load("Only an unrelated statement.")
