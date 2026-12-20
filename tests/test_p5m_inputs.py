"""P5.M input preparation using one synthetic panel and a temporary output root."""
from contextlib import ExitStack, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts import p5m_evidence, p5m_inputs as inputs


class FrozenEvidence(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(redirect_stdout(StringIO()))
        question = "What changed in the study?"
        qid = "W16_EXT_01"
        context, result = "Adults were enrolled.", "Mortality decreased by 5%."
        abstract = context + " " + result + " An unrelated result was also reported."
        self.trace = dict(qid=qid, question=question, answer="PRIVATE", docs={
            "789": dict(pmid="789", abstract=abstract, title="Synthetic trial", year=2001,
                        score="PRIVATE")}, spans={
            "789#a1": dict(id="789#a1", key="789", view="abstract", text=result)})
        row = dict(qid=qid, question=question, sources=[
            dict(source_pmid="789", abstract_sha256=sha256(abstract.encode()).hexdigest())],
            nuggets=[dict(source_pmid="789", source_span_ids=["789#a1"], source_span=result,
                          id="PRIVATE", text="PRIVATE")])
        self.gold = root / "retired/w16/locked/gold.jsonl"
        self.gold.parent.mkdir(parents=True)
        raw = (json.dumps(row) + "\n").encode()
        self.gold.write_bytes(raw)
        stack.enter_context(patch.object(p5m_evidence, "_PANELS", {"W16": (1, sha256(raw).hexdigest())}))
        self.archive = Mock()
        self.archive.traces.return_value = [self.trace]
        self.panel = Mock(return_value=[inputs.qhash(question)])
        stack.enter_context(patch.multiple(
            inputs, OLD=root / "retired", OUT=root / "out", PAPER=root / "paper",
            panel=self.panel, SPECS=((self.archive, qid, ("789#a0",)),)))
        self.audit = Mock(return_value=b'{"source_sha256":{"traces":{"trace":"digest"}}}')
        stack.enter_context(patch.multiple(
            inputs.p1_checkpoint, checked_bytes=self.audit,
            hashes=Mock(return_value={"data/p1/checkpoint/audit.json": "expected"})))
        self.writer = inputs.OUT / "writer/1.json"
        self.coords = inputs.OUT / "coordinates/1.json"
        self.manifest = inputs.PAPER / "evidence.sha256"
        self.files = (self.writer, self.coords, self.manifest)

    def test_projection_and_source_contract(self):
        (qid, writer, links), = inputs.material()
        self.panel.assert_called_once_with("M")
        self.audit.assert_called_once_with(Path("data/p1/checkpoint/audit.json"), "expected")
        self.archive.traces.assert_called_once_with(inputs.OLD / "w16", {"trace": "digest"})
        self.assertEqual(qid, self.trace["qid"])
        self.assertEqual(writer, dict(question=self.trace["question"], lines=[
            dict(id="E1", report="R1", text="Adults were enrolled."),
            dict(id="E2", report="R1", text="Mortality decreased by 5%.")],
            reports={"R1": dict(pmid="789", title="Synthetic trial", year=2001)}))
        self.assertEqual(links, {"E1": "789#a0", "E2": "789#a1"})

    def test_catalog_is_separate_and_whitelisted(self):
        self.trace["docs"]["789"].update(doi="10.1234/synthetic", authors=["Author"])
        self.trace["docs"]["123"] = dict(pmid="123", title="PRIVATE")
        (default,) = inputs.material()
        (extended,) = inputs.material(include_catalog=True)
        self.assertEqual(extended[:3], default)
        self.assertEqual(extended[3], {"789": dict(
            authors=["Author"], doi="10.1234/synthetic", journal=None, key=None, pmcid=None,
            pmid="789", title="Synthetic trial", year=2001)})
        self.assertNotIn("10.1234/synthetic", json.dumps(default))

    def test_panel_drift_or_length_mismatch(self):
        correct = self.panel.return_value[0]
        for panel in ([], ["wrong"], [correct, correct]):
            with self.subTest(panel=panel), self.assertRaises(ValueError):
                self.panel.return_value = panel
                list(inputs.material())

    def test_missing_or_duplicate_input(self):
        for rows in ([], [dict(qid="different")], [self.trace, self.trace]):
            with self.subTest(rows=len(rows)), self.assertRaises(ValueError):
                self.archive.traces.return_value = rows
                list(inputs.material())

    def test_changed_source(self):
        self.trace["spans"]["789#a1"]["text"] = "Mortality increased."
        with self.assertRaisesRegex(ValueError, "span mismatch"):
            list(inputs.material())
        self.gold.write_bytes(self.gold.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            list(inputs.material())

    def test_nonincremental_context(self):
        for context in (("789#a0", "789#a0"), ("789#a1",)):
            with self.subTest(context=context), patch.object(
                    inputs, "SPECS", ((self.archive, self.trace["qid"], context),)):
                with self.assertRaisesRegex(ValueError, "Nonincremental"):
                    list(inputs.material())

    def test_replay_hashes_and_no_overwrite(self):
        inputs.freeze(False)
        original = [p.read_bytes() for p in self.files]
        self.assertEqual(self.manifest.read_text(), "".join(
            f"{sha256(p.read_bytes()).hexdigest()}  {p}\n" for p in (self.writer, self.coords)))
        inputs.freeze(True)
        with self.assertRaises((FileExistsError, ValueError)):
            inputs.freeze(False)
        self.assertEqual([p.read_bytes() for p in self.files], original)

    def test_reject_changed_bytes_on_replay(self):
        inputs.freeze(False)
        for path in self.files:
            raw = path.read_bytes()
            path.write_bytes(raw.replace(b"789#a1", b"789#a2") if path == self.coords else raw + b" ")
            with self.subTest(path=path), self.assertRaises(ValueError):
                inputs.freeze(True)
            self.assertNotEqual(path.read_bytes(), raw)
            path.write_bytes(raw)

    def test_reject_missing_files_on_replay(self):
        inputs.freeze(False)
        for path in self.files:
            raw = path.read_bytes()
            path.unlink()
            with self.subTest(path=path), self.assertRaises((ValueError, FileNotFoundError)):
                inputs.freeze(True)
            path.write_bytes(raw)

    def test_reject_stale_files_before_writing(self):
        for path in (self.writer, self.coords):
            path.parent.mkdir(parents=True, exist_ok=True)
            extra = path.parent / "unexpected.json"
            extra.write_bytes(b"{}")
            with self.subTest(path=path), self.assertRaises(ValueError):
                inputs.freeze(False)
            self.assertFalse(any(p.exists() for p in self.files))
            extra.unlink()

    def test_late_panel_mismatch_leaves_no_partial_output(self):
        self.panel.return_value *= 2
        with self.assertRaises(ValueError):
            inputs.freeze(False)
        self.assertFalse(any(p.exists() for p in self.files))

    def test_reject_extra_files_on_replay(self):
        inputs.freeze(False)
        for path in (self.writer, self.coords):
            extra = path.parent / "unexpected.json"
            extra.write_bytes(b"{}")
            with self.subTest(path=path), self.assertRaises(ValueError):
                inputs.freeze(True)
            extra.unlink()

    def test_reject_symlink_with_correct_bytes(self):
        inputs.freeze(False)
        for path in (self.writer, self.coords):
            copy = inputs.OUT / "saved"
            path.rename(copy)
            path.symlink_to(copy)
            with self.subTest(path=path), self.assertRaises(ValueError):
                inputs.freeze(True)
            path.unlink()
            copy.rename(path)

    def test_reject_symlinked_directory(self):
        inputs.freeze(False)
        for folder in (self.writer.parent, self.coords.parent):
            copy = inputs.OUT / "saved"
            folder.rename(copy)
            folder.symlink_to(copy, target_is_directory=True)
            with self.subTest(folder=folder), self.assertRaises(ValueError):
                inputs.freeze(True)
            folder.unlink()
            copy.rename(folder)
