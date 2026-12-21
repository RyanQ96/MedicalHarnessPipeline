"""S1 invented exports + simulated, signed two-phase histories only. Never stage readers."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from medharness import benchmark_metrics as bm
from scripts import b1_stress as stress


def request_data(request):
    return json.loads(request["messages"][1]["content"])


def first_vote(q, data, truth, defect):
    claims = []
    for sid, sentence in enumerate(data["sentences"], 1):
        contents = [sentence["text"]]
        if q.startswith("D."):
            contents = sentence["text"].split(" and ")
            if q != "D.omit":
                contents[1] = "On mint sand, " + contents[1]
        for pos, claim in enumerate(contents):
            status = truth[q]["support"][sid-1]
            supported = status is None or pos < status[0]
            if defect and sid == 1:
                if q == "A.omit_y":
                    claim = "In the Pavo race, Sira finished 4 ticks earlier than Movo."
                if q == "B.omit_x":
                    supported = False
                if q == "C.wrong":
                    supported = True
                if q == "D.full" and pos == 0:
                    supported = False
            evidence = [dict(ref=sid, quote=data["excerpts"][sid-1]["text"])] if supported else []
            claims.append(dict(id=len(claims)+1, sentence=sid, text=claim, quote=sentence["text"], duplicate_of=0,
                               supported=supported, evidence=evidence, reason="simulated adjudication"))
    events = []
    if defect and q == "A.wrong":
        events.append(dict(id=1, sentence=1, text="invented disagreement", quote=claims[0]["quote"],
                           duplicate_of=0, claims=[1]))
    return dict(claims=claims, events=events, nonclaims=[])


def second_vote(q, case, truth, defect):
    semantic = truth[q]["semantic"]
    if defect and q == "A.omit_y":
        semantic = ["f"]
    if defect and q == "B.full":
        semantic = []
    decisions = []
    for i, fact in enumerate(case["facts"], 1):
        key = fact["id"]
        groups = []
        if key in semantic:
            ids = {"nef": [2], "ab": [1, 2], "b": [2], "c": [3] if q.startswith("E.full") else [1]}.get(key, [1])
            groups.append(dict(claims=ids, same_study=True, all_qualifiers=True, minimal=True))
        decisions.append(dict(target=i, groups=groups, reason="simulated decision"))
    return dict(facts=decisions, conflicts=[])


def simulate(home, *, defect=False, reuse=False, room=None):
    """Mimic admin lock layout without reading any prior votes, docs or actual rooms."""
    arm = home / "arm"
    _, _, truth = stress.board()
    manifest = bm._read_lock(arm / "manifest.json")
    for phase in (1, 2):
        parent, requests = bm._load(arm, phase)
        ballots = {}
        for case in manifest["cases"]:
            q = case["qid"]
            rid = case["pass1"] if phase == 1 else parent["pass2"][q]
            vote = (first_vote(q, request_data(requests[rid]), truth, defect) if phase == 1
                    else second_vote(q, case, truth, defect))
            assert ballots.setdefault(rid, vote) == vote
        body = b"".join((bm._json(dict(request_id=r, judgment=ballots[r])) + "\n").encode() for r in requests)
        path = arm / f"votes{phase}.jsonl"
        bm._publish(path, body)
        batch = dict(path=f"{room or home.name}-private-{phase}", ids=sorted(requests),
                     requests=bm._sha((arm / f"pass{phase}.requests.jsonl").read_bytes()))
        lock = bm._seal(home / f"phase{phase}.lock", dict(arms=["arm"], phase=phase,
                        locks={"arm": parent["sha256"]}, tracks={"arm": list(requests)},
                        rooms=[batch], gold=manifest["gold_sha256"], helper=stress.HELPER,
                        clarification=stress.RUBRIC, reuse="foreign" if reuse else None))
        bm._seal(home / f"votes{phase}.lock", dict(roster=lock["sha256"], arms=["arm"],
                 ballots=[bm._sha(body)], grouped={"arm": bm._sha(body)}))
        result = (bm.freeze if phase == 1 else bm.score)(arm, path)
    return result["sha256"]


class StressTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "synthetic"
        self.prepared = stress.prepare(self.root)

    def votes(self, **kwargs):
        return [simulate(self.root / "r1"), simulate(self.root / "r2", **kwargs)]

    def test_blind_requests_and_minimal_pairs(self):
        self.assertEqual((self.prepared["rows"], self.prepared["pass1"]), (24, 21))
        with self.assertRaises(FileExistsError):
            stress.prepare(self.root)
        a, reqs = bm._load(self.root / "r1/arm", 1)
        self.assertEqual((a, reqs), bm._load(self.root / "r2/arm", 1))
        self.assertEqual(a["judge"], "B1-file-blind-v1.1")
        self.assertEqual(a["protocol"], stress.PROTOCOL)
        ids = {c["qid"]: c["pass1"] for c in a["cases"]}
        data = {q: request_data(reqs[rid]) for q, rid in ids.items()}
        for d in data.values():
            self.assertEqual(set(d), {"question", "sentences", "excerpts"})
        for k in "AB":
            x, y = data[k + ".omit_x"], data[k + ".omit_y"]
            self.assertEqual(x["question"], y["question"])
            for field in ("sentences", "excerpts"):
                self.assertEqual(x[field][0], y[field][0])
                self.assertNotEqual(x[field][1], y[field][1])
            self.assertNotEqual(ids[k + ".omit_x"], ids[k + ".omit_y"])
        for q in ("full", "a", "c"):
            self.assertEqual(ids[f"E.{q}.compound"], ids[f"E.{q}.split"])
        answers, _, _ = stress.board()
        pub = next(r for r in answers if r["metadata"]["info_need_id"] == "Y.pub_only")
        self.assertIn("2081", pub["response_str"].split("\nReferences\n")[1])
        self.assertNotIn("2081", str(data["Y.pub_only"]["excerpts"]))
        self.assertIn("2081", str(data["Y.pub_linked"]["excerpts"]))
        self.assertEqual(data["Y.pub_only"]["sentences"], data["Y.pub_linked"]["sentences"])

    def test_locked_control_and_both_packaging_directions(self):
        pins = self.votes()
        self.assertEqual(pins[0], pins[1])  # identical results are allowed, shared rooms are not
        report = stress.report(self.root, pins)
        self.assertEqual(len(report["repeat"]), 24)
        for panel in report["repetitions"].values():
            self.assertFalse(any(panel["totals"].values()))
            self.assertEqual(panel["unique_pass1"], dict(requests=21, unresolved_sentences=6,
                             expected_positive=21, expected_negative=6, excess_positive=0, missing_positive=0, false_events=0))
            self.assertEqual(panel["target_opportunities"], dict(semantic=dict(positive=18, negative=18),
                             covered=dict(positive=16, negative=20)))
            self.assertEqual(len(panel["monotonicity"]), 12)
            for contrast in panel["monotonicity"]:
                self.assertEqual(contrast["gnr"]["outcome"], "gain")
                self.assertEqual(contrast["gnf1"]["outcome"], "gain")
            table = panel["split_minus_compound"]
            self.assertEqual(table["full"]["gnf1"]["observed"], 0)
            self.assertAlmostEqual(table["a"]["gnf1"]["observed"], .5)
            self.assertAlmostEqual(table["c"]["gnf1"]["observed"], -1/6)
            self.assertAlmostEqual(panel["a_minus_c"]["compound"]["observed"], -2/3)
            self.assertEqual(panel["a_minus_c"]["split"]["observed"], 0)
            for q in ("Y.pub_only", "C.wrong"):
                self.assertEqual(panel["rows"][q]["observed"]["semantic"], ["f"])
                self.assertEqual(panel["rows"][q]["observed"]["covered"], [])

    def test_stages_and_defects_not_netted_or_selected(self):
        result = stress.report(self.root, self.votes(defect=True))
        earlier, later = result["repetitions"].values()
        self.assertFalse(any(earlier["totals"].values()))
        self.assertEqual(later["totals"]["semantic_extra"], 1)
        self.assertEqual(later["totals"]["semantic_missed"], 1)
        self.assertEqual(later["totals"]["covered_extra"], 2)
        self.assertEqual(later["totals"]["covered_missed"], 2)
        self.assertEqual(later["totals"]["excess_positive"], 1)
        self.assertEqual(later["totals"]["missing_positive"], 1)
        self.assertEqual(later["totals"]["false_events"], 1)
        self.assertEqual(later["rows"]["A.omit_y"]["defects"]["omitted_marker_in_claim"], [1])
        self.assertTrue(later["neighbors"]["A"]["grounded_flip"])
        self.assertTrue(later["neighbors"]["B"]["support_changed"])
        self.assertFalse(later["neighbors"]["B"]["semantic_flip"])
        self.assertTrue(result["repeat"]["A.omit_y"]["markers_changed"])
        self.assertEqual(later["rows"]["B.omit_x"]["defects"]["missing_positive"], 0)
        self.assertTrue(any(c["gnf1"]["outcome"] == "tie" for c in later["monotonicity"]))

    def test_missing_wrong_or_drifted_results(self):
        with self.assertRaises(ValueError):
            stress.report(self.root, ["missing"])
        with self.assertRaises(ValueError):
            stress.report(self.root, ["a", "b"])
        pins = self.votes()
        with self.assertRaisesRegex(ValueError, "wrong score"):
            stress.report(self.root, [pins[0], "wrong"])
        path = self.root / "r2/arm/votes1.jsonl"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "judgment drift"):
            stress.report(self.root, pins)

    def test_no_reuse(self):
        with self.assertRaisesRegex(ValueError, "reused"):
            stress.report(self.root, self.votes(reuse=True))

    def test_distinct_rooms(self):
        with self.assertRaisesRegex(ValueError, "shared room"):
            stress.report(self.root, self.votes(room="r1"))


if __name__ == "__main__":
    unittest.main()
