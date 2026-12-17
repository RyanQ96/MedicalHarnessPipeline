"""Offline replay of the exact W4 Writer messages with a file-based model adapter."""
import argparse
import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import adaptive, evaluate, focus
from medharness.llm import LLM
from medharness.pipeline import Harness, State
from scripts.oracle_experiment import save, window


class Transport:
    def __init__(self, reply=None):
        self.reply = reply
        self.packet = None

    def chat(self, messages, schema, max_tokens):
        if self.packet is not None:
            raise ValueError("Expected one Writer call")
        self.packet = dict(messages=messages, response_format=dict(type="json_schema", json_schema=dict(
            name="output", schema=schema)), max_tokens=max_tokens)
        if self.reply is None:
            return {"sentences": []}, {}
        rows = self.reply["sentences"]
        spec = schema["properties"]["sentences"]
        refs = spec["items"]["properties"]["evidence"]
        allowed = set(refs["items"]["enum"])
        if not isinstance(rows, list) or not spec["minItems"] <= len(rows) <= spec["maxItems"]:
            raise ValueError("Invalid sentence count")
        for row in rows:
            ids = row["evidence"]
            if (not isinstance(row["text"], str) or not isinstance(ids, list)
                    or not refs["minItems"] <= len(ids) <= refs["maxItems"]
                    or not all(isinstance(x, str) and x in allowed for x in ids)):
                raise ValueError("Invalid Writer reply")
        return self.reply, {}


def replay(state, kind, cfg, reply=None):
    client = Transport(reply)
    result = focus.compose(SimpleNamespace(llm=client), state, kind, cfg["focus"])
    # No metered endpoint usage is available for a file adapter.
    state.events[-1]["usage"] = None
    return client.packet, result


def load_window(root, arm, qid):
    t = json.loads((root / arm / "traces" / f"{qid}.json").read_text())
    m = json.loads((root / "manifest.json").read_text())
    base = json.loads((Path(m["base"]) / "traces" / f"{qid}.json").read_text())
    if t["qid"] != qid or t["question"] != base["question"] or t["evidence"] != t["events"][0]["spans"]:
        raise ValueError(f"Invalid source for {arm} {qid}")
    kind = next(e["kind"] for e in base["events"] if e["stage"] == "route")
    s = window(qid, t["question"], t["plan"], t["docs"], [t["spans"][i] for i in t["evidence"]])
    return s, kind, m["config"]


def prepare(root, dest, manifest):
    import secrets
    records = {}
    for arm in ("G", "A", "C"):
        for i in range(1, 7):
            qid = f"PMT2_{i}"
            s, kind, cfg = load_window(root, arm, qid)
            packet, _ = replay(s, kind, cfg)
            key = secrets.token_hex(4)
            folder = dest / key
            folder.mkdir(parents=True, mode=0o700, exist_ok=False)
            system, user = packet["messages"]
            assert system["role"] == "system" and user["role"] == "user"
            schema = json.dumps(packet["response_format"], ensure_ascii=False)
            plain = f'[system]\n{system["content"]}\n\n[user]\n{user["content"]}\n\n[response_format]\n{schema}\n[max_tokens]\n{packet["max_tokens"]}\n'
            (folder / "request.txt").write_text(plain)
            records[key] = dict(arm=arm, qid=qid, packet_hash=evaluate.digest(packet), file_hash=evaluate.digest(plain))
            print(arm, qid, key, len(plain))
    with manifest.open("x") as f:
        json.dump(records, f, indent=2)


def import_response(folder, record, root, model):
    s, kind, cfg = load_window(root, record["arm"], record["qid"])
    if evaluate.digest((folder / "request.txt").read_text()) != record["file_hash"]:
        raise ValueError(f"Request changed for {s.qid}")
    reply = json.loads((folder / "response.json").read_text())
    packet, s.answer = replay(s, kind, cfg, reply)
    if evaluate.digest(packet) != record["packet_hash"] or not s.answer:
        raise ValueError(f"Writer input changed for {s.qid}")
    s.events[-1].update(model=model, packet_hash=record["packet_hash"], response_hash=evaluate.digest(reply))
    return s


def verify(cfg, s):
    final = copy.deepcopy(s)
    h = Harness.__new__(Harness)
    h.cfg, h.llm = cfg, LLM(**cfg["llm"])
    h.verify(final)
    adaptive.reconcile(h, final, [], preserve_order=True, limit=cfg["focus"]["max_sentences"])
    return final


def compare(root, dest, manifest, out, arm, model, paired):
    records = [(dest / key, row) for key, row in json.loads(manifest.read_text()).items() if row["arm"] == arm]
    records.sort(key=lambda pair: pair[1]["qid"])
    if [r["qid"] for _, r in records] != [f"PMT2_{i}" for i in range(1, 7)]:
        raise ValueError("Expected all six Demo prompts")
    cfg = json.loads((root / "manifest.json").read_text())["config"]
    raw = [import_response(folder, r, root, model) for folder, r in records]
    baselines = []
    for path in (root, *paired):
        original = []
        for _, record in records:
            qid = record["qid"]
            control, kind, config = load_window(path, arm, qid)
            if cfg != config or evaluate.digest(replay(control, kind, config)[0]) != record["packet_hash"]:
                raise ValueError(f"Unpaired request at {path} / {qid}")
            t = json.loads((path / arm / "traces" / f"{qid}.json").read_text())
            event = next(e for e in t["events"] if e["stage"] == "focus_write")
            control.events[-1], control.answer = event, event["answer"]
            original.append((control, State(**{k: t[k] for k in State.__dataclass_fields__})))
        baselines.append(list(zip(*original)))
    with ThreadPoolExecutor(6) as pool:
        final = list(pool.map(lambda s: verify(cfg, s), raw))
    out.mkdir(parents=True, exist_ok=True)
    save(out, arm + "-model-raw", raw, cfg)
    save(out, arm + "-model-verified", final, cfg)
    for i, (draft, checked) in enumerate(baselines, 1):
        save(out, f"{arm}-base{i}-raw", draft, cfg)
        save(out, f"{arm}-base{i}-verified", checked, cfg)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--compare", choices=["G", "A", "C"])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--paired", action="append", type=Path, default=[])
    args = parser.parse_args()
    if args.compare:
        if not args.out or not args.model:
            parser.error("--compare requires --out and --model")
        compare(args.root, args.dest, args.manifest, args.out, args.compare, args.model, args.paired)
    else:
        prepare(args.root, args.dest, args.manifest)
