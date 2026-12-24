"""Bounded Fast control contract. No service transport, credentials, or production input source."""

from dataclasses import dataclass, asdict
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "523c21f99fefdff1cc092b1761efbad7b5191bb3"
STAGES = ("plan", "screen", "read", "supplement", "write", "local", "whole")
LIMITS = (288, 224, 1088, 640, 832, 320, 192)
CAP = dict(zip(STAGES, LIMITS, strict=True))
ROUTES = (STAGES, STAGES[:3] + STAGES[4:])
MODEL = "Qwen/Qwen3.5-35B-A3B"
MAX_N = 60
NS = 10**9
FAULTS = ("none", "empty", "deny", "loss", "usage", "crash", "duplicate", "skipped")


class Error(ValueError):
    pass


def need(ok, code):
    if not ok:
        raise Error(code)


def integer(x):
    return type(x) is int and x >= 0


def encode(x):
    return json.dumps(
        x, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()


def unique(kv):
    need(len(kv) == len(dict(kv)), "duplicate_key")
    return dict(kv)


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pin(x):
    return sha(encode(x))


def seal(path, x):
    raw = encode(x) + b"\n"
    with path.open("xb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    return sha(raw)


def local_only():
    need(
        sys.flags.isolated
        and sys.dont_write_bytecode
        and not sys.flags.optimize
        and os.environ.get("CUDA_VISIBLE_DEVICES") == ""
        and os.environ.get("HF_HUB_OFFLINE") == "1"
        and os.environ.get("TRANSFORMERS_OFFLINE") == "1",
        "offline_env",
    )
    os.umask(0o077)
    sys.path.insert(0, str(ROOT))

    def audit(event, args):
        if event.startswith(("socket.", "fcntl.flock", "fcntl.lockf")):
            raise PermissionError("offline")
        if event == "import" and args[0].split(".")[0] in (
            "torch",
            "sglang",
            "transformers",
            "a100_service_guard",
        ):
            raise PermissionError("runtime_not_allowed")
        if event == "open" and args and isinstance(args[0], (str, bytes)):
            f = os.fsdecode(args[0])
            if f.startswith(
                ("/dev/nvidia", "/dev/dri", "/proc/driver/nvidia", "/dev/kfd")
            ) or f.endswith((".safetensors", ".gguf", ".pt")):
                raise PermissionError("device_or_model")

    sys.addaudithook(audit)


def source_pin():
    # Only source code; do not visit any data directories or use a working-copy git hash as an asset pin.
    files = list(HERE.glob("*.py")) + list((ROOT / "scripts/batch04").glob("*.py"))
    files += list((ROOT / "scripts/batch04/runtime").glob("*.py")) + list(
        (ROOT / "medharness").glob("*.py")
    )
    return pin({str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in files})


def config():
    return dict(
        team_id="toy",
        submission_id="bounded09",
        llm=dict(model=MODEL, thinking=False),
        fast=dict(enabled=True, admission="qwen", whole="keyed", reader_overlap="result_first"),
        run=dict(workers=6),
    )


def pairs(n):
    need(integer(n) and 1 <= n <= MAX_N, "N")
    return tuple(
        (f"tile_{i:03}", f"Which rack holds the quartz tiles for lot {i}?") for i in range(n)
    )


@dataclass(frozen=True)
class Manifest:
    run: str
    origin_ns: int
    deadline_s: int
    rows: tuple
    code: str
    fault: str = "none"

    def __post_init__(self):
        need(
            integer(self.origin_ns)
            and self.origin_ns > 0
            and integer(self.deadline_s)
            and 1 <= self.deadline_s <= 3600,
            "deadline",
        )
        need(
            re.fullmatch("[0-9a-f]{32}", self.run)
            and re.fullmatch("[0-9a-f]{64}", self.code)
            and self.fault in FAULTS,
            "identity",
        )
        need(
            type(self.rows) is tuple and all(type(r) is tuple and len(r) == 2 for r in self.rows),
            "immutable_rows",
        )
        need(
            len({r[0] for r in self.rows}) == len({r[1] for r in self.rows}) == len(self.rows),
            "duplicate_question",
        )
        need(self.rows == pairs(len(self.rows)), "toy_only")

    @property
    def n(self):
        return len(self.rows)

    @property
    def max_calls(self):
        return self.n * len(STAGES)

    @property
    def max_tokens(self):
        return self.n * sum(LIMITS)

    @property
    def expires(self):
        return self.origin_ns + self.deadline_s * NS

    @property
    def ids(self):
        return tuple(q for q, _ in self.rows)

    def spec(self):
        return dict(
            **asdict(self),
            version=1,
            base=BASE,
            scope="cpu_synthetic_only",
            live=False,
            n=self.n,
            caps=CAP,
            per_question=[7, 3584],
            total=[self.max_calls, self.max_tokens],
            workers=6,
            running=4,
            mamba=20,
            queue=32,
            wait_s=900,
            min_free_mib=2048,
            allocator_fraction=0.13,
            context=32768,
            config=pin(config()),
            sla_ns=60 * self.n * NS,
        )

    @classmethod
    def load(cls, x):
        m = cls(
            x["run"],
            x["origin_ns"],
            x["deadline_s"],
            tuple(tuple(r) for r in x["rows"]),
            x["code"],
            x["fault"],
        )
        need(pin(m.spec()) == pin(x) and m.code == source_pin(), "manifest_drift")
        return m


def is_prefix(stages):
    return any(tuple(stages) == r[: len(stages)] for r in ROUTES)


def fields(ticket, raw):
    body = parse(raw)
    stage = ticket.tag.removeprefix("fast_")
    need(
        ticket.tag == "fast_" + stage and stage in CAP and ticket.model == body["model"] == MODEL,
        "route",
    )
    need(
        ticket.request_sha256 == sha(raw)
        and body["max_tokens"] == CAP[stage]
        and body["chat_template_kwargs"] == {"enable_thinking": False},
        "wire",
    )
    message_bytes = sum(len(m["content"].encode()) for m in body["messages"])
    need(message_bytes + CAP[stage] + 2048 <= 32768, "message_bound")
    return dict(
        batch=ticket.batch,
        index=ticket.index,
        key=ticket.key,
        qid=ticket.qid,
        ordinal=ticket.ordinal,
        stage=stage,
        model=MODEL,
        cap=CAP[stage],
        request=sha(raw),
        message_bytes=message_bytes,
    )


class Authority:
    """Parent-owned finite reservations; all admissions on a single pipe. Never refund a spent grant."""

    def __init__(self, m):
        self.m = m
        self.binding = pin(m.spec())
        self.batch = None
        self.paths = {q: [] for q in m.ids}
        self.grants = {}
        self.active = {}
        self.finished = {}
        self.reserved = 0
        self.first = None
        self.peak = 0

    def check(self, frame, now_ns):
        try:
            need(self.first is None, "latched")
            need(self.m.origin_ns <= now_ns < self.m.expires, "deadline")
            need(frame["manifest"] == self.binding and frame["run"] == self.m.run, "foreign_run")
            item = frame["item"]
            k = item["key"]
            q = item["qid"]
            s = item["stage"]
            i = item["index"]
            need(
                q in self.paths
                and integer(i)
                and 1 <= i <= self.m.max_calls
                and k == f"{item['batch']}-{i}"
                and (self.batch is None or item["batch"] == self.batch),
                "identity",
            )
            need(
                item["model"] == MODEL
                and s in CAP
                and integer(item["cap"])
                and item["cap"] == CAP[s]
                and integer(item["message_bytes"])
                and 0 < item["message_bytes"] <= 32768 - CAP[s] - 2048
                and re.fullmatch("[0-9a-f]{64}", item["request"]),
                "stage_budget",
            )
            if frame["op"] == "permit":
                path = self.paths[q]
                need(
                    k not in self.grants and q not in self.active and len(self.active) < 4,
                    "duplicate_or_capacity",
                )
                need(
                    integer(item["ordinal"])
                    and item["ordinal"] == len(path) + 1
                    and is_prefix(path + [s]),
                    "stage_order",
                )
                need(
                    len(path) < 7
                    and sum(CAP[v] for v in path) + CAP[s] <= 3584
                    and len(self.grants) < self.m.max_calls
                    and self.reserved + CAP[s] <= self.m.max_tokens,
                    "reservation",
                )
                need(self.m.fault != "deny" or len(self.grants) != 1, "guard_denied")
                self.batch = item["batch"]
                self.grants[k] = dict(item)
                self.active[q] = k
                path.append(s)
                self.reserved += CAP[s]
                self.peak = max(self.peak, len(self.active))
            else:
                if frame["op"] == "transport_lost":
                    need(self.active.get(q) == k and self.grants[k] == item, "unpermitted_loss")
                    raise Error("transport_lost")
                need(
                    frame["op"] == "complete"
                    and self.active.get(q) == k
                    and self.grants[k] == item,
                    "unpermitted_completion",
                )
                p, c = frame["prompt"], frame["completion"]
                need(
                    integer(p)
                    and 0 < p <= 32768 - CAP[s]
                    and integer(c)
                    and 0 < c <= CAP[s]
                    and frame["stop"] is True
                    and re.fullmatch("[0-9a-f]{64}", frame["value"]),
                    "usage_or_stop",
                )
                self.finished[k] = (p, c, frame["value"])
                del self.active[q]
        except BaseException as exc:
            if self.first is None:
                self.first = str(exc) if type(exc) is Error else type(exc).__name__
            raise
