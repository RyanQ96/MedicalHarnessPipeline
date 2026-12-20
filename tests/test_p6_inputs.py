"""Synthetic retired rows only. Use the same pinned projector as generation."""
from hashlib import sha256
import json
import unittest

from scripts import p6_inputs as p


def sample(q):
    return dict(question=q, qid="PRIVATE_01",
                eligible=["old-one", "old-two"], selected=["old-two", "old-one"],
                candidates={"old-one": dict(text="One.", spans=["raw-one"]),
                            "old-two": dict(text="Two.", spans=["raw-two", "raw-one"])},
                spans={s: dict(id=s, key="12", section="Abstract", view="abstract", text=text)
                       for s, text in [("raw-one", "First."), ("raw-two", "Second.")]},
                docs={"12": dict(key="12", pmid="12", year=2021, title="Synthetic.")})


class Projection(unittest.TestCase):
    def test_projection_order_and_poison(self):
        _, writer, _ = p.modules()
        row = sample("What changed?")
        expected, aliases = writer.project(row)
        payload, private = p._project(row, writer)
        self.assertEqual(private["aliases"], aliases)
        self.assertEqual(payload["sources"], expected["sources"])
        self.assertEqual(payload["findings"], [dict(id=f"F{j}", **x)
                         for j, x in enumerate(expected["findings"], 1)])
        findings = {x["id"]: x["text"] for x in payload["findings"]}
        self.assertEqual([findings[i] for i in payload["selected"]], ["Two.", "One."])
        for secret in ("PRIVATE", "old-", "raw-"):
            self.assertNotIn(secret, json.dumps(payload))
        row.update(terminal="POISON", answer="POISON", gold="POISON", comparison="POISON")
        row["candidates"]["old-one"]["verdict"] = "POISON"
        row["candidates"]["unused"] = {"text": "POISON"}
        row["docs"]["12"]["answer"] = "POISON"
        row["spans"]["raw-two"]["score"] = "POISON"
        self.assertEqual(p._project(row, writer), (payload, private))

    def choose(self, rows):
        raw = b"\n".join(json.dumps(x).encode() for x in rows)
        return p._choose(raw, sha256(raw).hexdigest(), {p.qhash("excluded")})

    def test_exclude_before_membership_then_take_lowest_two(self):
        rows = [sample(q) for q in ("a", "b", "c", "d")]
        rows += [dict(question="excluded"), dict(sample("empty"), selected=[]),
                 dict(sample("none"), selected=[], eligible=[])]
        expected = sorted(("a", "b", "c", "d"),
                          key=lambda q: sha256(("P6.v1|" + q).encode()).digest())[:2]
        for order in (rows, reversed(rows)):
            self.assertEqual([r["question"] for r in self.choose(order)], expected)

    def test_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "drift"):
            p._choose(b"malformed", "invalid", set())
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            self.choose([sample("a"), dict(sample("b"), selected=[])])
        for eligible in ([], ["old-two"]):
            with self.assertRaisesRegex(ValueError, "Selected outside eligible"):
                self.choose([sample("a"), sample("b"), dict(sample("c"), eligible=eligible)])
