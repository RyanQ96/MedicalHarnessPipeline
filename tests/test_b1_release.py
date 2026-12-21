"""Offline synthetic fixture: uses real b1_shards.make, intake checks and export.render.

Run with the coordinator scripts on PYTHONPATH (including the _intake_questions
extraction documented in scripts.b1_release). No gold files or model dependencies.
"""
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import benchmark_metrics as bm, export
from scripts import b1_intake, b1_release as release, b1_shards
from scripts.benchmark_registry import encode, file_hash, sha, unpack


CODES = dict(upstream={"loom.py": sha(b"loom")}, writer=sha(b"chime"))
FAILED, FALLBACK = "confirm-017", "confirm-070"


def put(path, value):
    data = value if isinstance(value, bytes) else bm._json(value).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha(data)


@contextmanager
def changed(path, value):
    saved = path.read_bytes()
    try:
        yield put(path, value)
    finally:
        path.write_bytes(saved)


def original(q):
    qid = q["info_need_id"]
    bindings = [] if qid == FAILED else [dict(text="The chime rang.", spans=["a"])]
    return dict(qid=qid, question=q["info_need"], docs={"paper": dict(abstract="A chime rang.", pmid="fake")},
                spans={"a": dict(id="a", key="paper", text="A chime rang.")}, answer=bindings)


def generate(root, key, body, expected):
    """Emit every linked file used by intake(), including a tiny fictitious call receipt."""
    source, writer = root / key / "input", root / key / "writer"
    run = source / "original/run"
    qs = unpack(body)
    n = len(qs)
    panel = [dict(index=i, qid=q["info_need_id"]) for i, q in enumerate(qs, 1)]
    put(source / "questions.jsonl", body)
    up = put(source / "plan.json", dict(code=CODES["upstream"]))
    errors = [dict(qid=FAILED, error="fictional failure") for m in panel if m["qid"] == FAILED]
    config = dict(team_id="fixture", submission_id="trial", export=dict(citation_field="record_id"))
    ledger = {"run/errors.jsonl": put(run / "errors.jsonl", encode(errors)),
              "run/manifest.json": put(run / "manifest.json", dict(n=n, errors=len(errors), config=config))}
    items, buffers = [], {"O": [], "P": []}
    for q, meta in zip(qs, panel, strict=True):
        qid = meta["qid"]
        state = original(q)
        if qid != FAILED:
            path = f"traces/{qid}.json"
            ledger["run/" + path] = put(run / path, state)
        fallback = qid in (FAILED, FALLBACK)
        bindings = state["answer"] if fallback else [dict(text="A chime rang.", spans=["a"])]
        rows = {}
        for arm, answer in (("O", state["answer"]), ("P", bindings)):
            obj = export.render(SimpleNamespace(**dict(state, answer=answer)), "fixture", "trial")
            # Noncanonical whitespace, escaped Unicode and mixed LF/CRLF must survive assembly.
            line = json.dumps(obj, ensure_ascii=arm == "O").encode() + (b" \r\n" if meta["index"] % 2 else b"\n")
            expected[arm][qid] = line
            buffers[arm].append(line)
            rows[arm] = obj
        logical = dict(attempts=1, prompt_tokens=8, completion_tokens=2, missing_usage=0)
        outcome = dict(fallback=fallback, admitted=bindings, logical_cost=logical,
                       reason="unchanged" if fallback else "delivered")
        candidate = dict(bindings=bindings, delivered=rows["P"], outcome=outcome)
        items.append(dict(item=meta, bindings=state["answer"], original=rows["O"], candidates=dict(P=candidate)))
    answers = {k: put(writer / k / "answers.jsonl", b"".join(v)) for k, v in buffers.items()}
    ledger["run/answers.jsonl"] = put(run / "answers.jsonl", b"".join(buffers["O"]))
    original_pin = put(source / "original.lock", ledger)
    metered = dict(prompt=n * (100 if key != "sample" else 500), completion=10*n, finish_stop=n-1, finish_length=1)
    summary = put(source / "original_summary.json", dict(cost=dict(attempts=n, metered=metered)))
    plan = put(writer / "plan.json", dict(panel=panel, code=CODES["writer"], original=original_pin, up_plan=up))
    records = {}
    for i, item in enumerate(items, 1):
        folder = writer / "items" / str(i)
        call = folder / "calls"
        label = f"{i}.draft"
        entry = dict(request=put(call / (label + ".request"), dict(max_tokens=12)),
                     start=put(call / (label + ".start"), dict(started=True)),
                     response=put(call / (label + ".json"), dict(finish="stop")))
        record = dict(generation=put(folder / "generation.lock", dict(sealed=True)),
                      output=put(folder / "output.json", item), reserved=12, order=[label], calls={label: entry})
        records[str(i)] = record
        put(folder / "item.lock", dict(plan=plan, record=record))
    physical = dict(attempts=n, dispatch_attempts=n, prompt=8*n, completion=2*n, errors=0,
                    reserved=12*n, unknown_usage=0, context_skips=0)
    result = dict(plan=plan, answers=answers, records=records, physical=physical)
    seal = {"plan.json": plan, "results.lock": put(writer / "results.lock", result),
            "closed.json": put(writer / "closed.json", {}), "start.lock": put(writer / "start.lock", {})}
    return dict(source=str(source), writer=str(writer), original=original_pin, summary=summary,
                plan=plan, complete=put(writer / "complete.lock", seal))


class ReleaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory(dir=Path.cwd())
        cls.addClassCleanup(tmp.cleanup)
        cls.root = root = Path(tmp.name)
        cls.registry, cls.public = root / "registry", root / "public"
        cls.orders, cls.expected = {}, {"O": {}, "P": {}}
        manifest = dict(files={}, batches={})
        for role, size in (("confirm", 110), ("sample", 6)):
            qs = [dict(info_need_id=f"{role}-{i:03}", info_need=f"Fictional chime · {role} {i}") for i in range(size)]
            cls.orders[role] = [q["info_need_id"] for q in qs]
            path = role + "/questions.jsonl"
            h = manifest["files"][path] = put(cls.registry / path, encode(qs))
            manifest["batches"][role] = dict(questions=size, questions_sha256=h)
            if role == "confirm":
                audit = sorted(qs, key=lambda q: (sha(("MH-B1-audit-v1|" + q["info_need"]).encode()), q["info_need_id"]))[:12]
                cls.audit = [q["info_need_id"] for q in audit]
                path = "confirm/independent-audit.jsonl"
                manifest["files"][path] = put(cls.registry / path, encode([dict(qid=q) for q in cls.audit]))
        lock = put(cls.registry / "manifest.json", manifest)
        mocked = patch.object(b1_intake, "LOCK", lock)
        mocked.start()
        cls.addClassCleanup(mocked.stop)
        with patch.multiple(b1_shards, B1=cls.registry, LOCK=lock):
            files = b1_shards.make()
        groups = {}
        for path, body in files.items():
            put(cls.public / path, body)
            if path.endswith("questions.jsonl"):
                key = path.split("/")[0]
                groups[key] = generate(root, key, body, cls.expected)
        cls.receipt = dict(benchmark=lock, shards=sha(files["shards.lock"]), runner=CODES, groups=groups)

    def setUp(self):
        self.out = self.root / self._testMethodName
        self.spec = deepcopy(self.receipt)

    def run_assembly(self, verify=False, pin=None):
        path = self.root / "receipt.json"
        digest = put(path, self.spec)
        return release.assemble(path, pin or digest, self.out, registry=self.registry, public=self.public, verify=verify)

    def test_exact_reconstruction_and_costs(self):
        h = self.run_assembly()
        self.assertEqual(h, file_hash(self.out / "release.lock"))
        self.assertEqual(h, self.run_assembly(verify=True))
        lock = bm._read_lock(self.out / "release.lock")
        for path, digest in lock["files"].items():
            self.assertEqual(file_hash(self.out / path), digest)
        for role, order in self.orders.items():
            home = self.out / role
            panel = bm._read_lock(home / "panel.lock")
            self.assertEqual([r["qid"] for r in panel["rows"]], order)
            self.assertEqual(panel["failures"], [FAILED] if role == "confirm" else [])
            self.assertEqual(panel["fallbacks"]["P"], [FAILED, FALLBACK] if role == "confirm" else [])
            for arm in ("O", "P"):
                self.assertEqual((home / arm / "answers.jsonl").read_bytes(), b"".join(self.expected[arm][q] for q in order))
            costs = bm._read_lock(home / "cost.lock")
            n = len(order)
            self.assertEqual(costs["physical"]["attempts"], 2*n)
            self.assertEqual(costs["logical"]["O"]["attempts"], n)
            self.assertEqual(costs["logical"]["P"]["attempts"], 2*n)
            self.assertEqual(costs["finishes"]["finish_length"], 3 if role == "confirm" else 1)
            self.assertAlmostEqual(costs["logical_tokens_P_over_O"], 120/110 if role == "confirm" else 520/510)
        self.assertEqual(len([p for p in lock["files"] if p.endswith("legacy.json")]), 2)
        for i in (1, 2):
            legacy = b1_intake.load(self.out / f"confirm/audit{i}/legacy.json")
            self.assertEqual([r["question"] for r in legacy["items"]],
                             [f"Fictional chime · confirm {int(q[-3:])}" for q in self.audit[6*i-6:6*i]])
        with self.assertRaises(ValueError):
            self.run_assembly()
        with changed(self.out / "sample/P/answers.jsonl", b"corrupt"), self.assertRaises(ValueError):
            self.run_assembly(verify=True)

    def test_sample_only(self):
        self.spec["groups"] = {"sample": self.spec["groups"]["sample"]}
        self.run_assembly()
        self.assertFalse((self.out / "confirm").exists())
        self.assertNotIn("audit", bm._read_lock(self.out / "sample/panel.lock"))

    def test_confirm_only_and_cost_basis(self):
        del self.spec["groups"]["sample"]
        self.run_assembly()
        self.assertFalse((self.out / "sample").exists())
        cost = bm._read_lock(self.out / "confirm/cost.lock")
        self.assertEqual(cost["finishes"], {"finish_length": 3, "finish_stop": 107})
        self.assertEqual(cost["writer_physical"]["reserved"], 110 * 12)
        # A distinct physical overhead must not be added to deployment or vice versa.
        parts = cost["by_shard"]
        parts["part3"]["writer_physical"]["prompt"] += 17
        modified = release._costs(parts)
        self.assertEqual(modified["logical"], cost["logical"])
        self.assertEqual(modified["physical"]["prompt_tokens"], 110 * 108 + 17)

    def test_wrong_pins_and_missing_parts(self):
        with self.assertRaises(ValueError):
            self.run_assembly(pin="1"*64)
        for field in ("summary", "original", "plan", "complete"):
            self.spec = deepcopy(self.receipt)
            self.spec["groups"]["part1"][field] = "2"*64
            with self.assertRaises(ValueError):
                self.run_assembly()
        self.spec["groups"].pop("part2")
        with self.assertRaisesRegex(ValueError, "partial"):
            self.run_assembly()
        self.assertFalse(self.out.exists())

    def test_untrusted_runner_and_wrong_shard(self):
        for name in ("writer", "upstream"):
            self.spec = deepcopy(self.receipt)
            self.spec["runner"][name] = "wrong"
            with self.assertRaisesRegex(ValueError, "runner drift"):
                self.run_assembly()
        self.spec = deepcopy(self.receipt)
        self.spec["groups"]["part1"] = self.spec["groups"]["part2"]
        with self.assertRaises(ValueError):
            self.run_assembly()
        self.assertFalse(self.out.exists())

    def test_public_and_nested_receipt_drift(self):
        for path in (self.public / "part1/questions.jsonl", self.public / "shards.lock",
                     self.registry / "confirm/independent-audit.jsonl", self.root / "part1/writer/P/answers.jsonl",
                     self.root / "part1/writer/items/1/calls/1.draft.json", self.root / "part1/input/original_summary.json"):
            with changed(path, b"{}"), self.assertRaises(ValueError):
                self.run_assembly()
        self.assertFalse(self.out.exists())

    def test_block_unreconciled_usage_even_with_trusted_pins(self):
        path = self.root / "part1/input/original_summary.json"
        for field, value in (("finish_length", 0), ("unknown_usage", 1), ("prompt", True), ("completion", -1)):
            summary = b1_intake.load(path)
            summary["cost"]["metered"][field] = value
            with changed(path, summary) as pin:
                self.spec["groups"]["part1"]["summary"] = pin
                with self.assertRaises(ValueError):
                    self.run_assembly()
        self.assertFalse(self.out.exists())

    def test_unknown_writer_usage_does_not_publish_partial_panels(self):
        writer = self.root / "sample/writer"
        result, seal = (b1_intake.load(writer / name) for name in ("results.lock", "complete.lock"))
        result["physical"]["unknown_usage"] = 1
        with changed(writer / "results.lock", result) as pin:
            seal["results.lock"] = pin
            with changed(writer / "complete.lock", seal) as complete:
                self.spec["groups"]["sample"]["complete"] = complete
                with self.assertRaisesRegex(ValueError, "unknown writer usage"):
                    self.run_assembly()
        self.assertFalse(self.out.exists())
