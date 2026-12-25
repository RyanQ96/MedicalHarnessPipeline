"""Standalone Linux test. Run with python3 -I -S -B as documented in the design."""
import ctypes
import os
import sys


def isolate():
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("use -I -S -B")
    os.environ.update(CUDA_VISIBLE_DEVICES="", HIP_VISIBLE_DEVICES="", ROCR_VISIBLE_DEVICES="",
                      NVIDIA_VISIBLE_DEVICES="void", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    # Install before third-party or repository imports. Kill even native calls.
    lib = ctypes.CDLL("/lib64/libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.seccomp_init(0x7fff0000))  # ALLOW
    if not ctx:
        raise RuntimeError("seccomp_init")
    for name in ("socket socketpair connect bind listen accept accept4 sendto sendmsg sendmmsg "
                 "clone clone3 fork vfork execve execveat io_uring_setup").split():
        nr = lib.seccomp_syscall_resolve_name(name.encode())
        if nr < 0 or lib.seccomp_rule_add(ctx, ctypes.c_uint32(0x80000000), nr, 0):
            raise RuntimeError(name)
    if lib.seccomp_load(ctx):
        raise RuntimeError("seccomp_load")
    lib.seccomp_release(ctx)

    def guard(event, args):
        if (event.startswith(("socket.", "subprocess.")) or event in ("os.system", "os.exec")
                or event == "import" and args[0].split(".")[0] in {"torch", "cupy", "cuda", "jax"}
                or event == "open" and str(args[0]).startswith(("/dev/nvidia", "/dev/kfd", "/dev/dri"))):
            raise SystemExit("forbidden operation " + event)
    sys.addaudithook(guard)


if __name__ != "__main__":
    raise RuntimeError("standalone test only")
isolate()

import json
from hashlib import sha256
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.extend(sys.argv[1:])  # installed offline dependencies only
from jsonschema import Draft202012Validator
import medharness
from medharness import export, full_writer
# State imports the retrieval module. Any actual index access must fail.
sys.modules["tantivy"] = ModuleType("tantivy")
from medharness.pipeline import State

# Only these two existing modules differ. Use the same checkout for unchanged dependencies.
pinned = Path(sys.argv[1]) / "pinned"
for name, digest in {
    "full_writer": "4fc1795ba22714fa47fb99008c4c274f5a5e043a05fa0b203bb430eb2eac742f",
    "relation_witnesses": "38ee255a94e6f310f0533b83cef79e1afe221de6f6933c248f9e821b4fa6f017",
}.items():
    if sha256((pinned / (name + ".py")).read_bytes()).hexdigest() != digest:
        raise RuntimeError(f"expected {name}.py from 6b5c4c1")
baseline = sys.modules["baseline"] = ModuleType("baseline")
baseline.__path__ = [str(pinned), *medharness.__path__]
from baseline import full_writer as BASE


def warehouse():
    s = State("warehouse", "Compare night shift parcel delays with scanners versus paper at Ash, Elm and Oak.")
    for i, (site, left, right) in enumerate([("Ash", 7, 11), ("Elm", 9, 13), ("Oak", 5, 12)], 1):
        key = str(i)
        context = f"{site} warehouse compared scanners with paper on the night shift."
        result = f"At {site}, delays affected {left}% of parcels with scanners versus {right}% with paper."
        s.docs[key] = dict(key=key, pmid=key, title=f"{site} warehouse", year=2025,
                           abstract=context + " " + result)
        ids = []
        for n, text in enumerate((context, result)):
            sid = f"{key}#a{n}"
            s.spans[sid] = dict(key=key, id=sid, text=text, view="abstract", section="Abstract")
            ids.append(sid)
        s.evidence.extend(ids)
        s.answer.append(dict(text=result, spans=ids))
    return s


def singles(s):
    return [dict(uses=[f"U{i}"], text=a["text"].replace("delays", "night shift delays"))
            for i, a in enumerate(s.answer[:3], 1)]


OVERVIEW = "Ash, Elm and Oak each reported lower night shift parcel delay rates with scanners than with paper."


def comparison(s, ids=(1, 2, 3), text=OVERVIEW):
    _, aliases, _ = full_writer.project(s)
    labels = {v: k for k, v in aliases.items()}
    return dict(witnesses=[f"U{i}:" + labels[f"{i}#a1"] for i in ids],
                outcome="night shift parcel delays with scanners versus paper", text=text)


def registered():
    s = warehouse()
    for key in s.docs:
        sid = key + "#a0"
        code = "NCT0000000" + key
        s.spans[sid]["text"] += " " + code
        s.docs[key]["abstract"] = s.spans[sid]["text"] + " " + s.spans[key + "#a1"]["text"]
        s.events.append(dict(stage="study_map", key=key, sources=[sid, key + "#a1"],
                             edges={"identity": [sid]}, registrations={code: [sid]},
                             findings=[dict(result=[key + "#a1"])]))
    return s


def with_overview(*, incoming=False):
    s = registered()
    # The upstream summary is attached to Ash only. B0 can identify its redundant anchor.
    s.answer.append(dict(text=OVERVIEW, spans=list(s.answer[0]["spans"])))
    if incoming:
        s.answer.append(dict(text=OVERVIEW, spans=list(s.evidence)))
    return s


B0 = dict(enabled=True, order="uses_first", revision="preserve_explicit",
          outcome_map="off", relation_completion=True)


def run_case(s, draft, *, module=full_writer, enabled=True, settings=None, local=(), reject=(),
             safe=True, edits=None, truncate=None, vote="bind_lower"):
    opts = dict(enabled=True, order="uses_first", revision="preserve_explicit")
    if enabled is not None:
        opts["clinical_governed"] = enabled
    opts.update(settings or {})
    raw_calls, calls = {}, {}

    def backend(tag, raw):
        if tag in calls:
            raise AssertionError("retry")
        raw_calls[tag] = raw
        wire = json.loads(raw)
        data = calls[tag] = json.loads(wire["messages"][1]["content"])
        if tag == "write":
            value = dict(sentences=draft)
        elif tag == "complete" and "comparisons" in data:
            votes = [dict(result=x["result"], direction="lower") for x in data["comparisons"]]
            if vote == "conflict":
                votes[-1]["direction"] = "unclear"
            if vote == "missing":
                votes.pop()
            value = (dict(decision="keep", witnesses=[]) if vote == "keep"
                     else dict(decision="bind_lower", witnesses=votes))
        elif tag == "complete":
            value = {p["position"]: p["draft"] for p in data["positions"]}
            value.update(edits or {})
        elif tag == "local":
            value = dict(sentences=[dict(index=i, supported=i not in local,
                                         defect="unsupported" if i in local else "")
                                    for i in (case["index"] for case in data["cases"])])
        elif tag == "whole":
            value = dict(reject=list(reject), residual_safe=safe, defect="unsafe" if not safe else "")
        else:
            raise AssertionError(tag)
        return dict(prompt=200, completion=99, finish="length" if tag == truncate else "stop", value=value)

    module.deliver(SimpleNamespace(cfg=dict(full_writer=opts)), s, backend=backend)
    row = export.render(s, "warehouse", "offline")
    if export.verbatim_issues(s) or export.audit([row])["warnings"]:
        raise AssertionError("invalid export")
    return SimpleNamespace(log=s.events[-1], calls=calls, raw=raw_calls, row=row, answer=s.answer)


class WriterTest(unittest.TestCase):
    def test_no_incoming_relationship_three_reports_to_export(self):
        s = warehouse()
        self.assertEqual(s.events, [])
        draft = [comparison(s), *singles(s)]
        edited = OVERVIEW.replace("each reported", "all reported")
        r = run_case(s, draft, edits={"sentence1": edited})
        self.assertEqual(list(r.calls), ["write", "complete", "local", "whole"])
        self.assertEqual(r.log["final_indices"], [1, 2, 3, 4])
        self.assertEqual(r.log["first_draft"][0], dict(text=OVERVIEW, spans=s.evidence))
        self.assertEqual(r.log["candidate"][0], dict(text=edited, spans=s.evidence))
        self.assertEqual(r.log["uses"], [["U1", "U2", "U3"], ["U1"], ["U2"], ["U3"]])
        self.assertEqual(r.calls["write"]["witness_options"][1::2], draft[0]["witnesses"])
        self.assertEqual(set(r.calls["write"]), {"question", "cards", "sources", "witness_options"})
        sources = r.calls["write"]["sources"]
        for i, a in enumerate(r.answer, 1):
            ids = {v: k for k, v in r.log["aliases"].items()}
            expected = {ids[sid]: sources[ids[sid]] for sid in a["spans"]}
            self.assertEqual(r.calls["complete"]["positions"][i-1]["excerpts"], list(expected.values()))
            for cases in [r.calls["local"]["cases"], r.calls["whole"]["answer"]]:
                self.assertEqual(next(x for x in cases if x["index"] == i),
                                 dict(index=i, text=a["text"], excerpts=expected))
            citations = ["1", "2", "3"] if i == 1 else [str(i-1)]
            self.assertEqual(r.row["sentences"][i-1][f"sentence{i}"],
                             dict(text=a["text"], supported_citations=citations))
        for i, ref in enumerate(r.row["references"], 1):
            self.assertEqual(ref["ref_excerpt"], " ... ".join(s.spans[f"{i}#a{n}"]["text"] for n in (0, 1)))
            self.assertEqual(ref["record_id"], f"PMID: {i}")
        self.assertEqual(r.row["response_str"].count("7%"), 1)

    def test_two_outcomes_bound_separately(self):
        s = warehouse()
        s.question = "Compare night shift parcel delays and day shift damage with scanners versus paper at Ash and Elm."
        for i, site in enumerate(("Ash", "Elm"), 1):
            key, sid = str(i), f"{i}#a2"
            text = f"At {site} on days, damage was higher with scanners than with paper."
            s.docs[key]["abstract"] += " " + text
            s.spans[sid] = dict(s.spans[f"{i}#a1"], id=sid, text=text)
            s.answer.append(dict(text=text, spans=[sid]))
            s.evidence.append(sid)
        _, aliases, _ = full_writer.project(s)
        labels = {v: k for k, v in aliases.items()}
        delay = comparison(s, (1, 2), "Ash and Elm reported lower night shift delay rates with scanners than with paper.")
        damage = dict(witnesses=["U4:" + labels["1#a2"], "U5:" + labels["2#a2"]],
                      outcome="day shift damage", text="Ash and Elm reported higher day shift damage with scanners than with paper.")
        r = run_case(s, [delay, damage])
        self.assertEqual([a["spans"] for a in r.answer], [["1#a0", "1#a1", "2#a0", "2#a1"], ["1#a2", "2#a2"]])
        self.assertEqual([entry[f"sentence{i}"]["supported_citations"]
                          for i, entry in enumerate(r.row["sentences"], 1)], [["1", "2"], ["1", "2"]])
        self.assertNotIn("Oak", r.row["response_str"])

    def test_observations_only_and_omission_is_not_rejection(self):
        s = warehouse()
        r = run_case(s, singles(s)[:2])
        self.assertEqual(r.log["status"], "global_checked")
        self.assertEqual(r.log["final_indices"], [1, 2])
        self.assertEqual(r.log["clinical_governed"]["positions"], [])
        self.assertNotIn("Oak", r.row["response_str"])  # supported residual can still omit a requested report
        s = warehouse()
        s.question = "What did Elm report about night shift parcel delays?"
        r = run_case(s, [singles(s)[1]])
        self.assertEqual(r.log["uses"], [["U2"]])
        self.assertEqual(len(r.row["references"]), 1)

    def test_same_trial_is_not_two_independent_sides(self):
        for overlap in ("registration", "name", "doi"):
            with self.subTest(overlap=overlap):
                s = warehouse()
                for key in ("1", "2"):
                    if overlap == "registration":
                        s.docs[key]["abstract"] += " Warehouse test NCT00000000."
                    elif overlap == "doi":
                        s.docs[key]["doi"] = "warehouse/same"
                    else:
                        s.events.append(dict(stage="study_map", key=key, name="Shelf trial"))
                original = s.answer
                r = run_case(s, [comparison(s, (1, 2), "Ash and Elm were independent night shift trials.")])
                self.assertEqual(r.log["reason"], "binding_failure")
                self.assertIs(r.answer, original)
                self.assertEqual(list(r.calls), ["write"])
                self.assertNotIn("independent", r.row["response_str"])

    def test_context_and_stale_excerpts_cannot_supply_extra_sides(self):
        s = warehouse()
        s.events.append(dict(stage="study_map", key="1", edges={"identity": ["1#a0"], "timing": ["1#a1"]},
                             findings=[dict(result=["1#a1"])]))
        s.docs["3"]["abstract"] = "Oak recorded shifts."
        link = comparison(s, (1, 2), "Ash and Elm reported lower night shift delay rates with scanners than with paper.")
        r = run_case(s, [link])
        options = r.calls["write"]["witness_options"]
        self.assertEqual([x for x in options if x.startswith("U1:")], [link["witnesses"][0]])
        self.assertFalse(any(x.startswith("U3:") for x in options))
        self.assertEqual(r.answer[0]["spans"], ["1#a0", "1#a1", "2#a0", "2#a1"])

    def test_duplicate_reports_alone_offer_no_cross_report_syntax(self):
        s = warehouse()
        s.answer.pop()
        for key in ("1", "2"):
            s.docs[key]["abstract"] += " Registration NCT00000000."
        r = run_case(s, singles(s)[:1])
        self.assertNotIn("witness_options", r.calls["write"])
        self.assertEqual(r.log["final_indices"], [1])

    def test_structural_failures_fall_back_without_repair(self):
        s = warehouse()
        triple, atomic = comparison(s), singles(s)
        labels = triple["witnesses"]
        for reason, draft in [
            ("binding_failure", [triple, *atomic[:2]]),
            ("binding_failure", [dict(triple, witnesses=[labels[0], labels[0], labels[2]]), *atomic]),
            ("binding_failure", [dict(atomic[0], uses=["U1", "U2"])]),
            ("write_failure", [dict(triple, witnesses=labels[:1])]),
            ("write_failure", [dict(triple, witnesses=[labels[0], labels[1].replace("U2", "U3")])]),
            ("write_failure", [atomic[0]] * 11),
        ]:
            with self.subTest(draft=draft):
                s = warehouse()
                original, evidence = s.answer, s.evidence
                r = run_case(s, draft)
                self.assertEqual(r.log["reason"], reason)
                self.assertEqual(list(r.calls), ["write"])
                self.assertTrue(r.log["fallback"])
                self.assertIs(s.answer, original)
                self.assertIs(s.evidence, evidence)

    def test_missing_or_unsupported_side_rejected_locally(self):
        for missing in (True, False):
            with self.subTest(missing=missing):
                s = warehouse()
                if not missing:
                    # Card prose is still positive but its cited result is absent.
                    line = s.spans["3#a1"]
                    methods = "Oak recorded night shift parcel delays."
                    s.docs["3"]["abstract"] = s.docs["3"]["abstract"].replace(line["text"], methods)
                    line["text"] = methods
                link = comparison(s, (1, 2) if missing else (1, 2, 3))
                r = run_case(s, [link, *singles(s)], local=(1,))
                claim = r.calls["local"]["cases"][-1]
                self.assertEqual(claim["text"], OVERVIEW)
                excerpts = [x["text"] for x in claim["excerpts"].values()]
                self.assertEqual(len(excerpts), 4 if missing else 6)
                if not missing:
                    self.assertIn(methods, excerpts)
                    self.assertEqual(r.log["flags"][3], ["unlocated_number"])
                kept = [2, 3, 4] if missing else [2, 3]
                self.assertEqual([x["index"] for x in r.calls["whole"]["answer"]], kept)
                self.assertEqual(r.log["final_indices"], kept)
                self.assertNotIn("each reported", r.row["response_str"])
                self.assertFalse(r.log["fallback"])

    def test_whole_rejection_and_unresolved_remainder(self):
        for safe in (True, False):
            s = warehouse()
            original, evidence = s.answer, s.evidence
            r = run_case(s, [comparison(s), *singles(s)], reject=(1,), safe=safe)
            self.assertEqual(r.log["kept"], [1, 2, 3, 4])
            self.assertEqual(r.log["final_indices"], [2, 3, 4] if safe else [])
            self.assertEqual(r.log["fallback"], not safe)
            self.assertNotIn("each reported", r.row["response_str"])
            if not safe:
                self.assertEqual(r.log["status"], "residual_unresolved")
                self.assertIs(s.answer, original)
                self.assertIs(s.evidence, evidence)

    def test_atomic_rejection_retains_only_the_checked_remainder(self):
        s = warehouse()
        r = run_case(s, [comparison(s), *singles(s)], local=(4,))
        self.assertEqual(r.log["kept"], [1, 2, 3])
        self.assertEqual(r.log["final_indices"], [1, 2, 3])
        self.assertEqual(r.answer[0]["spans"], s.evidence)
        self.assertEqual(r.row["sentences"][0]["sentence1"]["supported_citations"], ["1", "2", "3"])
        self.assertNotIn("5%", r.row["response_str"])  # no restoration of rejected atomic detail

    def test_unchanged_downstream_requests_for_same_rows(self):
        s = warehouse()
        sentence = comparison(s, (1, 2), "Ash and Elm reported lower night shift delay rates with scanners than with paper.")
        r = run_case(s, [sentence])
        b = run_case(warehouse(), [dict(uses=["U1", "U2"], text=sentence["text"])], module=BASE, enabled=None)
        self.assertNotEqual(r.raw["write"], b.raw["write"])
        self.assertEqual(list(r.raw), ["write", "complete", "local", "whole"])
        for tag in ("complete", "local", "whole"):
            self.assertEqual(r.raw[tag], b.raw[tag])
        self.assertEqual(r.row, b.row)

    def test_default_and_explicit_off_match_base_bytes_and_decisions(self):
        for settings in ({}, {"relation_witnesses": True}, {"relation_completion": True}):
            for controls in ({}, dict(local=(2,)), dict(reject=(1,)), dict(safe=False),
                             dict(local=(1, 2, 3)), dict(truncate="complete")):
                draft = singles(warehouse())
                b = run_case(warehouse(), draft, module=BASE, enabled=None, settings=settings, **controls)
                for flag in (None, False):
                    with self.subTest(settings=settings, controls=controls, flag=flag):
                        r = run_case(warehouse(), draft, enabled=flag, settings=settings, **controls)
                        self.assertEqual(list(r.raw), list(b.raw))
                        self.assertEqual(r.raw, b.raw)
                        self.assertEqual(r.row, b.row)
                        for k in ("reason", "fallback", "status", "kept", "final_indices", "admitted"):
                            self.assertEqual(r.log.get(k), b.log.get(k))

    def test_existing_witness_syntax_still_needs_three(self):
        for ids, reason in [((1, 2), "write_failure"), ((1, 2, 3), "delivered")]:
            draft = [comparison(registered(), ids)]
            opts = dict(relation_witnesses=True)
            b = run_case(registered(), draft, module=BASE, enabled=None, settings=opts)
            r = run_case(registered(), draft, enabled=False, settings=opts)
            self.assertEqual(r.raw, b.raw)
            self.assertEqual(r.row, b.row)
            self.assertEqual(r.log["reason"], reason)

    def test_incoming_multi_report_stays_on_p1(self):
        def incoming():
            s = warehouse()
            s.answer.append(dict(text=OVERVIEW, spans=list(s.evidence)))
            return s
        draft = singles(warehouse())
        b = run_case(incoming(), draft, module=BASE, enabled=None)
        r = run_case(incoming(), draft)
        self.assertEqual(r.raw, b.raw)
        self.assertEqual(r.log["clinical_governed"]["skip"], "incoming_multi_report")

    def test_full_writer_disabled(self):
        s = warehouse()
        original = s.to_json()
        full_writer.deliver(SimpleNamespace(cfg={"full_writer": {"enabled": False, "clinical_governed": True}}),
                            s, backend=lambda *_: self.fail("disabled Writer made a call"))
        self.assertEqual(s.to_json(), original)

    def test_only_compatible_p1_and_budget(self):
        for settings in (dict(clinical_governed="yes"), dict(relation_completion=1),
                         dict(relation_witnesses=True), dict(order="text_first"),
                         dict(evidence_rebind=True), dict(revision="original")):
            r = run_case(warehouse(), [], settings=settings)
            self.assertEqual(r.raw, {})
            self.assertTrue(r.log["fallback"])
        r = run_case(warehouse(), singles(warehouse()), truncate="write")
        self.assertEqual(r.log["reason"], "write_failure")
        self.assertEqual(r.log["attempts"], 1)
        wire = json.loads(r.raw["write"])
        self.assertEqual(wire["max_tokens"], 2048)
        schema = wire["response_format"]["json_schema"]["schema"]
        Draft202012Validator.check_schema(schema)
        self.assertEqual(schema["properties"]["sentences"]["maxItems"], 10)


class FrozenB0Test(unittest.TestCase):
    def paired(self, factory, draft, *, skip=False, **replies):
        control = run_case(factory(), draft, module=BASE, enabled=None, settings=B0, **replies)
        off = run_case(factory(), draft, enabled=False, settings=B0, **replies)
        self.assertEqual(off.raw, control.raw)
        self.assertEqual(off.row, control.row)
        treatment = run_case(factory(), draft, settings=B0, **replies)
        self.assertEqual(treatment.log["reason"], control.log["reason"])
        self.assertEqual(list(treatment.raw), list(control.raw))
        for tag in control.raw:
            if tag == "write" and not skip:
                self.assertNotEqual(treatment.raw[tag], control.raw[tag])
            else:
                self.assertEqual(treatment.raw[tag], control.raw[tag])
        for field in ("relation_completion", "first_draft", "uses", "candidate", "kept",
                      "final_indices", "admitted", "status", "fallback", "attempts"):
            self.assertEqual(treatment.log.get(field), control.log.get(field), field)
        self.assertEqual(treatment.row, control.row)
        return treatment

    def test_off_path_native_two_three_four_calls(self):
        draft = singles(warehouse())
        invalid = [dict(draft[0], text="Ash reported 99% delayed parcels.")]
        for rows, replies, calls, status, fallback in (
            (invalid, {}, 2, "no_valid_input", True),
            (draft, dict(local=(1, 2, 3)), 3, "local_checked", True),
            (draft, dict(local=(2,)), 4, "global_checked", False),
            (draft, dict(reject=(2,), safe=False), 4, "residual_unresolved", True),
            (draft, dict(reject=(2,)), 4, "global_checked", False),
        ):
            with self.subTest(status=status, replies=replies):
                r = self.paired(warehouse, rows, **replies)
                self.assertEqual(list(r.raw), ["write", "complete", "local", "whole"][:calls])
                self.assertEqual(r.log["status"], status)
                self.assertEqual(r.log["fallback"], fallback)
                self.assertEqual(r.log["relation_completion"]["status"], "off_path")
                if not fallback:
                    self.assertEqual(r.log["final_indices"], [1, 3])

    def test_existing_summary_preserves_old_offer_and_vetoes(self):
        draft = [dict(uses=["U4"], text=OVERVIEW), *singles(warehouse())]
        for vote, status in (("bind_lower", "proposed"), ("conflict", "direction_conflict"),
                             ("missing", "incomplete_or_wrong_order"), ("keep", "keep")):
            with self.subTest(vote=vote):
                accepted = status == "proposed"
                r = self.paired(with_overview, draft, vote=vote, local=() if accepted else (1,))
                self.assertEqual(r.log["relation_completion"]["status"], status)
                self.assertEqual(r.log["excluded_positions"], [])
                self.assertEqual(r.log["first_draft"][0]["spans"], ["1#a0", "1#a1"])
                added = ["2#a1", "3#a1"] if accepted else []
                self.assertEqual(r.log["candidate"][0]["spans"], ["1#a0", "1#a1"] + added)
                self.assertEqual(r.log["final_indices"], [1, 2, 3, 4] if accepted else [2, 3, 4])
                if accepted:
                    self.assertEqual(r.row["sentences"][0]["sentence1"]["supported_citations"], ["1", "2", "3"])

    def test_incoming_skip_keeps_all_bytes_including_offer(self):
        draft = [dict(uses=["U4"], text=OVERVIEW), *singles(warehouse())]
        r = self.paired(lambda: with_overview(incoming=True), draft, skip=True)
        self.assertEqual(r.log["clinical_governed"]["skip"], "incoming_multi_report")
        self.assertEqual(r.log["relation_completion"]["status"], "proposed")

    def test_bound_triple_and_atomic_veto_do_not_reindex_or_rebind(self):
        for local in ((), (3,), (1,)):
            s = with_overview()
            # Put the overview second, with witnesses in a different order than the atomic rows.
            atomic = singles(s)
            link = comparison(s, (3, 1, 2), OVERVIEW.replace("Ash, Elm and Oak", "Oak, Ash and Elm"))
            draft = [atomic[0], link, *atomic[1:]]
            r = run_case(s, draft, settings=B0, local=local)
            self.assertEqual(r.log["reason"], "delivered")
            self.assertEqual(r.log["relation_completion"], dict(status="off_path", plan=None))
            self.assertIn("positions", r.calls["complete"])
            self.assertEqual(r.log["uses"][1], ["U3", "U1", "U2"])
            expected = ["3#a0", "3#a1", "1#a0", "1#a1", "2#a0", "2#a1"]
            self.assertEqual(r.log["candidate"][1]["spans"], expected)
            indices = [i for i in range(1, 5) if i not in local]
            self.assertEqual([a["index"] for a in r.calls["whole"]["answer"]], indices)
            self.assertEqual(r.log["final_indices"], indices)
            self.assertEqual(r.answer[indices.index(2)]["spans"], expected)

    def test_mixed_draft_never_offers_a_reindexed_subset(self):
        # Removing the pair would manufacture an eligible offer for U4.
        s = with_overview()
        pair = comparison(s, (1, 2), "Ash and Elm reported lower night shift delay rates with scanners than with paper.")
        draft = [pair, dict(uses=["U4"], text=OVERVIEW), *singles(s)]
        b = run_case(with_overview(), [dict(uses=["U1", "U2"], text=pair["text"]), *draft[1:]],
                     module=BASE, enabled=None, settings=B0, local=(2,))
        r = run_case(s, draft, settings=B0, local=(2,))
        self.assertEqual(r.log["relation_completion"]["status"], "off_path")
        self.assertEqual(r.log["candidate"][1]["spans"], ["1#a0", "1#a1"])
        self.assertEqual(r.log["final_indices"], [1, 3, 4, 5])
        for tag in ("complete", "local", "whole"):
            self.assertEqual(r.raw[tag], b.raw[tag])
        self.assertEqual(r.row, b.row)

    def test_bad_structure_cannot_be_promoted_by_completion(self):
        s = with_overview()
        original, evidence = s.answer, s.evidence
        r = run_case(s, [comparison(s), *singles(s)[:2]], settings=B0)
        self.assertEqual(list(r.raw), ["write"])
        self.assertEqual(r.log["reason"], "binding_failure")
        self.assertTrue(r.log["fallback"])
        self.assertEqual(r.log["candidate"], [])
        self.assertEqual(r.log["admitted"], [])
        self.assertIs(s.answer, original)
        self.assertIs(s.evidence, evidence)


unittest.main(argv=[sys.argv[0]], verbosity=2)
