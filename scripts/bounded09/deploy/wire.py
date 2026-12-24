"""One-shot wire transcript validator. No transport, no socket imports."""

import re
import time
import policy as p
from policy import c


def header(key, length):
    return (
        f"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1:32571\r\n"
        f"Accept-Encoding: identity\r\nContent-Length: {length}\r\nContent-Type: application/json\r\n"
        f"X-Request-ID: {key}\r\n\r\n"
    ).encode("ascii")


def proof(intent, item, size):
    return dict(
        scope=intent,
        ticket=c.pin(item),
        length=size,
        header_sha=c.sha(header(item["key"], size)),
        body_sha=item["request"],
        endpoint=p.TOPOLOGY["endpoint"],
    )


class Wire:
    """Owned by a single serialized event loop. Denial is terminal for ALL outstanding tickets."""

    def __init__(self, m, intent):
        self.m = m
        self.intent = intent
        self.auth = c.Authority(m)
        self.state = {}
        self.first = None
        self.connections = []

    def event(self, event, key, *, frame=None, conn=None, raw=None, address=None, now=None):
        try:
            c.need(not self.first, "latched")
            now = time.monotonic_ns() if now is None else now
            c.need(self.m.origin_ns <= now < self.m.expires, "deadline")
            if event == "permit":
                item = frame["item"]
                c.need(
                    frame["op"] == "permit"
                    and frame["scope"] == self.intent
                    and key == item["key"]
                    and re.fullmatch("[0-9a-f]{32}", item["batch"])
                    and key not in self.state,
                    "permit_binding",
                )
                self.auth.check(frame, now)
                self.state[key] = ("connect", None)
                return
            c.need(key in self.state and self.state[key][0] == event, "wire_order")
            ticket = self.auth.grants[key]
            if event == "connect":
                c.need(
                    address == ("127.0.0.1", 32571)
                    and conn is not None
                    and not any(conn is old for old in self.connections),
                    "connection",
                )
                self.connections.append(conn)
                self.state[key] = ("headers", conn)
                return
            c.need(conn is self.state[key][1], "wrong_connection")
            if event == "headers":
                c.need(
                    type(raw) is bytes and len(raw) <= 2048 and raw.endswith(b"\r\n\r\n"),
                    "header_bounds",
                )
                lines = raw[:-4].split(b"\r\n")
                c.need(lines[0] == b"POST /v1/chat/completions HTTP/1.1", "post")
                headers = {}
                for part in lines[1:]:
                    name, sep, val = part.partition(b": ")
                    name = name.lower()
                    c.need(
                        sep and re.fullmatch(rb"[a-z-]+", name) and name not in headers,
                        "duplicate_or_invalid_header",
                    )
                    headers[name] = val
                c.need(
                    headers.get(b"x-request-id") == key.encode()
                    and re.fullmatch(rb"[1-9][0-9]{0,5}", headers.get(b"content-length", b"")),
                    "request_id_or_size",
                )
                length = int(headers[b"content-length"])
                c.need(length <= 128 * 1024 and raw == header(key, length), "header_contract")
                self.state[key] = ("body", conn, length)
                return
            if event == "body":
                c.need(
                    type(raw) is bytes
                    and len(raw) == self.state[key][2]
                    and c.sha(raw) == ticket["request"],
                    "body_digest",
                )
                self.state[key] = ("complete", conn)
                return proof(self.intent, ticket, len(raw))
            c.need(
                event == "complete"
                and frame["op"] == "complete"
                and frame["scope"] == self.intent
                and frame["item"] == ticket,
                "receipt_binding",
            )
            self.auth.check(frame, now)
            self.state[key] = ("spent", None)
        except BaseException as exc:
            self.first = self.first or (str(exc) if type(exc) is c.Error else type(exc).__name__)
            raise
