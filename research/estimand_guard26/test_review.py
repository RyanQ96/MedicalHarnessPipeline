"""Invented records, upstream checks and replies. No reader, Writer or verifier calls."""
from copy import deepcopy
import sys
from types import ModuleType, SimpleNamespace
import unittest

# Native pipeline imports index eagerly. This test process needs only spans_of.
_stub = ModuleType("tantivy")
sys.modules.setdefault("tantivy", _stub)
try:
    from medharness import _writer_contract as protocol, full_writer, study_binding
    from medharness.pipeline import Harness
    from research.estimand_guard26.review import prepare, validate
finally:
    if sys.modules.get("tantivy") is _stub:
        sys.modules.pop("tantivy")


EFFECT = "HR 0.72 (95% CI 0.54–0.96)"
CURL = f"The first leaf curl had {EFFECT}."
CLAIM = CURL.replace("first ", "")
SLEEP = "In the per-protocol analysis, sleep onset had RR 1.24 (95% CI 1.10 to 1.50)."


def example(source=CURL, claim=CLAIM, *, card=None, other=None):
    s = SimpleNamespace(question=None, docs={}, spans={}, answer=[], events=[])
    for n, result in enumerate([source] + ([other] if other else []), 1):
        key, name = f"paper{n}", ("GROVE", "MIST")[n-1]
        doc = dict(key=key, pmid=key, title=f"{name} study", year=None,
                   abstract=f"The {name} study compared two conditions.\n{result}")
        s.docs[key] = doc
        lines = Harness.spans_of(None, doc)
        s.spans.update({sp["id"]: sp for sp in lines})
        text = card if n == 1 and card is not None else result
        finding = dict(text=text, result=[3], context=[2])
        node = study_binding.graph(lines, dict(name=name, identity=2, findings=[finding]))
        sid, context = lines[2]["id"], lines[1]["id"]
        row = dict(text=text, spans=[sid, context])
        s.answer.append(row)
        s.events.extend([
            dict(stage="report_read", key=key, sources=node["sources"], error=None),
            dict(stage="study_map", error=None, **node),
            dict(stage="study_check", key=key, candidate_id=f"P{n}R1", repair=False,
                 candidate=deepcopy(row), result_ids=[sid], accepted=True, flags=[], error=None,
                 response=dict(supported=True, reason="")),
        ])
    payload, aliases, excluded = full_writer.project(s)
    summary = dict(original=s.answer, aliases=aliases, excluded_positions=excluded,
                   candidate=[], uses=[], flags=[])
    s.answer = None  # Accidentally reading delivered rows should break these tests.
    s.events.append(dict(stage="scope_pool"))

    def append(text, *uses):
        expanded, = full_writer.expand(payload, dict(sentences=[dict(text=text, uses=list(uses))]))
        summary["uses"].append(list(uses))
        summary["candidate"].append(dict(text=text, spans=[aliases[i] for i in expanded["source_ids"]]))
        summary["flags"].append(protocol.issues(expanded, payload["sources"]))

    append(claim, "U1")
    return s, summary, append


def negative(status):
    return dict(status=status, source="", role="none", phrase="", before="")


def loss(**changes):
    return dict(dict(status="material_loss", source="paper1#a1", role="endpoint",
                     phrase="first", before="leaf"), **changes)


