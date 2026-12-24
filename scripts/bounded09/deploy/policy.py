"""Offline-only policy. No live capability, import of guard code or asset lookup."""

from pathlib import Path
import hashlib
import os
import re
import stat
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import contract as c

BASE_PIN = "a735536ee65b5455d539809d37f6437b9fb950d7bac4c947aad9cf88740df8c2"
REQUIRED_SOURCE = {
    "guard": "fb6ccdd6c9212aef788d529e60382e7a286366cb78c6fd150f4b24936bbf4493",
    "09b_launch": "d54b8082d198a53a9ac8cdbaf05c2e14d39937615bc16f6475cafd885375b96f",
    "09b_interlock": "152937f0c87c16d8add54bfdb9c79da2fb099f405510cfd6c7b8388eca1cf9d0",
    "09b_freeze": "2a975487935193b19aa01c613abd78fb9a73c068e4073c647d3d19c79076dd14",
    "09b_evidence": "261927529eaa8d16925cd9d70528bed91471c307aa552918cb0ca7405042b8b1",
    "09c_shutdown": "b6ef452fb9b979452521678e5c655e66245395bda94a09175d62ee637503aaf5",
}
# These are required interfaces, not boolean attestations accepted from a caller.
BLOCKED = (
    "one_shot_external_approval",
    "authorized_input_and_asset_rehash",
    "runtime_source_and_argv_pin",
    "verified_disk_reservation_and_memory_enforcement",
    "09b_dual_ownership_and_first_idle",
    "09b_interlock_monitor_and_pre_post_guard",
    "actual_wire_and_usage_audit",
    "09c_owned_drain_and_guard_close",
    "independent_release",
)


def deployment(*args, **kwargs):
    # Deliberately no callbacks, loader, credentials, paths or subprocess before this refusal.
    raise c.Error("live_disabled:" + ",".join(BLOCKED))


TOPOLOGY = dict(
    only=c.MODEL,
    endpoint=["127.0.0.1", 32571],
    devices=[0, 1],
    gpt=0,
    secondary="MedCPT",
    eager=True,
    graphs=False,
    sm=80,
    mem_fraction=0.93,
    min_free_mib=2048,
    secondary_fraction=0.13,
    context=32768,
    total=33792,
    prefill=2048,
    running=4,
    mamba=20,
    workers=6,
    queue=32,
    wait_s=900,
)
FAULTS = (
    "none",
    "empty",
    "usage",
    "loss",
    "crash",
    "guard",
    "wire",
    "trace",
    "idle",
    "drain",
    "release",
    "late",
    "log",
)
M = 1 << 20
CHUNK = 65536


def resources(n):
    # These are enforced *fixture quotas*, not statistical estimates of production maxima.
    limits = {
        "trace": [n, 16 * M],
        "request": [7 * n, 128 * 1024],
        "value": [7 * n, 128 * 1024],
        "ledger": [7, 4 * M],
        "control": [6, 4 * M],
        "log": [2, 8 * M],
        "receiver": [2, 8 * M],
    }
    files = sum(count for count, _ in limits.values())
    peak = sum(count * size for count, size in limits.values())
    ram = dict(worker=512 * M, parent=256 * M, receiver=512 * M, shared=128 * M)
    return dict(
        limits=limits,
        files=files,
        payload=peak,
        fs_overhead=(files + 16) * 8192,
        disk_reserve=256 * M,
        disk_available=2**31,
        ram=ram,
        ram_reserve=256 * M,
        ram_available=2**31,
    )


def fit(r, n):
    c.need(c.integer(n) and 1 <= n <= 60, "count")
    expected = resources(n)
    c.need(
        set(r) == set(expected)
        and all(
            c.pin(r[k]) == c.pin(expected[k]) for k in expected if not k.endswith("_available")
        ),
        "quota_shape",
    )
    for kind, cost in [("disk", r["payload"] + r["fs_overhead"]), ("ram", sum(r["ram"].values()))]:
        x = r[kind + "_available"]
        c.need(c.integer(x) and cost + r[kind + "_reserve"] <= x <= 2**63 - 1, kind + "_shortfall")


def root():
    p = c.HERE / ".runs"
    p.mkdir(mode=0o700, exist_ok=True)
    c.need(
        p.resolve() == p and p.stat().st_uid == os.getuid() and not p.stat().st_mode & 0o077,
        "private_root",
    )
    return p


def location(run):
    c.need(type(run) is str and re.fullmatch("[a-f0-9]{32}", run), "run")
    return root() / run


def source():
    c.need(c.source_pin() == BASE_PIN, "base_drift")
    return c.pin({p.name: c.sha(p.read_bytes()) for p in HERE.glob("*.py")})


def spec(run, n, d, fault):
    rows = c.pairs(n)
    c.need(c.integer(d) and 1 <= d <= 3600 and fault in FAULTS, "deadline_or_fault")
    return dict(
        run=run,
        kind="quartz-fixture-only",
        live=False,
        version=2,
        rows=rows,
        input_sha=c.pin(rows),
        assets={"fixture": c.pin(["green rack", "quartz", rows]), "real_assets": None},
        base=BASE_PIN,
        adapter=source(),
        required_sources=REQUIRED_SOURCE,
        required_live_interfaces=BLOCKED,
        config=c.pin(c.config()),
        topology=TOPOLOGY,
        resources=resources(n),
        deadline_s=d,
        fault=fault,
        n=n,
        stages=c.CAP,
        total=[7 * n, 3584 * n],
        per_question=[7, 3584],
        sla_s=n * 60,
    )


