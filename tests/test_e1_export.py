"""Native-renderer schema tests with handcrafted toy records only."""

import unittest
from copy import deepcopy

from spark2.e1_export import build


def toy():
    answer = dict(
        metadata=dict(info_need_id="toy", info_need="Snapshot", team_id="hidden"),
        response_str=(
            "A [1]. B [1, 2]\nReferences\n"
            "[1] T. A study. J. 1999. PMID: 1.\n"
            "[2] S. B study. PMCID: PMC2."
        ),
        sentences=[
            dict(sentence1=dict(text="A.", supported_citations=[1])),
            dict(sentence2=dict(text="B", supported_citations=["1", "2"])),
        ],
        references=[
            dict(
                reference_id="1",
                record_id="PMID: 1",
                ref_excerpt="A study. ... First. ... Next.",
                year=2099,
            ),
            dict(
                reference_id=2,
                citation="PMCID: PMC2",
                ref_excerpt="B study ... Second.",
            ),
        ],
    )
    gold = dict(
        qid="toy",
        question="Snapshot",
        nuggets=[
            dict(id="x", text="A.", key_elements=["one", "two"], source_span="hidden"),
            dict(id=2, text="B"),
        ],
        conflicts=[dict(id="c1", text="Disagree.", left="x", right="2"), "Other."],
    )
    return answer, gold


class ExportTest(unittest.TestCase):
    def test_exact_fields(self):
        answer, gold = toy()
        self.assertEqual(
            build([answer], [gold], title_first=True),
            {
                "toy": {
                    "question": "Snapshot",
                    "sentences": [
                        {"text": "A.", "refs": ["1"]},
                        {"text": "B", "refs": ["1", "2"]},
                    ],
                    "references": {
                        "1": {
                            "label": "T. A study. J. 1999. PMID: 1.",
                            "title": "A study.",
                            "excerpt": "First. ... Next.",
                        },
                        "2": {
                            "label": "S. B study. PMCID: PMC2.",
                            "title": "B study",
                            "excerpt": "Second.",
                        },
                    },
                    "facts": {"x": "A.\nRequired: one\nRequired: two", "2": "B"},
                    "conflicts": ["Disagree. [facts x and 2]", "Other."],
                },
            },
        )
        self.assertEqual((answer, gold), toy())

    def test_title_policy(self):
        answer, gold = toy()
        ref = answer["references"][0]
        for excerpt in ("Plain evidence.", "First. ... Next.", "A study. ... "):
            ref["ref_excerpt"] = excerpt
            item = build([answer], [gold])["toy"]["references"]["1"]
            self.assertEqual(item["excerpt"], excerpt)
            self.assertEqual(item["title"], "")
            with self.assertRaises(ValueError):
                build([answer], [gold], title_first=True)

    def test_pair_by_id_or_fail(self):
        answer, gold = toy()
        other_answer, other_gold = deepcopy((answer, gold))
        other_answer["metadata"]["info_need_id"] = "two"
        other_gold.pop("qid")
        other_gold["info_need_id"] = "two"
        other_gold["nuggets"][1]["text"] = "C"
        packets = build([answer, other_answer], [other_gold, gold])
        self.assertEqual(packets["two"]["facts"]["2"], "C")
        for answers, targets in (
            ([], []),
            ([answer], [other_gold]),
            ([answer, answer], [gold]),
            ([answer], [gold, gold]),
            ([answer], [gold, other_gold]),
        ):
            with self.assertRaises(ValueError):
                build(answers, targets)

    def test_bad_links_and_targets(self):
        for mutate in (
            lambda a, g: a["references"][1].update(reference_id="1"),
            lambda a, g: a["references"][0].update(record_id="PMID: 9"),
            lambda a, g: a["references"][0].update(citation="other"),
            lambda a, g: a["references"].pop(),
            lambda a, g: a["sentences"][0]["sentence1"].update(
                supported_citations=[True]
            ),
            lambda a, g: a["sentences"][0]["sentence1"].update(
                supported_citations=["3"]
            ),
            lambda a, g: a["sentences"][0]["sentence1"].update(
                supported_citations=[1, "1"]
            ),
            lambda a, g: a["sentences"].reverse(),
            lambda a, g: a.update(
                response_str=a["response_str"].replace("A [1]", "A [2]")
            ),
            lambda a, g: a.update(response_str=a["response_str"] + "\n[1] Extra."),
            lambda a, g: g.update(question="mismatch"),
            lambda a, g: g.update(info_need_id="other"),
            lambda a, g: g.update(nuggets=[]),
            lambda a, g: g["nuggets"][0].update(id="2"),
            lambda a, g: g["nuggets"][0].update(key_elements="one"),
            lambda a, g: g["conflicts"][0].update(left="unknown"),
            lambda a, g: g["conflicts"][0].pop("right"),
            lambda a, g: g["conflicts"].append(dict(id="c1", text="Again")),
        ):
            answer, gold = toy()
            mutate(answer, gold)
            with (
                self.subTest(line=mutate.__code__.co_firstlineno),
                self.assertRaises(ValueError),
            ):
                build([answer], [gold])
