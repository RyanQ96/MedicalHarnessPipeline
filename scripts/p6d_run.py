"""P6.D. Wire-order and output-bound checks. No accuracy grading or answer selection."""
from argparse import ArgumentParser
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
from time import monotonic, time
from unittest.mock import patch

import psutil
from scripts import p6_service as svc, p6_writer as w
from scripts.p5_blind import require, seal, load, line, unique, signature
from scripts.p5m_settings import parse
from scripts.p6_preflight import panel
from scripts.p6_run import path_for, body, BASE as HISTORY

BASE = Path("data/p6d")
DOC = Path("docs/results/p6d")
ORDER = ("id", "result", "context", "conflict", "unknown", "action")


def wire(data):
    # Preserve dictionary insertion order recursively. Never call line() for transmission.
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def schema(req):
    return req["response_format"]["json_schema"]["schema"]


def variant(kind, raw):
    req = json.loads(raw, object_pairs_hook=unique)
    require(wire(req) == raw, "Noncanonical source bytes")
    if kind == "plan":
        node = schema(req)["properties"]["rows"]["items"]
        props = node["properties"]
        require(list(props) == sorted(ORDER), "Unexpected control order")
        node["properties"] = {k: props[k] for k in ORDER}
        out = wire(req)
        require(raw != out and json.loads(out) == json.loads(raw), "Changed plan semantics")
        node["properties"] = props
    else:
        require(kind == "write", "Unknown variant")
        node = schema(req)["properties"]["sentences"]
        require(node.pop("maxItems", None) == 10, "Unexpected control cap")
        out = wire(req)
        require(raw.replace(b'"maxItems":10,', b'', 1) == out, "Unexpected writer delta")
        return out
    require(wire(req) == raw, "Plan round trip")
    return out


def requests():
    manifest = load(HISTORY / "results.lock")
    require(sha256((HISTORY / "results.lock").read_bytes()).hexdigest() ==
            "97d21c64487be1c918dac8f56e4b0488304f6246c26cb3cbb58a070e45d20d26", "History lock drift")
    for i, (p, _) in enumerate(panel(), 1):
        kinds = ("plan", "write") if i % 2 else ("write", "plan")
        for kind in kinds:
            is_plan = kind == "plan"
            stem = path_for(i, 1, 2 if is_plan else 1)
            for ext in (".request", ".start", ".json"):
                f = stem.with_suffix(ext)
                require(sha256(f.read_bytes()).hexdigest() == manifest[str(f)], "Old record drift")
            raw = stem.with_suffix(".request").read_bytes().removesuffix(b"\n")
            digest = sha256(raw).hexdigest()
            old = load(stem.with_suffix(".json"))
            require(digest == load(stem.with_suffix(".start"))["request"] == old["meta"]["request"],
                    "Original POST mismatch")
            rebuilt = body(dict(setting="qwen_off", system=w.planning.PLAN if is_plan else w.WRITE,
                                payload=p, schema=w.planning.schema(p) if is_plan else w.io.prose(p), cap=2048))
            require(raw == line(rebuilt).encode() and old["meta"]["prompt"] + 2048 <= 32768,
                    "Original contract mismatch")
            pair = [("control", raw), ("variant", variant(kind, raw))]
            if bool(i % 2) == is_plan:
                pair.reverse()
            for arm, data in pair:
                yield f"{i}-{kind}-{arm}", data


def prepare(check):
    manifest = []
    for tag, raw in requests():
        path = BASE / "inputs" / (tag + ".json")
        if check:
            require(path.read_bytes() == raw, "Changed request")
        else:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(raw)
        manifest.append(dict(tag=tag, sha256=sha256(raw).hexdigest(), size=len(raw)))
    require(len({m["sha256"] for m in manifest}) == len(manifest) == 24, "Unexpected schedule")
    seal(DOC / "schedule.json", manifest, check)


def order_of(value):
    if value is None:
        return []
    nodes = value.get("rows", value.get("sentences", []))
    return [list(x) for x in nodes if isinstance(x, dict)] if isinstance(nodes, list) else []


def issue(owner, tag, raw):
    pid, port = owner
    require(port == svc.PORTS[svc.QWEN], "Wrong port")
    path = BASE / "outputs" / tag
    digest = sha256(raw).hexdigest()
    seal(path.with_suffix(".start"), dict(time=time(), digest=digest))
    origin = monotonic()
    conn = HTTPConnection("127.0.0.1", port, timeout=300)
    value, meta, code = None, {}, None
    try:
        require(any(c.status == "LISTEN" and c.laddr == ("127.0.0.1", port)
                    for c in psutil.Process(pid).net_connections(kind="tcp")), "Not owned")
        conn.request("POST", "/v1/chat/completions", raw, {"Content-Type": "application/json"})
        reply = conn.getresponse()
        code = reply.status
        require(code == 200, "Bad status")
        result = json.loads(reply.read())
        value, meta = parse(result, "qwen_off")
        if value is not None:
            public = result["choices"][0]["message"]["content"]
            meta.update(public_bytes=len(public.encode()), public_sha256=sha256(public.encode()).hexdigest())
    except InterruptedError:
        raise
    except Exception as e:
        value, meta = None, dict(error=type(e).__name__, ok=False)
    finally:
        conn.close()
    meta.update(status=code, request=digest, elapsed=monotonic()-origin)
    # Order arrays survive sorted archival serialization. No raw response or reasoning.
    seal(path.with_suffix(".json"), dict(meta=meta, field_order=order_of(value), value=value))


def frozen():
    for path in (DOC / "freeze.sha256", Path("docs/results/p6/freeze.sha256"),
                 Path("docs/results/p6/transport.sha256")):
        for row in path.read_text().splitlines():
            expected, f = row.split()
            require(sha256(Path(f).read_bytes()).hexdigest() == expected, "Source drift " + f)
    prepare(True)


def run():
    frozen()
    begin = time()
    seal(BASE / "start.lock", dict(time=begin))
    with patch.object(svc, "BASE", BASE.resolve() / "service"), svc.serving(svc.QWEN, 1) as owner:
        for tag, raw in requests():
            issue(owner, tag, raw)
    seal(BASE / "wall.json", dict(start=begin, elapsed=time()-begin))
    files = sorted((BASE / "outputs").iterdir())
    require(len(files) == 48, "Incomplete outputs")
    seal(BASE / "outputs.lock", {x.name: sha256(x.read_bytes()).hexdigest() for x in files})
    print("Service closed. Twenty-four records sealed.")


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("step", choices=("prepare", "check", "run"))
    args = cli.parse_args()
    if args.step == "run":
        run()
    elif args.step == "check":
        frozen()
    else:
        prepare(False)
