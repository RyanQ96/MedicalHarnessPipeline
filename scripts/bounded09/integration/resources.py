"""Frozen 06 API and a private, never-consumed, nonblocking first-stop channel."""

import os
from pathlib import Path
import select
import sys
from types import ModuleType, SimpleNamespace
import boundary as b
from boundary import c
from storage import Store

PIN = "44eb28af0b19246b4cd118b76174255212e98b4c2d4183ca6f97000777a33001"


def libraries():
    root = Path.home() / "MedHarnessCompute/fast-bounded-resource-06b"

    def raw(name, expected):
        f = root / name
        c.need(f.resolve() == f and f.is_file(), "resource_path")
        data = f.read_bytes()
        c.need(c.sha(data) == expected, "resource_pin")
        return data

    listing = dict(
        (name, h)
        for h, name in (row.split() for row in raw("SHA256SUMS", PIN).decode().splitlines())
    )
    modules = []
    for name, h in b.PIN06.items():
        filename = name + ".py"
        c.need(listing[filename] == h and name not in sys.modules, "resource_shadow")
        data = raw(filename, h)
        mod = ModuleType(name)
        mod.__file__ = str(root / filename)
        sys.modules[name] = mod
        exec(compile(data, mod.__file__, "exec"), vars(mod))
        modules.append(mod)
    return tuple(modules)


class Stop:
    """First write poisons BOTH processes. No read/drain/rearm while either side is live."""

    def __init__(self, fd=None):
        self.fd = fd if fd is not None else os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        self.local = None

    def trip(self, code):
        if self.local is not None:
            return
        self.local = code
        try:
            os.write(self.fd[1], str(code).encode("ascii", "replace")[:63].ljust(64, b" "))
        except BaseException:
            pass  # nonblocking pipe full already means STOP

    def check_stop(self):
        c.need(self.local is None and not select.select([self.fd[0]], [], [], 0)[0], "shared_stop")

    def terminal_reason(self):
        # Only after admission closed and worker reaped. Never clear a poisoned channel.
        if not getattr(self, "sealed", False):
            if select.select([self.fd[0]], [], [], 0)[0]:
                self.local = self.local or "shared_stop"
                self.local = (
                    os.read(self.fd[0], 64).decode("ascii", "replace").strip() or "shared_stop"
                )
            self.sealed = True
        return self.local

    def close(self):
        for fd in self.fd:
            os.close(fd)


class Bound:
    def __init__(self, s, stop):
        self.authority = s
        self.stop = stop

    def __getattr__(self, name):
        return getattr(self.authority, name)

    def trip(self, code):
        self.stop.trip(code)
        self.authority.trip(code)

    def check_stop(self):
        self.stop.check_stop()
        self.authority.check_stop()


def attach(s, m, x, role):
    c.need(
        PIN != "fd770ad52008c3d875e50501e3cf7abaa4748199109018935bd6c8c68964daa5",
        "retired_resource_contract",
    )
    arc, phy = libraries()
    source = s.resources(role)
    plan = arc.Plan(m.ids, arc.Limits(**source.limits))
    c.need(
        source.scope == x["resource_lease"] and phy.schedule(plan) == x["resource_schedule"],
        "resource_scope",
    )
    if role == "controller":
        physical = phy.Boundary(plan, source.scope, s.trip, provider=source.provider)
        physical.check("preflight")
        s.check_stop()
    else:
        # Worker verifies the parent's live, scoped receipt. It must not restart preflight on used volumes.
        b.digest(s.verify("redeem_resource_lease", m.scope))
        s.check_stop()
        physical = None
    meter = arc.Archive(plan, "parent" if role == "controller" else "worker", s.trip)
    return SimpleNamespace(
        plan=plan, archive06=arc, physical=physical, store=Store(s.out, meter, s.trip, s.incident)
    )
