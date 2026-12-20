"""Adversarial P7 protocol tests. Only synthetic records and callback returns."""
from copy import deepcopy
import json
import unittest

from scripts import p5_blind as blind, p6_io, p7_inputs as source, p7_writer as w, p7_readers as review


def fixture():
    docs = {i: dict(pmid=i, key=i, title="Paper " + i, year=2010) for i in ("101", "202")}
    docs["202"]["pmcid"] = "PMC900"
    ids = ["101#a1", "101#a2", "PMC900:2.s1"]
    values = ["METHODS: We planned to measure change in adults.", "The score rose in adults.",
              "The score fell in children."]
    spans = {sid: dict(id=sid, key="202" if i == 2 else "101", text=values[i],
                       view="fulltext" if i == 2 else "abstract", section="Abstract")
             for i, sid in enumerate(ids)}
    candidates = {k: dict(spans=[ids[i] for i in links], text=values[links[0]], judgment="not visible")
                  for k, links in zip("abcde", [[1, 0], [0], [2], [0, 2], [2]])}
    return dict(qid="synthetic", question="Compare outcomes.", candidates=candidates, selected=list("cbda"),
                eligible=list(candidates), docs=docs, spans=spans, answer="not visible")


def project():
    return source.project(fixture(), source.modules()[1])


class Stub:
    def __init__(self):
        self.requests = []
        self.edits = {}

    def __call__(self, name, raw):
        self.requests.append(name)
        obj = json.loads(raw)
        user = json.loads(obj["messages"][1]["content"])
        if name.endswith(".write"):
            row = dict(text="Outcomes differed between the reports.", uses=["U3", "U1"])
            value = dict(sentences=[row if name[0] == "A" else dict(reversed(list(row.items())))])
        elif name.endswith(".local"):
            value = dict(sentences=[dict(index=r["index"], supported=True, defect="") for r in user["cases"]])
        else:
            value = dict(reject=[], residual_safe=True, defect="")
        response = dict(value=value, finish="stop", prompt=10, completion=4)
        response.update(self.edits.get(name, {}))
        return response


class WriterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p, cls.v = project()

    def test_no_unselected_or_future_influence(self):
        row = fixture()
        row["candidates"]["e"] = None
        row["candidates"]["a"]["judgment"] = "POISON"
        row["candidates"]["d"]["text"] = "POISON"
        row.update(answer=[], targets=["POISON"], trace=["POISON"])
        p, v = source.project(row, source.modules()[1])
        self.assertEqual((self.p, self.v), (p, v))
        self.assertNotIn("POISON", blind.line(p))
        self.assertNotIn("synthetic", blind.line(p))
        self.assertEqual(source.restrict(row), (list("cba"), [3]))
        self.assertEqual([x["text"] for x in p["cards"]], [row["candidates"][k]["text"] for k in "cba"])
        row["selected"] = ["d"]
        self.assertEqual(source.restrict(row), ([], [1]))

    def test_wrong_article_and_wrong_assignment(self):
        for key in ("101#a1", "PMC900:2.s1"):
            row = fixture()
            row["spans"][key]["key"] = "202" if key.startswith("101") else "101"
            with self.assertRaises(ValueError):
                source.restrict(row)
        bad = deepcopy(self.p)
        bad["cards"][2]["source_ids"].reverse()
        with self.assertRaises(ValueError):
            source.validate(bad, self.v)
        bad = deepcopy(self.p)
        bad["sources"][bad["cards"][0]["source_ids"][0]]["year"] = 2011
        with self.assertRaises(ValueError):
            source.validate(bad, self.v)

    def test_order_factor(self):
        bodies = w.paired(self.p)
        a, b = (json.loads(bodies[k]) for k in "AB")
        self.assertEqual(a, b)
        self.assertNotEqual(bodies["A"], bodies["B"])
        for op in ("sort", "required", "enum", "prompt"):
            changed = json.loads(bodies["B"])
            item = changed["response_format"]["json_schema"]["schema"]["properties"]["sentences"]["items"]
            if op == "required":
                item["required"].reverse()
            elif op == "enum":
                item["properties"]["uses"]["items"]["enum"].reverse()
            elif op == "prompt":
                changed["messages"][0]["content"] += " "
            variant = json.dumps(changed, ensure_ascii=False, separators=(",", ":"), sort_keys=op=="sort").encode()
            with self.assertRaises(ValueError):
                w.verify_pair(self.p, dict(bodies, B=variant))

    def test_six_sequences_and_budget(self):
        self.assertEqual(len(set(w.schedule(i)[1] for i in range(1, 7))), 6)
        for i in range(1, 7):
            stub = Stub()
            run = w.execute(i, self.p, self.v, stub)
            a, b = w.schedule(i)
            self.assertEqual(stub.requests, [k+".write" for k in a] +
                             [k+"."+s for k in b for s in ("local", "whole")])
            self.assertEqual(len(run["events"]), 8)
            self.assertEqual(sum(x["cap"] for x in run["events"]), 22528)
            self.assertTrue(all(x["order_match"] for x in run["events"][:2]))
            self.assertEqual(run["arms"]["R"]["raw_export"]["sentence_support"], self.v["bindings"])
            self.assertEqual(run["arms"]["A"]["post_export"], run["arms"]["B"]["post_export"])

    def test_order_match_measured_not_assumed(self):
        stub = Stub()
        stub.edits["B.write"] = dict(value=dict(sentences=[dict(text="Valid.", uses=["U2"])]))
        run = w.execute(2, self.p, self.v, stub)
        self.assertFalse(run["events"][0]["order_match"])
        self.assertEqual(run["events"][0]["field_order"], [["text", "uses"]])
        self.assertTrue(run["arms"]["B"]["raw"])
        self.assertEqual(run["arms"]["B"]["lineage"][0]["potential_anchor"], [False])

    def test_overlapping_paths_and_original_order(self):
        rows, audit = w.expand(self.p, [dict(text="Outcome.", uses=["U2","U3"]),
                                       dict(text="Comparison.", uses=["U1","U3"])])
        self.assertEqual(audit[0]["repeated_links"], 1)
        self.assertEqual(audit[0]["reports"], ["PMID: 101"])
        self.assertEqual([len(x["reports"]) for x in audit], [1, 2])
        self.assertEqual(audit[0]["potential_anchor"], [False, True])
        render = p6_io._verifier().render(self.v["row"], rows, self.v["aliases"])
        self.assertEqual(render["sentence_support"][0]["spans"], ["101#a1", "101#a2"])
        self.assertEqual(render["sentence_support"][1]["spans"], ["PMC900:2.s1", "101#a2", "101#a1"])
        self.assertEqual(render["rendered"]["sentences"][1]["sentence2"]["supported_citations"], ["2", "1"])

    def test_same_export_does_not_imply_same_local_support(self):
        def render(last):
            rows, _ = w.expand(self.p, [dict(text="Context.", uses=["U3"]), dict(text="Result.", uses=[last])])
            return p6_io._verifier().render(self.v["row"], rows, self.v["aliases"])
        a, b = render("U2"), render("U3")
        self.assertEqual(a["rendered"], b["rendered"])
        self.assertNotEqual(a["sentence_support"], b["sentence_support"])

    def test_incomplete_and_invalid_answers_are_empty_no_retry(self):
        row = dict(text="A statement.", uses=["U1"])
        cases = [dict(finish="length"), dict(finish="transport_error"), dict(completion=2049), dict(prompt=32768),
                 dict(value=dict(sentences=[row] * 11)), dict(value=dict(sentences=[])),
                 dict(value=dict(sentences=[dict(text=" ", uses=["U1"])]))]
        cases.extend(dict(value=dict(sentences=[dict(row, uses=u)])) for u in (
            [], ["U0"], ["U1","U1"], ["U1","U2","U3"], ["S1"], [1]))
        for edit in cases:
            stub = Stub()
            stub.edits["A.write"] = edit
            run = w.execute(1, self.p, self.v, stub)
            self.assertEqual(run["arms"]["A"]["post"], [])
            self.assertTrue(run["arms"]["A"]["failure"])
            self.assertEqual(stub.requests.count("A.write"), 1)
            self.assertNotIn("A.local", stub.requests)
            self.assertTrue(run["arms"]["B"]["post"])

    def test_budget_and_sparse_deletions(self):
        ledger = w.Ledger(Stub())
        for tag, cap in (("write", 3072), ("check", 2048)):
            with self.assertRaises(ValueError):
                ledger.ask("A", tag, w.WRITE, self.p, w.schema(self.p, "A"), cap)
        ledger.ask("A", "write", w.WRITE, self.p, w.schema(self.p, "A"), 2048)
        with self.assertRaises(ValueError):
            ledger.ask("A", "write", w.WRITE, self.p, w.schema(self.p, "A"), 2048)
        stub = Stub()
        stub.edits["R.local"] = dict(value=dict(sentences=[
            dict(index=i, supported=i != 2, defect="") for i in (3, 2, 1)]))
        stub.edits["R.whole"] = dict(value=dict(reject=[1], residual_safe=True, defect=""))
        arms = w.execute(1, self.p, self.v, stub)["arms"]
        self.assertEqual([x["outcome"] for x in arms["R"]["lineage"]], ["whole","local","survived"])
        self.assertEqual(arms["R"]["final_indices"], [3])
        review.extract(self.p, self.v, arms)
        arms["R"]["final_indices"] = [2]
        with self.assertRaises(ValueError):
            review.extract(self.p, self.v, arms)

    def test_malformed_check_or_leftover_without_antecedent(self):
        stub = Stub()
        stub.edits["A.whole"] = dict(value=dict(reject=[], residual_safe=False, defect="unclear referent"))
        stub.edits["B.local"] = dict(value=dict(sentences=[]))
        arms = w.execute(1, self.p, self.v, stub)["arms"]
        self.assertEqual(arms["A"]["lineage"][0]["outcome"], "whole_unresolved")
        self.assertEqual(arms["B"]["lineage"][0]["outcome"], "local_unresolved")
        self.assertFalse(arms["A"]["post"] or arms["B"]["post"])
