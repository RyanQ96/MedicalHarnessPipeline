"""Offline P6 view tests with synthetic responses, exports and decoded judgments."""
import re
import unittest

from scripts.p5_metrics import _score_arm
from scripts.p5m_packets import _project
from scripts.p6_readers import _extract
from scripts.p6_view import case_html


def arm(raw, kept):
    def export(text):
        return dict(rendered=dict(response_str=text, metadata="PRIVATE"))
    return dict(raw=raw, post=[raw[i-1] for i in kept], kept=kept, final_indices=kept,
                flags=[[] for _ in raw], status="global_checked", local="PRIVATE", whole="PRIVATE",
                raw_export=export("Raw <export>." if raw else ""),
                post_export=export("Verified & rendered." if kept else ""))


def record():
    a = dict(text="Outcome <script>.", source_ids=["S9", "S3"])
    b = dict(text="Second finding.", source_ids=["S9"])
    sources = {s: dict(record_id=f"PMID {n}", year=2020, title="Study & report",
                       section="Abstract", text=f"Quote <{n}>.") for s, n in [("S3", 1), ("S9", 2)]}
    payload = dict(question="Q & <img>?", sources=sources, selected=["F1", "F2"],
                   findings=[dict(id="F1", **a), dict(id="F2", **b)])
    arms = dict(R=arm([a, b], [1]), A=arm([], []), B=arm([b], [1]), C=arm([a, b], [2]))
    c = dict(state="patch_removed", raw=[a, b], delivered=[b], export=arms["B"]["post_export"],
             fallback=True, review="PRIVATE", recheck="PRIVATE")
    return dict(input=payload, result=dict(arms=arms, correction=c, events=["PRIVATE"]))


def ballots(rec):
    votes, scores = {}, {}
    for label, answer in _extract(rec["input"], rec["result"])["arms"].items():
        indices = list(range(1, len(answer["sentences"]) + 1))
        first = [dict(answer_id="PRIVATE", direct=2, coverage=1, order=1, concise=1,
                      reference=2, relation="na", rank=1, why="PRIVATE",
                      sentences=[dict(support="full" if i == 1 else "partial", misbound=k == 1,
                                      overreach=k == 2, why=f"Reader {k} saw R1 & <why>.")
                                 for i in indices]) for k in (1, 2)]
        second = [[dict(target_id=f"t{n}", why="A <reason>.", groups=(
            [indices] if n == 1 and indices else None if n == 2 and indices else []))
                   for n in range(1, 5)] for _ in range(2)]
        votes[label] = dict(first=first, second=second, visible=_project(answer)[0])
        scores[label] = _score_arm(votes[label])
    return votes, scores


class CaseView(unittest.TestCase):
    def test_complete_accessible_versions(self):
        rec = record()
        votes, scores = ballots(rec)
        html = case_html(2, rec, votes, scores)
        for label in votes:
            self.assertIn(f"<summary>{label} · ", html)
        self.assertEqual(html.count("<h4>Exported response</h4>"), 8)
        self.assertIn("Raw &lt;export&gt;.", html)
        self.assertIn("Verified &amp; rendered.", html)
        self.assertIn("Empty response.", html)
        self.assertLess(html.index("Quote &lt;2&gt;."), html.index("Quote &lt;1&gt;."))
        self.assertIn("PMID 2", html)
        self.assertIn("misattribution", html)
        self.assertIn("overreach", html)
        self.assertIn("partial support", html)
        self.assertIn("restored B_post", html)
        self.assertIn("S2 · Removed at local check", html)
        self.assertIn("Abstained", html)
        self.assertIn("Reader 2 saw excerpt 1 &amp; &lt;why&gt;.", html)
        self.assertIn('<a href="#p6-q2-R-s1">S1</a> + <a href="#p6-q2-R-s2">S2</a>', html)
        ids = re.findall(r' id="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(set(re.findall(r'href="#([^"]+)"', html)) <= set(ids))
        for hidden in ("<img>", "<script>", "<reason>", "PRIVATE", "S9", "R1", "F1"):
            self.assertNotIn(hidden, html)

    def test_no_revision_is_not_a_reversion(self):
        rec = record()
        del rec["result"]["arms"]["C"]
        correction = rec["result"]["correction"]
        correction.update(raw=correction["delivered"], state="keep", fallback=False)
        html = case_html(1, rec, *ballots(rec))
        self.assertIn("no separate revision", html)
        self.assertNotIn("restored B_post", html)

    def test_disallow_cross_question_votes(self):
        rec = record()
        votes, scores = ballots(rec)
        votes["B"]["visible"] = "wrong"
        with self.assertRaisesRegex(ValueError, "Ballot"):
            case_html(1, rec, votes, scores)

    def test_invalid_group_cannot_create_a_link(self):
        rec = record()
        votes, scores = ballots(rec)
        votes["B"]["second"][0][0]["groups"] = [['1" onclick="window.close()']]
        with self.assertRaisesRegex(ValueError, "target links"):
            case_html(1, rec, votes, scores)
