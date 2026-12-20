"""Synthetic offline checks for W16 archive handling. No saved answers required."""
from copy import deepcopy
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from scripts import p1_checkpoint as p


class ArchiveTest(TestCase):
    def test_only_the_original_negative_check_can_be_replaced(self):
        event = dict(stage="contrast_check", seconds=1, usage=None, error=None, response=dict(supported=False))
        trace = dict(qid="demo", events=[event])
        original = deepcopy(trace)
        mismatch = ValueError("Replay mismatch at demo #1 contrast_check")
        with patch.object(p, "reconstruct", side_effect=[mismatch, {}]) as rebuild:
            row, changed = p.replay(trace)
            self.assertTrue(changed)
            self.assertEqual(row["cost"]["seconds"], 1)
            self.assertEqual(rebuild.call_args.args[0]["events"][0]["reason"], "unresolved_report_year")
        self.assertEqual(trace, original)
        event["response"]["supported"] = True
        with patch.object(p, "reconstruct", side_effect=mismatch) as rebuild:
            with self.assertRaisesRegex(ValueError, "contrast_check"):
                p.replay(trace)
            rebuild.assert_called_once()

    def test_prior_check_needs_exact_text_and_ordered_spans(self):
        record = dict(text="Trial duration.", spans=["31#a0", "31#t"])
        doc = dict(title="Trial", abstract="Duration", key="31", pmid="31")
        spans = {i: dict(key="31", text=t) for i, t in zip(record["spans"], ["Duration", "Trial"])}
        s = p.State("demo", "Duration?", docs={"31": doc}, spans=spans)
        check = dict(stage="study_check", key="31", accepted=True, candidate=deepcopy(record),
                     error=None, flags=[], response=dict(supported=True))
        trace = dict(docs=s.docs, spans=s.spans, answer=[], cost={}, events=[check])
        row = dict(qid=s.qid, question=s.question, candidates={"C1": record}, answer=[], cost={},
                   counters=dict(before=1), checked=["C1"])
        published = p.export.render(s, "team", "demo")
        p.verify(trace, row, published)
        for change in (dict(spans=record["spans"][::-1]), dict(text=record["text"].upper())):
            check["candidate"] = dict(record, **change)
            with self.assertRaisesRegex(ValueError, "prior check"):
                p.verify(trace, row, published)

    def test_overlap_detects_case_spacing_and_partial_matches(self):
        metrics = p.text_overlap({"Ｔrial-A!", "Long term survival after surgery in adults"},
                                 {"trial a", "Long term survival after surgery in adults?"})
        self.assertEqual((metrics["exact"], metrics["normalized"]), (0, 2))
        self.assertEqual(p.text_overlap({"a b c d e"}, {"a b c d"})["near_pairs"], 1)

    def test_unexpected_member_and_wrong_hash_are_rejected(self):
        import zstandard

        name = "run/A/traces/demo.json"
        buf = BytesIO()
        with p.tarfile.open(fileobj=buf, mode="w") as archive:
            member = p.tarfile.TarInfo(name)
            member.size = 2
            archive.addfile(member, BytesIO(b"{}"))
        compressed = zstandard.ZstdCompressor().compress(buf.getvalue())
        for expected in ({}, {name: "changed"}):
            with patch.object(p.Path, "open", return_value=BytesIO(compressed)):
                with self.assertRaises(ValueError):
                    list(p.traces(p.Path("."), expected))
