"""Warehouse-only contract tests. No corpus, stored responses or model dependency."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from medharness import cli, comparison_completion as completion, export, full_writer
from medharness.pipeline import Harness, State


CONFIG = Path(__file__).resolve().parents[1] / "configs" / "full_quality_1224.toml"
NORTH = ("At North, scanner versus manual picking increased output by 4 picks/hour "
         "(95% CI 1 to 7), a significant increase.")
SOUTH = ("At South, scanner versus manual picking increased output by 3 picks/hour "
         "(95% CI -1 to 7), a nonsignificant increase.")
WEST = "At West, scanner versus manual picking increased output by 8 picks/hour."
BOTH = ("Scanner versus manual picking had higher estimated output at both sites, "
        "significant at North (4 picks/hour, 95% CI 1 to 7) and nonsignificant "
        "at South (3 picks/hour, 95% CI -1 to 7).")
WRONG = "Only North showed significance, proving that site drove the difference."


def inventory(relation):
    s = State("stock", "Compare scanner versus manual picking across warehouses.")
    for name, line in zip(("North", "South", "West"), (NORTH, SOUTH, WEST)):
        key = name.lower()
        sid, anchor = key + "#a1", key + "#a2"
        code = "DEPOT-" + name.upper()
        s.docs[key] = dict(key=key, pmid=key, title=name + " stock", year=2026,
                           abstract=line + " " + code, pub_types=[])
        for i, text in [(sid, line), (anchor, code)]:
            s.spans[i] = dict(id=i, key=key, section="Abstract", view="abstract", text=text)
        s.answer.append(dict(text=name + " reported a gain.", spans=[sid]))
        s.evidence.append(sid)
        s.events.append(dict(stage="study_map", key=key, registrations={code: [anchor]},
                             sources=[sid, anchor], findings=[dict(result=[sid])], edges={}))
    s.events.append(dict(stage="scope_pool", candidates={}, eligible=[]))
    if relation:
        s.answer.insert(0, dict(text="Output was higher with scanners at all three warehouses.",
                                spans=["north#a1"]))
    return s


def payload(raw):
    return json.loads(json.loads(raw)["messages"][1]["content"])


def exercise(*, relation=False, settings=None, revised=BOTH, veto=(), reject=(),
             safe=True, fail=None, decision="bind_higher", no_switch=False):
    """Real late path with a fixed pre-reconsider state and scripted transport."""
    cfg = cli.load_config(CONFIG)
    if no_switch:
        del cfg["full_writer"]["comparison_fidelity"]
    cfg["full_writer"].update(settings or {})
    s = inventory(relation)
    original = deepcopy(s.answer)
    wires = {}

    def transport(config, role, raw):
        tag = "complete" if role == "write" and wires else role
        if tag in wires:
            raise AssertionError("repeat call")
        wires[tag] = raw
        data = payload(raw)
        if tag == "write":
            rows = [(["U1", "U2"], WRONG), (["U3"], WEST)]
            if relation:
                rows = [([f"U{i}"], t) for i, t in enumerate(
                    [original[0]["text"], NORTH, SOUTH, WEST], 1)]
            value = dict(sentences=[dict(uses=ids, text=t) for ids, t in rows])
        elif tag == "complete" and relation:
            value = dict(decision=decision, witnesses=[] if decision == "keep" else [
                dict(result=x["result"], direction="higher") for x in data["comparisons"]])
        elif tag == "complete":
            value = dict(sentence1=revised, sentence2=WEST)
        elif tag == "local":
            value = dict(sentences=[dict(index=x["index"], supported=x["index"] not in veto,
                                         defect="") for x in data["cases"]])
        elif tag == "whole":
            value = dict(reject=list(reject), residual_safe=safe, defect="")
        else:
            raise AssertionError(tag)
        return dict(prompt=200, completion=50, finish="length" if fail == tag else "stop", value=value)

    h = Harness.__new__(Harness)
    h.cfg = cfg
    h.initial = lambda *args: (s, False)
    h.finish_initial = lambda state, acquired: state
    with patch.object(full_writer, "_local", transport):
        out = h.run(s.qid, s.question)
    assert out.events[-1]["stage"] == "full_writer"
    assert next(e for e in out.events if e["stage"] == "reconsider_action")["action"] == "STOP"
    assert [e["request_sha256"] for e in out.events if e["stage"].startswith("full_writer_")] == [
        sha256(raw).hexdigest() for raw in wires.values()]
    assert not export.verbatim_issues(out)
    assert out.events[-1]["original"] == original
    submitted = export.render(out, cfg["team_id"], cfg["submission_id"], cfg["export"]["citation_field"])
    return wires, out.events[-1], submitted


class QualityTests(unittest.TestCase):
    def test_only_target_config_delta(self):
        cfg = cli.load_config(CONFIG)
        expected = cli.load_config(CONFIG.with_name("w15_recheck.toml"))
        self.assertEqual(expected["reconsider"], dict(mode="check", confirm=True))
        self.assertNotIn("full_writer", expected)
        expected["name"] = "full-quality-1224"
        expected["scope_synthesis"].update(complementary=True, guard_challenged_fills=True)
        expected["full_writer"] = dict(enabled=True, order="uses_first", revision="preserve_explicit",
                                       outcome_map="off", relation_completion=True, comparison_fidelity=True)
        self.assertEqual(cfg, expected)

    def test_original_instruction(self):
        self.assertEqual(sha256(completion.PRESERVE_EXPLICIT.encode()).hexdigest(),
                         "828a1cfe31891323688a6c9c33ab330257ce04c2768bd50f476af9e4afe3802e")
        with self.assertRaises(ValueError):
            completion.request("", {}, [], comparison_fidelity=True)

    def test_single_divergence_holding_replies_fixed(self):
        control, base, old_row = exercise(no_switch=True)
        off, _, off_row = exercise(settings=dict(comparison_fidelity=False))
        candidate, audit, row = exercise()
        self.assertEqual((control, old_row), (off, off_row))
        # Independent control run of 6b5c4c1 with this same synthetic backend.
        self.assertEqual([sha256(raw).hexdigest() for raw in control.values()], [
            "1c496bf2525baf5b54783a2fd730e8a0c47a502b9ca1063dacbbdc5a4a52b8a5",
            "831c8e757e49069bfd4bb27b5ef68f935e5cf811c27303ad66104d1193275445",
            "ced289272bbbfe853123984251f3fab76300549caa2d67ab96619b07b32c4ee9",
            "f3fe15b13e578f78bdd52e1f72100921e335532ea5b8083288e88596fe3e55f7",
        ])
        self.assertEqual(list(candidate), ["write", "complete", "local", "whole"])
        self.assertEqual([json.loads(v)["max_tokens"] for v in candidate.values()],
                         [2048, 2048, 3072, 3072])
        self.assertEqual([k for k in candidate if control[k] != candidate[k]], ["complete"])
        new = json.loads(candidate["complete"])
        self.assertEqual(new["messages"][0]["content"], completion.COMPARISON_FIDELITY)
        new["messages"][0]["content"] = completion.PRESERVE_EXPLICIT
        self.assertEqual(json.dumps(new, ensure_ascii=False, separators=(",", ":")).encode(),
                         control["complete"])
        self.assertTrue(audit["comparison_fidelity"])
        self.assertNotIn("comparison_fidelity", base)
        self.assertEqual(base["first_draft"], audit["first_draft"])
        self.assertEqual(audit["relation_completion"]["status"], "off_path")
        self.assertEqual(row, old_row)

    def test_position_boundaries_and_export(self):
        wires, audit, row = exercise()
        first = payload(wires["complete"])["positions"][0]
        self.assertEqual(first["draft"], WRONG)
        self.assertEqual([x["text"] for x in first["excerpts"]], [NORTH, SOUTH])
        self.assertEqual(audit["candidate"][0]["spans"], ["north#a1", "south#a1"])
        self.assertEqual(audit["final_indices"], [1, 2])
        self.assertFalse(audit["fallback"])
        self.assertEqual(row["sentences"][0]["sentence1"], dict(text=BOTH, supported_citations=["1", "2"]))
        self.assertEqual([x["ref_excerpt"] for x in row["references"]], [NORTH, SOUTH, WEST])

    def test_true_offer_binding_and_keep_unchanged(self):
        for decision, status, links in [("bind_higher", "proposed", ["1", "2", "3"]), ("keep", "keep", ["1"])]:
            with self.subTest(decision=decision):
                ctrl, _, old_row = exercise(relation=True, decision=decision, no_switch=True)
                calls, audit, row = exercise(relation=True, decision=decision)
                self.assertEqual((calls, row), (ctrl, old_row))
                self.assertEqual(sha256(calls["complete"]).hexdigest(),
                                 "e065652bcc29879c85abc80517ad853850a9ecba3c2137e4895a4147ab11d695")
                self.assertEqual(audit["relation_completion"]["status"], status)
                self.assertNotIn("comparison_fidelity", audit)
                self.assertEqual(row["sentences"][0]["sentence1"]["supported_citations"], links)
                self.assertEqual([r["text"] for r in audit["candidate"]],
                                 [r["text"] for r in audit["first_draft"]])
                self.assertEqual(audit["attempts"], 4)

    def test_wrong_modes_never_issue(self):
        for changes in [dict(relation_completion=False), dict(order="text_first"),
                        dict(relation_witnesses=True), dict(outcome_map="map"),
                        dict(inline_card_evidence=True), dict(evidence_menu=True),
                        dict(evidence_rebind=True), dict(comparison_fidelity="yes")]:
            with self.subTest(changes=changes):
                wires, audit, _ = exercise(settings=changes)
                self.assertEqual(wires, {})
                self.assertTrue(audit["fallback"])

    def test_condition_supplied_only_by_neighbor_is_unlocated(self):
        calls, audit, row = exercise(revised="North gained 8 picks/hour.")
        self.assertEqual(audit["flags"], [["unlocated_number"], []])
        self.assertEqual([c["index"] for c in payload(calls["local"])["cases"]], [2])
        self.assertEqual([c["index"] for c in payload(calls["whole"])["answer"]], [2])
        self.assertFalse(audit["fallback"])
        self.assertEqual([r["ref_excerpt"] for r in row["references"]], [WEST])

    def test_vetoes_apply_to_the_actual_combination(self):
        for kwargs, seen in [(dict(veto=[1]), [2]), (dict(reject=[1]), [1, 2])]:
            calls, audit, row = exercise(revised=WRONG, **kwargs)
            self.assertEqual([x["index"] for x in payload(calls["whole"])["answer"]], seen)
            self.assertEqual(audit["final_indices"], [2])
            self.assertEqual(row["sentences"], [{"sentence1": dict(text=WEST, supported_citations=["1"])}])

    def test_failure_preserves_pre_writer_answer(self):
        for kwargs, attempts in [(dict(veto=[1, 2]), 3), (dict(safe=False), 4),
                                 (dict(reject=[7]), 4), (dict(fail="complete"), 2),
                                 (dict(fail="whole"), 4)]:
            with self.subTest(kwargs=kwargs):
                calls, audit, row = exercise(**kwargs)
                self.assertTrue(audit["fallback"])
                self.assertEqual(audit["admitted"], [])
                self.assertEqual(len(calls), attempts)
                self.assertEqual(audit["attempts"], attempts)
                self.assertEqual([next(iter(x.values()))["text"] for x in row["sentences"]],
                                 [r["text"] for r in audit["original"]])

    def test_changed_completion_is_checked_afresh(self):
        calls, _, _ = exercise()
        changed, audit, _ = exercise(revised=WRONG, reject=[1])
        self.assertEqual(changed["complete"], calls["complete"])
        self.assertNotEqual(changed["local"], calls["local"])
        self.assertNotEqual(changed["whole"], calls["whole"])
        self.assertEqual(payload(changed["whole"])["answer"][0]["text"], WRONG)
        self.assertEqual(audit["final_indices"], [2])

    def test_double_false_accept_is_still_possible(self):
        # Control-flow counterexample, no claim about actual verifier behavior.
        _, audit, row = exercise(revised=WRONG)
        self.assertFalse(audit["fallback"])
        self.assertEqual(row["sentences"][0]["sentence1"]["text"], WRONG)


if __name__ == "__main__":
    unittest.main()
