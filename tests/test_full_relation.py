"""Fictional warehouses. Scripted votes exercise admission logic, not semantic accuracy."""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import cli, export, full_relation as rel, full_writer, scope_synthesis
from medharness.pipeline import Harness, State


ROOT = Path(__file__).resolve().parents[1]
CFG = cli.load_config(ROOT / "configs/full_relation_1224.toml")
BASE = cli.load_config(ROOT / "configs/full_quality_1224.toml")
LEFT = "At North, scanning versus manual sorting reduced late orders by 4 points in May"
RIGHT = "at South, scanning versus manual sorting reduced late orders by 3 points in May"
SENTENCE = LEFT + ", and similarly " + RIGHT + "."
PRIOR = "Earlier synthesis without a test of interaction."
TAGS = ["relation_write", "relation_left", "relation_right", "relation_local", "relation_whole"]


def incoming(*, right=RIGHT, with_roles=True):
    s = State("inventory", "Did the two depots report the same direction for late orders?")
    cards = {}
    for n, (key, part) in enumerate([("north", LEFT), ("south", right)], 1):
        doc = dict(key=key, pmid=key, title=key.title() + " dispatch", year=2026,
                   abstract=part.capitalize() + ". Late orders missed their promised dispatch window.")
        s.docs[key] = doc
        lines = Harness.spans_of(None, doc)
        s.spans.update({x["id"]: x for x in lines})
        path = [x["id"] for x in lines[1:]]
        card = dict(text="Untrusted finding about " + key + ".", spans=path)
        cards[f"C{n}"] = card
        s.evidence.extend(path)
        if with_roles:
            s.events.append(dict(stage="study_check", candidate=card, key=key,
                                 result_ids=path[:1], response=dict(private_marker="old-check")))
    cards["C3"] = dict(text="Another north observation.", spans=["north#a0"])
    s.events.append(dict(stage="scope_pool", candidates=cards, eligible=list(cards)))
    s.events.append(dict(stage="contrast", response=dict(left="C1", right="C2", kind="mixed", text=PRIOR)))
    s.events.append(dict(stage="contrast_check", response=dict(private_marker="old-verdict")))
    summary = dict(text=PRIOR, spans=list(s.evidence))
    s.answer = list(cards.values()) + [summary]
    s.events.append(dict(stage="scope_merge", relation=summary, selected=list(cards),
                         answer=s.answer, fallback=False))
    return s


def user(raw):
    return json.loads(json.loads(raw)["messages"][1]["content"])


def reply(value):
    return dict(finish="stop", value=value, prompt=400, completion=60)


def original_wire(raw, keep=("U1",)):
    data = user(raw)
    if "cards" in data:
        return reply(dict(sentences=[dict(uses=[k], text=RIGHT.capitalize() + "." if k == "U2"
                                          else LEFT + ".") for k in keep]))
    if "positions" in data:
        return reply({x["position"]: x["draft"] for x in data["positions"]})
    if "cases" in data:
        return reply(dict(sentences=[dict(index=x["index"], supported=True, defect="")
                                     for x in data["cases"]]))
    return reply(dict(reject=[], residual_safe=True, defect=""))


def delivered(keep=("U1",), **kwargs):
    s = incoming(**kwargs)
    full_writer.deliver(SimpleNamespace(cfg=BASE), s, backend=lambda tag, raw: original_wire(raw, keep))
    assert s.events[-1]["fallback"] is False
    return s


def render(s):
    return export.render(s, CFG["team_id"], CFG["submission_id"], CFG["export"]["citation_field"])


class Script:
    def __init__(self, change=None):
        self.calls = {}
        self.change = change

    def __call__(self, tag, raw):
        assert tag == TAGS[len(self.calls)]
        self.calls[tag] = raw
        data = user(raw)
        if tag == "relation_write":
            value = dict(propose=True, sentence=SENTENCE)
            for side, clause in [("left", LEFT), ("right", RIGHT)]:
                value[side] = dict(clause=clause, result=data["sides"][side]["result_options"][:1])
        elif tag in ("relation_left", "relation_right"):
            value = dict(observed=True, scoped=True, supported=True, defect="")
        elif tag == "relation_local":
            value = dict(sentences=[dict(index=data["cases"][0]["index"], supported=True, defect="")],
                         same_endpoint=True, comparable=True, warranted=True)
        else:
            value = dict(reject=[], residual_safe=True, defect="", necessary=True)
        ret = reply(value)
        if self.change:
            self.change(tag, data, ret)
        return ret


