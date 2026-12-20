"""Purely synthetic delivery review tests. No archived labels, model or network."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from medharness import export
from scripts import paired_delivery_readers as pr, p5_blind as blind


CFG = dict(team_id="t", submission_id="s", export=dict(citation_field="record_id"))


def sample(n):
    qid = str(n)
    text = ["The estimate was 3.", "Only group A was analyzed."]
    docs = {"1": dict(pmid="1", title="Trial", year=2001, abstract=" ".join(text))}
    spans = {f"1#a{i}": dict(key="1", id=f"1#a{i}", text=s) for i,s in enumerate(text)}
    rows = [dict(text=s, spans=[key]) for key,s in zip(spans,text,strict=True)]
    trace = dict(qid=qid,question=f"Question {n}",docs=docs,spans=spans,answer=rows)
    def render(body):
        return export.render(SimpleNamespace(**dict(trace,answer=body)), "t", "s")
    base = render(rows)
    final = [dict(text="The estimate in group A was 3.",spans=list(reversed(spans)))]
    keep = dict(delivered=render(final), bindings=final, events=[{}, {}, {}],
                outcome=dict(fallback=False, reason="delivered", attempts=3,
                             candidate=final, admitted=final, final_indices=[1]))
    back = dict(delivered=base, bindings=rows, events=[{}],
                outcome=dict(fallback=True, reason="write_failure", attempts=1, candidate=[], admitted=[]))
    out = dict(original=base, bindings=rows, candidates=dict(B0=back, B1=keep))
    return trace, base, out


def fixture():
    cases, audit = [], {}
    for n in range(6):
        item, info = pr.extract(*sample(n), CFG)
        cases.append(item)
        audit[blind.qhash(item["question"])] = info
    return cases, audit


def write_votes(root, phase):
    for side in blind.READERS:
        first, links, second = [], [], []
        chamber = root/"chambers"/side
        path = (root/"readers"/f"{side}.jsonl" if phase == 1 else
                root/"administration"/"phase2"/side/"items.jsonl")
        for key, doc in blind.read_rows(path).items():
            a, b, c = [], [], []
            for answer in doc["answers"]:
                aid = answer["answer_id"]
                rows = answer["sentences"]
                a.append(dict(answer_id=aid, rank=1, relation="na", why="x",
                              **dict.fromkeys(blind.DIM, 1),
                              sentences=[dict(support="full", misbound=False, overreach=False, why="x")
                                         for _ in rows]))
                b.append(dict(answer_id=aid, sentences=[dict(links=dict.fromkeys(r["source_ids"], "relevant"),
                              reports={r["source_ids"][0]:"full"}, cross="na", why="x") for r in rows]))
                if phase == 2:
                    c.append(dict(answer_id=aid, targets=[dict(target_id=t["target_id"], groups=[[1]], why="x")
                                                          for t in doc["targets"]]))
            for dst, source in ((first,a), (links,b), (second,c)):
                dst.append(dict(item_id=key, answers=source))
        for fname, batch in ([("first", first), ("citations", links)] if phase == 1 else [("second",second)]):
            blind.write(chamber/(fname+".jsonl"), "".join(blind.line(row)+"\n" for row in batch).encode())


class Bindings(unittest.TestCase):
    def test_local_and_export_scope(self):
        trace, original, out = sample(1)
        item, report = pr.extract(trace, original, out, CFG)
        self.assertEqual(len(original["references"]), 1)
        self.assertIn(" ... ", original["references"][0]["ref_excerpt"])
        self.assertEqual(item["arms"]["original"]["sentences"][0]["source_ids"], ["1#a0"])
        self.assertEqual(item["arms"]["B1"]["sentences"][0]["source_ids"], ["1#a1","1#a0"])
        self.assertEqual(report["B0"]["raw_count"], 0)
        self.assertTrue(report["B0"]["fallback"])

    def test_alias_does_not_erase_attempt(self):
        items, audit = fixture()
        views = items[0]["arms"]
        self.assertEqual(views["original"], views["B0"])
        self.assertEqual(next(iter(audit.values()))["B0"]["attempts"], 1)

    def test_reject_edited_fallback(self):
        trace, base, out = sample(0)
        out["candidates"]["B0"]["bindings"] = []
        with self.assertRaisesRegex(ValueError, "fallback"):
            pr.extract(trace, base, out, CFG)

    def test_reject_export_drift(self):
        trace, base, out = sample(0)
        out["candidates"]["B1"]["delivered"]["response_str"] = ""
        with self.assertRaisesRegex(ValueError, "Rendered"):
            pr.extract(trace, base, out, CFG)

    def test_reject_bad_indices(self):
        trace, base, out = sample(0)
        out["candidates"]["B1"]["outcome"]["final_indices"] = [0]
        with self.assertRaisesRegex(ValueError, "mapping"):
            pr.extract(trace, base, out, CFG)

    def test_failed_upstream(self):
        trace, base, out = sample(0)
        trace.update(answer=[], spans={}, docs={})
        base = export.empty_row("0", trace["question"], "t", "s")
        fail = dict(bindings=[], delivered=base, events=[],
                    outcome=dict(fallback=True, reason="upstream_failed", attempts=0, candidate=[], admitted=[]))
        result = dict(original=base, bindings=[], candidates=dict(B0=fail, B1=fail))
        item, audit = pr.extract(trace, base, result, CFG)
        self.assertTrue(all(not x["sentences"] for x in item["arms"].values()))
        self.assertTrue(audit["B1"]["fallback"])


class Review(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"review"
        self.items, self.audit = fixture()
        self.calls = 0

    def targets(self):
        self.assertTrue((self.root/"administration"/"first.lock").exists())
        self.assertTrue((self.root/"administration"/"citations.lock").exists())
        self.calls += 1
        return dict.fromkeys(self.audit, ["a","b","c","d"])

    def step(self, phase, check=False):
        pr.stage(phase, self.items, self.audit, {}, self.root, check=check, source=self.targets)

    def test_full_mask_seal_decode(self):
        self.step("phase1")
        self.assertEqual(self.calls, 0)
        for path in (self.root/"readers").iterdir():
            for packet in blind.read_rows(path).values():
                self.assertEqual(len(packet["answers"]), 2)
                self.assertEqual(set(packet), {"item_id","question","answers"})
                self.assertNotIn("1#a", blind.line(packet))
        write_votes(self.root, 1)
        self.step("phase2")
        self.assertFalse((self.root/"administration"/"keys.lock").exists())
        write_votes(self.root, 2)
        self.step("score")
        self.step("score", True)
        report = blind.load(self.root/"administration"/"decision.json")
        self.assertEqual(report["arms"]["B0"]["fallback"], 6)
        self.assertEqual(report["pairs"]["B0_vs_original"]["preference"]["ties"], 6)

    def test_invalid_votes_hide_targets(self):
        self.step("phase1")
        write_votes(self.root, 1)
        (self.root/"chambers"/"r2"/"citations.jsonl").write_bytes(b"")
        with self.assertRaises(ValueError):
            self.step("phase2")
        self.assertEqual(self.calls, 0)

    def test_failed_second_never_decodes(self):
        self.step("phase1")
        write_votes(self.root, 1)
        self.step("phase2")
        write_votes(self.root, 2)
        (self.root/"chambers"/"r1"/"second.jsonl").write_bytes(b"")
        with self.assertRaises(ValueError):
            self.step("score")
        self.assertFalse((self.root/"administration"/"keys.lock").exists())

    def test_motion_after_first_lock(self):
        self.step("phase1")
        write_votes(self.root, 1)
        self.step("phase2")
        write_votes(self.root, 2)
        p = self.root/"chambers"/"r2"/"first.jsonl"
        p.write_bytes(p.read_bytes().replace(b'"rank":1', b'"rank":2'))
        with self.assertRaises(ValueError):
            self.step("score")

    def test_no_second_draw(self):
        self.step("phase1")
        with self.assertRaises(ValueError):
            self.step("phase1")
