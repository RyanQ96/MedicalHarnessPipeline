"""P6-only transport with the pre-specified role-specific caps."""
from hashlib import sha256
from http.client import HTTPConnection
import json
import time

from jsonschema import Draft202012Validator
import psutil

from scripts.p5_blind import line, require, seal
from scripts.p5m_serve import HOST
from scripts.p5m_settings import parse, GPT, QWEN
from scripts.p6_service import PORTS
from scripts import p6_writer as writer
from scripts.p5m_settings import probe


def issue(owner, setting, body, path, *, synthetic=False, admission=False):
    """Only persist validated final objects and accounting fields. No raw responses."""
    pid, port = owner
    system = body["messages"][0]["content"]
    if synthetic:
        allowed = (128,) if setting == "qwen_off" else (256,)
        require(body == dict(probe(setting), max_tokens=allowed[0]), "Synthetic contract")
    elif admission:
        verifier = writer.io._verifier()
        require(system in (verifier.ATOM, verifier.WHOLE), "Admission prompt")
        allowed = (3072,)
    else:
        require(system in (writer.PATCH, writer.WRITE, writer.planning.PLAN, writer.CHECK, writer.RECHECK),
                "Writer prompt")
        allowed = (1024,) if system == writer.PATCH else (2048,)
    require(setting in ("qwen_off", "gpt_low") and not (synthetic and admission)
            and (synthetic or admission == (setting == "gpt_low"))
            and body["model"] == (GPT if setting == "gpt_low" else QWEN)
            and PORTS[body["model"]] == port and type(body["max_tokens"]) is int
            and body["max_tokens"] in allowed, "Wrong P6 listener or cap")
    data = line(body).encode()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    seal(path.with_suffix(".start"), dict(request=sha256(data).hexdigest(), start=time.time()))
    started = time.monotonic()
    conn = HTTPConnection(HOST, port, timeout=300)
    result, status, meta = None, None, {}
    try:
        if not any(c.status == "LISTEN" and c.laddr == (HOST, port)
                   for c in psutil.Process(pid).net_connections(kind="tcp")):
            raise RuntimeError("Lost owned service")
        conn.request("POST", "/v1/chat/completions", data, {"Content-Type": "application/json"})
        response = conn.getresponse()
        status = response.status
        raw = response.read()
        if status != 200:
            raise ValueError("HTTP status")
        result, meta = parse(json.loads(raw), setting, preflight=synthetic,
                             max_tokens=body["max_tokens"], admission=admission)
        if result is not None:
            schema = body["response_format"]["json_schema"]["schema"]
            if not Draft202012Validator(schema).is_valid(result):
                result = None
                meta.update(ok=False, error="invalid_schema")
    except InterruptedError:
        raise
    except Exception as error:
        result = None
        meta.update(error="transport_" + type(error).__name__, ok=False)
    finally:
        conn.close()
    meta.update(status=status, elapsed=time.monotonic() - started, request=sha256(data).hexdigest(),
                setting=setting, admission=admission, synthetic=synthetic)
    rec = dict(meta=meta, result=result)
    seal(path, rec)
    return rec
