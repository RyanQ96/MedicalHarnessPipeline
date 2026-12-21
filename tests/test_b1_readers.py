"""Synthetic only: exercise the frozen CLI, never load a panel, previous review or run."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parents[1]
LOCK = sha256((HERE / "docs/b1_readers/protocol.sha256").read_bytes()).hexdigest()


def rows(path):
    return [json.loads(s) for s in path.read_text().splitlines()]


def write_rows(path, data):
    path.write_text("".join(json.dumps(x) + "\n" for x in data))


def answer(n):
    pool = {f"hidden-source-{i}": dict(record_id=str(i // 2), title="Synthetic", year=None,
                                       text=f"Fictional excerpt {i}.") for i in range(3)}
    return dict(sentences=[dict(text=f"Fictional sentence {i}.", source_ids=list(pool) if i == 0 else
                                ["hidden-source-2"]) for i in range(n)], sources=pool if n else {})


def first_votes(doc, reader):
    j = int(doc["question"][-1])
    first, cites = [], []
    for a in doc["answers"]:
        n, aid = len(a["sentences"]), a["answer_id"]
        rank = 2 if n == 1 else 4 if not n else {2: 1, 3: 3, 4: 1 + 2 * reader, 5: 2}[j]
        votes, links = [], []
        for i in range(n):
            partial = i == 2 and reader == 0
            votes.append(dict(support="partial" if partial else "full", misbound=partial,
                              overreach=partial, why="Synthetic sentence vote"))
            links.append(dict(links={"R1": "relevant", "R2": "irrelevant", "R3": "relevant"} if i == 0
                              else {"R3": "relevant"}, reports={"R1": "full", "R3": "full"} if i == 0
                              else {"R3": "partial" if partial else "full"},
                              cross="missing_side" if partial else "invalid" if i == 2 else "na",
                              why="Synthetic citation vote"))
        dim = 1 if n else None
        first.append(dict(answer_id=aid, rank=rank, direct=int(bool(n)), coverage=int(bool(n)), order=dim,
                          reference=dim, concise=dim, relation="na", why="Synthetic rank", sentences=votes))
        cites.append(dict(answer_id=aid, sentences=links))
    return [dict(item_id=doc["item_id"], answers=v) for v in (first, cites)]


def second_votes(doc, reader):
    answers = []
    for a in doc["answers"]:
        n = len(a["sentences"])
        votes = []
        for target in doc["targets"]:
            k = int(target["text"].split()[-1])
            groups = []
            if k == 1 and n:
                groups = [[1, 3]] if n == 3 else [[1]]
            elif n == 3 and k == len(doc["targets"]):
                groups = [[reader + 1]]  # different sufficient groups, both unanimously full
            elif n == 3 and k == 2:
                groups = [[1]] if reader else [[3]]  # one reader lacks a jointly full group
            votes.append(dict(target_id=target["target_id"], groups=groups, why="Synthetic group"))
        answers.append(dict(answer_id=a["answer_id"], targets=votes))
    return dict(item_id=doc["item_id"], answers=answers)


class ReaderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "private"
        self.data, self.target = self.base / "in.json", self.base / "ref.jsonl"
        self.admin = self.root / "administration"
        self.chambers = [self.root / "chambers" / s for s in ("r1", "r2")]
        self.prepare()

    def prepare(self, dev=False):
        items, self.refs = [], []
        for j, count in enumerate([4] * 6 if dev else [3, 3, 4, 5, 6, 6]):
            q = f"Synthetic question {j}"
            arms = {"O": answer(int(j > 0)), "P": answer(j if j < 2 else 3)}
            if dev:
                arms.update(B0=answer(0), B2=arms["P"])
            items.append(dict(question=q, arms=arms))
            self.refs.append(dict(question=q, qid=f"private-q-{j}", nuggets=[
                dict(id=f"private-n-{k}", text=f"Synthetic target {k}") for k in range(1, count + 1)]))
        self.data.write_text(json.dumps(dict(items=items, signed={"private-token": "not-for-readers"})))

    def cli(self, step, *extra, fails=None):
        cmd = [sys.executable, "-B", "scripts/b1_readers.py", step, "--input", str(self.data),
               "--root", str(self.root), "--lock", LOCK, *extra]
        if step != "phase1":
            cmd.extend(["--targets", str(self.target)])
        run = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
        if fails is None:
            self.assertEqual(run.returncode, 0, run.stderr)
        else:
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(fails, run.stderr)

    def first(self):
        self.cli("phase1")
        self.cli("phase1", "--check")
        self.assertFalse(self.target.exists())
        for i, dest in enumerate(self.chambers):
            batch = rows(self.root / "readers" / f"r{i + 1}.jsonl")
            votes = [first_votes(d, i) for d in batch]
            for name, v in zip(("first", "citations"), zip(*votes), strict=True):
                write_rows(dest / (name + ".jsonl"), v)
            self.assertFalse((dest / "second").exists())
            self.assertEqual(len(list((dest / "first").iterdir())), 7)

    def second(self):
        write_rows(self.target, reversed(self.refs))
        self.cli("phase2")
        self.cli("phase2", "--check")
        seen = set()
        for i, dest in enumerate(self.chambers):
            docs = rows(self.admin / "phase2" / f"r{i + 1}" / "items.jsonl")
            for doc in docs:
                for token in [doc["item_id"], *(a["answer_id"] for a in doc["answers"]),
                              *(t["target_id"] for t in doc["targets"])]:
                    self.assertNotIn(token, seen)
                    seen.add(token)
            for packet in ("first", "second"):
                for path in (dest / packet).iterdir():
                    text = path.read_text()
                    for secret in ("private-", "not-for-readers", "hidden-source-", "qid", "B0", "B2",
                                   '"arms"', '"signed"', "question_sha256"):
                        self.assertNotIn(secret, text)
                    if packet == "first":
                        self.assertNotIn("Synthetic target", text)
            write_rows(dest / "second.jsonl", [second_votes(d, i) for d in docs])

    def test_variable_targets_seals_and_drift(self):
        self.first()
        keys = self.root / "sealed"
        keys.rename(self.base / "held")  # neither phase-two operation needs keys
        self.second()
        ballot = self.chambers[0] / "second.jsonl"
        original = ballot.read_bytes()
        votes = rows(ballot)
        docs = rows(self.admin / "phase2/r1/items.jsonl")
        idx = next(i for i, d in enumerate(docs) if d["question"].endswith("5"))
        tail = next(t["target_id"] for t in docs[idx]["targets"] if t["text"].endswith("6"))
        entry = votes[idx]["answers"][0]
        entry["targets"] = [v for v in entry["targets"] if v["target_id"] != tail]
        write_rows(ballot, votes)
        self.cli("score", fails="Mismatched target_id")
        self.assertFalse((self.admin / "second.lock").exists())
        ballot.write_bytes(original)
        self.cli("score", fails="FileNotFoundError")
        self.assertTrue((self.admin / "second.lock").exists())
        (self.base / "held").rename(keys)
        ballot.write_bytes(original.replace(b"\n", b"\r\n"))
        self.cli("score", fails="second.lock")
        ballot.write_bytes(original)
        self.cli("score")
        self.cli("score", "--check")
        result = json.loads((self.admin / "metrics.json").read_text())
        self.assertEqual(result["targets"], 27)
        self.assertEqual(result["pairs"][0]["targets"], 27)
        self.assertEqual(result["arms"]["O"]["targets"], 27)
        self.assertEqual(result["arms"]["P"]["grounded"], 5)
        self.assertEqual(result["arms"]["P"]["shared"], 1)
        self.assertEqual(result["arms"]["P"]["credited"], 13)
        self.assertEqual(result["arms"]["P"]["empty"], 1)
        for key in ("misbound_any", "overreach_any", "missing_side_any", "relation_error_both"):
            self.assertEqual(result["arms"]["P"][key], 4)
        self.assertEqual(result["arms"]["P"]["irrelevant_both"], 5)
        pair, = result["pairs"]
        self.assertEqual((pair["left"], pair["right"], pair["identical_visible"]), ("P", "O", 2))
        self.assertEqual(pair["preference"], dict(wins=1, losses=1, ties=3, split=1, abstain=0))
        self.assertEqual(pair["drift"]["grounded"], dict(gained=4, lost=4, swaps=4, delta=0, wins=0, losses=0, ties=6))
        self.assertEqual(sum("t6" in r["arms"]["P"]["grounded"] for r in result["items"]), 2)

    def test_dev_and_ballot_gates(self):
        self.prepare(dev=True)
        self.first()
        self.cli("phase1", fails="FileExistsError")
        cite = self.chambers[1] / "citations.jsonl"
        raw = cite.read_bytes()
        cite.unlink()
        self.cli("phase2", fails="regular file")
        cite.write_bytes(raw)
        ballots = rows(cite)
        next(s for b in ballots for a in b["answers"] for s in a["sentences"])["links"].pop("R1")
        write_rows(cite, ballots)
        self.cli("phase2", fails="citation or report membership")
        self.assertFalse((self.admin / "first.lock").exists())
        cite.write_bytes(raw)
        self.cli("phase2", fails="regular file: ref.jsonl")
        for name in ("first.lock", "citations.lock"):
            self.assertTrue((self.admin / name).is_file())
        self.assertFalse((self.admin / "phase2").exists())
        self.second()
        for path, lock in ((cite, "citations.lock"), (self.chambers[0] / "first.jsonl", "first.lock"),
                           (self.target, "targets.lock")):
            old = path.read_bytes()
            path.write_bytes(old.replace(b"\n", b"\r\n"))
            self.cli("score", fails=lock)
            path.write_bytes(old)
        self.cli("score")
        self.cli("score", "--check")
        result = json.loads((self.admin / "metrics.json").read_text())
        self.assertEqual(len(result["pairs"]), 6)
        self.assertEqual(result["arms"]["B2"], result["arms"]["P"])
        self.assertEqual(result["arms"]["B0"]["empty"], 6)
        self.assertEqual(result["pairs"][0]["preference"]["ties"], 6)

    def test_links_replay_and_read_only_checks(self):
        self.first()
        path = self.chambers[1] / "first.jsonl"
        original = path.read_bytes()
        path.unlink()
        path.hardlink_to(self.chambers[0] / "first.jsonl")
        self.cli("phase2", fails="independent regular file")
        path.unlink()
        path.write_bytes(original)
        self.second()
        self.cli("phase2", fails="already released")
        self.cli("score", "--check", fails="second.lock")
        self.assertFalse((self.admin / "second.lock").exists())
        self.cli("score")
        out = self.admin / "metrics.json"
        before = out.stat().st_mtime_ns
        self.cli("score", "--check")
        self.assertEqual(out.stat().st_mtime_ns, before)
        out.write_bytes(b"{}\n")
        self.cli("score", "--check", fails="metrics.json")
        self.assertEqual(out.read_bytes(), b"{}\n")

    def test_leakage_and_invalid_input(self):
        self.cli("phase1", "--targets", str(self.target), fails="only for phase2")
        self.cli("phase1", "--lock", "wrong", fails="Wrong protocol lock")
        good = self.data.read_bytes()
        for case, error in (("qid", "Question schema"), ("citation", "Unknown or missing citation"),
                            ("duplicate", "Duplicate question"), ("label", "Source schema")):
            obj = json.loads(good)
            item = obj["items"][1]
            if case == "qid":
                item["qid"] = "leak"
            elif case == "citation":
                item["arms"]["P"]["sentences"][0]["source_ids"] = []
            elif case == "duplicate":
                obj["items"][0] = item
            else:
                item["arms"]["P"]["sources"]["hidden-source-0"]["label"] = "leak"
            self.data.write_text(json.dumps(obj))
            self.cli("phase1", fails=error)
        self.data.write_bytes(good)
        self.first()
        leak = self.chambers[0] / "extra.txt"
        leak.write_text("unexpected")
        self.cli("phase1", "--check", fails="Unexpected chamber")
        leak.unlink()
        self.data.write_bytes(good + b" ")
        self.cli("phase1", "--check", fails="Changed input")
        self.data.write_bytes(good)
        self.refs[-1]["nuggets"][-1]["id"] = "private-n-1"
        write_rows(self.target, self.refs)
        self.cli("phase2", fails="Duplicate or invalid id")
        self.assertFalse((self.admin / "phase2").exists())


if __name__ == "__main__":
    unittest.main()
