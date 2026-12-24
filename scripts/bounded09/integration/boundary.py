"""Trust boundary for the reviewed V3 cold path. No credential issuer or live-mode flag."""

from dataclasses import dataclass
from pathlib import Path
import re
import sys
from typing import Protocol

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "deploy"))
import policy as policy09
from policy import c
import wire

DEPLOY = "de71b30340108225a9f4a47972cbd28b984252ca31c0edf36f40f0ce7bc48cf8"
PARENT = "653d2bbbd0cafbf36ea63eba35f5681e57c0ca56"
DISPATCH = "266db9480b56a29d2ade6d4175d56b2b075c859b1d0227efbf947ba3e9c41eb3"
HTTP = "c2c0694155837d72fc710a4138e5d1e53ae1a652b117a2e23a5b1b0db527a0f9"
EAGER = "8c8fdac7e7b57930b0788ac1633c4ba29d377675df1ddd2ae10bb467d2531f3b"
PROBE = "4c9353df960f41f80c18f309fc97e812abcf4dfca2a108082713b409deecb455"
SOURCE = "131d93cca9662ba445a8b994127f524ab62ceb7a0b011adf5e5b2604cef456e5"
PIN06 = {
    "archive06": "e06991028e576bba3c99e9a96e09fa8859538e036f883f23602249424f0ef7f8",
    "physical06": "b0bd6c6cafbc6aba5dbab84eacf9f90a175713bd4da2f9aed6c20e10abaec170",
}
BINDINGS = (
    "approval",
    "input",
    "config",
    "assets",
    "asset_snapshot",
    "index_payloads",
    "source_tree",
    "integration",
    "environment",
    "gpu_topology",
    "resource_lease",
    "resource_schedule",
    "output_lease",
    "release_verifier",
    "isolation",
)


def source_pin():
    return c.pin({p.name: c.sha(p.read_bytes()) for p in HERE.glob("*.py")})


class Session(Protocol):
    """Required externally authenticated services, *not* fields a CLI caller may provide.

    The issuer must atomically spend a fresh grant, seal input/source/argv/asset bytes,
    reserve exclusive output + disk/inodes/log/scratch + hard aggregate RAM limits, prove
    host, endpoint isolation and original guard eligibility before returning. A child must
    independently redeem a one-use inherited handle tied to this exact owner and output.
    Every method raises on absence, mismatch, expiry, cancellation, or inspection denial.
    """

    record: bytes
    out: Path
    incident: Path
    controller: int
    origin_ns: int

    def verify(
        self, phase: str, scope: str
    ) -> str: ...  # fresh immutable check/reservation witness SHA
    def read(self, kind: str) -> bytes: ...  # fresh externally bound, no arbitrary paths
    def reserve_write(
        self, name: str, amount: int
    ) -> None: ...  # in addition to kernel enforcement
    def child_handle(self) -> int: ...  # private one-use inheritable fd only
    def bind_worker(self, pid: int, born: float, uid: str) -> None: ...
    def worker_device(self) -> str: ...  # compare to original card-1 lock owner
    def resources(
        self, role: str
    ): ...  # pinned 06 Plan/Archive/Drain/Boundary plus mandatory physical provider
    def trip(
        self, code: str
    ) -> None: ...  # nonblocking no-throw shared first-failure latch inherited by child
    def check_stop(self) -> None: ...  # raise on shared failure or unobservable owner
    def archive(
        self, batch: Path, scope: str
    ) -> str: ...  # bounded streamed archive + independent scientific replay
    def independent_release(
        self, scope: str, close_sha: str
    ) -> bytes: ...  # independent post-lock receipt
    def verify_release(self, receipt: bytes, scope: str, close_sha: str) -> str: ...


def consume_external_approval(origin_ns: int) -> Session:
    raise c.Error("no_external_approval_or_resource_provider")


def redeem_inherited_child() -> Session:
    raise c.Error("no_authenticated_child_provider")


def require_issued(session: Session, role: str):
    # No test-only signer, local hash-as-credential, fallback or bypass predicate.
    raise c.Error("no_issued_session")


def digest(v):
    c.need(type(v) is str and re.fullmatch("[a-f0-9]{64}", v) and v != "0" * 64, "evidence_digest")
    return v


