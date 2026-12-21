"""End-to-end fictional chain, including independent receipt replay and input drift."""

import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from uuid import uuid4
from scripts import d1_admin as adm, directional_eval as ev, d1_ballot as ballot
from scripts.benchmark_registry import encode, file_hash
from medharness import export, benchmark_metrics as b


class Chain(unittest.TestCase):
    def test_roundtrip(self):
        with TemporaryDirectory() as tmp, patch.object(adm, "ROOT", Path(tmp) / "private"):
            h = Path(tmp)
            home = h / "pass"
            docs = {"1": dict(title="Stone", year=2020, pmid="1")}
            fact = "Seven stones fell."
            a = export.render(
                SimpleNamespace(
                    qid="a",
                    question="What fell?",
                    answer=[dict(text=fact, spans=["s"])],
                    docs=docs,
                    spans={"s": dict(key="1", text=fact)},
                ),
                "t",
                "s",
            )
            g = dict(
                qid="a",
                question="What fell?",
                source_docs=docs,
                nuggets=[dict(id="n", text=fact)],
                cca="negative",
            )
            for key, v in [("a", a), ("g", g)]:
                b._publish(h / key, encode([v]))
            b._seal(
                h / "study.lock",
                dict(
                    answers=file_hash(h / "a"),
                    gold=file_hash(h / "g"),
                    families={"a": "f"},
                    scorer=ev.protocol(),
                ),
            )
            phase = adm.stage_rooms(home, "units", ev.prepare(h / "a", h / "g", home, "test")["sha256"])
            votes = dict(
                units=[[[1, fact, fact, 0]], [], [], []],
                support=[[[0, True, [[1, "*"]], [], "as quoted"]], []],
                precision=[[[1, [[1]], "exact"]], []],
                recall=[[[1, [["SQM", [1]]], "explicit"]], [], []],
            )
            for step in ("units", "votes"):
                proofs = []
                for task, path, n in phase["rooms"]:
                    p = Path(path)
                    raw = b._json([votes[task]]).encode()
                    out = ballot.expand(task, list(b._rows((p / "requests.jsonl").read_bytes())), raw)
                    b._publish(p / "my.json", raw)
                    b._publish(p / "judgments.jsonl", out)
                    proofs.append(
                        dict(reader=str(uuid4()), path=path, raw=b._sha(raw), votes=b._sha(out))
                    )
                b._publish(home / (step + ".receipts.json"), b._json(proofs).encode())
                phase = adm.collect(home, step, phase["pin"])
                self.assertEqual(
                    adm.replay(home, step, phase["returned"]), [x["reader"] for x in proofs]
                )
            r = ev.score(
                home,
                adm.lock(home, "freeze")["sha256"],
                *[home / (k + ".votes.jsonl") for k in ev.TASKS],
            )
            self.assertEqual(r["macro"]["full"]["gnf1"], 1)
            (p / "my.json").write_text("[]")
            with self.assertRaisesRegex(ValueError, "changed"):
                adm.replay(home, step, phase["returned"])

    def test_family_grouping(self):
        fam = {i: chr(65 + i // 3) for i in range(18)}
        m = {i: {"units": str(i)} for i in fam}
        packs = adm.partition(set(map(str, fam)), m, fam, "units")
        self.assertEqual(len(packs), 3)
        for p in packs:
            self.assertEqual(len({fam[int(i)] for i in p}), 6)
