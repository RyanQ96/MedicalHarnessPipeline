"""Offline pinning of the complete original CLI path and six question-only records."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp

from scripts.p5_blind import line, load, require, seal, signature, write
from scripts.p5m_serve import CACHE
from scripts.p5m_settings import QWEN, GPT, REVISIONS

MAIN = Path("/home/qiurui96/MedicalHarness")
HERE = Path(__file__).resolve().parents[1]
DATA = HERE / "data/full_writer"
PAPER = HERE / "docs/results/full_writer"
CONFIG = "configs/w15_recheck.toml"
BASELINE = "ced3a33dd861ec924f530067981a51ee8e7f9906"
BRANCH = "d8a4e38c1bc04acc7e85f07053a270caeb46153f"
MERGED = "5de175be42e770007b9799cee10be552e49ca172f4893763a6d41a53d7979d79"
PANEL = "3e8a17221eb3cdefae20c7444286f09e1567f273f58939b2143440af0d82b3ae"
PORTS = {QWEN: 32571, GPT: 32572}
ENV = Path("/home/qiurui96/.conda/envs/sglang")


def digest(path):
    with path.open("rb") as f:
        return __import__("hashlib").file_digest(f, "sha256").hexdigest()


def git(*args):
    return sp.check_output(["git", "--no-optional-locks", "-C", str(MAIN), *args])


def verify_code():
    require(git("rev-parse","HEAD").decode().strip() == BASELINE, "Changed main")
    names = git("ls-tree", "-r", "--name-only", BASELINE, "medharness", "configs").decode().splitlines()
    fingerprint = {p:digest(MAIN / p) for p in names}
    require(not git("diff", "--name-only", BASELINE, "--", "medharness", "configs"), "Changed source")
    tracked = set(git("ls-tree", "-r", "--name-only", BRANCH, "medharness", "configs").decode().splitlines())
    changes = set(git("diff", "--name-only", BASELINE, BRANCH, "--", "medharness", "configs").decode().splitlines())
    require(changes.intersection(names) == {"medharness/"+k+".py" for k in ("pipeline","expansion","focus")}
            and tracked >= set(names), "Unexpected baseline delta")
    require({p.name for p in (MAIN/"medharness").glob("*.py")} ==
            {Path(p).name for p in names if p.endswith(".py")}, "Unexpected local modules")
    return signature(fingerprint)


def questions():
    spec = HERE / "docs/results/p7/panel.json"
    require(digest(spec) == PANEL, "Panel drift")
    result = []
    for i, expected in enumerate(load(spec)["panel"],1):
        src = HERE / "data/p7/inputs" / str(i) / "render.json"
        item = load(src)
        row = item["row"]
        require(signature(item) == expected["render_sha256"] and
                sha256(row["question"].encode()).hexdigest()==expected["question_sha256"], "Input drift")
        require(row["qid"].replace("_","").isalnum(), "Question identifier")
        result.append(dict(info_need_id=row["qid"], info_need=row["question"]))
    require(len({r["info_need_id"] for r in result}) == len(result) == 6, "Question count")
    return result


def endpoints():
    return ('extends = "' + str(MAIN / CONFIG) + '"\n[llm]\nbase_url = "http://127.0.0.1:32571"\n'
            '[verifier]\nbase_url = "http://127.0.0.1:32572"\n').encode()


def resources():
    ids = {}
    for name in ("pubmed", "pmc"):
        folder = MAIN / "data/index" / name
        files = sorted(set(load(folder / ".managed.json")) | {".managed.json","meta.json","build.json"})
        stamp = {k: [(folder/k).stat().st_size, (folder/k).stat().st_mtime_ns] for k in files}
        ids[name] = dict(build=digest(folder/"build.json"), meta=digest(folder/"meta.json"),
                         managed=signature(stamp), files=len(files))
    dense = MAIN / "data/w2/dense-pmc"
    info = load(dense/"build.json")
    require(info["counts"]["indexed"] == 511674, "Dense size")
    for name in ("pmids.txt","vectors.f16"):
        require(digest(dense/name) == info["sha256"][name], "Wrong dense matrix")
    ids["dense"] = digest(dense/"build.json")
    for name in ("medcpt","medcpt-query"):
        local = MAIN/"data/models"/name
        record = load(local/"provenance.json")
        for key, value in record["sha256"].items():
            require(digest(local/key) == value, "Invalid encoder " + key)
        ids[name] = dict(provenance=digest(local/"provenance.json"), revision=record["revision"])
    for model, rev in REVISIONS.items():
        local = CACHE/("models--"+model.replace("/","--"))/"snapshots"/rev
        parts = sorted(set(load(local/"model.safetensors.index.json")["weight_map"].values()))
        require(len(parts) == (14 if model == QWEN else 3), "Wrong shard count")
        files = {p.name:digest(p) for p in local.iterdir() if p.is_file() and p.suffix != ".safetensors"}
        for key in parts:
            p = local/key
            addr = p.resolve(strict=True).name
            require(len(addr) == 64 and int(addr,16) > 0, "Expected pinned weight blob")
            files[key] = [addr, p.stat().st_size, p.stat().st_mtime_ns]
        ids[model] = dict(revision=rev, files=signature(files), shards=len(parts),
                          bytes=sum(files[k][1] for k in parts))
    return ids


def prepare(check=True):
    qs = questions()
    raw = "".join(line(q)+"\n" for q in qs).encode()
    write(DATA/"questions.jsonl",raw,check)
    write(DATA/"config.toml",endpoints(),check)
    from medharness.cli import load_config
    main = load_config(MAIN/CONFIG)
    modified = load_config(DATA/"config.toml")
    require(signature(main)==MERGED and main["run"]["workers"] == 6 and
            main["policy"]["max_rounds"]==0 and not main.get("draft_ablation") and
            not main["expansion"].get("retention"), "Not the single-draft control")
    for k in ("llm", "verifier"):
        main[k]["base_url"] = "http://127.0.0.1:" + str(PORTS[main[k]["model"]])
    require(modified == main, "Only endpoints may change")
    record = dict(baseline=BASELINE, merged=MERGED, runtime=signature(modified), panel=PANEL,
                  inputs=sha256(raw).hexdigest(), config=digest(DATA/"config.toml"),
                  code=verify_code(), resources=resources())
    seal(PAPER/"assets.json",record,check)
    return record
