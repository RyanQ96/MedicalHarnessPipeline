"""Pin the public S projection/admission modules and precompute M requests on CPU."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from threading import Lock
from types import ModuleType
from unittest.mock import patch

from scripts.p5_blind import PAPER, line, load, panel, qhash, require, write
from scripts.p5m_inputs import OUT, material
from scripts.p5m_settings import SETTINGS, adapt, probe

BASE = OUT.parent
PLAN = BASE / "plan"
# Git objects only. Never import or run code from a sibling working tree.
PUBLIC = {
    "p5s_panel": ("511b41685f03f38d31ee32bb4f0dae89a5ce6feb",
                   "189d5680ec1a0ad6d843a50ba3f06bf7ffc9681482d7965287a4ff8edaca905e"),
    "p5s_writer": ("1b0141657ca343ab5033301246bc6c64d0e0f48f",
                    "d45fb6655c701bda62ec2d0c2a6e3bdab17be85283ac6fd5f95afdea671ce55f"),
    "p5s_verify": ("cf43128255e5f94ca9c0a8c7aa35874c48ba90cd",
                    "6d86d78eeaff06948e7af5e1adde0aaea72462e52d4183f77ac89c4c6be70627"),
}


def modules():
    loaded = {}
    for name, (commit, digest) in PUBLIC.items():
        path = f"scripts/{name}.py"
        src = subprocess.check_output(["git", "show", f"{commit}:{path}"])
        require(sha256(src).hexdigest() == digest, "Public code mismatch")
        mod = ModuleType("scripts." + name)
        mod.__file__ = str(Path(path).absolute())
        with patch.dict(sys.modules, loaded):
            exec(compile(src, f"{commit}:{path}", "exec"), vars(mod))
        loaded[mod.__name__] = mod
    archive, writer, verifier = loaded.values()
    archive.ARCHIVE = Path.cwd()
    archive.PAPER = PAPER
    return archive, writer, verifier


_CAPTURE = Lock()


class Captured(Exception):
    pass


def request_body(writer, mode, prompt, data, schema):
    # Stop the exact S function on its first save, before HTTP creation or disk output.
    def capture(_file, data):
        raise Captured(data)
    with _CAPTURE, patch.object(writer, "save", capture), patch.object(
            writer, "HTTPConnection", side_effect=RuntimeError("Network disabled in request builder")):
        try:
            writer.request(mode, PLAN, "capture", prompt, data, schema)
        except Captured as e:
            return e.args[0]
    raise RuntimeError("Missing S request")


def privileged(qid, payload, coordinates, docs):
    # The markup is the same as B. One verbatim source line per finding.
    row = dict(question=payload["question"], qid=qid, docs=docs, spans={}, candidates={}, eligible=[])
    for x in payload["lines"]:
        key = payload["reports"][x["report"]]["pmid"]
        sid = coordinates[x["id"]]
        require(sid.startswith(key + "#a") and key in docs and sid not in row["spans"], "Article binding")
        row["spans"][sid] = dict(id=sid, key=key, section="Abstract", text=x["text"], view="abstract")
        row["candidates"][sid] = dict(text=x["text"], spans=[sid])
        row["eligible"].append(sid)
    return row


def rendering_data(row, aliases):
    spans = {sid: row["spans"][sid] for sid in aliases.values()}
    docs = {s["key"]: row["docs"][s["key"]] for s in spans.values()}
    return dict(qid=row["qid"], question=row["question"], docs=docs, spans=spans)


def prepare(check=False):
    archive, writer, verifier = modules()
    expected = panel("M")
    rows = {qhash(r["question"]): r for r in archive.inputs()}
    private = list(material(include_catalog=True))
    digests = []

    def put(name, value):
        p = PLAN / (name + ".json")
        raw = archive.encode(value)
        require(raw == line(value).encode(), "Request serialization drift")
        write(p, raw, check)
        digests.append(f"{sha256(raw).hexdigest()}  {p}\n")

    for setting in SETTINGS:
        put("probe/" + setting, probe(setting))
    for i, (h, extra) in enumerate(zip(expected, private, strict=True), 1):
        qid, payload, coordinates, catalog = extra
        require(payload == load(OUT / "writer" / f"{i}.json")
                and coordinates == load(OUT / "coordinates" / f"{i}.json"), "E changed")
        for bundle, row in (("B", rows[h]), ("E", privileged(qid, payload, coordinates, catalog))):
            require(row["qid"] == qid and qhash(row["question"]) == h, "M pairing")
            flat, aliases = writer.project(row)
            projected = rendering_data(row, aliases)
            require(set(flat) == {"question", "findings", "sources"}, "Unexpected input")
            if bundle == "E":
                require(all(len(f["source_ids"]) == 1 and f["text"] == flat["sources"][
                    f["source_ids"][0]]["text"] for f in flat["findings"]), "Nonverbatim finding")
            # Exercise real export including every materialized excerpt, without model output.
            for sid in aliases:
                verifier.render(projected, [dict(text="Synthetic check.", source_ids=[sid])], aliases)
            prefix = f"{i}/{bundle}/"
            put(prefix + "render", dict(row=projected, aliases=aliases))
            body = request_body(writer, "write", writer.WRITE, flat, writer.PROSE)
            for setting in SETTINGS:
                put(prefix + setting, adapt(body, setting))
            print(i, bundle, len(projected["docs"]), "articles,", len(aliases), "sources,",
                  len(flat["findings"]), "findings,", archive.digest(archive.encode(body)))
    write(PAPER / "plan.sha256", "".join(digests).encode(), check)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    prepare(parser.parse_args().check)
