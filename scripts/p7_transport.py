"""Single-use P7 transport. Preserve frozen wire bytes and first public object order."""
from hashlib import sha256
from http.client import HTTPConnection
import json
from time import monotonic, time

import psutil
from jsonschema import Draft202012Validator
from scripts import p6_io, p7_writer as w
from scripts.p5_blind import load, require, seal, unique, write
from scripts.p5m_settings import GPT, QWEN, parse
from scripts.p5m_serve import HOST

PORTS = {QWEN: 32371, GPT: 32372}


def check(model, name, raw, writers):
    """Check the full Writer bytes or reconstruct the pinned verifier request."""
    arm, tag = name.split(".")
    require(arm in ("R", "A", "B") and tag in w.CAP, "Unknown operation")
    body = json.loads(raw, object_pairs_hook=unique)
    if tag == "write":
        require(model == QWEN and arm in ("A", "B") and raw == writers[arm], "Unfrozen Writer")
        return body
    require(model == GPT, "Admission role required")
    v = p6_io._verifier()
    prompt, contract = (v.ATOM, v.LOCAL) if tag == "local" else (v.WHOLE, v.GLOBAL)
    data = json.loads(body["messages"][1]["content"], object_pairs_hook=unique)
    expected = {"cases"} if tag == "local" else {"answer", "question"}
    require(set(data) == expected and 1 <= len(data.get("cases", data.get("answer"))) <= 10,
            "Admission shape")
    require(raw == w.wire(tag, prompt, data, contract), "Wrong admission request")
    return body


def parse_final(response, body):
    writer = body["model"] == QWEN
    value, meta = parse(response, "qwen_off" if writer else "gpt_low",
                        max_tokens=body["max_tokens"], admission=not writer)
    if value is not None:
        contract = body["response_format"]["json_schema"]["schema"]
        if not Draft202012Validator(contract).is_valid(value):
            meta.update(ok=False, error="invalid_schema")
            return None, meta
        public = response["choices"][0]["message"]["content"].encode()
        meta.update(public_sha256=sha256(public).hexdigest(), public_bytes=len(public))
        if writer:
            meta["field_order"] = [list(row) for row in value["sentences"]]
    return value, meta


def issue(folder, owner, model, tokenizer, name, raw, writers):
    pid, port = owner
    require(port == PORTS[model], "Foreign service port")
    body = check(model, name, raw, writers)
    count = sum(len(tokenizer.encode(m["content"], add_special_tokens=False).ids) for m in body["messages"])
    require(any(c.status == "LISTEN" and c.laddr == (HOST, port)
                for c in psutil.Process(pid).net_connections(kind="tcp")), "Lost owned listener")
    digest = sha256(raw).hexdigest()
    write(folder / (name + ".request"), raw)
    seal(folder / (name + ".start"), dict(name=name, request=digest, start=time(), model=model))
    start = monotonic()
    status, value = None, None
    if count + 2048 + body["max_tokens"] > 32768:
        meta = dict(ok=False, error="context_limit")
    else:
        conn = HTTPConnection(HOST, port, timeout=300)
        try:
            conn.request("POST", "/v1/chat/completions", raw, {"Content-Type": "application/json"})
            response = conn.getresponse()
            status = response.status
            if status != 200:
                meta = dict(ok=False, error="http_status")
            else:
                value, meta = parse_final(json.loads(response.read(), object_pairs_hook=unique), body)
        except InterruptedError:
            raise
        except Exception as exc:
            value, meta = None, dict(ok=False, error="transport_" + type(exc).__name__)
        finally:
            conn.close()
    meta.update(name=name, model=model, status=status, request=digest,
                message_tokens=count, elapsed=monotonic()-start)
    # Only the bounded parsed final object is stored. Keep its insertion order over replay.
    record = json.dumps(dict(meta=meta, value=value), ensure_ascii=False, allow_nan=False,
                        separators=(",", ":")).encode()
    write(folder / (name + ".json"), record)


def replay(folder, name, raw):
    digest = sha256(raw).hexdigest()
    start = load(folder / (name + ".start"))
    record = load(folder / (name + ".json"))
    meta, value = record["meta"], record["value"]
    require((folder / (name + ".request")).read_bytes() == raw and
            start["name"] == name == meta["name"] and start["request"] == digest == meta["request"]
            and start["model"] == meta["model"] == json.loads(raw)["model"], "Event mismatch")
    require(meta["ok"] == (value is not None), "Missing or unapproved completion")
    if meta["ok"] and name.endswith(".write"):
        require(meta["field_order"] == [list(row) for row in value["sentences"]], "Lost key order")
    return dict(value=value, finish=meta["finish"] if meta["ok"] else meta["error"],
                prompt=meta.get("prompt"), completion=meta.get("completion"))
