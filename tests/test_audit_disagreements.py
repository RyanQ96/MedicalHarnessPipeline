import unittest

from scripts.audit_disagreements import priorities, stages


class DisagreementTests(unittest.TestCase):
    def test_join_by_id_keep_missing_reason_and_exclude_ordinary_negative(self):
        keys = [dict(id="s", task="support", v2=True, sources=[]),
                dict(id="m", task="match", v2=False, recheck=True, sources=[]),
                dict(id="n", task="match", v2=False, recheck=False, sources=[])]
        writer = [dict(id=k["id"], decision=k["id"] != "s", anchored=True) for k in keys]
        cross = [writer[2], writer[1], dict(writer[0], anchored=False, usage={"model": "cross"})]
        rows = list(priorities(keys, writer, cross))
        self.assertEqual([(r["id"], r["unanchored"]) for r in rows], [("s", ["cross"]), ("m", [])])
        for bad in [cross[:-1], [writer[0], writer[0], writer[2]], [*cross[:2], dict(cross[2], decision=None)]]:
            with self.assertRaises(ValueError):
                list(priorities(keys, writer, bad))

    def test_best_supported_claim_only_and_deduplicate_facts(self):
        gold = dict(nuggets=[dict(id="n", text="A and B", key_elements=["A", "B"])])

        def claim(*missing, supported=True):
            return dict(sentence=1, supported=supported, missing={"n": list(missing)},
                        nuggets=[] if missing else ["n"])

        claims = [claim(supported=False), claim("e1", "e2", "entails")]
        self.assertEqual(stages(gold, claims)["facts"]["n"], "none")
        claims.extend([claim("e1", "entails"), claim("e2", "entails")])
        self.assertEqual(stages(gold, claims)["facts"]["n"], "partial")
        claims.append(claim("entails"))
        self.assertEqual(stages(gold, claims)["facts"]["n"], "entails_rejected")
        claims.append(claim("recheck: population"))
        self.assertEqual(stages(gold, claims)["facts"]["n"], "veto")
        claims.extend([claim(), claim("recheck: study")])
        row = stages(gold, claims)
        self.assertEqual(row["facts"], {"n": "covered"})
        self.assertEqual(row["first_pass_pairs"], 3)
        self.assertEqual(len(row["vetoes"]), 2)
