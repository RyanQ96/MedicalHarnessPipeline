"""Offline report contract. Stub the data modules before loading the renderer."""

from html.parser import HTMLParser
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch


TRAP = """</summary></details></script><script>bad()</script><img src=x onerror="bad()"> ' & &amp; <2"""
ARMS = ("B_qwen_off", "B_qwen_on", "B_gpt_low", "E_qwen_off", "E_qwen_on", "E_gpt_low")


def synthetic_report():
    # No real reader, audit or run code is imported, even during test discovery.
    paper = MagicMock()
    paper.__truediv__.return_value.read_text.return_value = "Headline\nFinding " + TRAP
    blind = SimpleNamespace(PAPER=paper, qhash=lambda q: q)
    modules = {
        "scripts": SimpleNamespace(p5_blind=blind),
        "scripts.p5m_finish": SimpleNamespace(MASK=Path("."), audit=None),
        "scripts.p5m_run": SimpleNamespace(RUN=None, source=None, SETTINGS=("qwen_off", "qwen_on", "gpt_low"),
                                           BUNDLES=("B", "E")),
        "scripts.p5_metrics": SimpleNamespace(evaluate=None),
    }
    path = Path(__file__).resolve().parents[1] / "scripts/p5m_report.py"
    spec = spec_from_file_location("synthetic_report", path)
    render = module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(render)
    answer = {
        "sentences": [{"text": "First " + TRAP, "source_ids": ["b", "a"]},
                      {"text": "Second", "source_ids": ["c"]}],
        "sources": {k: dict(record_id="PMID-" + k, title="Title " + k + TRAP,
                            text="Evidence " + k + TRAP, year=2020) for k in "abc"},
    }
    votes = dict(first=[], second=[])
    for reader in ("one", "two"):
        votes["first"].append(dict(
            rank=1, direct=1, coverage=2, order=2, reference=2, concise=2, relation="valid",
            why="Whole " + reader + TRAP,
            sentences=[dict(support="full", misbound=False, overreach=False, why="First " + reader + TRAP),
                       dict(support="partial", misbound=reader == "one", overreach=reader == "two",
                            why="Second " + reader + TRAP)]))
        votes["second"].append([dict(groups=g, why=f"Fact {n} {reader}" + TRAP)
                                for n, g in enumerate(([[1]], [[1, 2], [2]], [], None), 1)])
    score = dict(stats={"grounded": 1}, grounded=["t1"], credited=["t1", "t2"])
    labels = [a + stage for a in ARMS for stage in ("", "_post")]
    questions = [f"Question {n} " + TRAP for n in range(1, 4)]
    items = [dict(question=q, arms=dict.fromkeys(labels, answer)) for q in questions]
    blind.targets = lambda: {q: [f"Target {j} " + TRAP for j in range(1, 5)] for q in questions}
    render.checked = lambda: (items, {}, {q: dict.fromkeys(labels, votes) for q in questions},
                              {q: dict.fromkeys(labels, score) for q in questions}, {})
    render.failure = lambda *args: ""
    render.summaries = render.resources = render.comparisons = lambda _: ""
    return render.report()


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.articles, self.tags, self.details, self.text, self.script = [], [], [], [], []
        self.links, self.ids = [], set()
        self.in_script = self.in_detail = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append(tag)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "a":
            self.links.append(attrs["href"])
        elif tag == "article":
            self.articles.append(dict(dataset=dict(q=attrs["data-q"], a=attrs["data-a"]),
                                      hidden="hidden" in attrs))
        elif tag == "details":
            self.in_detail = True
            self.details.append([])
        elif tag == "script":
            self.in_script = True

    def handle_endtag(self, tag):
        if tag == "details":
            self.in_detail = False
        elif tag == "script":
            self.in_script = False

    def handle_data(self, text):
        self.text.append(text)
        if self.in_detail:
            self.details[-1].append(text)
        if self.in_script:
            self.script.append(text)


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = Page()
        cls.page.feed(synthetic_report())
        cls.page.close()

    def test_body_escaped_once_and_internal_navigation(self):
        self.assertEqual(self.page.tags.count("script"), 1)
        self.assertNotIn("img", self.page.tags)
        self.assertNotIn("bad()", "".join(self.page.script))
        decoded = "".join(self.page.text)
        for prefix in ("Finding ", "Question 1 ", "Whole one", "Whole two", "Title a", "Evidence a"):
            self.assertIn(prefix + TRAP, decoded)
        self.assertIn("#example", self.page.links)
        self.assertTrue(all(x.startswith("#") and x[1:] in self.page.ids for x in self.page.links))

    def test_sentence_link_order_scope_and_independent_reasons(self):
        self.assertEqual(len(self.page.details), 36 * 6)
        first, second = ("".join(d) for d in self.page.details[:2])
        self.assertIn("S1 · full / full · First " + TRAP, first)
        self.assertIn("S2 · partial / partial · Second", second)
        self.assertLess(first.index("PMID-b"), first.index("PMID-a"))
        for k in "ab":
            self.assertIn("Evidence " + k + TRAP, first)
            self.assertNotIn("PMID-" + k, second)
        self.assertNotIn("PMID-c", first)
        self.assertIn("Evidence c" + TRAP, second)
        for reader in ("one", "two"):
            self.assertIn("First " + reader + TRAP, first)
            self.assertIn("Second " + reader + TRAP, second)
        self.assertIn("R1 · partial · misbound", second)
        self.assertIn("R2 · partial · overreach", second)

    def test_target_groups_and_abstentions(self):
        for n, pattern in enumerate(("S1", "S1+S2 or S2", "Missing", "Abstain"), 1):
            row = "".join(self.page.details[n + 1])
            self.assertIn(f"Target {n} " + TRAP, row)
            for j, reader in enumerate(("one", "two"), 1):
                self.assertIn(f"R{j} · {pattern}", row)
                self.assertIn(f"Fact {n} {reader}" + TRAP, row)

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_switches_show_exactly_one_matching_article(self):
        # Only the synthetic document's fixed script runs. No browser or packages.
        script = """const inputs = {q:{value:'1'}, a:{value:'B_qwen_off'}, stage:{value:''}};
for (const el of Object.values(inputs)) el.addEventListener = (type, fn) => {el[type] = fn};
const document = {getElementById:id=>inputs[id], querySelectorAll:q=>q==='article'?rows:[]};
function check(){
  const shown=rows.filter(r=>!r.hidden);
  if(shown.length!==1 || shown[0].dataset.q!==inputs.q.value ||
     shown[0].dataset.a!==inputs.a.value+inputs.stage.value) throw Error('wrong answer');
}
""" + "".join(self.page.script) + """
check();
for (const q of ['1','2','3']) for (const a of arms) for (const stage of ['','_post']) {
  for (const [id,value] of Object.entries({q,a,stage})) {
    inputs[id].value=value; inputs[id].change(); check();
  }
}"""
        data = f"const rows={json.dumps(self.page.articles)}, arms={json.dumps(ARMS)};\n"
        subprocess.run([shutil.which("node"), "-"], input=data + script, timeout=5, text=True,
                       env={}, check=True)
