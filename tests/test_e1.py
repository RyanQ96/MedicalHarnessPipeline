"""All ballot shapes below are arithmetic fixtures, never reader responses."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from copy import deepcopy
from collections import Counter, defaultdict

from spark2 import e1
from scripts import e1_study as study


def record():
    return dict(
        id="example",
        question="Evidence",
        facts={"a": "fact A", "b": "fact B"},
        conflicts=["event"],
        units=[[1, "one"], [2, "two"]],
        sentences=[dict(text="one.", refs=["1"]), dict(text="two.", refs=["2"])],
        references={
            "1": dict(label="J", title="Heading", excerpt="First."),
            "2": dict(label="K", title="Second article", excerpt="Next."),
        },
    )


def shape():
    return dict(
        id="example",
        P=[["a"], []],
        R={"a": [[1, 2]], "b": [[1], [2]]},
        E=[{"1": "First."}, {}],
        C=[2],
        X=[],
        note="check",
    )


class ValidationTest(unittest.TestCase):
    def test_bad_input(self):
        for mutate in (
            lambda x: x.update(units=[]),
            lambda x: x.update(units=[[1, "one"]]),
            lambda x: x.update(units=[[2, "two"], [1, "one"]]),
            lambda x: x["units"].append([2, "two"]),
            lambda x: x.update(skips=[[2, "also counted"]]),
            lambda x: x["sentences"][1].update(text="two two"),
            lambda x: x["sentences"][1].update(refs=["3"]),
            lambda x: x.update(facts={}),
        ):
            item = record()
            mutate(item)
            with (
                self.subTest(line=mutate.__code__.co_firstlineno),
                self.assertRaises(ValueError),
            ):
                e1.make_packet("e1", [item])

    def test_malformed_rows(self):
        packet = e1.make_packet("e1", [record()])
        for mutate in (
            lambda x: x.update(id="wrong"),
            lambda x: x.update(note=" "),
            lambda x: x.update(E=[{"2": "Next."}, {}]),
            lambda x: x.update(E=[{"1": "Heading"}, {}]),
            lambda x: x.update(E=[{"1": "J"}, {}]),
            lambda x: x.update(E=[{"1": "first."}, {}]),
            lambda x: x.update(E=[{"1": ""}, {}]),
            lambda x: x.update(P=[["a"]]),
            lambda x: x.update(P=[["a", "a"], []]),
            lambda x: x.update(P=[["c"], []]),
            lambda x: x.update(C=[True]),
            lambda x: x.update(X=[2]),
            lambda x: x.update(X=[0]),
            lambda x: x.update(C=[]),
            lambda x: x["R"].pop("a"),
            lambda x: x["R"].update(b=[[True]]),
            lambda x: x["R"].update(a=[[1], [1, 2]]),
            lambda x: x["R"].update(b=[[2], [2]]),
            lambda x: x["R"].update(b=[[1, 1]]),
            lambda x: x["R"].update(b=[[]]),
            lambda x: x["R"].update(a=[[3]]),
            lambda x: x.update(S=[1, 1]),
        ):
            row = shape()
            mutate(row)
            with (
                self.subTest(line=mutate.__code__.co_firstlineno),
                self.assertRaises(ValueError),
            ):
                e1.read_votes(packet, e1.encode(row))
        for raw in (
            "",
            e1.encode(shape()) + "\n" + e1.encode(shape()),
            '{"k":0,"k":1}',
            "NaN",
        ):
            with self.assertRaises(ValueError):
                e1.read_votes(packet, raw)

    def test_independent_directions_and_joint_proofs(self):
        item, row = record(), shape()
        e1.read_votes(e1.make_packet("e1", [item]), e1.encode(row))
        x = e1.verdict(item, row, "e1")
        self.assertEqual(x["GP"], [True, False])
        self.assertEqual(x["R"], [True, True])
        self.assertEqual(x["GR"], [False, True])
        self.assertEqual(e1.metrics(x)["GNF1"], 0.5)
        row["E"][1] = {"2": "Next."}
        y = e1.verdict(item, row, "e1")
        self.assertEqual(y["GR"], [True, True])
        self.assertAlmostEqual(e1.metrics(y)["GNF1"], 2 / 3)
        summary = e1.summaries({"q": [x, y]})
        self.assertAlmostEqual(summary["macro"]["GNF1"], 7 / 12)
        self.assertEqual(summary["per_question"]["q"]["disagreements"]["GR"], 1)
        row.update(E=[{}, {}])
        self.assertEqual(e1.metrics(e1.verdict(item, row, "ir1"))["GNF1"], 0.0)

    def test_judge3_modes(self):
        packet = e1.make_packet("judge3", [record()])
        row = dict(shape(), S=[0, 0], B=[0, 0], T=[1, 0])
        e1.read_votes(packet, e1.encode(row))
        self.assertEqual(e1.verdict(record(), row, "excerpt")["E"], [True, False])
        self.assertEqual(e1.verdict(record(), row, "strict")["E"], [False, False])
        self.assertEqual(e1.verdict(record(), row, "strict")["P"], [False, False])
        for update in (dict(T=[1, 1]), dict(T=[0, 0], B=[1, 0]), dict(S=[True, False])):
            with self.assertRaises(ValueError):
                e1.read_votes(packet, e1.encode(dict(row, **update)))

    def test_pinned_inputs_and_blinding(self):
        packets = study.render()
        self.assertEqual(
            study.freeze(packets), e1.decode(e1.read(study.HERE / "freeze.json"))
        )
        seen = Counter()
        blocks = defaultdict(set)
        for packet, mapping, rule in packets.values():
            actual, items = e1.unpack(packet)
            self.assertEqual(actual, rule)
            self.assertEqual(len({k[0] for k in mapping.values()}), 26)
            self.assertEqual(sum(v for _, v, _ in mapping.values()), 13)
            for key in mapping.values():
                seen[(key, rule)] += 1
            for item in items:
                self.assertEqual(
                    set(item),
                    set(
                        "id question facts conflicts sentences references units".split()
                    ),
                )
            blocks[e1.sha(e1.encode(items))].add(rule)
        self.assertEqual(len(blocks), 4)
        self.assertTrue(all(x == set(e1.RULES) for x in blocks.values()))
        self.assertEqual(len(seen), 312)
        self.assertEqual(set(seen.values()), {1})

    def test_pooled_counts_detect_stable_wrong_and_matched_regression(self):
        # Tiny algebra test independent of the actual readers and calibration cases.
        g = dict(P=[1], R=[1], E=[1], C=[])
        bad = dict(g, E=[0])
        c = dict(
            name="dummy",
            variants=[dict(gold=x, units=[0]) for x in (g, bad)],
            facts={"f": "a"},
            conflicts=[],
        )
        data = {"dummy": ("test", c)}
        perfect = {("dummy", v, r): study.gold(c, v) for v, r in study.SLOTS}
        flat = {("dummy", v, r): study.gold(c, 0) for v, r in study.SLOTS}
        self.assertEqual(study.tabulate(data, perfect)["damage.exact"], 2)
        table = study.tabulate(data, flat)
        self.assertEqual(table["agree"], 2)
        self.assertEqual(table["damage.direction"], 0)
        self.assertEqual(table["E.FP"], 2)
        self.assertEqual(study.changes(data, perfect, flat)["GP.FP.added"], 2)
        self.assertEqual(study.changes(data, flat, perfect)["E.FP.fixed"], 2)


class PilotTest(unittest.TestCase):
    def test_cli_all_paths(self):
        def cli(*args):
            return subprocess.check_output(
                [sys.executable, "-BS", "-m", "spark2.e1", *args], text=True
            ).strip()

        with TemporaryDirectory(dir=".") as tmp:
            path = Path(tmp)
            answers = path / "a"
            gold = path / "g"
            sheet = path / "u"
            data = dict(
                metadata=dict(
                    info_need_id="holder", info_need="Material", team_id="hidden"
                ),
                response_str="Alpha [1].\nReferences\n[1] N. Letter. 1999. PMID: 1.",
                sentences=[
                    dict(sentence1=dict(text="Alpha.", supported_citations=["1"]))
                ],
                references=[
                    dict(
                        reference_id="1",
                        record_id="PMID: 1",
                        ref_excerpt="Letter. ... AB.",
                    )
                ],
            )
            answers.write_text(e1.encode(data))
            target = dict(qid="holder", nuggets=[dict(id="F", text="Alpha")])
            gold.write_text(e1.encode(target))
            cli("inventory", "--answers", answers, "--out", sheet)
            self.assertNotIn("1999", sheet.read_text())
            u = json.loads(sheet.read_text())
            u["holder"]["units"] = [[1, "Alpha"]]
            sheet.write_text(e1.encode(u))
            stale = deepcopy(u)
            stale["holder"]["sentences"] = ["Beta."]
            with self.assertRaises(ValueError):
                e1.prepare([data], [target], stale, True, "e1", path / "stale")
            locks = set()
            for rule in e1.RULES:
                folder = path / rule
                token = cli(
                    "prepare",
                    "--answers",
                    answers,
                    "--gold",
                    gold,
                    "--inventory",
                    sheet,
                    "--title-first",
                    "--rubric",
                    rule,
                    "--out",
                    folder,
                )
                locks.add(token)
                with self.assertRaises(FileNotFoundError):
                    e1.score(folder, token)
                for reader in ("r1", "r2"):
                    packet = folder / (reader + ".txt")
                    votes = folder / (reader + ".jsonl")
                    _, [item] = e1.unpack(e1.read(packet))
                    self.assertNotIn("hidden", packet.read_text())
                    self.assertNotIn("holder", packet.read_text())
                    row = dict(
                        id=item["id"],
                        P=[["F"]],
                        R={"F": [[1]]},
                        C=[],
                        X=[],
                        E=[{"1": "AB."}] if reader == "r1" else [{}],
                        note="test",
                    )
                    if rule == "judge3":
                        row.update(S=[0], T=[0], B=[0])
                    votes.write_text(e1.encode(row))
                    self.assertEqual(
                        cli("check", "--packet", packet, "--votes", votes),
                        "valid rows 1",
                    )
                out = json.loads(cli("score", "--run", folder, "--lock", token))
                self.assertEqual(out, e1.score(folder, token))
                self.assertEqual(out["scores"][rule]["macro"]["GNF1"], 0.5)
                if rule == "judge3":
                    self.assertEqual(out["scores"]["strict"]["macro"]["GNF1"], 0.0)
                with self.assertRaises(ValueError):
                    e1.score(folder, "other")
                votes.write_text((folder / "r1.jsonl").read_text())
                with self.assertRaises(ValueError):
                    e1.score(folder, token)
                packet.write_text(packet.read_text() + " ")
                with self.assertRaisesRegex(ValueError, "packet mismatch"):
                    e1.score(folder, token)
            self.assertEqual(len(locks), 3)


if __name__ == "__main__":
    unittest.main()
