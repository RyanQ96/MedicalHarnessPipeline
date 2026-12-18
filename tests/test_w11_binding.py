import unittest
from unittest.mock import Mock, patch

from medharness import study_binding as sb
from medharness.pipeline import State
from scripts.w11_run import configs, paired


def sp(i, text):
    return dict(id=f"p#a{i}", key="p", text=text, view="abstract")


class StudyGraphTest(unittest.TestCase):
    def setUp(self):
        self.lines = [sp(0, "METHODS: We randomized adults to study drug or control."),
                      sp(1, "Recovery occurred in 12% versus 10% after 2 weeks."),
                      sp(2, "MOON-2 ClinicalTrials.gov number, NCT01234567.")]
        self.spans = {v["id"]: v for v in self.lines}
        self.claim = "In MOON-2 recovery occurred in 12% versus 10% after 2 weeks."
        self.payload = dict(identity=3, name="MOON-2", population=1, intervention=1, comparator=1,
                            conditions=2, findings=[dict(text=self.claim, result=[2], context=[1])])
        self.node = sb.graph(self.lines, self.payload)
        self.row = self.node["findings"][0]

    def test_document_only(self):
        with patch.object(sb, "ask", return_value=(self.payload, {}, None)) as ask:
            node = sb.map_report(None, self.lines)
        self.assertEqual(ask.call_args.args[2], {"lines": {i: s["text"] for i, s in enumerate(self.lines, 1)}})
        self.assertEqual(node["edges"]["identity"], ["p#a2"])
        self.assertEqual(node["registrations"], {"NCT01234567": ["p#a2"]})
        self.assertEqual(self.row["bindings"]["comparator"], ["p#a0"])
        self.assertEqual(self.row["bindings"]["conditions"], ["p#a1"])

    def test_reject_unanchored_or_ambiguous_identity(self):
        for name in ("MOON", "MOON-3", "MOON-2B", "MOON-2 and MOON-3"):
            self.assertEqual(sb.graph(self.lines, dict(self.payload, name=name))["name"], "")
        self.assertRaises(ValueError, sb.graph, self.lines + self.lines, self.payload)
        self.assertRaises(ValueError, sb.graph, self.lines + [dict(self.lines[0], key="other", id="q")], self.payload)
        self.assertRaises(ValueError, sb.witness, self.node, dict(self.row, result=["q"]), self.spans)

    def test_separate_labels_and_rates(self):
        result, context, flags = sb.witness(self.node, self.row, self.spans)
        self.assertEqual(result, self.lines[1:2])
        self.assertIn(self.lines[2], context)
        self.assertFalse(flags)
        for text in (self.claim.replace("MOON-2", "MOON-3"), self.claim.replace("12%", "12.5%")):
            self.assertTrue(sb.witness(self.node, dict(self.row, text=text), self.spans)[2])

    def test_fresh_verdict_required(self):
        bad = dict(self.row, text=self.claim.replace("MOON-2", "MOON-3"))
        rejected = sb.check(None, self.node, bad, self.spans, "r")
        self.assertFalse(rejected["accepted"])
        with patch.object(sb, "ask", side_effect=[(self.payload["findings"][0], {}, None),
                                                 (dict(supported=False), {}, None)]) as ask:
            repair = sb.correction(Mock(), None, self.node, bad, self.spans, rejected)
        self.assertEqual(ask.call_count, 2)
        self.assertFalse(repair[-1]["accepted"])
        self.assertTrue(repair[-1]["repair"])
        self.assertEqual(sb.correction(Mock(), None, self.node, bad, self.spans, repair[-1]), [])

    def test_repair_cannot_exchange_outcome(self):
        bad = dict(self.row, text=self.claim.replace("MOON-2", "MOON-3"))
        rejected = sb.check(None, self.node, bad, self.spans, "r")
        with patch.object(sb, "ask", return_value=(dict(text=self.claim, result=[1], context=[]), {}, None)):
            retry = sb.correction(Mock(), None, self.node, bad, self.spans, rejected)
        self.assertEqual(len(retry), 1)
        self.assertFalse(retry[0]["submitted"])

    def test_invalid_merge_keeps_base(self):
        state = State("id", "q", docs={"p": {"title": "t"}}, spans=self.spans)
        old = dict(text="The prior sentence.", spans=["p#a0"])
        state.answer = [old]
        checked = dict(accepted=True, candidate=dict(text=self.claim, spans=["p#a1"]))
        with patch.object(sb, "ask", return_value=(dict(ids=["phantom"]), {}, None)):
            sb.combine(Mock(cfg=configs()["D"]), state, [checked], "graph")
        self.assertEqual(state.answer, [old])

    def test_paired_stages_are_not_mutated(self):
        a = Mock()
        a.run.return_value = State("id", "q")
        def change(h, s):
            s.done.append(h)
        with patch.object(sb, "supplement", change), patch.object(sb, "bind", change), patch.object(sb, "correct", change):
            states = paired(dict(A=a, B="B", G="G", D="D"), "id", "q")
        self.assertEqual([x.done for x in states.values()], [[], ["B"], ["B", "G"], ["B", "G", "D"]])