@dataclass(frozen=True)
class Batch:
    run: str
    origin_ns: int
    deadline_s: int
    ids: tuple
    scope: str
    fault = "none"  # c.Authority never injects faults here

    def __post_init__(self):
        c.need(
            c.integer(self.origin_ns)
            and self.origin_ns > 0
            and c.integer(self.deadline_s)
            and 1 <= self.deadline_s <= 3600,
            "deadline",
        )
        c.need(
            type(self.ids) is tuple
            and 1 <= len(self.ids) <= 60
            and len(self.ids) == len(set(self.ids))
            and all(
                type(q) is str and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,126}", q)
                for q in self.ids
            ),
            "ids",
        )
        c.need(re.fullmatch("[a-f0-9]{32}", self.run), "run")
        digest(self.scope)

    @property
    def n(self):
        return len(self.ids)

    @property
    def expires(self):
        return self.origin_ns + self.deadline_s * c.NS

    @property
    def max_calls(self):
        return 7 * self.n

    @property
    def max_tokens(self):
        return 3584 * self.n

    def spec(self):
        return dict(
            run=self.run,
            scope=self.scope,
            origin_ns=self.origin_ns,
            deadline_s=self.deadline_s,
            ids=self.ids,
            total=[self.max_calls, self.max_tokens],
            caps=c.CAP,
        )


def validate_record(raw, origin):
    x = c.parse(raw)
    c.need(
        set(x)
        == set(BINDINGS)
        | {
            "run",
            "ids",
            "deadline_s",
            "origin_ns",
            "base",
            "topology",
            "policy",
            "argv",
            "sources",
            "caps",
            "limits",
        }
        and x["origin_ns"] == origin
        and x["base"] == c.BASE
        and x["policy"] == "ordinary_v3_cold"
        and c.pin(x["topology"]) == c.pin(policy09.TOPOLOGY)
        and x["argv"] == EAGER
        and x["sources"] == policy09.REQUIRED_SOURCE
        and c.pin(x["caps"]) == c.pin(c.CAP),
        "approval_shape",
    )
    for k in BINDINGS:
        digest(x[k])
    c.need(x["integration"] == source_pin(), "integration_pin")
    m = Batch(x["run"], origin, x["deadline_s"], tuple(x["ids"]), c.sha(raw))
    c.need(c.pin(x["limits"]) == c.pin([7, 3584, m.max_calls, m.max_tokens]), "limits")
    return m, x


def validate_input(raw, m, expected):
    c.need(
        c.sha(raw) == expected
        and expected != "bb9c1a88473a29b1b9670a3489befcf8dd5331b160ef69c8fa7931416de5801b",
        "input_pin_or_retired",
    )
    pairs = []
    for line in raw.splitlines():
        x = c.parse(line)
        c.need(
            set(x) == {"info_need_id", "info_need"}
            and type(x["info_need"]) is str
            and x["info_need"].strip(),
            "input_shape",
        )
        pairs.append((x["info_need_id"], x["info_need"]))
    c.need(tuple(q for q, _ in pairs) == m.ids and len({s for _, s in pairs}) == m.n, "input_order")
    return pairs


def config(raw, pin):
    c.need(c.sha(raw) == pin, "cfg_pin")
    v = c.parse(raw)
    c.need(
        v["fast"]
        == {
            "enabled": True,
            "admission": "qwen",
            "whole": "keyed",
            "reader_overlap": "result_first",
        }
        and v["fast"]["enabled"] is True
        and v["llm"]["model"] == c.MODEL
        and v["llm"]["thinking"] is False
        and v["llm"]["base_url"] == "http://127.0.0.1:32571"
        and v["run"]["workers"] == 6
        and v["dense"]["device"] == v["rerank"]["device"] == "cuda:0"
        and v["paths"] == {"pubmed_index": "data/index/pubmed", "pmc_index": "data/index/pmc"}
        and v["dense"]["path"] == "data/w2/dense-pmc"
        and v["dense"]["query_model"] == "data/models/medcpt-query"
        and v["rerank"]["path"] == "data/models/medcpt",
        "v3_config",
    )
    return v
