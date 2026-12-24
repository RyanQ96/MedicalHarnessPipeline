"""Production event interposition. All bytes still go through stock LocalPair and decode."""

import os
import threading
import time
import re
from boundary import c, wire, digest, policy09

ENDPOINT = ("127.0.0.1", 32571)


def check_clock(m):
    c.need(m.origin_ns <= time.monotonic_ns() < m.expires, "deadline")


class Book:
    """Parent state. No assumption that a permit or a pre-send ACK proves delivery."""

    def __init__(self, m):
        self.m = m
        self.auth = c.Authority(m)
        self.seq = 0
        self.ready = False
        self.end = False
        self.phase = {}
        self.sizes = {}
        self.responses = set()
        self.ids = {}
        self.first = None

    def accept(self, f):
        try:
            m = self.m
            check_clock(m)
            c.need(
                not self.first
                and not self.end
                and f["scope"] == m.scope
                and f["run"] == m.run
                and f["manifest"] == self.auth.binding
                and c.integer(f["seq"])
                and f["seq"] == self.seq,
                "protocol",
            )
            op = f["op"]
            self.seq += 1
            common = {"op", "scope", "run", "manifest", "seq"}
            fields = {
                "ready": set(),
                "end": {"worker_sha"},
                "permit": {"item", "length"},
                "headers": {"item", "header"},
                "body": {"item", "body"},
                "complete": {"item", "prompt", "completion", "stop", "value", "response"},
                "incomplete": {"item", "prompt", "completion", "reason", "value", "response"},
            }
            c.need(op in fields and set(f) == common | fields[op], "control_fields")
            if op == "end":
                digest(f["worker_sha"])
            if "item" in f:
                c.need(
                    set(f["item"])
                    == {
                        "batch",
                        "index",
                        "key",
                        "qid",
                        "ordinal",
                        "stage",
                        "model",
                        "cap",
                        "request",
                        "message_bytes",
                    },
                    "ticket_fields",
                )
            c.need((op == "ready") != self.ready and self.seq <= 4 * m.max_calls + 2, "order")
            if op == "ready":
                self.ready = True
                return
            if op == "end":
                c.need(
                    not self.auth.active
                    and all(tuple(v) in c.ROUTES for v in self.auth.paths.values())
                    and len(self.responses) == len(self.auth.finished) == len(self.phase)
                    and all(v == "spent" for v in self.phase.values()),
                    "incomplete",
                )
                self.end = True
                return
            if op == "abort":
                raise c.Error("worker_abort")
            t = f["item"]
            k = t["key"]
            if op == "incomplete":
                c.need(
                    self.phase.get(k) == "complete"
                    and self.auth.grants[k] == t
                    and c.integer(f["prompt"])
                    and c.integer(f["completion"]),
                    "invalid_partial",
                )
                self.partial = {k: (f["prompt"], f["completion"], f["value"])}
                raise c.Error("missing_value" if f["value"] is None else "decode_failure")
            if op == "permit":
                n = f["length"]
                c.need(
                    c.integer(n) and 0 < n <= 131072 and re.fullmatch("[0-9a-f]{32}", t["batch"]),
                    "request_size",
                )
                self.auth.check(f, time.monotonic_ns())
                self.sizes[k] = n
                self.phase[k] = "headers"
                return
            c.need(self.phase.get(k) == op and self.auth.grants[k] == t, "ticket_phase")
            if op == "headers":
                c.need(f["header"] == c.sha(wire.header(k, self.sizes[k])), "wire_headers")
                self.phase[k] = "body"
            elif op == "body":
                c.need(f["body"] == t["request"], "wire_body")
                self.phase[k] = "complete"
            else:
                c.need(
                    op == "complete" and digest(f["response"]) not in self.responses,
                    "response_reuse",
                )
                self.auth.check(f, time.monotonic_ns())
                self.phase[k] = "spent"
                self.responses.add(f["response"])
                self.ids[k] = f["response"]
        except BaseException as exc:
            self.first = self.first or (str(exc) if type(exc) is c.Error else type(exc).__name__)
            raise

    def counts(self):
        partial = getattr(self, "partial", {})
        known = sum(x[1] for x in self.auth.finished.values()) + sum(x[1] for x in partial.values())
        unknown = sorted(set(self.auth.active.values()) - set(partial))
        return dict(
            missing_values=sorted(k for k, v in partial.items() if v[2] is None),
            unclosed=sorted(self.auth.active.values()),
            permits=len(self.auth.grants),
            spent_caps=self.auth.reserved,
            header_intents=sum(k != "headers" for k in self.phase.values()),
            body_intents=sum(k in ("complete", "spent") for k in self.phase.values()),
            closed=len(self.auth.finished),
            known_generated=known,
            generated=None if unknown else known,
            unknown=unknown,
        )