class Review(unittest.TestCase):
    def request(self, s, summary):
        result = prepare(s, summary)
        self.assertEqual(result["status"], "ready", result)
        return result["request"]

    def check(self, s, summary, sent, first, **others):
        return validate(s, summary, sent, dict(case=sent["data"]["case"], C1=first, **others))

    def test_one_reversible_insertion(self):
        cases = [(CURL, CLAIM, loss()),
                 (SLEEP, SLEEP.replace("per-protocol ", ""),
                  loss(phrase="per-protocol", role="population", before="analysis")),
                 ("The masked review of chimes found OR 1.35.", "The review of chimes found OR 1.35.",
                  loss(phrase="masked", role="analysis", before="review"))]
        for text, claim, item in cases:
            with self.subTest(text=text):
                s, summary, _ = example(text, claim)
                saved = deepcopy((s, summary))
                sent = self.request(s, summary)
                out = self.check(s, summary, sent, item)
                self.assertEqual(out["admission"], "not_run")
                edit = out["proposal"]
                self.assertIsNotNone(edit, out)
                start, insert = edit["start"], edit["insert"]
                self.assertEqual(claim[:start] + insert + claim[start:], text)
                self.assertEqual(text[:start] + text[start+len(insert):], claim)
                self.assertEqual(edit["spans"], summary["candidate"][0]["spans"])
                edit["spans"].reverse()
                self.assertEqual((s, summary), saved)

    def test_complete_candidate_grouped_with_draft_no_downstream_inputs(self):
        s, summary, append = example(other=SLEEP)
        append(CURL, "U1")
        append(SLEEP, "U2")
        append("The study described a different observation.", "U1")
        summary["first_draft"] = deepcopy(summary["candidate"])
        summary["first_draft"][0]["text"] = CURL
        sent = self.request(s, summary)
        data = sent["data"]
        self.assertEqual([g["claims"] for g in data["groups"]], [["C1", "C2"], ["C3"]])
        self.assertEqual(len(data["candidate"]), 4)
        self.assertEqual(data["candidate"][0]["draft"], CURL)
        self.assertEqual(data["candidate"][0]["text"], CLAIM)
        summary.update(admitted=[], kept=[], final_indices=[], fallback=True)
        s.events.append(dict(stage="full_writer_local", invalid=object()))
        s.question = s.answer = object()
        self.assertEqual(sent, self.request(s, summary))
        out = self.check(s, summary, sent, loss(before=""), C2=negative("preserved"), C3=negative("unknown"))
        self.assertIsNone(out["proposal"])
        self.assertEqual(out["reviews"]["C3"]["status"], "unknown")
        edits = self.check(s, summary, sent, loss(), C2=negative("preserved"), C3=negative("unknown"))
        self.assertIsNone(edits["proposal"])

    def test_dropped_statistic_unrelated_modifier_and_paraphrase(self):
        alarm = f"The alarm failure had {EFFECT}."
        cases = [(f"Median follow-up was 8 weeks; {alarm}", alarm, "omitted_observation", "Median"),
                 (f"With first-line treatment, itching had {EFFECT}.",
                  f"With treatment, itching had {EFFECT}.", "nonmaterial", "first"),
                 (CURL, f"Initial leaf curl had {EFFECT}.", "preserved", "first"),
                 (CURL.replace("curl", "curl or wilt"), CLAIM.replace("curl", "curl or wilt"),
                  "ambiguous", "first")]
        for source, claim, status, phrase in cases:
            s, summary, _ = example(source, claim)
            sent = self.request(s, summary)
            out = self.check(s, summary, sent, negative(status))
            self.assertEqual(out["reviews"]["C1"]["status"], status)
            self.assertIsNone(out["proposal"])
            anchor = "treatment" if status == "nonmaterial" else claim.split()[1]
            self.assertIsNone(self.check(s, summary, sent, loss(phrase=phrase, before=anchor))["proposal"])

    def test_material_loss_needs_both_witnesses(self):
        for source, card in ((CLAIM, CURL), (CURL, CLAIM)):
            s, summary, _ = example(source, card=card)
            sent = self.request(s, summary)
            self.assertEqual(self.check(s, summary, sent, loss())["status"], "abstain")
            self.assertIsNone(self.check(s, summary, sent, negative("card_gap"))["proposal"])

    def test_budget_never_truncates_the_candidate(self):
        s, summary, append = example()
        for _ in range(6):
            append("x" * 4000, "U1")
        self.assertEqual(prepare(s, summary)["reason"], "review budget")

    def test_wrong_or_missing_observation(self):
        for claim in ("Only the observation period was described.", CLAIM.replace("HR", "OR"),
                      CLAIM.replace("0.72", "0.27"), CLAIM.replace("0.96", "0.98"),
                      CLAIM.replace("0.54–0.96", "0.96–0.54"), CLAIM.replace("0.72", "-0.72"),
                      CLAIM.replace("0.72", "0.72%"), CLAIM.replace("leaf", "MIST study leaf")):
            s, summary, _ = example(claim=claim)
            self.assertIsNone(prepare(s, summary)["request"], claim)
        for claim in (CLAIM.replace("curl", "rot"), CLAIM.replace("leaf", "recurrent leaf")):
            s, summary, _ = example(claim=claim)
            self.assertIsNone(self.check(s, summary, self.request(s, summary), loss())["proposal"])

    def test_strict_reply_and_pointer(self):
        s, summary, _ = example()
        sent = self.request(s, summary)
        for item in (loss(status="yes"), loss(status="unknown"), loss(role="none"), loss(role="other"),
                     loss(phrase="First"), loss(phrase="firs"), loss(phrase="0.72"), loss(phrase=""),
                     loss(source="paper1#a0"), loss(source="paper2#a1"), loss(before="curl"),
                     loss(before=True), loss(text=CURL), {}, None, dict(negative("preserved"), role="time")):
            self.assertEqual(self.check(s, summary, sent, item)["status"], "abstain", item)
        self.assertIsNone(validate(s, summary, sent, dict(case="stale", C1=loss()))["proposal"])
        self.assertIsNone(self.check(s, summary, sent, loss(), C2=loss())["proposal"])

    def test_multiple_edits_and_cross_study(self):
        s, summary, append = example(other=SLEEP)
        append(SLEEP.replace("per-protocol ", ""), "U2")
        sent = self.request(s, summary)
        self.assertEqual(len(sent["data"]["groups"]), 2)
        second = loss(source="paper2#a1", phrase="per-protocol", role="population", before="analysis")
        self.assertEqual(self.check(s, summary, sent, loss(), C2=second)["reason"], "multiple insertions")
        append(CLAIM, "U1", "U2")
        mixed = self.request(s, summary)
        self.assertNotIn("C3", mixed["schema"]["properties"])
        self.assertIsNone(self.check(s, summary, mixed, loss(), C2=negative("unknown"))["proposal"])

    def test_stale_paths_and_unchecked_card(self):
        s, summary, append = example()
        append("An unrelated sentence.", "U1")
        summary["first_draft"] = deepcopy(summary["candidate"])
        sent = self.request(s, summary)
        for field in ("candidate", "first_draft", "original"):
            bad = deepcopy(summary)
            bad[field][-1]["spans"].reverse()
            self.assertIsNone(prepare(s, bad)["request"])
        for field in ("aliases", "flags", "uses"):
            self.assertIsNone(prepare(s, dict(summary, **{field: []}))["request"])
        summary["candidate"][1]["text"] = "A changed sentence."
        self.assertIsNone(self.check(s, summary, sent, loss())["proposal"])
        s.events[2]["accepted"] = False
        self.assertIsNone(prepare(s, summary)["request"])
        s.events[2]["accepted"] = True
        s.spans["paper1#a1"]["text"] = CLAIM
        self.assertIsNone(prepare(s, summary)["request"])
