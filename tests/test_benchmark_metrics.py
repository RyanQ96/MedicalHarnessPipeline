"""Offline, fictional mechanics only. No benchmark records, corpus, services or models."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

from medharness import benchmark_metrics as bm, export


Q = "Fictional loom audit"
LINES = ["At Loom A a blue tile glowed and a bell rang.", "The Loom A test took place at dusk.",
         "At Loom A a blue tile glowed.", "A wheel spun and a kite fell.",
         "Reports disagree on whether a lamp blinked.", "A cloud passed.", "In summary:"]
EXCERPTS = [LINES[0], LINES[1], "A wheel spun.", LINES[4], LINES[5]]
REFS = [1, 2, 1, 3, 4, 5, 5]
FULL = "The blue tile glowed at dusk in the Loom A test."
MIXED = "A bell rang and a kite fell."
PARTIAL = "A cloud passed and a bronze drum tilted."
WHEEL = "A wheel spun."
KITE = "A kite fell."


def reference(qid="private-Q"):
    return dict(qid=qid, question=Q, nuggets=[dict(id="private-f", text=FULL),
                dict(id="mixed", text=MIXED), dict(id="partial", text=PARTIAL)],
                excluded_nuggets=[dict(id="private-X", text=WHEEL), dict(id="unsupported", text=KITE)],
                conflicts=[dict(id="private-c", text=LINES[4])], note="private-note")


def answer(qid="private-Q"):
    # Pass through the real export boundary. The scorer never gets the state or its spans.
    spans = {f"private-span{i}": dict(key=i, text=text) for i, text in enumerate(EXCERPTS, 1)}
    docs = {i: dict(pmid=f"private-publication{i}") for i in REFS}
    state = SimpleNamespace(qid=qid, question=Q, spans=spans, docs=docs,
                            answer=[dict(text=t, spans=[f"private-span{r}"]) for t, r in zip(LINES, REFS)])
    row = export.render(state, "private-team", "private-arm")
    row["references"].append(dict(reference_id="99", ref_excerpt="private-unused"))
    row["sentences"][0]["sentence1"]["span_ids"] = ["private-metadata"]
    return row


def first():
    claims = []
    for i, (s, text) in enumerate([(1, LINES[2]), (1, "A bell rang."), (2, LINES[1]), (3, LINES[2]),
                                   (4, WHEEL), (4, KITE), (5, LINES[4]), (6, LINES[5])], 1):
        rid = REFS[s - 1]
        evidence = [] if i == 6 else [dict(ref=rid, quote=EXCERPTS[rid - 1])]
        claims.append(dict(id=i, sentence=s, quote=LINES[s - 1], text=text, duplicate_of=1 if i == 4 else 0,
                           supported=bool(evidence), evidence=evidence, reason="verbatim" if evidence else "absent"))
    event = dict(id=1, sentence=5, quote=LINES[4], text=LINES[4], claims=[7], duplicate_of=0)
    return dict(claims=claims, nonclaims=[dict(sentence=7, reason="heading")], events=[event])


def group(*ids):
    return dict(claims=list(ids), same_study=True, all_qualifiers=True, minimal=True)


def second(request):
    data = payload(request)
    groups = {FULL: [group(1, 3)], MIXED: [group(2, 6)], PARTIAL: [], WHEEL: [group(5)], KITE: [group(6)]}
    return dict(facts=[dict(target=t["target"], groups=groups[t["text"]],
                            reason="complete" if groups[t["text"]] else "missing bronze drum") for t in data["facts"]],
                conflicts=[dict(target=1, event=1, reason="explicit disagreement")] if data["conflicts"] else [])


def payload(request):
    return json.loads(request["messages"][1]["content"])


def write(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def requests(out, stage):
    return [json.loads(line) for line in (out / f"pass{stage}.requests.jsonl").read_text().splitlines()]


def response(req, judgment):
    return dict(request_id=req["request_id"], judgment=judgment)


class BenchmarkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "batch"
        self.gold = write(self.root / "gold.jsonl", [reference()])
        self.answers = write(self.root / "answers.jsonl", [answer()])
        self.one, self.two = self.root / "one", self.root / "two"

    def prepare(self):
        bm.prepare(self.answers, self.gold, self.out, judge="fictional")
        return requests(self.out, 1)[0]

    def freeze(self, judgment=None):
        req = self.prepare()
        bm.freeze(self.out, write(self.one, [response(req, judgment or first())]))
        return requests(self.out, 2)[0]

    def score(self, req, judgment=None):
        return bm.score(self.out, write(self.two, [response(req, judgment or second(req))]))

    def test_blinding_and_label_invariance(self):
        req = self.prepare()
        data = payload(req)
        self.assertEqual(set(data), {"question", "sentences", "excerpts"})
        self.assertEqual([e["text"] for e in data["excerpts"]], EXCERPTS)
        self.assertEqual([s["refs"] for s in data["sentences"]], [[r] for r in REFS])
        self.assertNotIn("private-", json.dumps(req))
        self.assertNotIn(FULL, json.dumps(req))
        bm.freeze(self.out, write(self.one, [response(req, first())]))
        req2 = requests(self.out, 2)[0]
        for hidden in ("private-", "excluded", "supported", "evidence", "verbatim"):
            self.assertNotIn(hidden, json.dumps(payload(req2)))
        # Change arm + IDs + exclusion labels; neither blinded request nor ID changes.
        row, ref = answer("new-id"), reference("new-id")
        row["metadata"]["submission_id"] = "other"
        ref["nuggets"][0], ref["excluded_nuggets"][0] = ref["excluded_nuggets"][0], ref["nuggets"][0]
        write(self.answers, [row])
        write(self.gold, [ref])
        self.out = self.root / "other"
        self.assertEqual(self.freeze(), req2)
        self.assertEqual(requests(self.out, 1)[0], req)

    def test_precisions_and_recall(self):
        result = self.score(self.freeze())
        row = result["per_question"][0]
        self.assertEqual(row["counts"], dict(raw_output=8, output=7, matched=2, reference=3, covered=1,
                                             unsupported=1, duplicates=1, neutralized=1, tp=1, fp=0, fn=0))
        self.assertEqual(row["covered_by"], {"private-f": [1, 3]})
        self.assertEqual(row["neutral"], [5])  # never neutralize the unsupported excluded kite
        self.assertEqual(row["conflicts_by"], {"private-c": 1})
        for k, v in result["macro"].items():
            self.assertEqual(v, result["pooled"][k])
        self.assertAlmostEqual(result["macro"]["gnp"], 2/7)
        self.assertAlmostEqual(result["macro"]["raw_gnp"], 2/8)
        self.assertAlmostEqual(result["macro"]["gnr"], 1/3)
        self.assertAlmostEqual(result["macro"]["gnf1"], 4/13)
        self.assertAlmostEqual(result["macro"]["raw_gnf1"], 2/7)
        self.assertEqual(result["macro"]["cca_f1"], 1)
        self.assertNotIn("t2qs", result)
        with self.assertRaises(FileExistsError):
            bm.score(self.out, self.two)

    def test_shared_claims_one_precision_vote_and_no_exclusion_overlap(self):
        req = self.freeze()
        match = second(req)
        for t, d in zip(payload(req)["facts"], match["facts"]):
            if t["text"] == PARTIAL:
                d["groups"] = [group(1, 5)]  # exercise reducer with a second group sharing claim 1
        row = self.score(req, match)["per_question"][0]
        self.assertEqual(row["counts"]["matched"], 3)
        self.assertEqual(row["counts"]["covered"], 2)
        self.assertEqual(row["neutral"], [])

    def test_supported_repeat_can_witness_once_not_forgive_original(self):
        judgment = first()
        judgment["claims"][0].update(supported=False, evidence=[])
        row = self.score(self.freeze(judgment))["per_question"][0]
        self.assertEqual(row["covered_by"], {"private-f": [4, 3]})
        self.assertEqual(row["counts"]["unsupported"], 2)
        self.assertEqual(row["counts"]["output"], 7)

    def test_no_conflict_false_alarm(self):
        ref = reference()
        del ref["conflicts"]
        write(self.gold, [ref])
        result = self.score(self.freeze())
        self.assertIsNone(result["macro"]["cca_f1"])
        self.assertIsNone(result["pooled"]["cca_f1"])
        self.assertEqual(result["pooled"]["false_alarms"], 1)
        self.assertEqual(result["false_alarm_questions"], 1)
        self.assertEqual(result["cca_applicable"], 0)

    def test_mixed_cca_strata_and_content_deduplication(self):
        # Two identical blind pass-one inputs, different conflict inventories. No ID-based leaks.
        write(self.gold, [reference(), dict(reference("other"), conflicts=[])])
        write(self.answers, [answer("other"), answer()])
        self.freeze()
        self.assertEqual(len(requests(self.out, 1)), 1)
        batch = requests(self.out, 2)
        self.assertEqual(len(batch), 2)
        result = bm.score(self.out, write(self.two, [response(r, second(r)) for r in reversed(batch)]))
        self.assertEqual(result["macro"]["cca_f1"], 1)
        self.assertEqual(result["pooled"]["cca_f1"], 1)
        self.assertEqual(result["pooled"]["false_alarms"], 1)
        self.assertAlmostEqual(result["pooled"]["all_cca_f1"], 2/3)

    def test_no_event_reuse_or_implicit_match(self):
        ref = reference()
        ref["conflicts"].append(dict(id="other", text="Reports disagree on the bell."))
        write(self.gold, [ref])
        req = self.freeze()
        match = second(req)
        match["conflicts"].append(dict(target=2, event=1, reason="reused"))
        with self.assertRaisesRegex(ValueError, "reused"):
            self.score(req, match)
        for decision in match["conflicts"]:
            decision.update(event=0, reason="not expressed")
        counts = self.score(req, match)["counts"]
        self.assertEqual((counts["tp"], counts["fp"], counts["fn"]), (0, 1, 2))

    def test_uncited_and_no_scorable_claims(self):
        row = answer()
        row["sentences"][0]["sentence1"]["supported_citations"] = []
        write(self.answers, [row])
        req = self.prepare()
        with self.assertRaisesRegex(ValueError, "own linked excerpt"):
            bm.freeze(self.out, write(self.one, [response(req, first())]))
        # A nonempty nonfactual answer is not a missing ballot. It must be accounted for.
        self.out = self.root / "heading"
        row.update(sentences=[{"sentence1": dict(text="In summary:", supported_citations=[])}],
                   response_str="In summary:", references=[])
        write(self.answers, [row])
        req = self.prepare()
        j = dict(claims=[], events=[], nonclaims=[dict(sentence=1, reason="heading")])
        bm.freeze(self.out, write(self.one, [response(req, j)]))
        req2, = requests(self.out, 2)
        match = second(req2)
        for decision in match["facts"]:
            decision.update(groups=[], reason="absent")
        match["conflicts"][0].update(event=0, reason="absent")
        result = self.score(req2, match)
        self.assertEqual(result["counts"]["raw_output"], 0)
        self.assertEqual(result["pooled"]["gnf1"], 0)

    def test_missing_empty_fallback_macro_pooled_and_signed_cli(self):
        gold = [dict(qid="missing", question=Q, nuggets=[dict(id=1, text=FULL)]), reference(),
                dict(qid="empty", question=Q, nuggets=[dict(id=2, text=FULL)], conflicts=[dict(id=1, text=KITE)])]
        write(self.gold, gold)
        write(self.answers, [export.empty_row("empty", Q, "a", "b"), answer()])
        base = self.root / "base"
        empty = write(self.root / "blank", [])

        def cli(*args):
            with redirect_stdout(io.StringIO()) as buf:
                bm.main(list(map(str, args)))
            return json.loads(buf.getvalue())

        self.assertEqual(cli("prepare", empty, self.gold, base, "--judge", "fictional")["n_requests"], 0)
        cli("freeze", base, empty)
        cli("score", base, empty)
        cli("prepare", self.answers, self.gold, self.out, "--judge", "fictional", "--fallback-qid", "private-Q")
        req, = requests(self.out, 1)
        cli("freeze", self.out, write(self.one, [response(req, first())]))
        req2, = requests(self.out, 2)
        cli("score", self.out, write(self.two, [response(req2, second(req2))]))
        result = json.loads((self.out / "score.json").read_text())
        self.assertEqual([r["status"] for r in result["per_question"]], ["missing", "answered", "empty"])
        self.assertEqual(result["fallback"], 1)
        self.assertEqual(result["macro"]["cca_f1"], .5)
        self.assertAlmostEqual(result["pooled"]["cca_f1"], 2/3)
        self.assertAlmostEqual(result["macro"]["gnf1"], 4/39)
        self.assertAlmostEqual(result["pooled"]["gnr"], 1/5)
        self.assertAlmostEqual(result["pooled"]["gnp"], 2/7)
        paired = cli("compare", base, self.out)
        self.assertEqual([p["qid"] for p in paired["per_question"]], [g["qid"] for g in gold])
        self.assertAlmostEqual(paired["macro"]["gnf1"], 4/39)
        self.assertAlmostEqual(bm.compare(self.out, base)["pooled"]["gnr"], -1/5)

    def test_reject_invalid_sources(self):
        for field, value in (("sentences", []), ("references", []), ("references", answer()["references"] * 2)):
            row = answer()
            row[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                bm.prepare(write(self.answers, [row]), self.gold, self.out, judge="fixture")
        for rows in ([answer(), answer()], [answer("unknown")]):
            with self.assertRaises(ValueError):
                bm.prepare(write(self.answers, rows), self.gold, self.out, judge="fixture")
        for refs in ([reference(), reference()], [dict(reference(), nuggets=[])],
                     [dict(reference(), excluded_nuggets=[dict(id="other", text=FULL)])]):
            with self.assertRaises(ValueError):
                bm.prepare(write(self.answers, [answer()]), write(self.gold, refs), self.out, judge="fixture")
        self.assertFalse(self.out.exists())

    def test_bad_first_pass_no_release(self):
        req = self.prepare()
        j = first()
        for edit in (lambda x: x["nonclaims"].clear(), lambda x: x["claims"][1].update(sentence=True),
                     lambda x: x["claims"][0].update(quote="invented"), lambda x: x.update(unsolicited=True),
                     lambda x: x["claims"][3].update(duplicate_of=0), lambda x: x["events"][0].update(claims=[]),
                     lambda x: x["claims"][0].update(evidence=[dict(ref=2, quote=EXCERPTS[1])]),
                     lambda x: x["claims"][0].update(evidence=[dict(ref=1, quote="invented")]),
                     lambda x: x["claims"][0].update(supported=False)):
            bad = deepcopy(j)
            edit(bad)
            with self.assertRaises(ValueError):
                bm.freeze(self.out, write(self.one, [response(req, bad)]))
        for rows in ([], [response(req, j)] * 2, [dict(request_id="stale", judgment=j)]):
            with self.assertRaises(ValueError):
                bm.freeze(self.out, write(self.one, rows))
        self.assertFalse((self.out / "pass2.requests.jsonl").exists())

    def test_bad_second_pass_no_score(self):
        req = self.freeze()
        for groups in ([group(4)], [group(0)], [group(1, 1)], [group(1), group(1, 3)],
                       [dict(group(1), same_study=False)], [dict(group(1), all_qualifiers=False)],
                       [dict(group(1), minimal=False)], [group(True)]):
            bad = second(req)
            bad["facts"][0]["groups"] = groups
            with self.assertRaises(ValueError):
                self.score(req, bad)
        for edit in (lambda x: x["facts"].reverse(), lambda x: x["conflicts"].clear(),
                     lambda x: x["conflicts"][0].update(event=99)):
            bad = second(req)
            edit(bad)
            with self.assertRaises(ValueError):
                self.score(req, bad)
        with self.assertRaises(ValueError):
            bm.score(self.out, write(self.two, []))
        self.assertFalse((self.out / "score.json").exists())

    def test_foreign_or_modified_lock(self):
        req = self.freeze()
        path = self.out / "freeze.json"
        path.write_text(path.read_text().replace("verbatim", "changed"))
        with self.assertRaisesRegex(ValueError, "modified"):
            self.score(req)
        self.assertFalse((self.out / "score.json").exists())

    def test_compare_rejects_drift(self):
        self.score(self.freeze())
        base = self.out
        for name in ("judge", "gold"):
            self.out = self.root / name
            if name == "gold":
                write(self.gold, [dict(reference(), note="changed")])
            bm.prepare(write(self.answers, []), self.gold, self.out, judge="new" if name == "judge" else "fictional")
            bm.freeze(self.out, self.answers)
            bm.score(self.out, self.answers)
            with self.assertRaisesRegex(ValueError, "mismatch"):
                bm.compare(base, self.out)
        (base / "pass1.requests.jsonl").write_text("")
        with self.assertRaisesRegex(ValueError, "changed pass"):
            bm.compare(base, base)

    def test_two_mocked_wire_calls(self):
        calls = []

        def mock(body):
            calls.append(body)
            self.assertEqual(set(body), {"model", "messages", "response_format"})
            self.assertTrue(body["response_format"]["json_schema"]["strict"])
            judgment = first() if len(calls) == 1 else second(body)
            return dict(choices=[dict(finish_reason="stop", message=dict(content=json.dumps(judgment)))])

        one = bm.respond(self.prepare(), "qwen-fixture", mock)
        bm.freeze(self.out, write(self.one, [one]))
        req, = requests(self.out, 2)
        two = bm.respond(req, "gpt-oss-fixture", mock)
        self.assertEqual(bm.score(self.out, write(self.two, [two]))["n"], 1)
        self.assertEqual(len(calls), 2)
        for finish, content in (("length", "{}"), ("stop", '{"facts":[],"facts":[],"conflicts":[]}'),
                                ("stop", "not JSON"), ("stop", "{}")):
            with self.assertRaises(ValueError):
                bm.respond(req, "mock", lambda _: dict(choices=[dict(finish_reason=finish, message=dict(content=content))]))


if __name__ == "__main__":
    unittest.main()
