import unittest

from medharness.pipeline import State
from medharness.relevance import select


def paper(title, abstract="", types=()):
    return dict(title=title, abstract=abstract, pmid=True, pub_types=types)


class RelevanceTests(unittest.TestCase):
    def test_specific_symbol_and_original_results(self):
        s = State("case", "Does XYZ-2 affect epithelial transport? Compare epithelial repair.")
        s.docs = {
            "lead": paper("Epithelial transport", "Background."),
            "next": paper("Epithelial repair", "Background."),
            "third": paper("Epithelial tissue", "Background."),
            "last": paper("Unrelated review", "No results", ["Review"]),
        }
        chosen = list(s.docs)
        title = "Epithelial transport and repair"
        result = "We found that XYZ-2 affects epithelial transport. XYZ-2 increased epithelial repair."
        s.docs.update({
            "wrong": paper(title, result.replace("XYZ-2", "XYZ-20")),
            "mention": paper(title, "We found epithelial repair was unrelated to XYZ-2."),
            "review": paper(title, result, ["Review"]),
            "secondary": paper(title + " subgroup analysis", result),
            "setup": paper(title, "We plan to compare XYZ-2 transport with XYZ-2 repair."),
        })
        self.assertEqual(select(s, chosen), chosen)
        s.docs["report"] = paper(title, result)
        keys = select(s, chosen)
        self.assertEqual(keys, ["lead", "next", "report", "third"])
        event = s.events[-1]
        self.assertEqual(event["stage"], "relevance_selection")
        self.assertEqual(event["before"], chosen)
        self.assertEqual(event["keys"], keys)
        self.assertEqual(event["promotions"]["report"]["replaces"], "last")

    def test_protect_anchored_tail_and_cap_new_reports(self):
        codes = [f"NCT{i:08d}" for i in range(1, 5)]
        s = State("case", "Compare epithelial repair in " + " and ".join(codes))
        chosen = list("abcdefg")
        s.docs = {k: paper("Context") for k in chosen}
        for k, code in zip("ghij", codes, strict=True):
            s.docs[k] = paper("Epithelial repair", f"RESULTS: Epithelial repair increased. {code}.")
        keys = select(s, chosen)
        self.assertEqual(keys[:4], chosen[:4])
        self.assertIn("g", keys)
        self.assertEqual(len(keys), len(chosen))
        self.assertEqual(len(set(keys)), len(keys))
        self.assertEqual(len(set(keys) - set(chosen)), 2)
        self.assertEqual(select(s, chosen), keys)

    def test_generic_overlap_cannot_promote(self):
        s = State("case", "Compare growth after deletion in mice. How did mass change?")
        s.docs = {k: paper("Growth in mice after deletion") for k in "ab"}
        s.docs["x"] = paper("Growth in mice after deletion", "We found mass increased after deletion.")
        self.assertEqual(select(s, ["a", "b"]), ["a", "b"])
        self.assertEqual(select(s, []), [])
