"""D1: real export and file round trip with hand-written, fictional decisions only."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from medharness import benchmark_directional as d, benchmark_metrics as b, export
from scripts import directional_eval as ev


def save(path, rows):
    path.write_text("".join(b._json(x) + "\n" for x in rows))
    return path


def group(*ids):
    return dict(claims=list(ids), same_study=True, all_qualifiers=True, minimal=True)


def vote(claim, groups):
    return dict(claim=claim, groups=groups, reason="source relation")


class RoundTrip(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "new"
        self.text = "The red tile measured 9 marks and the blue tile measured 3 marks."
        self.a = "The red tile measured 9 marks"
        self.c = "the blue tile measured 3 marks"
        s = SimpleNamespace(
            qid="secret-q",
            question="secret-question",
            answer=[dict(text=self.text, spans=["x"])],
            docs={"d": dict(title="Trial of tiles", year=2047, pmid="11")},
            spans={"x": dict(key="d", text="Tile readings: red 9; blue 3. SECRET-EXCERPT")},
        )
        self.ans = export.render(s, "secret-team", "secret-arm")
        self.ref = dict(
            qid=s.qid,
            question=s.question,
            nuggets=[dict(id="secret-target", text="Red 9 and blue 3 marks.")],
            source_docs={"1": s.docs["d"]},
        )
        self.units = dict(
            flags=[],
            claims=[
                dict(id=i, sentence=1, quote=q, text=q, duplicate_of=0)
                for i, q in enumerate((self.a, self.c), 1)
            ],
            nonclaims=[],
            events=[],
        )
        self.p = dict(flags=[], claims=[vote(1, [[1]]), vote(2, [[1]])])
        self.r = dict(
            flags=[], facts=[dict(target=1, groups=[group(1, 2)], reason="both tiles")], conflicts=[]
        )
        self.support = dict(
            flags=[],
            claims=[
                dict(
                    claim=i,
                    duplicate_of=0,
                    supported=True,
                    evidence=[dict(ref=1, quote=q)],
                    labels=[],
                    reason="own cited measurement",
                )
                for i, q in enumerate(("red 9", "blue 3"), 1)
            ],
        )

    def ballot(self, name, result):
        rows = list(b._rows((self.out / (name + ".requests.jsonl")).read_bytes()))
        self.assertEqual(len(rows), 1)
        return save(
            self.root / (name + ".jsonl"), [dict(request_id=rows[0]["request_id"], judgment=result)]
        )

    def stage(self):
        answers = save(
            self.root / "ans", [self.ans, export.empty_row("empty", "secret-question", "a", "b")]
        )
        gold = save(self.root / "refs", [self.ref, dict(self.ref, qid="empty", source_docs={})])
        m = ev.prepare(answers, gold, self.out, "fixture")
        return ev.freeze(self.out, m["sha256"], self.ballot("units", self.units))["sha256"]

    def finish(self, pin):
        return ev.score(
            self.out,
            pin,
            self.ballot("support", self.support),
            self.ballot("precision", self.p),
            self.ballot("recall", self.r),
        )

    def test_no_hidden_joins_and_preserve_empty_missing(self):
        pin = self.stage()

        def payload(name):
            req = next(b._rows((self.out / (name + ".requests.jsonl")).read_bytes()))
            return b._loads(req["messages"][1]["content"])

        self.assertEqual(payload("units"), {"sentences": [dict(sentence=1, text=self.text)]})
        self.assertNotIn("facts", payload("support"))
        self.assertIn("SECRET-EXCERPT", str(payload("support")))
        self.assertNotIn("conflicts", payload("precision"))
        for name in ("precision", "recall"):
            text = str(payload(name))
            self.assertNotIn("secret-", text)
            self.assertNotIn("SECRET-EXCERPT", text)
            self.assertNotIn("Trial of tiles", text)
            self.assertNotIn("supported", text)
            self.assertNotIn("text", payload(name)["claims"][0])
            self.assertIn("Red 9 and blue 3", text)
        self.assertNotIn("duplicate_of", payload("support")["claims"][0])
        report = self.finish(pin)
        self.assertAlmostEqual(report["macro"]["full"]["gnf1"], 1 / 2)
        self.assertEqual([r["status"] for r in report["per_question"]], ["answered", "empty"])
        self.assertIsNone(report["per_question"][0]["full"]["metrics"]["false_alarms"])
        self.assertNotIn("fp", report["per_question"][0]["full"]["counts"])
        self.assertTrue(all(x["full"]["counts"]["reference"] == 1 for x in report["per_question"]))
        self.assertFalse(report["admissible"])
        self.assertEqual(b._read_lock(self.out / "directional.lock"), report)
        with self.assertRaises(FileExistsError):
            self.finish(pin)

    def test_mixed_sentence(self):
        self.support["claims"][1].update(supported=False, evidence=[])
        r = self.finish(self.stage())["per_question"][0]["full"]
        self.assertEqual(r["metrics"]["gnp"], 0.5)
        self.assertEqual(r["metrics"]["gnr"], 0)
        self.assertEqual(r["matched_unsupported"], [2])

    def test_reverse_is_not_derived_from_forward(self):
        self.r["facts"][0]["groups"] = []
        r = self.finish(self.stage())["per_question"][0]["full"]
        self.assertEqual((r["metrics"]["gnp"], r["metrics"]["gnr"]), (1, 0))

    def test_unsupported_reference_cannot_establish_precision(self):
        self.p["claims"][1]["groups"] = []
        r = self.finish(self.stage())["per_question"][0]["full"]
        self.assertEqual((r["metrics"]["gnp"], r["metrics"]["gnr"]), (0.5, 1))
        self.assertEqual(r["supported_unmatched"], [2])

    def test_no_evidence_from_other_citation(self):
        self.support["claims"][1]["evidence"][0]["ref"] = 2
        with self.assertRaisesRegex(ValueError, "own linked"):
            self.finish(self.stage())

    def test_wrong_label_source(self):
        self.support["claims"][0]["labels"] = [dict(ref=1, quote="wrong title")]
        with self.assertRaisesRegex(ValueError, "printed citation"):
            self.finish(self.stage())

    def test_printed_identity_has_a_separate_strict_readout(self):
        label = "The log was published in 2047"
        self.ans["sentences"][0]["sentence1"]["text"] = self.text.replace(self.a, label)
        self.ans["response_str"] = self.ans["response_str"].replace(self.a, label)
        self.ref["nuggets"][0]["text"] = "The log was published in 2047 and blue measured 3 marks."
        self.units["claims"][0].update(text=label, quote=label)
        self.support["claims"][0].update(labels=[dict(ref=1, quote="2047")], reason="publication year")
        r = self.finish(self.stage())["per_question"][0]
        self.assertEqual(r["label_dependent"], [1])
        self.assertEqual(r["reported_label_ablation"]["metrics"]["gnp"], 0.5)
        self.assertEqual(r["reported_label_ablation"]["metrics"]["gnr"], 0)
        self.assertEqual(r["full"]["metrics"]["gnf1"], 1)

    def test_wrong_duplicate_cannot_launder_support(self):
        self.units["claims"][1]["duplicate_of"] = 1
        with self.assertRaisesRegex(ValueError, "independent duplicate"):
            self.finish(self.stage())

    def test_no_implicit_zero(self):
        with self.assertRaisesRegex(ValueError, "missing generation"):
            ev.prepare(save(self.root / "a", []), save(self.root / "g", [self.ref]), self.out, "fixture")

    def test_multiple_identifiers(self):
        self.ans["response_str"] = self.ans["response_str"].replace("PMID: 11.", "PMID: 2, PMID: 11.")
        with self.assertRaisesRegex(ValueError, "unbound reference"):
            self.stage()

    def test_citation_required(self):
        self.ans["sentences"][0]["sentence1"]["supported_citations"] = []
        with self.assertRaisesRegex(ValueError, "uncited"):
            self.stage()

    def test_overstrong_claim_not_hidden_by_exclusion(self):
        case = dict(
            facts=[dict(id="n", kind="nuggets"), dict(id="x", kind="excluded_nuggets")], conflicts=[]
        )
        first = dict(claims=[dict(id=i, duplicate_of=0, supported=True) for i in (1, 2)], events=[])
        p = dict(claims=[vote(1, [[1]]), vote(2, [])])
        r = dict(
            facts=[dict(target=i, groups=[group(i)], reason="weaker target") for i in (1, 2)],
            conflicts=[],
        )
        self.assertEqual(b._metrics(d.count(case, first, p, r)["counts"])["gnp"], 0.5)

    def test_no_favorable_reader_or_guess_on_flag(self):
        self.p["flags"] = ["two readings of denominator"]
        with self.assertRaisesRegex(ValueError, "quarantine"):
            self.finish(self.stage())
        self.assertFalse((self.out / "directional.lock").exists())

    def test_reject_shared_focus(self):
        self.units["claims"][1]["quote"] = self.a
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.stage()

    def test_reject_missing_and_swapped_direction(self):
        pin = self.stage()
        p = self.ballot("precision", self.p)
        r = self.ballot("recall", self.r)
        s = self.ballot("support", self.support)
        with self.assertRaises(ValueError):
            ev.score(self.out, pin, s, r, p)
        with self.assertRaisesRegex(ValueError, "missing judgments"):
            ev.score(self.out, pin, s, save(p, []), r)

    def test_pin_or_request_drift(self):
        pin = self.stage()
        with self.assertRaisesRegex(ValueError, "external lock"):
            self.finish("0" * 64)
        path = self.out / "precision.requests.jsonl"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "packet drift"):
            self.finish(pin)

    def test_rendered_text_must_be_identical(self):
        self.ans["response_str"] = "modified"
        with self.assertRaisesRegex(ValueError, "rendered"):
            self.stage()


class Boundaries(unittest.TestCase):
    def test_excluded_only_cannot_pay_or_erase_overlap(self):
        case = dict(
            facts=[dict(id="n", kind="nuggets"), dict(id="skip", kind="excluded_nuggets")], conflicts=[]
        )
        first = dict(
            claims=[dict(id=i, duplicate_of=0, supported=i != 4) for i in range(1, 5)], events=[]
        )
        p = dict(claims=[vote(1, [[1]]), vote(2, [[2]]), vote(3, [[1], [2]]), vote(4, [[2]])])
        r = dict(
            facts=[
                dict(target=1, groups=[group(1)], reason="yes"),
                dict(target=2, groups=[group(2), group(3), group(4)], reason="yes"),
            ],
            conflicts=[],
        )
        result = d.count(case, first, p, r)
        m = b._metrics(result["counts"])
        self.assertEqual(result["neutral"], [2])
        self.assertEqual((m["gnp"], m["raw_gnp"], m["gnr"]), (2 / 3, 1 / 2, 1))
        self.assertEqual([a["claim"] for a in result["precision_credit"]], [1, 3])

    def test_conflict_alone_is_not_a_fact(self):
        case = dict(facts=[dict(id="n", kind="nuggets")], conflicts=[dict(id="cx")])
        first = dict(
            claims=[dict(id=1, duplicate_of=0, supported=True)], events=[dict(id=1, duplicate_of=0)]
        )
        p = dict(claims=[vote(1, [])])
        r = dict(
            facts=[dict(target=1, groups=[], reason="missing")],
            conflicts=[dict(target=1, event=1, reason="explicit")],
        )
        m = b._metrics(d.count(case, first, p, r)["counts"])
        self.assertEqual((m["gnp"], m["gnr"], m["cca_f1"]), (0, 0, 1))

    def test_nonsensical_certificate_is_not_a_zero(self):
        case = dict(facts=[dict(id="n", kind="nuggets")], conflicts=[])
        first = dict(claims=[dict(id=1, duplicate_of=0, supported=True)], events=[])
        r = dict(facts=[dict(target=1, groups=[], reason="not asserted")], conflicts=[])
        for invalid in ([[True]], [[1, 1]], [[1], [1]], [[0]], [[2]]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                d.count(case, first, dict(claims=[vote(1, invalid)]), r)
