"""Standalone fictional controls. Only python3 -I -S -B test_cpu.py."""
import ctypes
import os
import sys

if __name__ != "__main__" or not (sys.flags.isolated and sys.flags.no_site
                                   and sys.dont_write_bytecode):
    raise SystemExit("standalone -I -S -B required")
os.environ.clear()
os.environ.update(CUDA_VISIBLE_DEVICES="", HIP_VISIBLE_DEVICES="", ROCR_VISIBLE_DEVICES="",
                  NVIDIA_VISIBLE_DEVICES="void", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")


def isolate():
    # Process-local, fail closed, before any science, validator or test imports.
    lib = ctypes.CDLL("/lib64/libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.seccomp_init(0x7fff0000))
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


isolate()
import ast
import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
STDLIB = Path(os.__file__).parent.resolve()
if HERE != Path.cwd() or HERE.name != "cmp25-w1-paired-offline":
    raise SystemExit("wrong test root")
PINS = {}
LOCAL = {HERE / "paired.py", HERE / "INPUTS.sha256", HERE / "test_cpu.py"}


def deny(event, args):
    if (event.startswith(("socket.", "subprocess.", "ctypes.dlopen"))
            or event in {"os.exec", "os.system", "os.fork", "os.posix_spawn", "os.spawn",
                         "os.mkdir", "os.remove", "os.rename", "os.link", "os.symlink"}
            or event == "import" and args[0].split(".")[0] in
            {"torch", "jax", "cupy", "cuda", "transformers", "tantivy", "triton", "numpy"}):
        raise SystemExit("forbidden operation " + event)
    if event == "open":
        file, _, flags = args
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
            raise SystemExit("test writes blocked")
        if isinstance(file, (str, bytes)):
            path = Path(os.fsdecode(file)).resolve()
            if path not in LOCAL and path not in PINS and not path.is_relative_to(STDLIB):
                raise SystemExit("unexpected test read " + str(path))


sys.addaudithook(deny)


def sha(raw):
    return sha256(raw).hexdigest()


manifest = (HERE / "INPUTS.sha256").read_bytes()
if sha(manifest) != "51f71389835a1f7235bc712b2f35e9c1039093f22fcfddfa73aeefd6a92d144e":
    raise SystemExit("source inventory")
for line in manifest.decode().splitlines():
    pin, relative = line.split()
    path = HERE.parent / relative
    if path.resolve() != path:
        raise SystemExit("unexpected source path")
    PINS[path] = pin


def module(name, **attrs):
    m = sys.modules[name] = ModuleType(name)
    vars(m).update(attrs)
    return m


class Schema:
    """Offline strict subset for the exact closed P1 schemas, after the review meter."""

    def __init__(self, schema):
        self.s = schema

    def is_valid(self, value):
        s = self.s
        kind = s["type"]
        keys = dict(object={"properties", "required", "additionalProperties"},
                    array={"minItems", "maxItems", "items"}, string={"minLength", "enum"},
                    boolean=set(), integer=set())
        if set(s) - keys[kind] - {"type"}:
            raise ValueError("unhandled schema")
        if kind == "object":
            return (type(value) is dict and s["additionalProperties"] is False
                    and set(value) == set(s["required"]) == set(s["properties"])
                    and all(Schema(t).is_valid(value[k]) for k, t in s["properties"].items()))
        if kind == "array":
            return (type(value) is list and s.get("minItems", 0) <= len(value) <= s.get("maxItems", len(value))
                    and all(Schema(s["items"]).is_valid(v) for v in value))
        if kind == "string":
            return type(value) is str and len(value) >= s.get("minLength", 0) and value in s.get("enum", [value])
        return type(value) is {"boolean": bool, "integer": int}[kind]


module("jsonschema", Draft202012Validator=Schema)
mh = module("medharness", __path__=[])
paired = module("paired")
exec(compile((HERE / "paired.py").read_bytes(), str(HERE / "paired.py"), "exec"), vars(paired))
BASE = "cmp25-binding-02"
TREES = {"pair_guide": "clinical-pair-guide-25", "clinical_measure": "clinical-measure-25"}


def load(name, directory=BASE, alias=None):
    """Compile digest-checked definitions only. Do not load a service, index or CLI."""
    path = HERE.parent / directory / "medharness" / (name + ".py")
    data = path.read_bytes()
    if sha(data) != PINS[path]:
        raise SystemExit("source drift " + name)
    tree = ast.parse(data)
    if name == "pipeline":
        # Only native State and the pure sentence-address enumerator.
        tree.body = [n for n in tree.body if (
            isinstance(n, ast.ClassDef) and n.name in ("State", "Harness")
            or isinstance(n, ast.ImportFrom) and n.module in ("dataclasses", "corpus")
            or isinstance(n, ast.Import) and n.names[0].name == "time")]
        harness, = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Harness"]
        harness.body = [n for n in harness.body if isinstance(n, ast.FunctionDef) and n.name == "spans_of"]
    elif name == "full_writer":
        tree.body = [n for n in tree.body if not (
            isinstance(n, ast.FunctionDef) and n.name == "_local"
            or isinstance(n, ast.ImportFrom) and n.module == "urllib.parse")]
        for n in tree.body:
            if isinstance(n, ast.ImportFrom) and n.module == "http.client":
                n.names = [a for a in n.names if a.name == "HTTPException"]
    elif name in ("primary", "registry", "corpus", "reader", "pilot"):
        needed = {"primary": {"_EXCLUDE"}, "registry": {"_CODE"},
                  "corpus": {"_BOUNDARY", "_ABBR", "sentences"},
                  "reader": {"QUANTITY", "_exact_offset"}, "pilot": {"audit"}}[name]
        tree.body = [n for n in tree.body if (
            isinstance(n, ast.Import) and n.names[0].name == "re"
            or isinstance(n, ast.ImportFrom) and n.module == "collections"
            or isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in needed
            or isinstance(n, ast.FunctionDef) and n.name in needed)]
    m = module("medharness." + (alias or name), __package__="medharness")
    setattr(mh, alias or name, m)
    exec(compile(tree, str(path), "exec"), vars(m))
    return m


for part in ("corpus", "pipeline", "pilot", "export", "_writer_contract", "registry", "reader",
             "primary", "intervals", "grounding", "question_scope", "relation_witnesses",
             "comparison_completion", "relation_completion"):
    load(part)
control = load("full_writer", alias="_control")
p = mh._writer_contract
PAIR, MEASURE = paired.OPTIONS
STEPS = ("write", "complete", "local", "whole")


def choose(option):
    for name in TREES:
        sys.modules.pop("medharness." + name, None)
        vars(mh).pop(name, None)
    flag = option.split("@")[0]
    load("full_writer", TREES[flag])
    return load(flag, TREES[flag])


def config():
    return dict(full_writer=dict(enabled=True, order="uses_first", revision="preserve_explicit",
                                 relation_completion=True, outcome_map="off"),
                llm=dict(model=p.QWEN), verifier=dict(model=p.GPT),
                team_id="fiction", submission_id="offline", export=dict(citation_field="record_id"))


def depot(*, guide=False, measure=True, offer=False):
    """Fictional warehouses only. Numeric keys and address shapes exercise native binding."""
    s = mh.pipeline.State("tiles", "Compare glazed tile counts between lines at the depots.")
    names = ("Azure", "Birch", "Coral")
    for j, name in enumerate(names, 1):
        key = str(90000000000 + j)
        code = "DEPOT-" + name.upper()
        text = f"{name} recorded {'a mean of ' if measure else ''}{j + 3} tiles on line A and 2 on line B."
        doc = s.docs[key] = dict(key=key, pmid=key, pmcid="PMC" + key, title=name + " tiles",
                                 year=2025, abstract=code, pub_types=[])
        if j == 2:
            pid = doc["pmcid"] + ":p1"
            doc["passages"] = {pid: dict(section="Counts", text="Counting began.\n" + text)}
            sid = pid + ".s1"
        else:
            doc["abstract"] += "\n" + text
            sid = key + "#a1"
        anchor = key + "#a0"
        s.spans.update({sp["id"]: sp for sp in mh.pipeline.Harness.spans_of(None, doc)})
        s.events.append(dict(stage="study_map", key=key, registrations={code: [anchor]},
                             sources=[sid, anchor], findings=[dict(result=[sid])], edges={}))
        s.answer.append(dict(text=f"{name} reported more tiles on line A.", spans=[sid]))
        s.evidence.extend([anchor, sid])
    if offer:
        s.answer.insert(0, dict(text="Line A had higher counts at all depots.", spans=s.answer[0]["spans"][:]))
    candidates = {f"C{i}": r for i, r in enumerate(s.answer, 1)}
    ids = list(candidates)
    s.events.append(dict(stage="scope_pool", candidates=candidates, eligible=ids,
                         facets=[dict(part="counts", ids=ids)]))
    if guide:
        relation = dict(text="Azure and Birch both counted more tiles on line A than line B.",
                        spans=s.answer[0]["spans"] + s.answer[1]["spans"])
        s.answer.append(relation)
        s.events.extend([
            dict(stage="scope_pick", error=None, response=dict(ids=ids)),
            dict(stage="scope_revision", error=None, response=dict(violations=[])),
            dict(stage="contrast", error=None, response=dict(
                kind="agree", left="C1", right="C2", text=relation["text"])),
            dict(stage="contrast_check", error=None, response=dict(supported=True)),
            dict(stage="scope_merge", fallback=False, selected=ids, relation=relation, answer=s.answer),
            dict(stage="dependency_decision", index=4, removed=False),
        ])
    else:
        s.events.append(dict(stage="scope_merge", fallback=False, selected=ids,
                             relation=None, answer=s.answer))
    s.events.append(dict(stage="reconsider_action"))
    return s


def project(s):
    t = s.to_json()
    t["original"] = t.pop("answer")
    t["prior_evidence"] = t.pop("evidence")
    return t


def canonical(data):
    return sha(json.dumps(data, ensure_ascii=False, allow_nan=False,
                          sort_keys=True, separators=(",", ":")).encode())


def args_for(option=MEASURE, s=None, script=None):
    science = choose(option)
    if s is None:
        s = depot(guide=option == PAIR)
    t, cfg = project(s), config()
    payload, _, _ = control.project(s)
    plain = candidate = None
    if payload["cards"]:
        plain = sha(p.wire("write", control.instruction(cfg["full_writer"]), payload, p.schema(payload, "B")))
        if option == PAIR:
            candidate = science.reconstruct(s)["guided_w1_sha256"]
        else:
            candidate = sha(science.reconstruct(s, enabled=True))
    release = paired.Release(s.qid, paired.CONTROL, canonical(t), canonical(t["events"]),
                             canonical(cfg), plain)
    return dict(release=release, trace=t, option=option, cfg=cfg, science=science,
                expected_w1_sha256=candidate, transport=script or Script())


def payload(raw):
    return json.loads(json.loads(raw)["messages"][1]["content"])


def ordinary():
    return dict(sentences=[
        dict(uses=["U1", "U1"], text="Azure counted more tiles on line A."),
        dict(uses=["U2"], text="Birch recorded more tiles on line A."),
        dict(uses=["U1", "U2"], text="Both depots counted more tiles on line A."),
    ])


def relation_draft(s):
    return dict(sentences=[dict(uses=[f"U{i}"], text=row["text"] if i == 1
                                else s.spans[row["spans"][0]]["text"])
                           for i, row in enumerate(s.answer, 1)])


class Script:
    def __init__(self, *, draft=None, edits=None, veto=(), reject=(), safe=True, hook=None):
        self.draft = draft or ordinary()
        self.edits, self.veto, self.reject = edits or {}, veto, reject
        self.safe, self.hook = safe, hook
        self.calls = []

    def __call__(self, step, raw):
        self.calls.append((step, raw))
        data = payload(raw)
        if step == "write":
            value = deepcopy(self.draft)
        elif step == "complete":
            if "positions" in data:
                value = {x["position"]: self.edits.get(x["position"], x["draft"]) for x in data["positions"]}
            else:
                value = dict(decision="bind_higher", witnesses=[
                    dict(result=x["result"], direction="higher") for x in data["comparisons"]])
        elif step == "local":
            value = dict(sentences=[dict(index=x["index"], supported=x["index"] not in self.veto,
                                         defect="LOCAL_FICTION_ONLY") for x in data["cases"]])
        elif step == "whole":
            value = dict(reject=list(self.reject), residual_safe=self.safe, defect="WHOLE_FICTION_ONLY")
        else:
            raise AssertionError("unexpected step")
        response = dict(model=p.QWEN if step in STEPS[:2] else p.GPT, status=200,
                        prompt=101, completion=17, finish="stop", value=value)
        if self.hook:
            self.hook(step, response)
        return response


def native(fw, state, cfg, script):
    """Independent synthetic differential. Never called by paired.run."""
    s = deepcopy(state)

    def backend(step, raw):
        response = script(step, raw)
        return {k: response[k] for k in ("prompt", "completion", "finish", "value")}

    fw.deliver(NS(cfg=cfg), s, backend=backend)
    if mh.export.verbatim_issues(s):
        raise AssertionError("reference verbatim")
    row = mh.export.render(s, cfg["team_id"], cfg["submission_id"], cfg["export"]["citation_field"])
    if mh.export.audit([row])["warnings"]:
        raise AssertionError("reference audit")
    return s, (json.dumps(row, ensure_ascii=False) + "\n").encode()


class Offline(unittest.TestCase):
    def abort(self, args, count, label=None):
        with self.assertRaises(paired.Abort) as caught:
            paired.run(**args)
        error = caught.exception
        self.assertEqual(len(args["transport"].calls), count)
        self.assertEqual(len(error.attempts), count)
        self.assertIsNone(error.__context__)
        if label:
            self.assertEqual(str(error), label)
        return error

    def test_real_deliver_to_export(self):
        for option in (PAIR, MEASURE):
            with self.subTest(option=option):
                s = depot(guide=True)
                args = args_for(option, s, Script(edits={"sentence2": "Birch recorded 5 tiles on line A."}))
                before = deepcopy([args["cfg"], args["trace"]])
                cfg = deepcopy(args["cfg"])
                cfg["full_writer"][option.split("@")[0]] = True
                original = deepcopy(args["transport"])
                direct = deepcopy(args["transport"])
                _, baseline = native(control, s, args["cfg"], original)
                reference, answer = native(mh.full_writer, s, cfg, direct)
                with patch.object(mh.full_writer, "deliver", wraps=mh.full_writer.deliver) as invoke:
                    result = paired.run(**args)
                    invoke.assert_called_once()
                self.assertEqual(before, [args["cfg"], args["trace"]])
                self.assertTrue(invoke.call_args.kwargs["backend"].closed)
                self.assertEqual(direct.calls, args["transport"].calls)
                self.assertEqual(original.calls[1:], direct.calls[1:])
                self.assertNotEqual(original.calls[0], direct.calls[0])
                self.assertEqual(sha(original.calls[0][1]), args["release"].control_w1_sha256)
                self.assertEqual(sha(direct.calls[0][1]), args["expected_w1_sha256"])
                self.assertEqual(result.answer_bytes, answer)
                self.assertEqual(answer, baseline)
                self.assertEqual(sha(answer), result.summary["export_sha256"])
                self.assertEqual(canonical(result.trace), result.summary["trace_sha256"])
                self.assertEqual(canonical(list(result.attempts)), result.summary["attempts_sha256"])
                self.assertEqual(result.trace["evidence"], reference.evidence)
                self.assertEqual(result.trace["collapsed_uses_positions"], [1])
                self.assertEqual(result.trace["excluded_positions"], [4])
                self.assertEqual(result.trace["linked_evidence"], s.answer[3]["spans"])
                self.assertEqual(result.summary["completion_path"], "ordinary")
                self.assertEqual(result.summary["coverage"]["linked"], 2)
                self.assertEqual(result.summary["coverage"]["refs"], 2)
                self.assertEqual(result.summary["prompt"], 404)
                self.assertEqual(result.summary["completion"], 68)
                self.assertEqual([r["step"] for r in result.attempts], list(STEPS))
                self.assertEqual([r["reserved"] for r in result.attempts], [2048, 2048, 3072, 3072])
                self.assertEqual([r["request"] for r in result.attempts], [sha(raw) for _, raw in direct.calls])
                self.assertNotIn("FICTION_ONLY", repr(result))
                self.assertNotIn("messages", repr(result))

    def test_both_off_paths_and_no_cards(self):
        for opt in (PAIR, MEASURE):
            for kind in ("unchanged_w1", "no_single_report"):
                with self.subTest(opt=opt, kind=kind):
                    s = depot(measure=False)
                    if kind == "no_single_report":
                        s.answer = [dict(text="The depots reported tile counts.", spans=[
                            r["spans"][0] for r in s.answer])]
                    args = args_for(opt, s)
                    self.assertEqual(args["release"].control_w1_sha256, args["expected_w1_sha256"])
                    with patch.object(mh.full_writer, "deliver") as deliver, patch.object(mh.export, "render") as render:
                        out = paired.run(**args)
                        deliver.assert_not_called()
                        render.assert_not_called()
                    self.assertTrue(out.summary["noop"])
                    self.assertEqual(out.summary["reason"], kind)
                    self.assertEqual((out.answer_bytes, out.trace, out.attempts), (None, None, ()))
                    self.assertEqual(args["transport"].calls, [])
                    args["expected_w1_sha256"] = "f" * 64
                    self.abort(args, 0, "W1 pins")

    def test_signed_prefixes_and_fallback(self):
        bad = {f"sentence{i}": "The depot reported 999 tiles." for i in range(1, 4)}
        cases = [
            (dict(edits=bad), 2, "no_valid_input", []),
            (dict(veto=[1, 2, 3]), 3, "local_checked", []),
            (dict(reject=[1, 2, 3]), 4, "global_checked", []),
            (dict(reject=[2], safe=False), 4, "residual_unresolved", []),
            (dict(reject=[2, 2]), 4, "bad_indices", []),
            (dict(reject=[4]), 4, "bad_indices", []),
            (dict(veto=[1], reject=[1]), 4, "bad_indices", []),
            (dict(veto=[1], reject=[3]), 4, "global_checked", [2]),
            (dict(edits={"sentence2": bad["sentence2"]}, reject=[1]), 4, "global_checked", [3]),
        ]
        for opt in (MEASURE, PAIR):
            for script, count, status, final in cases:
                with self.subTest(opt=opt, script=script):
                    state = depot(guide=True)
                    args = args_for(opt, state, Script(**script))
                    cfg = deepcopy(args["cfg"])
                    cfg["full_writer"][opt.split("@")[0]] = True
                    direct = Script(**script)
                    reference, encoded = native(mh.full_writer, state, cfg, direct)
                    out = paired.run(**args)
                    self.assertEqual(out.answer_bytes, encoded)
                    self.assertEqual(out.trace["evidence"], reference.evidence)
                    self.assertEqual(out.trace["final_indices"], final)
                    self.assertEqual(out.summary["status"], status)
                    self.assertEqual(out.summary["attempts"], count)
                    self.assertEqual(out.summary["fallback"], not final)
                    self.assertEqual([t for t, _ in args["transport"].calls], list(STEPS[:count]))
                    self.assertEqual(args["transport"].calls, direct.calls)
                    if not final:
                        self.assertEqual(out.summary["reason"], "empty_after_admission")
                        self.assertEqual(out.trace["answer_sha256"], canonical(state.answer))
                        self.assertEqual(out.trace["evidence"], state.evidence)
                        self.assertEqual(out.summary["coverage"]["exported"], 4)
                    else:
                        self.assertEqual(out.summary["reason"], "delivered")
                        self.assertEqual(out.summary["coverage"]["exported"], 1)

    def test_relation_completion_as_offered_and_exported(self):
        for rejection, veto, safe in (([], [], True), ([1], [], True), ([], [1], True), ([], [], False)):
            with self.subTest(rejection=rejection, veto=veto, safe=safe):
                s = depot(offer=True)
                script = Script(draft=relation_draft(s), veto=veto, reject=rejection, safe=safe)
                args = args_for(s=s, script=script)
                direct = deepcopy(script)
                cfg = deepcopy(args["cfg"])
                cfg["full_writer"]["clinical_measure"] = True
                reference, encoded = native(mh.full_writer, s, cfg, direct)
                result = paired.run(**args)
                self.assertEqual(result.answer_bytes, encoded)
                self.assertEqual(direct.calls, script.calls)
                self.assertEqual(len(payload(script.calls[1][1])["comparisons"]), 3)
                self.assertEqual(result.summary["completion_path"], "relation_completion")
                self.assertEqual(result.summary["relation_status"], "proposed")
                self.assertEqual(result.trace["linked_by_sentence"], [x["spans"] for x in reference.answer])
                self.assertEqual(result.summary["exported_additions"], 2 if safe and not (veto or rejection) else 0)
                self.assertNotIn("witnesses", repr(result))
                self.assertNotIn("bind_higher", repr(result))
                if result.summary["exported_additions"]:
                    row = json.loads(result.answer_bytes)
                    self.assertEqual(row["sentences"][0]["sentence1"]["supported_citations"], ["1", "2", "3"])
                if not safe:
                    self.assertTrue(result.summary["fallback"])
                    self.assertEqual(result.trace["linked_by_sentence"][0], s.answer[0]["spans"])

    def test_relation_keep_and_conflict(self):
        for kind in ("keep", "incomplete_or_wrong_order", "direction_conflict"):
            def change(step, r):
                if step == "complete":
                    v = r["value"]
                    if kind == "keep":
                        v.update(decision="keep", witnesses=[])
                    elif kind == "direction_conflict":
                        v["witnesses"][0]["direction"] = "lower"
                    else:
                        v["witnesses"].reverse()
            s = depot(offer=True)
            out = paired.run(**args_for(s=s, script=Script(draft=relation_draft(s), hook=change)))
            self.assertEqual(out.summary["relation_status"], kind)
            self.assertEqual(out.trace["linked_by_sentence"][0], s.answer[0]["spans"])
            self.assertEqual(out.summary["exported_additions"], 0)

    def test_missing_local_index_is_native_unresolved(self):
        def missing(step, row):
            if step == "local":
                row["value"]["sentences"].pop()
        result = paired.run(**args_for(script=Script(hook=missing)))
        self.assertEqual([r["step"] for r in result.attempts], list(STEPS[:3]))
        self.assertEqual(result.summary["status"], "local_unresolved")
        self.assertTrue(result.summary["fallback"])

    def test_actual_links_and_reversed_local_order(self):
        s = depot(guide=True)
        args = args_for(PAIR, s, Script(veto=[1], reject=[3]))
        result = paired.run(**args)
        calls = args["transport"].calls
        self.assertEqual([r["index"] for r in payload(calls[2][1])["cases"]], [3, 2, 1])
        self.assertEqual([r["index"] for r in payload(calls[3][1])["answer"]], [2, 3])
        self.assertEqual(result.trace["target"]["pair"], ["U1", "U2"])
        self.assertEqual(result.trace["final_indices"], [2])
        self.assertEqual(result.trace["linked_evidence"], s.answer[1]["spans"])
        self.assertEqual(result.trace["evidence"], s.evidence)
        self.assertEqual(json.loads(result.answer_bytes)["references"][0]["ref_excerpt"],
                         s.spans[s.answer[1]["spans"][0]]["text"])
        self.assertEqual(result.summary["coverage"]["refs"], 1)
        self.assertEqual(result.summary["coverage"]["linked"], 1)

    def test_newly_bound_evidence_and_utf8(self):
        s = depot()
        s.evidence = s.evidence[:1]
        s.question += " Compare café tiles."
        args = args_for(s=s, script=Script(reject=[3]))
        args["cfg"]["export"]["citation_field"] = "citation"
        args["release"] = replace(args["release"], cfg_sha256=canonical(args["cfg"]))
        result = paired.run(**args)
        self.assertEqual(result.trace["evidence"], s.evidence + [x["spans"][0] for x in s.answer[:2]])
        self.assertIn("café".encode(), result.answer_bytes)
        self.assertIn("citation", json.loads(result.answer_bytes)["references"][0])
        self.assertEqual(len(result.answer_bytes.splitlines()), 1)

    def test_control_and_expected_pins(self):
        args = args_for()
        release = args["release"]
        for field, value in (("control_commit", "f" * 40), ("qid", "wrong"),
                             ("cfg_sha256", "a" * 64), ("pre_state_sha256", "b" * 64),
                             ("dependency_sha256", "f" * 64),
                             ("control_w1_sha256", args["expected_w1_sha256"]),
                             ("control_w1_sha256", None)):
            with self.subTest(field=field):
                self.abort(dict(args, release=replace(release, **{field: value})), 0)
        for pin in (release.control_w1_sha256, "A" * 64, "0" * 64, None, True):
            self.abort(dict(args, expected_w1_sha256=pin), 0)
        args = args_for(PAIR, depot(guide=False))
        self.abort(dict(args, release=replace(args["release"], control_w1_sha256="a" * 64)), 0)

    def test_off_config_one_option_and_package(self):
        args = args_for()
        for label in ("clinical_measure", "clinical_measure@7fbcf70", "pair_guide@cf55a72+clinical_measure@55f7cfd",
                      "pair_guide@cf55a72", [PAIR], True):
            self.abort(dict(args, option=label), 0)
        self.abort(dict(args, science=ModuleType(args["science"].__name__)), 0)
        for changes in (dict(clinical_measure=True), dict(pair_guide=True), dict(pair_guide=0),
                        dict(relation_completion=1), dict(enabled=1), dict(order="text_first"),
                        dict(revision="original"), dict(evidence_menu=True), dict(reminder=True),
                        dict(semantic_position=True), dict(outcome_map="map"), dict(extra=False)):
            with self.subTest(changes=changes):
                cfg = config()
                cfg["full_writer"].update(changes)
                rel = replace(args["release"], cfg_sha256=canonical(cfg))
                self.abort(dict(args, cfg=cfg, release=rel), 0)
        cfg = config()
        cfg["llm"]["model"] = p.GPT
        self.abort(dict(args, cfg=cfg, release=replace(args["release"], cfg_sha256=canonical(cfg))), 0)

    def test_reject_downstream_private_and_non_json_even_if_repinned(self):
        args = args_for(PAIR)
        for update in (
            lambda t: t.update(answer=t["original"]), lambda t: t.update(evidence=[]),
            lambda t: t.update(cost={}), lambda t: t.update(receipts=[]),
            lambda t: t["events"].append(dict(stage="full_writer")),
            lambda t: t["events"].append(dict(stage="full_writer_write")),
            lambda t: t["events"].append(dict(stage="local")),
            lambda t: t["events"].append(dict(stage="export")),
            lambda t: t["events"].append(dict(stage="plan", response={})),
            lambda t: t["events"].append(dict(stage="scope_pick", response={"ids": [], "secret": "x"})),
            lambda t: t["events"][0].update(votes=[]),
            lambda t: t["plan"].update(local_votes=[]),
            lambda t: t["docs"][next(iter(t["docs"]))].update(raw_reply="x"),
            lambda t: next(iter(t["docs"].values())).update(answer=[]),
            lambda t: t["events"][0].update(findings=[dict(stage="full_writer")]),
            lambda t: t["events"][0].update(findings=[dict(response={"reject": []})]),
            lambda t: t["done"].append(dict(reasoning="secret")),
            lambda t: t["done"].append("<think>fiction"),
            lambda t: t["original"][0].update(uses=[]),
            lambda t: t["events"].append(dict(stage="dependency_decision", index=True, removed=False)),
        ):
            t = deepcopy(args["trace"])
            update(t)
            release = replace(args["release"], pre_state_sha256=canonical(t), dependency_sha256=canonical(t["events"]))
            self.abort(dict(args, trace=t, release=release), 0)
        for invalid in ((1,), float("nan"), {"bad": {2: "key"}}, object()):
            self.abort(dict(args, trace=dict(args["trace"], done=[invalid])), 0)

    def test_source_address_and_mutated_dependency(self):
        args = args_for(PAIR)
        t = deepcopy(args["trace"])
        t["events"][-2]["removed"] = True
        self.abort(dict(args, trace=t), 0, "release binding")
        rel = replace(args["release"], pre_state_sha256=canonical(t))
        self.abort(dict(args, trace=t, release=rel), 0, "release binding")
        sid = t["original"][0]["spans"][0]
        for field in ("text", "section", "id"):
            t = deepcopy(args["trace"])
            t["spans"][sid][field] = "changed"
            rel = replace(args["release"], pre_state_sha256=canonical(t))
            self.abort(dict(args, trace=t, release=rel), 0, "source address")
        t = deepcopy(args["trace"])
        doc = t["docs"][t["spans"][sid]["key"]]
        doc["abstract"] = "Other line.\n" + doc["abstract"]
        rel = replace(args["release"], pre_state_sha256=canonical(t))
        self.abort(dict(args, trace=t, release=rel), 0, "source address")

    def test_dependency_veto_off_path(self):
        s = depot(guide=True)
        s.events[-2]["removed"] = True
        args = args_for(PAIR, s)
        result = paired.run(**args)
        self.assertEqual(result.summary["reason"], "unchanged_w1")
        self.assertEqual(args["transport"].calls, [])

    def test_immutable_inputs_during_handoff(self):
        for where in ("cfg", "trace", "code"):
            def change(step, _):
                if step == "write":
                    if where == "cfg":
                        args["cfg"]["team_id"] = "mutated"
                    elif where == "trace":
                        args["trace"]["events"][0].update(key="wrong")
                    else:
                        mh.full_writer.expand = lambda *a: []
            args = args_for(script=Script(hook=change))
            self.abort(args, 1, "dependency drift" if where == "code" else "input drift")

    def test_caught_transport_error_stops_at_each_step(self):
        for n, fail in enumerate(STEPS, 1):
            def timeout(step, row):
                if step == fail:
                    raise TimeoutError("FICTION_SECRET")
            args = args_for(script=Script(hook=timeout))
            error = self.abort(args, n, "transport error")
            self.assertNotIn("FICTION_SECRET", repr(error))
            self.assertIsNone(error.attempts[-1]["prompt"])
            self.assertFalse(error.attempts[-1]["valid"])

    def test_invalid_usage_and_malformed_metadata(self):
        bad = [dict(status=200.0), dict(status=201), dict(model="other"), dict(prompt=True),
               dict(completion=0), dict(prompt=-1), dict(completion=2.0), dict(completion=2049),
               dict(prompt=30721), dict(finish="length"), dict(error=None), dict(value=None),
               dict(value={"sentences": []}), dict(value={"sentences": [dict(uses=["U4"], text="x")]}),
               dict(value={"sentences": [dict(uses=["U1"], text="<think>secret")]}),
               dict(value={"sentences": [dict(uses=["U1"], text="x", extra=1)]})]
        for fields in bad:
            with self.subTest(fields=fields):
                args = args_for(script=Script(hook=lambda step, row: row.update(fields)))
                error = self.abort(args, 1)
                self.assertFalse(error.attempts[0]["valid"])

    def test_count_and_context_exact_edges(self):
        def boundary(step, row):
            cap = 2048 if step in STEPS[:2] else 3072
            row.update(prompt=32768 - cap, completion=cap)
        result = paired.run(**args_for(script=Script(hook=boundary)))
        self.assertEqual(result.summary["prompt"] + result.summary["completion"], 4 * 32768)
        for n, fail in enumerate(STEPS, 1):
            for key in ("prompt", "completion"):
                def over(step, row):
                    boundary(step, row)
                    if step == fail:
                        row[key] += 1
                self.abort(args_for(script=Script(hook=over)), n, "usage or context")

    def test_schema_and_binding_errors_cannot_be_vetoes(self):
        for fail, invalid in (
            ("write", dict(sentences=[dict(uses=["U1"], text=" ")])),
            ("complete", dict(sentence1="Missing positions.")),
            ("complete", dict(sentence1=" ", sentence2="Tile.", sentence3="Tile.")),
            ("local", dict(sentences=[dict(index=True, supported=True, defect="")])),
            ("local", dict(sentences=[dict(index=1, supported=1, defect="")])),
            ("whole", dict(reject=[1.0], residual_safe=True, defect="")),
            ("whole", dict(reject=[], residual_safe=True, defect="<analysis>")),
        ):
            def change(step, row):
                if step == fail:
                    row["value"] = invalid
            self.abort(args_for(script=Script(hook=change)), STEPS.index(fail) + 1)

    def test_request_order_byte_and_count_drift(self):
        for option in (MEASURE, PAIR):
            for i, target in enumerate(STEPS):
                for mode in ("step", "bytes", "repeat"):
                    with self.subTest(option=option, target=target, mode=mode):
                        args = args_for(option)
                        native_deliver = mh.full_writer.deliver
                        def corrupt(h, s, *, backend):
                            def send(tag, raw):
                                if tag == target:
                                    if mode == "step":
                                        return backend("rewrite", raw)
                                    if mode == "bytes":
                                        return backend(tag, raw + b" ")
                                    backend(tag, raw)
                                return backend(tag, raw)
                            native_deliver(h, s, backend=send)
                        with patch.object(mh.full_writer, "deliver", corrupt):
                            self.abort(args, i + int(mode == "repeat"))

    def test_mutation_while_delivering(self):
        for key in ("initial", "doc", "event", "answer", "config", "receipt"):
            args = args_for(PAIR)
            native_deliver = mh.full_writer.deliver
            def mutate(h, s, *, backend):
                if key == "initial":
                    s.plan["changed"] = True
                def send(tag, raw):
                    if tag == "complete":
                        if key == "doc":
                            next(iter(s.docs.values()))["title"] += "x"
                        elif key == "event":
                            s.events[-3]["removed"] = True
                        elif key == "answer":
                            s.answer[0]["text"] += "x"
                        elif key == "config":
                            h.cfg["full_writer"]["inline"] = True
                        elif key == "receipt":
                            s.events[-1]["usage"]["completion"] = True
                    return backend(tag, raw)
                native_deliver(h, s, backend=send)
            with patch.object(mh.full_writer, "deliver", mutate):
                self.abort(args, 0 if key == "initial" else 1)

    def test_terminal_verdict_tamper(self):
        for change in (
            lambda s: s.events.pop(-2), lambda s: s.events[-1].update(error="caught"),
            lambda s: s.events[-1].update(status="bad_indices"),
            lambda s: s.events[-1].update(attempts=True),
            lambda s: s.events[-1].update(final_indices=[1]),
            lambda s: s.events[-1].update(admitted=[]),
            lambda s: s.events[-1]["candidate"][0].update(text="edited"),
            lambda s: s.events[-2].update(valid=1),
            lambda s: s.events[-2]["usage"].update(prompt=101.0),
            lambda s: s.events[-2].update(request_sha256="0" * 64),
            lambda s: s.events[-2].update(stage="full_writer_local"),
            lambda s: s.evidence.append("ghost"),
            lambda s: s.answer.reverse(),
            lambda s: s.spans[s.answer[0]["spans"][0]].update(text="changed"),
            lambda s: s.events[0].update(error="late"),
        ):
            args = args_for()
            native_deliver = mh.full_writer.deliver
            def mutate(h, s, *, backend):
                native_deliver(h, s, backend=backend)
                change(s)
            with patch.object(mh.full_writer, "deliver", mutate):
                self.abort(args, 4)

    def test_incomplete_or_extra_terminal(self):
        for mode in ("none", "after_one", "extra", "caught"):
            args = args_for()
            native_deliver = mh.full_writer.deliver
            def broken(h, s, *, backend):
                if mode == "none":
                    return
                def send(tag, raw):
                    reply = backend(tag, raw)
                    if mode == "after_one":
                        raise ValueError("internal")
                    return reply
                native_deliver(h, s, backend=send)
                if mode in ("extra", "caught"):
                    try:
                        backend("whole", b"")
                    except ValueError:
                        if mode == "extra":
                            raise
            with patch.object(mh.full_writer, "deliver", broken):
                self.abort(args, {"none": 0, "after_one": 1}.get(mode, 4))

    def test_native_export_and_audit_tamper(self):
        for target in ("audit", "verbatim_issues", "render", "source", "body", "order"):
            args = args_for()
            original = mh.export.render
            def mutate(*a):
                row = original(*a)
                if target == "render":
                    row["references"][0]["ref_excerpt"] += "fiction"
                elif target == "body":
                    row["response_str"] = "fiction"
                elif target == "order":
                    row = dict(reversed(list(row.items())))
                else:
                    a[0].done.append("changed")
                return row
            if target == "audit":
                mock = patch.object(mh.export, target, return_value=dict(warnings=[{}]))
            elif target == "verbatim_issues":
                mock = patch.object(mh.export, target, return_value=["bad"])
            else:
                mock = patch.object(mh.export, "render", mutate)
            with mock:
                self.abort(args, 4)


    def test_fictional_byte_regressions(self):
        # Fixed synthetic request and export pins. No timing values or reply snapshots.
        cases = [
            (PAIR, False,
             "d3f8b9ab7c7fdd55323059f62e19a32034f1d3e2562658f40ee10f894d71928b",
             "3e9cf98554ac929ffb9b783f9c1e7b58fa7f78a15efc888be08fdd12f92471e3",
             "7170ed37a436da0f692bf49bafc3ecb81a9f8a32d32008465ef72d2801c340ad",
             "b733ec0b8cd3355e3cfe75992d4666dce4169f1ca8ce00fb84268497fdb5ef88"),
            (MEASURE, False,
             "d3f8b9ab7c7fdd55323059f62e19a32034f1d3e2562658f40ee10f894d71928b",
             "eb363f9cfa2cb5e6657dbd43f827f5956a02397f06fb3ad07f880ce7a38e8a94",
             "d763b19d99061ffab0752a808e443485f0ca8bb2605a9c29722e46181eb374c0",
             "b733ec0b8cd3355e3cfe75992d4666dce4169f1ca8ce00fb84268497fdb5ef88"),
            (MEASURE, True,
             "7e6ae0a6d6dccb8dd42fed20c97714d854eb09946caeacd41abec878772d00fb",
             "30b327f7fbbcf2172e6d1dfb32a3d47eb67ead2c47b7f996e673d0e11b24852c",
             "c61cc078521b0faab571d7d1b1ad335db8aaa67b18938d0bea0c3b2978b765b8",
             "b39dac4757f1e024999e41a6242c27c424f1210ef083ae6cfc408519a64b9f66"),
        ]
        for opt, offer, off, on, attempts, export in cases:
            state = depot(guide=not offer, offer=offer)
            script = (Script(draft=relation_draft(state)) if offer else
                      Script(edits={"sentence2": "Birch recorded 5 tiles on line A."}))
            args = args_for(opt, state, script)
            args["release"] = replace(args["release"], control_w1_sha256=off)
            args["expected_w1_sha256"] = on
            out = paired.run(**args)
            self.assertEqual(out.summary["attempts_sha256"], attempts)
            self.assertEqual(sha(out.answer_bytes), export)

    def test_native_zero_signature(self):
        s = depot()
        s.answer = []
        script = Script()
        expected, _ = native(control, s, config(), script)
        self.assertEqual(script.calls, [])
        self.assertEqual(expected.events[-1]["reason"], "no_single_report")
        self.assertTrue(expected.events[-1]["fallback"])
        out = paired.run(**args_for(s=s))
        self.assertEqual(out.summary["reason"], "no_single_report")
        self.assertIsNone(out.summary["fallback"])
        self.assertIsNone(out.answer_bytes)

    def test_non_card_registration_address(self):
        state = depot(offer=True)
        state.spans[state.evidence[0]]["text"] = "DEPOT-OTHER"
        self.abort(args_for(s=state, script=Script(draft=relation_draft(state))), 0, "source address")

    def test_actual_control_writer_cannot_send_changed_arm(self):
        for opt in (PAIR, MEASURE):
            args = args_for(opt)
            self.assertFalse(hasattr(mh.full_writer, "_local"))
            self.assertFalse(hasattr(mh.pipeline.Harness, "run"))
            with patch.object(mh.full_writer, "deliver", control.deliver):
                self.abort(args, 0, "request order or bytes")

    def test_target_coverage_and_fallback(self):
        for veto in ([], [3], [1, 2, 3]):
            args = args_for(PAIR, script=Script(veto=veto))
            out = paired.run(**args)
            self.assertEqual(out.trace["target"]["joint_positions"], [3])
            self.assertEqual(out.trace["target"]["joint_admitted"], [] if veto else [3])
            self.assertEqual(out.trace["drafted_cards"], ["U1", "U2"])
            self.assertEqual(out.trace["admitted_cards"], [] if len(veto) == 3 else ["U1", "U2"])
            if len(veto) == 3:
                self.assertEqual(out.summary["coverage"]["linked"], 3)
                self.assertTrue(out.summary["fallback"])
        args = args_for(MEASURE, script=Script(veto=[1, 3]))
        out = paired.run(**args)
        target = out.trace["target"]
        self.assertEqual(len(target["measure_sources"]), 3)
        self.assertEqual(len(target["linked_measure_sources"]), 1)
        self.assertEqual([out.trace["aliases"][k] for k in target["linked_measure_sources"]],
                         out.trace["linked_evidence"])

    def test_projected_upstream_real_shapes(self):
        state = depot(guide=True)
        state.plan = dict(queries=["fictional depots"], facets=["tiles"], min_year=None)
        state.rounds = [dict(tag="initial", queries=["fictional depots"])]
        state.done = [json.dumps(dict(kind="SEARCH_FACET", target="tiles"))]
        stages = ["plan", "retrieve", "select", "compose", "expand", "route", "focus_papers",
                  "coverage_plan", "coverage_read", "coverage_write", "coverage_select",
                  "coverage_revision", "relevance_selection", "report_links", "report_read"]
        state.events[:0] = [dict(stage=stage) for stage in stages]
        args = args_for(PAIR, state)
        out = paired.run(**args)
        self.assertEqual(out.summary["dependency_sha256"], canonical(state.events))
        self.assertEqual(len(out.trace["events"]), 4)
        self.assertNotIn("fictional depots", repr(out.trace))

    def test_no_retry_after_swallowed_backend_failure(self):
        args = args_for(script=Script(hook=lambda tag, r: r.update(finish="length")))
        original = mh.full_writer.deliver
        def swallow(h, s, *, backend):
            def retry(tag, raw):
                for _ in range(2):
                    try:
                        return backend(tag, raw)
                    except ValueError:
                        pass
                raise RuntimeError("caught twice")
            original(h, s, backend=retry)
        with patch.object(mh.full_writer, "deliver", swallow):
            self.abort(args, 1, "response binding")


unittest.main(verbosity=2)