class Link:
    """Metadata only. One blocking request/receipt at a time across all worker lanes."""

    def __init__(self, m, parent, send_fd, read):
        self.m = m
        self.parent = parent
        self.fd = send_fd
        self.read = read
        self.seq = 0
        self.binding = c.pin(m.spec())

    def exchange(self, op, **fields):
        check_clock(self.m)
        c.need(os.getppid() == self.parent, "parent_changed")
        f = dict(
            op=op, scope=self.m.scope, run=self.m.run, manifest=self.binding, seq=self.seq, **fields
        )
        b = c.encode(f) + b"\n"
        c.need(len(b) <= 4096 and os.write(self.fd, b) == len(b), "short_control")
        c.need(self.read.readline(128) == c.pin(f).encode() + b"\n", "no_grant")
        check_clock(self.m)
        self.seq += 1
        return f


class Observe:
    def __init__(self, m, link, route, batch, session, store):
        self.session = session
        self.store = store
        self.m = m
        self.link = link
        self.route = route
        self.batch = batch
        self.local = threading.local()
        self.serial = threading.RLock()
        self.failed = threading.Event()
        self.first = None
        self.w = wire.Wire(m, m.scope)

    def stop(self, exc):
        self.failed.set()
        self.session.trip(type(exc).__name__)
        with self.serial:
            if self.first is None:
                self.first = type(exc).__name__

    def check(self):
        self.session.check_stop()
        c.need(not self.failed.is_set(), "stopped")
        check_clock(self.m)

    def call(self, client, ticket, raw):
        try:
            self.check()
            l = self.local
            c.need(not getattr(l, "phase", None), "unsettled")
            c.need(self.route(c.parse(raw)) == ticket.tag and len(raw) <= 131072, "route")
            l.item = c.fields(ticket, raw)
            l.size = len(raw)
            l.phase = "guard"
            l.conn = None
            l.sock = None
            receipt = client(ticket, raw)
            c.need(
                l.phase == "reply" and receipt.ticket == ticket and receipt.status == 200,
                "missing_wire_or_status",
            )
            l.phase = "decode"
            return receipt
        except BaseException as e:
            self.stop(e)
            raise OSError("transport_stopped") from None

    def guard(self):
        with self.serial:
            self.check()
            l = self.local
            c.need(l.phase == "guard", "unbound_client")
            f = self.link.exchange("permit", item=l.item, length=l.size)
            self.w.event("permit", l.item["key"], frame=f)
            l.phase = "connect"

    def audit(self, event, args):
        if not event.startswith(("http.client.", "socket.")):
            return
        try:
            with self.serial:
                self.check()
                l = self.local
                phase = getattr(l, "phase", None)
                if event == "http.client.connect":
                    conn, h, port = args
                    c.need(
                        phase == "connect" and (h, port) == (conn.host, conn.port) == ENDPOINT,
                        "endpoint",
                    )
                    self.w.event("connect", l.item["key"], conn=conn, address=(h, port))
                    l.conn = conn
                    l.phase = "socket"
                elif event == "socket.getaddrinfo":
                    c.need(phase == "socket" and args[:2] == ENDPOINT, "resolution")
                elif event == "socket.__new__":
                    c.need(phase == "socket", "extra_socket")
                elif event == "socket.connect":
                    sock, address = args
                    c.need(phase == "socket" and address == ENDPOINT, "socket_identity")
                    l.sock = sock
                    l.phase = "headers"
                elif event == "http.client.send":
                    conn, raw = args
                    c.need(
                        phase in ("headers", "body")
                        and conn is l.conn
                        and conn.sock is l.sock
                        and l.sock is not None,
                        "wire_object",
                    )
                    self.w.event(phase, l.item["key"], conn=conn, raw=raw)
                    if phase == "headers":
                        c.need(raw == wire.header(l.item["key"], l.size), "wire_length")
                        self.link.exchange("headers", item=l.item, header=c.sha(raw))
                        l.phase = "body"
                    else:
                        self.link.exchange("body", item=l.item, body=c.sha(raw))
                        l.phase = "reply"
                    self.check()
                else:
                    raise c.Error("unapproved_network_event")
        except BaseException as e:
            self.stop(e)
            raise PermissionError("transport_refused") from None

    def finish(self, ticket, receipt, error):
        # Called from PublicArchive.response OUTSIDE Broker.cv, after original decode.
        # Even a failed writer may have latched the shared stop. Preserve usage without authorizing another send.
        l = self.local
        # Only count usage and hash the ID. Never recover missing public text from this envelope.
        c.need(
            getattr(l, "phase", None) == "decode"
            and ticket.key == l.item["key"]
            and receipt.ticket == ticket
            and receipt.status == 200,
            "decode_failure",
        )
        reply = c.parse(receipt.payload)
        usage = reply["usage"]
        (choice,) = reply["choices"]
        p, n = usage["prompt_tokens"], usage["completion_tokens"]
        c.need(reply["model"] == ticket.model and c.integer(p) and c.integer(n), "usage")
        rid = c.sha(reply["id"].encode()) if type(reply.get("id")) is str and reply["id"] else None
        try:
            self.store.ready(f"batch/public/{ticket.index:05}.json")
            v = policy09.bounded(self.batch / "public" / f"{ticket.index:05}.json", 8388608)[1]
        except Exception:
            v = None
        with self.serial:
            if error or not v or not rid or choice.get("finish_reason") != "stop":
                self.failed.set()
                self.first = self.first or ("missing_value" if v is None else "decode_failure")
                self.session.trip(self.first)
                self.link.exchange(
                    "incomplete",
                    item=l.item,
                    prompt=p,
                    completion=n,
                    response=rid,
                    value=v,
                    reason=self.first,
                )
                raise c.Error(self.first)
            self.check()
            f = self.link.exchange(
                "complete", item=l.item, stop=True, prompt=p, completion=n, response=rid, value=v
            )
            self.w.event("complete", ticket.key, frame=f, conn=l.conn)
            l.phase = None


