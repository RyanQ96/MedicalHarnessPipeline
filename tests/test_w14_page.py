"""Offline W14 notebook tests using synthetic drafts, citations and reader votes."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts import w14_page


def fixture():
    q = dict(id="SAMPLE_1", kind="basic_open", papers=2, question="A or B?", targets=["One", "Two"],
             conflicts=[dict(left="n1", right="n2", text="Contrasting outcomes.")],
             contrast_reason="Direction differs.", arms={})
    totals = {}
    for arm in ("A", "B1", "B2", "C1", "C2", "D1", "D2", "E1", "E2"):
        steps = []
        n = 0 if arm == "A" else int(arm[1])
        search = arm[0] in "DE"
        for i in range(1, n + 1):
            stop = search and i == 2
            action = "STOP" if stop else "SEARCH_FACET" if search else "REWRITE"
            steps.append(dict(round=i, action=action, target="A < B" if search and not stop else "",
                              new_docs=int(search and not stop), new_spans=2 * int(search and not stop),
                              hints=arm[0] in "CE" and not stop, prompt=0 if stop else 888,
                              changed=search and not stop, draft=["After search." if search else "Initial <draft>."]))
        calls = 3 + min(n, 1 if search else 2)
        q["arms"][arm] = dict(
            initial=["Initial <draft>."], rounds=steps, votes=[2, 2 if search else 1],
            supported=1, total=1, overreach=0, calls=calls, tokens=calls * 500,
            answer=[dict(text=f"Answer {arm}.", refs=["s1", "s2"], support="full",
                         reason="Citations agree.", cross=True, overreach=False)],
            refs={"s1": dict(title="Study X", excerpt="Quote < 1.", url="javascript:alert(0)"),
                  "s2": dict(title="Study Y", excerpt="Quote 2.", url="https://pubmed.ncbi.nlm.nih.gov/123/")},
            relation="hit", readers={r: dict(label="hit", why=f"Reason {r}.") for r in "ab"})
        totals[arm] = dict(hits=1 + int(search), split=int(not search), tp=1, fp=0, fn=0, calls=calls,
                           tokens=calls * 500, supported=1, sentences=1, overreach=0, empty=0, false_alarms=0,
                           single_supported=0, single_sentences=0, multi_supported=1, multi_sentences=1)
    pairs = {}
    for arm in totals:
        if arm != "A":
            bases = ["A"] + ([arm[0] + "1"] if arm.endswith("2") else [])
            for base in bases:
                d = totals[arm]["hits"] - totals[base]["hits"]
                pairs[f"{arm}-{base}"] = dict(net=d, gained=d, lost=0, wtl=[d, 1-d, 0], p=1.0,
                                             leave_one_out=[0, 0])
    group = dict(n=1, hits={a: t["hits"] for a, t in totals.items()}, difference=pairs["E2-A"])
    return dict(questions=[q], totals=totals, pairs=pairs, strata={"basic_open": group},
                prompts=[dict(name="Writer", text="Line 1\n</script><img src=x>")], notes=["Default note."])


class NotebookTest(unittest.TestCase):
    def test_cli_offline_and_safe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "w14.json").write_text(json.dumps(fixture()))
            w14_page.main([str(root)])
            path = root / "MedHarness-W14.html"
            page = path.read_text()
            self.assertIn("Default note.", page)
            (root / "notes.json").write_text(json.dumps(["A & B <script>"]))
            w14_page.main([str(root)])
            updated = path.read_text()
            self.assertIn("A &amp; B &lt;script&gt;", updated)
            self.assertNotIn("Default note.", updated)

        for forbidden in ("<script src", "javascript:", "<img", "<draft>", "fetch("):
            self.assertNotIn(forbidden, page)
        for text in ("E2 vs A", "1 gained · 0 lost", "1.33×", "1.000", "100.0%", "1/2", "2/2",
                     "basic open", "Reason a.", "Reason b.", "Contrasting outcomes.", "Writer",
                     "Line 1\n&lt;/script&gt;", "Initial &lt;draft&gt;.", "After search.", "A &lt; B",
                     "Round 1 · SEARCH_FACET", "Round 2 · STOP", "Draft unchanged", "Draft changed",
                     "888 prompt tokens", "With memory hints", "Independent review · full", "Citations agree.",
                     "Multiple papers · Cited excerpts (2)", "Quote &lt; 1.", "Quote 2.",
                     'href="https://pubmed.ncbi.nlm.nih.gov/123/"', 'value="E2" aria-pressed="true"'):
            self.assertIn(text, page)
        for arm in fixture()["totals"]:
            self.assertEqual(page.count(f'data-answer="{arm}"'), 1)
            self.assertIn(f"Answer {arm}.", page)

    def test_rounds_count_only_new_decisions(self):
        report = fixture()
        first = '<th scope="row">E1-A</th><td>+1</td><td>1 / 0</td><td>+500</td>'
        second = '<th scope="row">E2-E1</th><td>+0</td><td>0 / 0</td><td>+0</td>'
        rows = w14_page.round_gains(report)
        self.assertIn(first + '<td>1 / 2</td><td>1</td><td>1 / 1</td><td>0</td>', rows)
        self.assertIn(second + '<td>0 / 0</td><td>0</td><td>0 / 0</td><td>1</td>', rows)
        # A path that stopped in round one carries its earlier result forward.
        for arm in ("D1", "D2", "E1", "E2"):
            panel = report["questions"][0]["arms"][arm]
            panel["rounds"] = [dict(round=1, action="STOP", target="", hints=False, changed=False,
                                    prompt=0, new_docs=0, new_spans=0, draft=panel["initial"])]
        self.assertIn(second + '<td>0 / 0</td><td>0</td><td>0 / 0</td><td>0</td>',
                      w14_page.round_gains(report))

    def test_citation_change_does_not_count_as_text_change(self):
        report = fixture()
        panel = report["questions"][0]["arms"]["B1"]
        panel["rounds"][0]["changed"] = True
        self.assertIn("Draft text unchanged", w14_page.history(panel))
        row = w14_page.round_gains(report).split('<th scope="row">B1-A</th>')[1].split("</tr>")[0]
        self.assertIn("<td>0 / 1</td>", row)

    def test_empty_answers_and_zero_denominators(self):
        report = fixture()
        panel = report["questions"][0]["arms"]["A"]
        panel.update(answer=[], initial=[], supported=0, total=0, tokens=0)
        report["totals"]["A"].update(empty=1, sentences=0, supported=0, tp=0, tokens=0)
        page = w14_page.render(report)
        for text in ("Empty draft.", "No answer sentences.", "No extra rounds.", "—"):
            self.assertIn(text, page)

    def test_invalid_inputs(self):
        report = fixture()
        with self.assertRaises(ValueError):
            w14_page.render(report, notes="not a list")
        report["questions"][0]["arms"]["C1"]["votes"].pop()
        with self.assertRaises(ValueError):
            w14_page.render(report)