def issue(n, d=120, fault="none"):
    run = uuid.uuid4().hex
    obj = spec(run, n, d, fault)
    return run, c.seal(root() / (run + ".toy"), obj)


def bounded(path, limit, collect=False):
    # All names are finite, supplied by the layout. Check parents separately before traversal.
    st = path.lstat()
    c.need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= limit, "file_budget")
    h = hashlib.sha256()
    size = 0
    data = bytearray()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        before = os.fstat(f.fileno())
        c.need(os.path.samestat(st, before) and before.st_size == st.st_size, "changed")
        while True:
            block = f.read(min(CHUNK, limit + 1 - size))
            if not block:
                break
            size += len(block)
            c.need(size <= limit, "file_growth")
            h.update(block)
            if collect:
                data.extend(block)
        after = os.fstat(f.fileno())
        c.need(
            before.st_ctime_ns == after.st_ctime_ns
            and size == after.st_size == st.st_size
            and os.path.samestat(after, path.lstat()),
            "changed",
        )
    return (size, h.hexdigest(), bytes(data))


def intake(run, pin):
    path = location(run).with_suffix(".toy")
    _, actual, b = bounded(path, CHUNK, True)
    c.need(actual == pin, "external_intent")
    x = c.parse(b)
    fit(x["resources"], x["n"])
    c.need(c.pin(x) == c.pin(spec(run, x["n"], x["deadline_s"], x["fault"])), "intent_drift")
    return x


def manifest(x, start):
    f = x["fault"] if x["fault"] in c.FAULTS else "none"
    return c.Manifest(x["run"], start, x["deadline_s"], tuple(map(tuple, x["rows"])), BASE_PIN, f)


def layout(m):
    names = {f"batch/traces/{q}.json": "trace" for q in m.ids}
    for i in range(1, m.max_calls + 1):
        names[f"batch/public/{i:05}.request"] = "request"
        names[f"batch/public/{i:05}.json"] = "value"
    for f in (
        "batch.json",
        "metrics.json",
        "questions.jsonl",
        "answers.jsonl",
        "errors.jsonl",
        "requests.jsonl",
        "public/index.json",
    ):
        names["batch/" + f] = "ledger"
    names.update(
        {
            "manifest.json": "control",
            "child.json": "control",
            "permits.jsonl": "control",
            "parent.json": "control",
            "posts.jsonl": "control",
            "lifecycle.json": "log",
            "result.json": "receiver",
            "accept.json": "receiver",
        }
    )
    return names


class Meter:
    def __init__(self, m):
        self.rules = layout(m)
        self.limits = resources(m.n)
        self.charges = {}
        self.first = None

    def charge(self, name, n):
        try:
            c.need(not self.first and name in self.rules and c.integer(n) and n >= 0, "write_scope")
            kind = self.rules[name]
            count, size = self.limits["limits"][kind]
            total = self.charges.get(name, 0) + n
            c.need(
                total <= size and sum(self.charges.values()) + n <= self.limits["payload"],
                "write_budget",
            )
            if name not in self.charges:
                c.need(sum(self.rules[k] == kind for k in self.charges) < count, "file_count")
            self.charges[name] = total
        except BaseException as e:
            self.first = self.first or str(e)
            raise


def inventory(out, m):
    # Streaming hashes only. Never descend into an unknown directory; never read an oversized object.
    meter = Meter(m)
    seen = {}
    totals = {}
    n = 0
    for rel in ("", "batch", "batch/traces", "batch/public"):
        p = out / rel
        try:
            st = p.lstat()
        except FileNotFoundError:
            continue
        c.need(stat.S_ISDIR(st.st_mode) and p.resolve() == p, "unsafe_directory")
        with os.scandir(p) as entries:
            for ent in entries:
                n += 1
                c.need(n <= len(meter.rules) + 3, "entry_budget")
                name = (Path(rel) / ent.name).as_posix()
                if name in ("batch", "batch/traces", "batch/public"):
                    c.need(ent.is_dir(follow_symlinks=False), "unsafe_directory")
                    continue
                c.need(name in meter.rules, "unexpected_file")
                kind = meter.rules[name]
                meter.charge(name, ent.stat(follow_symlinks=False).st_size)
                size, sha, _ = bounded(Path(ent.path), meter.charges[name])
                c.need(size == meter.charges[name], "changed")
                if name == "accept.json":
                    continue  # external receipt SHA; avoid self-reference
                totals[kind] = totals.get(kind, 0) + size
                seen[name] = [size, sha]
    return dict(
        files=len(seen),
        payload=sum(totals.values()),
        by_kind=totals,
        root=c.pin(seen),
        max_file=max([v[0] for v in seen.values()], default=0),
    )
