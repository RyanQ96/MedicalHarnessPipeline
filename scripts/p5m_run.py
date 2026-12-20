"""M-only local runner for the frozen, retired panel. One model at a time."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import time

from jsonschema import Draft202012Validator
import psutil

from scripts.p5_blind import PAPER, line, load, require, seal
from scripts.p5m_plan import BASE, PLAN, modules, request_body
from scripts.p5m_serve import serving, HOST, PORTS
from scripts.p5m_settings import QWEN, GPT, SETTINGS, parse

RUN = BASE / "runs"
BUNDLES = ("B", "E")


def validate_freeze():
    for name in ("freeze", "plan", "evidence"):
        rows = (PAPER / (name + ".sha256")).read_text().splitlines()
        require(rows, "No freeze")
        for row in rows:
            digest, path = row.split()
            require(sha256(Path(path).read_bytes()).hexdigest() == digest, "Changed " + path)


def issue(owner, setting, body, path, *, synthetic=False, admission=False):
    """Only persist validated final objects and accounting fields. No raw responses."""
    pid, port = owner
    require(PORTS[body["model"]] == port and body["max_tokens"] == (3072 if admission else 2048),
            "Wrong listener or cap")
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


def tasks(settings, reverse=False):
    questions = (3, 2, 1) if reverse else (1, 2, 3)
    return [(i, b, s) for i in questions for b in BUNDLES for s in settings]


def source(i, b, s="qwen_off"):
    request = load(PLAN / str(i) / b / (s + ".json"))
    return json.loads(request["messages"][1]["content"])["sources"]


def answer(i, b, setting, wave, writer):
    record = load(RUN / wave / str(i) / b / (setting + ".json"))
    value = record["result"]
    if value is None:
        return [], record["meta"]["error"]
    rows = value["sentences"]
    if not writer.validate(rows, source(i, b, setting)):
        return [], "empty" if not rows else "invalid_links_or_count"
    return rows, None


def generate(owner, settings, wave, writer, verifier):
    def run(t):
        i, b, s = t
        folder = RUN / wave / str(i) / b
        rec = issue(owner, s, load(PLAN / str(i) / b / (s + ".json")), folder / (s + ".json"))
        rows, error = answer(i, b, s, wave, writer)
        ctl = load(PLAN / str(i) / b / "render.json")
        exported = verifier.render(ctl["row"], rows, ctl["aliases"])
        require(exported is not None, "Render failure")
        seal(folder / (s + ".render"), dict(error=error, export=exported))
        return rec["meta"]["ok"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        ok = list(pool.map(run, tasks(settings, wave == "repeat")))
    print(wave, len(ok), "completed", sum(ok), "schema-valid", flush=True)


def admit_all(owner, settings, writer, verifier):
    jobs, mapping = {}, {}
    for i, b, s in tasks(settings):
        rows, _ = answer(i, b, s, "first", writer)
        src = source(i, b)
        # Never assign a check via bare S numbers. Include their exact local source records.
        used = {sid: src[sid] for a in rows for sid in a["source_ids"]}
        key = sha256(line([i, b, rows, used]).encode()).hexdigest()
        jobs.setdefault(key, (i, b, rows, src))
        mapping[f"{i}/{b}/{s}"] = key
    seal(RUN / "admission.json", mapping)

    def check(key):
        i, b, rows, src = jobs[key]
        ctl = load(PLAN / str(i) / b / "render.json")
        path = RUN / "admit" / key
        invoked = []

        def ask(mode, folder, tag, prompt, data, schema):
            require(mode == "check" and tag == ("local", "whole")[len(invoked)], "Extra admission")
            invoked.append(tag)
            body = request_body(writer, mode, prompt, data, schema)
            seal(folder / (tag + ".body"), body)
            return issue(owner, "gpt_low", body, folder / (tag + ".json"), admission=True)["result"]

        result = verifier.admit(ctl["row"], ctl["aliases"], src, rows, path, ask=ask)
        seal(path / "decision.json", result)
        return len(invoked)
    with ThreadPoolExecutor(max_workers=3) as pool:
        counts = list(pool.map(check, sorted(jobs)))
    print("admission", len(counts), "distinct", sum(counts), "calls", flush=True)


def execute(model, attempt=1, reason=None):
    os.umask(0o077)
    validate_freeze()
    _, writer, verifier = modules()
    settings = SETTINGS[:2] if model == QWEN else SETTINGS[2:]
    require((attempt == 1 and not reason) or (attempt == 2 and reason), "Document infrastructure retest")
    for i, b, s in tasks(settings):
        require(not (RUN / "first" / str(i) / b / (s + ".start")).exists(), "No reruns")
    if attempt == 2:
        seal(RUN / "probe" / (settings[0] + ".retest"), dict(reason=reason))
    with serving(model, attempt) as owner:
        ready = []
        for s in settings:
            rec = issue(owner, s, load(PLAN / "probe" / (s + ".json")),
                        RUN / "probe" / f"{s}-{attempt}.json", synthetic=True)
            meta = rec["meta"]
            print(s, "probe", {k: meta.get(k) for k in ("status", "ok", "error", "finish",
                  "prompt", "completion", "reasoning_chars")}, flush=True)
            if meta["ok"]:
                ready.append(s)
        require(ready, "No service setting available")
        generate(owner, ready, "first", writer, verifier)
        generate(owner, ready, "repeat", writer, verifier)
        seal(RUN / ("qwen.json" if model == QWEN else "gpt.json"), ready)
        if model == GPT:
            qwen = load(RUN / "qwen.json") if (RUN / "qwen.json").exists() else []
            admit_all(owner, qwen + ready, writer, verifier)
    print("service closed", model, flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=("qwen", "gpt"))
    parser.add_argument("--infra-retest-reason")
    args = parser.parse_args()
    execute(QWEN if args.model == "qwen" else GPT,
            2 if args.infra_retest_reason else 1, args.infra_retest_reason)