def instrument(broker, archive, obs):
    # Private interpreter only. No new IPC or archive IO in Broker.log.
    class Observed(broker):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            client = self.backend
            self.backend = lambda ticket, raw: obs.call(client, ticket, raw)

        def call(self, *args, **kwargs):
            try:
                return super().call(*args, **kwargs)
            except BaseException as exc:
                obs.stop(exc)
                raise

        def log(self, *args, **kwargs):
            try:
                return super().log(*args, **kwargs)
            except BaseException:
                obs.failed.set()
                obs.session.trip("ledger")
                raise

    class Checked(archive):
        def request(self, ticket, raw, body):
            try:
                obs.check()
                super().request(ticket, raw, body)
                obs.store.ready(f"batch/public/{ticket.index:05}.request")
                size, sha, _ = policy09.bounded(self.root / f"{ticket.index:05}.request", 131072)
                c.need(
                    size == len(raw) and sha == ticket.request_sha256 == c.sha(raw),
                    "request_not_archived",
                )
            except BaseException as exc:
                obs.stop(exc)
                raise OSError("request_not_archived") from None

        def response(self, ticket, receipt, error):
            try:
                try:
                    super().response(ticket, receipt, error)
                except BaseException as exc:
                    # Archive06.Refused is not among the exceptions swallowed by batch04.
                    # Stop immediately, but still inventory known usage on this last ticket.
                    obs.session.trip("response_archive")
                    error = "response_archive"
                if receipt is None:
                    raise c.Error("unknown_usage")
                obs.finish(ticket, receipt, error)
            except BaseException as exc:
                # Broker MUST still decrement inflight and write its real finish record.
                obs.stop(exc)

    return Observed, Checked
