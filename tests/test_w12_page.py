"""Exercise the offline W12 notebook using a small synthetic report."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts import w12_page


def fixture():
    question = dict(id="EXAMPLE_01", question="Study A or B?", kind="clinical_open", papers=2,
                    targets=["One", "Two"], contrast_reason="Distinct outcomes.",
                    conflicts=[dict(text="Mixed evidence.", left="n1", right="n2")], arms={})
    totals = {}
    for arm in "ARFTG":
        question["arms"][arm] = dict(
            votes=[2, 1], supported=1, total=1, tokens=1234, relation="hit",
            answer=[dict(text=f"Result {arm}.", refs=["s1", "s2"])],
            refs=dict(s1=dict(title="Report X", excerpt="One < two.", url="javascript:alert(0)"),
                      s2=dict(title="Report Y", excerpt="Study excerpt.", url="https://pubmed.ncbi.nlm.nih.gov/123/")),
            readers={r: dict(label="hit", why=f"Reason {r}.") for r in "ab"})
        totals[arm] = dict(hits=1, split=1, supported=1, sentences=1, tokens=1234,
                           tp=1, fp=0, fn=0, overreach=0, old_ref=1, window_ref=1 if arm == "A" else 2, calls=4)
    pair = dict(net=0, gained=0, lost=0, p=1, wtl=[0, 1, 0], leave_one_out=[0, 0])
    group = dict(n=1, hits={a: 1 for a in "ARFTG"}, difference=pair)
    summary = dict(totals=totals, pairs={"G-A": pair}, strata={"clinical_open": group},
                   rows=[dict(qid=question["id"])])
    return dict(questions=[question]), summary


class NotebookTest(unittest.TestCase):
    def test_cli(self):
        report, summary = fixture()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            notes = ["A & B </script><img src=x>"]
            for name, obj in [("w12", report), ("summary", summary), ("notes", notes)]:
                (root / f"{name}.json").write_text(json.dumps(obj))
            w12_page.main([str(root)])
            page = (root / "MedHarness-W12.html").read_text()
        self.assertNotIn("<script src", page)
        self.assertNotIn("javascript:", page)
        self.assertNotIn("<img", page)
        for text in ("A &amp; B &lt;/script&gt;", "One &lt; two.", "Reason a.", "Reason b.", "W11 prior 8",
                     "1,234", "1.000", "2 / 2", "1/2", "2/2", "G-A", "clinical open", "Mixed evidence.",
                     'href="https://pubmed.ncbi.nlm.nih.gov/123/"'):
            self.assertIn(text, page)
        for arm in "ARFTG":
            self.assertIn(f'data-answer="{arm}"', page)
            self.assertIn(f"Result {arm}.", page)

    def test_joint_f1(self):
        for counts, expected in [((0, 0, 0), "—"), ((0, 0, 2), "0.000"), ((3, 1, 2), "0.667")]:
            self.assertEqual(w12_page.f1(dict(zip(("tp", "fp", "fn"), counts))), expected)

    def test_mismatched_reports(self):
        report, summary = fixture()
        summary["rows"][0]["qid"] = "OTHER"
        with self.assertRaises(ValueError):
            w12_page.render(report, summary, [])
