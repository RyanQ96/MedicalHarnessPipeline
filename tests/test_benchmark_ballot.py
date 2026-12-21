"""Fictional, offline end-to-end contract tests against the frozen B1 evaluator."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from medharness import benchmark_metrics as metrics
from scripts import benchmark_ballot as tool


HELPER = Path(__file__).resolve().parents[1] / "scripts" / "benchmark_ballot.py"
QUESTION = "Fictional loom inspection"
A = "Loom A rang twice."
B = "Loom B rang four times."
WHEN = "Loom A was observed at dusk."
EVENT = "Observers disagree about the color."
COMPOUND = "Loom A rang twice at dusk."
LONG = "Loom A  rang twice; Loom B rang four times. " + "la " * 110 + "..."


def write(path, *rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def fixtures(root):
    texts = [LONG, WHEN, A, EVENT, "Summary:"]
    refs = ["At dusk Loom A\trang twice; Loom B rang three times.", WHEN, EVENT]
    sentences = [{f"sentence{i}": dict(text=t, supported_citations=[str(r)])}
                 for i, (t, r) in enumerate(zip(texts, [1, 2, 1, 3, 1]), 1)]
    row = dict(metadata=dict(info_need_id="private-q", info_need=QUESTION, submission_id="private-arm"),
               sentences=sentences, references=[dict(reference_id=str(i), ref_excerpt=t)
                                                for i, t in enumerate(refs, 1)])
    gold = dict(qid="private-q", question=QUESTION, nuggets=[dict(id="private-a", text=COMPOUND),
                dict(id="private-b", text=B), dict(id="private-c", text="The lamps were lit.")],
                conflicts=[dict(id="private-event", text=EVENT)])
    metrics.prepare(write(root / "answers", row), write(root / "gold", gold), root / "admin", judge="mock")


def ballot1(rid):
    return dict(request_id=rid, nonclaims=[[5, "heading"]], events=[[1, "4:*", EVENT, 0, [5]]], claims=[
        [1, "1:1-4", A, 0, "Y", ["1:3-6"], "direct count"],
        [2, "1:5-9", B, 0, "N", [], "wrong count"],
        [3, "2:*", WHEN, 0, "Y", ["2:*"], "explicit time"],
        [4, "3:*", A, 1, "Y", ["1:3-6"], "repeated count"],
        [5, "4:*", EVENT, 0, "Y", ["3:*"], "explicit contrast"],
    ])


def ballot2(rid, data):
    decisions = {COMPOUND: [["SQM", [1, 3]]], B: [["SQM", [2]]]}
    facts = [[t["target"], decisions.get(t["text"], []), "same finding" if t["text"] in decisions else "absent"]
             for t in data["facts"]]
    return dict(request_id=rid, facts=facts, conflicts=[[1, 1, "explicit contrast"]])


class BallotTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        fixtures(self.root)
        self.admin = self.root / "admin"
        self.stage(1)

    def stage(self, phase):
        self.room = self.root / f"blind-{phase}"
        self.room.mkdir()
        shutil.copy(HELPER, self.room / "helper.py")
        path = self.room / "requests"
        shutil.copy(self.admin / f"pass{phase}.requests.jsonl", path)
        self.phase, _, self.requests = tool.batch(path)
        self.rid, = self.requests
        self.ballot = ballot1(self.rid) if phase == 1 else ballot2(self.rid, self.requests[self.rid])

    def cli(self, action, valid=True):
        args = [sys.executable, "-I", "-B", "helper.py", action, "requests"]
        if action == "expand":
            write(self.room / "votes", self.ballot)
            args.append("votes")
        result = subprocess.run(args, cwd=self.room, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, valid, result.stderr)
        if not valid:
            self.assertEqual(result.stdout, "")
        return result.stdout

    def advance(self):
        path = self.room / "one"
        path.write_text(self.cli("expand"))
        metrics.freeze(self.admin, path)
        self.stage(2)

    def reject(self, edit):
        bad = deepcopy(self.ballot)
        edit(bad)
        with self.assertRaises(ValueError):
            tool.expand(self.phase, self.requests, {self.rid: bad})

    def test_standalone_rooms_through_frozen_metrics(self):
        view = self.cli("view")
        self.assertIn("110:la", view)
        self.assertIn("S1 refs=[1]", view)
        self.assertNotIn("private-", view)
        self.assertNotIn(COMPOUND, view)
        blank = json.loads(self.cli("form"))
        self.assertEqual(blank, dict(request_id=self.rid, claims=None, nonclaims=None, events=None))
        self.advance()
        self.assertEqual(sorted(p.name for p in self.room.iterdir()), ["helper.py", "requests"])
        frozen = json.loads((self.admin / "freeze.json").read_text())
        claims = next(iter(frozen["judgments"].values()))["claims"]
        self.assertEqual(claims[0]["quote"], "Loom A  rang twice;")
        self.assertEqual(claims[0]["evidence"], [dict(ref=1, quote="Loom A\trang twice;")])
        self.assertEqual(claims[1]["quote"], "Loom B rang four times.")
        self.assertFalse(claims[1]["supported"])
        view = self.cli("view")
        for field in ("private-", "wrong count", "direct count", "supported", "excerpts", "R1  ", "At dusk Loom"):
            self.assertNotIn(field, view)
        blank = json.loads(self.cli("form"))
        self.assertEqual(blank["facts"], [[i, None, None] for i in range(1, 4)])
        self.assertEqual(blank["conflicts"], [[1, None, None]])
        path = self.room / "two"
        path.write_text(self.cli("expand"))
        result = metrics.score(self.admin, path)
        self.assertEqual(result["per_question"][0]["covered_by"], {"private-a": [1, 3]})
        self.assertEqual(result["counts"]["unsupported"], 1)
        self.assertEqual(result["macro"]["gnp"], 2/5)
        self.assertEqual(result["macro"]["gnr"], 1/3)
        self.assertEqual(result["macro"]["cca_f1"], 1)

    def test_bad_first(self):
        for edit in (lambda b: b.pop("events"), lambda b: b.update(events=None),
                     lambda b: b.update(nonclaims=[]), lambda b: b["nonclaims"].append([1, "heading"]),
                     lambda b: b["events"][0].__setitem__(4, [1]), lambda b: b["claims"].pop(1)):
            self.reject(edit)
        for n, field, bad in [(0, 0, True), (0, 1, "1:1-1"), (0, 1, "1:1-999"), (0, 1, "1:0-2"),
                              (0, 1, "1:2-1"), (0, 1, "9:*"), (0, 2, ""), (0, 4, None), (0, 5, []),
                              (0, 5, ["2:*"]), (0, 5, ["1:3-3"]), (0, 6, ""), (1, 5, ["1:*"]),
                              (3, 3, 0), (3, 3, 4)]:
            with self.subTest(n=n, field=field, bad=bad):
                self.reject(lambda b: b["claims"][n].__setitem__(field, bad))
        self.ballot["claims"][0][4] = "N"
        self.cli("expand", valid=False)
        self.assertFalse((self.admin / "freeze.json").exists())

    def test_bad_second(self):
        self.advance()
        for edit in (lambda b: b["facts"].pop(), lambda b: b["facts"].reverse(),
                     lambda b: b.update(conflicts=[]), lambda b: b["conflicts"][0].__setitem__(1, True),
                     lambda b: b["conflicts"][0].__setitem__(1, 2), lambda b: b["facts"][0].__setitem__(2, "")):
            self.reject(edit)
        for groups in (None, [["yes", [1]]], [["SQM", []]], [["SQM", [True]]], [["SQM", [1, 1]]],
                       [["SQM", [4]]], [["SQM", [99]]], [["SQM", [1]], ["SQM", [1, 3]]]):
            self.reject(lambda b: b["facts"][0].__setitem__(1, groups))
        self.ballot["conflicts"][0][1] = None
        self.cli("expand", valid=False)
        self.assertFalse((self.admin / "score.json").exists())

    def test_batch_identity_and_separation(self):
        for votes in ({}, {"foreign": self.ballot}):
            with self.assertRaises(ValueError):
                tool.expand(1, self.requests, votes)
        with self.assertRaises(ValueError):
            tool.read(write(self.root / "repeated", self.ballot, self.ballot))
        req = json.loads((self.room / "requests").read_text())
        self.advance()
        req2 = json.loads((self.room / "requests").read_text())
        with self.assertRaisesRegex(ValueError, "mixed"):
            tool.batch(write(self.root / "mixed", req, req2))
        req2["messages"][1]["content"] += " "
        with self.assertRaisesRegex(ValueError, "checksum"):
            tool.batch(write(self.root / "changed", req2))
        leaked = json.loads(req2["messages"][1]["content"])
        leaked["claims"][0]["supported"] = True
        req2["messages"][1]["content"] = tool.encode(leaked)
        req2["request_id"] = tool.digest([req2["messages"], req2["schema"]])
        with self.assertRaisesRegex(ValueError, "unexpected frozen"):
            tool.batch(write(self.root / "leaked", req2))


if __name__ == "__main__":
    unittest.main()
