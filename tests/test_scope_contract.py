"""Offline P5 contract tests; only the optional replay reads external data."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

from medharness import scope_contract as p5, scope_synthesis as legacy
from medharness.llm import LLM
from scripts.hybrid_checkpoint import before_review, digest, encoded, reconstruct
from tests.test_hybrid_checkpoint import fixture


def reply(data, finish="stop"):
    message = dict(content=json.dumps(data) if not isinstance(data, str) else data)
    return BytesIO(encoded(dict(choices=[dict(finish_reason=finish, message=message)],
                                usage=dict(prompt_tokens=8, completion_tokens=5))))


def body(http, n=0):
    return json.loads(http.call_args_list[n].args[0].data)


def links(request):
    schema = request["response_format"]["json_schema"]["schema"]
    return schema["properties"]["facets"]["items"]["properties"]["ids"]


class ScopeContractTest(TestCase):
    def setUp(self):
        self.trace = fixture()
        self.s, _, self.candidates, self.data = before_review(self.trace)
        self.h = SimpleNamespace(llm=LLM("http://offline.invalid", "stub"),
                                 cfg={"focus": {"max_sentences": 10}})
        self.review = self.trace["events"][6]["response"]
        self.http = self.enterContext(patch("medharness.llm.urllib.request.urlopen"))

    def test_real_chat_body_and_serialized_recheck_after_unchanged_pick(self):
        self.http.side_effect = [reply(self.review), reply(dict(ids=[])), reply(dict(violations=[])), reply("")]
        messages = p5.run(self.h, self.s)
        self.assertEqual(self.http.call_count, 3)
        self.assertEqual(self.http.call_args_list[0].args[0].full_url, "http://offline.invalid/v1/chat/completions")
        request = body(self.http)
        self.assertEqual(request["response_format"]["type"], "json_schema")
        self.assertEqual(request["max_tokens"], 1050)
        self.assertIn("ids: []", request["messages"][0]["content"])
        self.assertEqual(json.loads(request["messages"][1]["content"]), self.data)
        self.assertEqual(links(request)["items"]["enum"], list(self.data["options"]))
        self.assertEqual((links(request)["minItems"], links(request)["maxItems"]), (0, 8))
        pick = json.loads(body(self.http, 1)["messages"][1]["content"])
        self.assertEqual(pick["facets"], self.review["facets"][:1])
        self.assertEqual(list(pick["candidates"]), ["C2"])
        self.assertEqual(self.s.answer, [self.candidates["C2"]])  # preserve, despite empty pick
        self.h.llm.chat(messages)
        data = json.loads(body(self.http, 3)["messages"][1]["content"])
        self.assertEqual(data["scope"], self.s.events[7]["contract"])
        self.assertEqual(data["scope"]["unmapped"], ["R2"])
        self.assertEqual(data["scope"]["requirements"][1], dict(rid="R2", part="Duration"))
        self.assertEqual(data["scope"]["nominations"]["R2"], dict(status="UNMATCHED", ids=[]))
        self.assertEqual(data["scope"]["scientific_satisfaction"], "UNASSESSED")
        self.assertEqual(data["selected"], ["C2"])
        self.assertEqual(data["answer"], self.s.answer)
        self.assertEqual(data["lines"]["31#a1"], self.s.spans["31#a1"]["text"])
        with self.assertRaisesRegex(ValueError, "pre-review"):
            p5.run(self.h, self.s)
        # Frozen before this change, including all three request digests and replayed outputs.
        self.assertEqual(digest(reconstruct(fixture())),
                         "03e4a925f5b2a7c7f798c512284ec0b7b5d83a2b53048f1d520eed2f77ef029a")

    def test_same_replies_keep_pick_and_revision_byte_identical(self):
        # Start with already-read candidates; only the scope request should change.
        self.s.events = [dict(stage="report_read", key="31", seconds=0, usage=None)]
        self.s.answer = list(self.candidates.values())
        control = deepcopy(self.s)
        mixed = deepcopy(self.review)
        mixed["facets"][0]["ids"] += ["", "C2", "unknown"]
        self.http.side_effect = [reply(r) for _ in range(2) for r in (mixed, dict(ids=[]), dict(violations=[]))]
        messages = p5.run(self.h, self.s)
        legacy.update(self.h, control)
        self.assertEqual(self.http.call_count, 6)
        self.assertEqual(body(self.http)["messages"][1], body(self.http, 3)["messages"][1])
        self.assertNotIn("enum", links(body(self.http, 3))["items"])
        for i in (1, 2):
            self.assertEqual(self.http.call_args_list[i].args[0].data, self.http.call_args_list[i+3].args[0].data)
        self.assertEqual(encoded(self.s.answer), encoded(control.answer))
        self.assertEqual(self.s.evidence, control.evidence)
        review = next(e for e in self.s.events if e["stage"] == "scope_review")
        self.assertEqual(review["raw_response"], mixed)
        self.assertEqual(review["response"], self.review)
        self.assertEqual(json.loads(messages[1]["content"])["scope"]["nominations"]["R1"]["status"],
                         "PARTIAL_INVALID")

    @skipUnless(os.environ.get("P5_GRAMMAR") == "1", "optional offline XGrammar check")
    def test_captured_grammar_accepts_empty_not_fabricated_ids(self):
        import xgrammar as xg

        for empty in (False, True):
            s = before_review(fixture())[0]
            if empty:
                s.events, s.answer = [], []
            self.http.side_effect = [reply(dict(facets=[]))]
            p5.run(self.h, s)
            schema = body(self.http, -1)["response_format"]["json_schema"]["schema"]
            grammar = xg.Grammar.from_json_schema(json.dumps(schema))
            for ids, ok in [([], True), (["C2"], not empty), (["F1"], False), ([""], False),
                            (["C3"], False), (["C2", " "], False), (["C2"] * 9, False)]:
                data = dict(facets=[dict(part="Duration", ids=ids)])
                self.assertEqual(xg.testing._is_grammar_accept_string(grammar, json.dumps(data)), ok, ids)

    def test_empty_menu_can_still_decompose_without_any_legal_id(self):
        self.s.events, self.s.answer = [], []
        self.http.side_effect = [reply(dict(facets=self.review["facets"][1:]))]
        data = json.loads(p5.run(self.h, self.s)[1]["content"])
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual(json.loads(body(self.http)["messages"][1]["content"])["options"], {})
        self.assertEqual(links(body(self.http))["maxItems"], 0)
        self.assertNotIn("enum", links(body(self.http))["items"])
        self.assertEqual(data["scope"]["unmapped"], ["R1"])
        self.assertTrue(data["fallback"])
        self.assertEqual(data["answer"], [])

    def test_all_foreign_links_never_become_ordinal_witnesses(self):
        prior = deepcopy(self.s.answer)
        for i, f in enumerate(self.review["facets"], 1):
            f["ids"] = [f"F{i}"]
        self.http.side_effect = [reply(self.review)]
        data = json.loads(p5.run(self.h, self.s)[1]["content"])
        self.assertEqual(data["scope"]["unmapped"], ["R1", "R2"])
        self.assertTrue(all(x["status"] == "INVALID" for x in data["scope"]["nominations"].values()))
        self.assertEqual(data["candidates"], {})
        self.assertEqual(data["selected"], [])
        self.assertEqual(data["answer"], prior)
        self.assertIn(prior[0]["spans"][0], data["lines"])
        self.assertEqual(self.http.call_count, 1)

    def test_ids_are_exact_and_positions_survive_bad_and_duplicate_parts(self):
        raw = dict(facets=[None, dict(part=" ", ids=["C1"]), dict(part="Duration", ids="C1"),
                           dict(part="Duration", ids=[" ", "C2", "C2", "F1", " C1", [], None, "C1"]),
                           dict(part="Duration", ids=["\t", ""])])
        prior = deepcopy(raw)
        c = p5.project(raw, self.candidates)
        self.assertEqual(c["status"], "PARTIAL_RESPONSE")
        self.assertEqual(c["invalid_parts"], ["R1", "R2"])
        self.assertEqual(c["unmapped"], ["R3", "R5"])
        self.assertEqual(c["nominations"]["R4"], dict(status="PARTIAL_INVALID", ids=["C2", "C1"],
                                                    rejected=[0, 3, 4, 5, 6]))
        self.assertEqual(p5.mapped_facets(c), [dict(part="Duration", ids=["C2", "C1"])])
        self.assertEqual(raw, prior)
        self.assertEqual(c, p5.project(raw, list(reversed(self.candidates))))

    def test_unavailable_malformed_empty_and_truncated_are_not_abstentions(self):
        for response, expected in [(RuntimeError("offline"), "UNAVAILABLE"), (BytesIO(b"{}"), "UNAVAILABLE"),
                                   (reply(self.review, "length"), "TRUNCATED"), (reply("{", "length"), "TRUNCATED"),
                                   (reply("{"), "INVALID_RESPONSE"), (reply(dict(facets={})), "INVALID_RESPONSE"),
                                   (reply(dict(facets=[])), "EMPTY")]:
            with self.subTest(status=expected):
                s = before_review(fixture())[0]
                prior = deepcopy(s.answer)
                self.http.side_effect = [response]
                data = json.loads(p5.run(self.h, s)[1]["content"])
                self.assertEqual(data["scope"]["status"], expected)
                self.assertEqual(data["scope"]["requirements"], [])
                self.assertTrue(data["fallback"])
                self.assertEqual(s.answer, prior)
                self.assertEqual(s.cost()["llm_calls"], int(expected != "UNAVAILABLE"))

    def test_schema_is_request_local(self):
        a = p5.review_schema(["C7", "C12"])
        b = p5.review_schema(["C1"])
        self.assertNotIn("C7", json.dumps(b))
        self.assertIn("C7", json.dumps(a))
        self.assertNotIn("enum", json.dumps(legacy._SCOPE_SCHEMA))
        for keys in ([""], [" "], [None], ["C1", "C1"]):
            with self.assertRaises(ValueError):
                p5.review_schema(keys)


@skipUnless(os.environ.get("P5_BASELINE"), "optional SHA-pinned retired replay")
class RetiredReplayTest(TestCase):
    def test_all_review_projections(self):
        raw = Path(os.environ["P5_BASELINE"]).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), "e654d68671b8345476fe7e2cb396c13f09f399200ec0abaa44047d195cb8b93a")
        rows = json.loads(raw)["rows"]
        self.assertEqual(len(rows), 48)
        counts, old, contracts = Counter(), [], {}
        for row in rows:
            q, review, valid = row["q"], row["review"], row["valid"]
            c = contracts[q] = p5.project(review, valid)
            before = legacy.clean_facets(review, valid)
            self.assertEqual(encoded(before), encoded(p5.mapped_facets(c)), q)
            old.append([q, before])
            self.assertEqual([r["part"] for r in c["requirements"]], [f["part"] for f in review["facets"]], q)
            counts.update(x["status"] for x in c["nominations"].values())
        self.assertEqual(digest(old), "82b661144964695bc98877530b9174a39e5562f6ca68707058bcb3c2149eaeef")
        self.assertEqual(counts, dict(NOMINATED=279, PARTIAL_INVALID=5, INVALID=17, UNMATCHED=24))
        self.assertEqual(contracts["W16_EXT_03"]["unmapped"], [f"R{i}" for i in range(1, 11)])
        self.assertEqual(contracts["W16_EXT_11"]["unmapped"], ["R1"])
        mixed = contracts["W12_EXT_17"]
        self.assertEqual(mixed["unmapped"], ["R1", "R4", "R5"])
        self.assertEqual(mixed["nominations"]["R2"]["ids"], ["C1", "C5"])
        self.assertEqual(sum(n["status"] == "PARTIAL_INVALID" for n in mixed["nominations"].values()), 5)
