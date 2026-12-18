"""Offline notebook checks on synthetic questions and policy decisions."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts import w13_page


def fixture():
    q = dict(id="SAMPLE_01", kind="clinical_open", papers=2, question="A or B?", targets=["One", "Two"],
             contrast_reason="Opposing findings.", conflicts=[dict(left="n1", right="n2", text="Mixed results.")],
             arms={})
    totals = {}
    for arm in "ABVCDE":
        agent = arm in "CDE"
        actions = [
            dict(stage="policy_decision", round=1, action="SEARCH", target={"topic": "A < B"},
                 reason="Check <missing> evidence."),
            dict(stage="policy_edit", round=1, accepted=False, reason="No reliable source."),
        ] if agent else []
        q["arms"][arm] = dict(
            actions=actions, votes=[2, 2 if agent else 1], supported=1, total=1, overreach=0, calls=3,
            tokens=1500 if agent else 1000, answer=[dict(text=f"Answer {arm}.", refs=["s1", "s2"])],
            refs={"s1": dict(title="X", excerpt="Quote < 1.", url="javascript:alert(0)"),
                  "s2": dict(title="Y", excerpt="Quote 2.", url="https://pubmed.ncbi.nlm.nih.gov/123/")},
            relation="hit", readers={r: dict(label="hit", why=f"Reason {r}.") for r in "ab"})
        totals[arm] = dict(hits=2 if agent else 1, split=0 if agent else 1, tp=1, fp=0, fn=0, calls=3,
                           tokens=1500 if agent else 1000, supported=1, sentences=1, overreach=0)
    pair = dict(net=1, gained=1, lost=0, wtl=[1, 0, 0], leave_one_out=[0, 0], p=1.0)
    group = dict(n=1, hits={a: t["hits"] for a, t in totals.items()}, difference=pair)
    return dict(questions=[q], totals=totals, pairs={"D-V": pair}, strata={"clinical_open": group},
                prompts=[dict(name="Agent prompt", text="First line\n</script><img src=x>")], notes=["In report."])


class NotebookTest(unittest.TestCase):
    def test_cli_offline_and_safe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "w13.json").write_text(json.dumps(fixture()))
            page_path = root / "MedHarness-W13.html"
            w13_page.main([str(root)])
            page = page_path.read_text()
            self.assertIn("In report.", page)
            (root / "notes.json").write_text(json.dumps(["Review A & B."]))
            w13_page.main([str(root)])
            updated = page_path.read_text()
            self.assertNotIn("In report.", updated)
            self.assertIn("Review A &amp; B.", updated)
        for forbidden in ("<script src", "javascript:", "<img", "<missing>"):
            self.assertNotIn(forbidden, page)
        for text in ("Agent prompt", "First line\n&lt;/script&gt;", "Check &lt;missing&gt; evidence.",
                     "A &lt; B", "Round 1 · SEARCH", "Edit rejected", "No reliable source.", "Quote &lt; 1.",
                     'href="https://pubmed.ncbi.nlm.nih.gov/123/"', "Reason a.", "Reason b.", "Mixed results.",
                     "1,500", "1.50×", "D-V", "1/2", "2/2", "100.0%", "1.000", "clinical open",
                     'value="D" aria-pressed="true"'):
            self.assertIn(text, page)
        for arm in "ABVCDE":
            self.assertIn(f'data-answer="{arm}"', page)
            self.assertIn(f"Answer {arm}.", page)

    def test_stopped_policy_and_empty_answer(self):
        report = fixture()
        panel = report["questions"][0]["arms"]["D"]
        panel.update(answer=[], total=0, supported=0, actions=[
            dict(stage="policy_decision", action="STOP", round=1, reason="No changes.", target=None)])
        report["totals"]["D"].update(sentences=0, supported=0, tp=0)
        report["totals"]["V"]["tokens"] = 0
        page = w13_page.render(report)
        for text in ("No answer sentences.", "No policy actions recorded.", "Round 1 · STOP", "No changes.", "—"):
            self.assertIn(text, page)
        self.assertNotIn("None", page)

    def test_counts_per_cumulative_path(self):
        report = fixture()
        events = report["questions"][0]["arms"]["E"]["actions"]
        events.extend([dict(stage="policy_decision", action="SEARCH", round=2, reason="Look again."),
                       dict(stage="policy_edit", round=2, accepted=True)])
        page = w13_page.render(report)
        self.assertIn("Round 2 · Edit accepted", page)
        for label, counts in [("SEARCH", "000112"), ("Edits accepted", "000001"), ("Edits rejected", "000111")]:
            row = f'<th scope="row">{label}</th>' + "".join(f"<td>{n}</td>" for n in counts)
            self.assertIn(row, page)

    def test_reject_incomplete_matrix(self):
        report = fixture()
        report["questions"][0]["arms"]["C"]["votes"].pop()
        with self.assertRaises(ValueError):
            w13_page.render(report)