def edit(target, **fields):
    def change(tag, data, ret):
        if target == tag:
            ret["value"].update(fields)
    return change


class RecoveryTests(unittest.TestCase):
    def attempt(self, s, status, count, change=None):
        before, submission = deepcopy(s), render(s)
        script = Script(change)
        log = rel.append(SimpleNamespace(cfg=CFG), s, backend=script)
        self.assertEqual(log["status"], status, log)
        self.assertEqual(log["appended"], status == "appended")
        self.assertEqual(log["attempts"], count)
        self.assertEqual(list(script.calls), TAGS[:count])
        self.assertEqual(log["reserved"], (2048 + 3072 * (count - 1)) if count else 0)
        self.assertEqual(before.events, s.events[:len(before.events)])
        for event, (tag, raw) in zip(s.events[len(before.events):-1], script.calls.items(), strict=True):
            self.assertEqual(event["stage"], tag)
            self.assertEqual(event["request_sha256"], sha256(raw).hexdigest())
            self.assertEqual(event["reserved"], json.loads(raw)["max_tokens"])
            for forbidden in [PRIOR, "old-verdict", "old-check", "Untrusted finding"]:
                self.assertNotIn(forbidden, raw.decode())
        self.assertEqual(s.events[-1]["stage"], "full_relation")
        if not log["appended"]:
            self.assertEqual((s.answer, s.evidence, render(s)), (before.answer, before.evidence, submission))
        return log, {k: user(v) for k, v in script.calls.items()}

    def test_actual_scope_compare_projection_and_suffix(self):
        s = incoming()
        s.answer = []
        s.events = s.events[:-3]
        pool = s.events[-1]["candidates"]
        h = SimpleNamespace(cfg=BASE, llm=object())
        replies = [dict(ids=list(pool)), dict(violations=[]),
                   dict(left="C1", right="C2", text=PRIOR, kind="agree"),
                   dict(supported=True, reason="old-verdict")]
        with patch.object(scope_synthesis, "LLM"), patch.object(
                scope_synthesis.study_binding, "ask",
                side_effect=[(x, None, None) for x in replies]):
            scope_synthesis.finish(h, s, (pool, {}, []), "G")
        self.assertEqual(s.events[-1]["relation"]["text"], PRIOR)
        full_writer.deliver(h, s, backend=lambda tag, raw: original_wire(raw))
        self.assertEqual(s.events[-1]["excluded_positions"], [4])
        self.assertEqual(len(s.answer), 1)
        self.attempt(s, "appended", 5)

    def test_read_only_gate_and_trace_roundtrip(self):
        s = delivered()
        snapshot = asdict(s)
        gate = rel.eligibility(State(**json.loads(json.dumps(snapshot))))
        self.assertEqual(gate, rel.eligibility(s))
        self.assertEqual(snapshot, asdict(s))
        self.assertTrue(gate["eligible"])
        self.assertEqual(gate["position"], 4)
        left, right = gate["sides"].values()
        self.assertEqual([left["cid"], right["cid"]], ["C1", "C2"])
        self.assertEqual([left["already_cited"], right["already_cited"]], [True, False])
        self.assertEqual(left["result_options"], left["source_ids"][:1])
        self.assertEqual(len(left["source_ids"]), 2)

    def test_one_side_recovered_verbatim_and_independent(self):
        s = delivered()
        before = render(s)
        log, data = self.attempt(s, "appended", 5)
        self.assertEqual(log["reserved"], 14336)
        self.assertNotIn("South", json.dumps(data["relation_left"]))
        self.assertNotIn("North", json.dumps(data["relation_right"]))
        self.assertEqual(set(data["relation_local"]["cases"][0]["excerpts"]),
                         set(data["relation_left"]["excerpts"]) | set(data["relation_right"]["excerpts"]))
        self.assertNotIn("question", data["relation_local"])
        self.assertEqual(data["relation_local"]["cases"], data["relation_whole"]["answer"][-1:])
        self.assertEqual(data["relation_local"]["cases"][0]["index"], 2)
        self.assertNotIn("existing", data["relation_local"])
        self.assertEqual([x["text"] for x in data["relation_whole"]["answer"]], [LEFT + ".", SENTENCE])
        out = render(s)
        self.assertEqual(before["references"], out["references"][:1])
        self.assertEqual(before["sentences"], out["sentences"][:1])
        self.assertEqual(out["sentences"][1]["sentence2"]["supported_citations"], ["1", "2"])
        self.assertEqual(s.answer[-1]["spans"], ["north#a0", "north#a1", "south#a0", "south#a1"])
        self.assertFalse(export.verbatim_issues(s))
        self.assertFalse(rel.eligibility(s)["eligible"])

    def test_two_separate_results_do_not_change_articles_or_old_order(self):
        s = delivered(("U2", "U1"))
        old = render(s)
        self.attempt(s, "appended", 5)
        new = render(s)
        self.assertEqual(new["references"], old["references"])
        self.assertEqual(new["sentences"][:-1], old["sentences"])
        self.assertEqual(new["sentences"][-1]["sentence3"]["supported_citations"], ["2", "1"])

    def test_existing_article_missing_definition_is_not_expanded(self):
        log, _ = self.attempt(delivered(("U3",)), "skipped", 0)
        self.assertEqual(log["reason"], "would_expand_old_reference")

    def test_provenance_barriers_before_call(self):
        def event(s, stage):
            return next(x for x in s.events if x["stage"] == stage)
        for label, change in [
            ("fallback", lambda s: s.events[-1].update(fallback=True)),
            ("ambiguous", lambda s: s.events.insert(0, event(s, "contrast"))),
            ("overlap", lambda s: [x.update(doi="shared") for x in s.docs.values()]),
            ("no_pair", lambda s: event(s, "scope_merge").update(relation=None)),
            ("unselected", lambda s: event(s, "scope_merge").update(selected=["C1"])),
            ("address", lambda s: s.docs["south"].update(abstract="Altered.")),
            ("self", lambda s: event(s, "contrast")["response"].update(right="C1")),
            ("role", lambda s: s.events.insert(0, dict(s.events[0], result_ids=["north#a0","north#a1"]))),
            ("full", lambda s: setattr(s, "answer", s.answer * 10)),
            ("excluded", lambda s: s.events[-1].update(excluded_positions=[])),
            ("delivery", lambda s: setattr(s, "answer", [dict(text="Other.", spans=["north#a0"])])),
        ]:
            with self.subTest(case=label):
                s = delivered()
                change(s)
                self.attempt(s, "skipped", 0)

    def test_abstention_and_restatement(self):
        blank = dict(clause="", result=[])
        self.attempt(delivered(), "abstained", 1, edit("relation_write", propose=False,
                                                      sentence="", left=blank, right=blank))
        self.attempt(delivered(), "vetoed", 1, edit("relation_write", sentence=LEFT + "."))
        self.attempt(delivered(), "vetoed", 5, edit("relation_whole", necessary=False))

    def test_side_pointer_cannot_name_peer_or_known_definition(self):
        for other in (True, False):
            def change(tag, data, ret):
                if tag == "relation_write":
                    sid = data["sides"]["right" if other else "left"]
                    wrong = sid["result_options"][0] if other else next(
                        x for x in sid["excerpts"] if x not in sid["result_options"])
                    ret["value"]["left"]["result"] = [wrong]
            self.attempt(delivered(), "failed", 1, change)

    def test_duplicate_result_or_orphan_number_does_not_survive(self):
        def duplicate(tag, data, ret):
            if tag == "relation_write":
                ret["value"]["left"]["result"] *= 2
        self.attempt(delivered(), "failed", 1, duplicate)
        self.attempt(delivered(), "vetoed", 1, edit("relation_write",
            sentence=LEFT + ", and across 3 sites " + RIGHT + "."))

    def test_misplaced_or_unsupported_clause(self):
        for clause in [LEFT.replace("4", "3"), "No such clause", RIGHT]:
            def change(tag, data, ret):
                if tag == "relation_write":
                    ret["value"]["left"]["clause"] = clause
                    if "3 points" in clause:
                        ret["value"]["sentence"] = SENTENCE.replace(LEFT, clause)
            self.attempt(delivered(), "vetoed", 1, change)

    def test_methods_and_missing_scope_require_own_votes(self):
        s = delivered(right="At South, a planned test required 3 points as the minimum change in May", with_roles=False)
        self.attempt(s, "vetoed", 3, edit("relation_right", observed=False))
        self.attempt(delivered(), "vetoed", 2, edit("relation_left", scoped=False))

    def test_compatible_numbers_cannot_override_a_negative_relation_vote(self):
        for field, replacement in [("same_endpoint", "late shipments"),
                                   ("comparable", "late orders in the extension period")]:
            phrase = RIGHT.replace("late orders", replacement)
            def change(tag, data, ret):
                if tag == "relation_write":
                    ret["value"]["right"]["clause"] = phrase
                    ret["value"]["sentence"] = SENTENCE.replace(RIGHT, phrase)
                if tag == "relation_local":
                    ret["value"][field] = False
            self.attempt(delivered(right=phrase), "vetoed", 4, change)

    def test_unsupported_link_and_common_error(self):
        def script(allow):
            def change(tag, data, ret):
                if tag == "relation_write":
                    ret["value"]["sentence"] = (LEFT + ", proving an interaction because only one "
                                                "report found significance, while " + RIGHT + ".")
                if tag == "relation_local":
                    ret["value"]["warranted"] = allow
            return change
        self.attempt(delivered(), "vetoed", 4, script(False))
        # If the relation auditor AND Whole miss the overclaim, it can survive.
        self.attempt(delivered(), "appended", 5, script(True))

    def test_incomplete_votes_and_unsafe_or_filtered_combination(self):
        self.attempt(delivered(), "failed", 4, edit("relation_local", sentences=[]))
        self.attempt(delivered(), "failed", 5, edit("relation_whole", reject=[4]))
        for fields in (dict(reject=[1]), dict(reject=[2]), dict(residual_safe=False)):
            self.attempt(delivered(), "vetoed", 5, edit("relation_whole", **fields))

    def test_existing_reference_drift_at_render_prevents_suffix_checks(self):
        s = delivered()
        actual = export.render

        def drift(state, *args):
            result = actual(state, *args)
            if len(state.answer) == 2:
                result["references"][0]["ref_excerpt"] += " unexpected extension"
            return result

        with patch.object(export, "render", drift):
            self.attempt(s, "failed", 1)

    def test_source_response_roles_are_not_accepted_votes(self):
        s = delivered()
        prior = rel.eligibility(s)
        for e in s.events:
            if e["stage"] in ("study_check", "contrast_check"):
                e.pop("response")
                e.pop("accepted", None)
        self.assertEqual(prior, rel.eligibility(s))
        self.attempt(s, "vetoed", 2, edit("relation_left", supported=False))

    def test_failed_or_ambiguous_transport_is_never_retried(self):
        for n, point in enumerate(TAGS, 1):
            def change(tag, data, ret):
                if tag == point:
                    raise TimeoutError
            self.attempt(delivered(), "failed", n, change)
        for updates in [dict(prompt=32000), dict(completion=3073), dict(finish="length")]:
            def invalid(tag, data, ret):
                if tag == "relation_whole":
                    ret.update(updates)
            self.attempt(delivered(), "failed", 5, invalid)

    def test_off_is_inert_and_on_preserves_the_real_writer_prefix(self):
        def run(config):
            h = Harness.__new__(Harness)
            h.cfg = config
            s = incoming()
            h.initial = lambda *args: (s, False)
            h.finish_initial = lambda s, ac: s
            calls, suffix = [], Script()

            def fake(cfg, role, raw):
                calls.append(raw)
                return original_wire(raw) if len(calls) <= 4 else suffix(TAGS[len(calls)-5], raw)

            with patch.object(full_writer, "_local", fake):
                return h.run(s.qid, s.question), calls

        control, old = run(BASE)
        candidate, new = run(CFG)
        self.assertEqual((len(old), len(new)), (4, 9))
        self.assertEqual(old, new[:4])
        self.assertEqual(control.answer, candidate.answer[:-1])
        self.assertEqual(control.events[-1]["stage"], "full_writer")
        self.assertEqual(candidate.events[-1]["status"], "appended")
        snapshot = deepcopy(control)
        self.assertIsNone(rel.append(SimpleNamespace(cfg=BASE), control))
        self.assertEqual(control, snapshot)


if __name__ == "__main__":
    unittest.main()
