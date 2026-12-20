"""P5 offline reader handoff. No model, generation log, service or experiment directory dependency."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import random
import secrets

PAPER = Path("docs/results/p5m")
DIM = {"direct", "coverage", "order", "reference", "concise"}
S_ARMS = {"historical", "A", "B", "B+", "C", "D"}
S_ARMS |= {a + "_post" for a in S_ARMS}
READERS = ("r1", "r2")


def require(value, why):
    if not value:
        raise ValueError(why)


def panel(name):
    raw = (PAPER / "panel.json").read_bytes()
    require(sha256(raw).hexdigest() == "202452d4f294b04a2fe6ace88d038ce41afa54fb02775c2d6550d5a6803376c9",
            "Public selection digest")
    selected = json.loads(raw)["selected"]
    if name == "M":
        selected = [next(x for x in selected if x["panel"] == p) for p in ("p1", "p2", "p3")]
    else:
        require(name == "S", "Unknown panel")
    return [x["question_sha256"] for x in selected]


def file_hashes(paths):
    return [sha256(p.read_bytes()).hexdigest() for p in paths]


def unique(items):
    require(len(dict(items)) == len(items), "Duplicate JSON key")
    return dict(items)


def line(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def signature(x):
    return sha256(line(x).encode()).hexdigest()


def qhash(q):
    return sha256(q.encode()).hexdigest()


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def write(path, raw, check=False):
    if check:
        require(path.read_bytes() == raw, "Changed or incomplete " + path.name)
    else:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with path.open("xb") as f:
            f.write(raw)
        path.chmod(0o600)


def seal(path, x, check=False):
    write(path, (line(x) + "\n").encode(), check)


def string(x):
    return type(x) is str and bool(x.strip())


def valid_id(x):
    return string(x) and len(x) <= 128 and not any(c.isspace() for c in x)


def index(rows, key, expected=None):
    require(type(rows) is list and rows, "Missing records")
    out = {}
    for row in rows:
        require(type(row) is dict and valid_id(row.get(key)) and row[key] not in out, "Duplicate or invalid " + key)
        out[row[key]] = row
    require(expected is None or set(out) == set(expected), "Mismatched " + key + " membership")
    return out


def read_rows(path, key="item_id", expected=None):
    return index([json.loads(b, object_pairs_hook=unique) for b in path.read_bytes().splitlines()], key, expected)


def visible(answer):
    require(set(answer) == {"answer_id", "sentences", "sources"}, "Unexpected answer fields")
    rows, sources = answer["sentences"], answer["sources"]
    require(type(rows) is list and type(sources) is dict, "Answer types")
    v, seen = [], set()
    for row in rows:
        require(set(row) == {"text", "source_ids"} and string(row["text"]), "Sentence schema")
        ids = row["source_ids"]
        require(type(ids) is list and ids and all(valid_id(i) for i in ids)
                and len(ids) == len(set(ids)) and set(ids) <= sources.keys(), "Unknown or missing citation")
        seen.update(ids)
        v.append((row["text"], [sources[i] for i in ids]))
    require(seen == sources.keys(), "Uncited source")
    for s in sources.values():
        require(set(s) == {"record_id", "title", "year", "text"} and string(s["record_id"]) and string(s["text"])
                and (s["title"] is None or type(s["title"]) is str)
                and (s["year"] is None or type(s["year"]) in (int, str)), "Source schema")
    return signature(v)


def neutral(packet):
    lines = ["Item " + packet["item_id"], line(packet["question"])]
    for a in packet["answers"]:
        lines.append("\nAnswer ID " + a["answer_id"])
        for j, sentence in enumerate(a["sentences"], 1):
            lines.append(f"S{j}  {line(sentence['text'])}  [" + ", ".join(sentence["source_ids"]) + "]")
        if not a["sentences"]:
            lines.append("(Empty answer)")
        if a["sources"]:
            lines.append("Cited excerpts")
        for sid in dict.fromkeys(s for row in a["sentences"] for s in row["source_ids"]):
            s = a["sources"][sid]
            lines.append(f"[{sid}] {line(s['record_id'])} | {line(s['title'])} | {line(s['year'])}\n{line(s['text'])}")
    return ("\n".join(lines) + "\n").encode()


def packets(paths, expected=None):
    require(len(paths) == 2 and not paths[0].samefile(paths[1]), "Distinct packets required")
    batches = [read_rows(p) for p in paths]
    prior = {}
    namespaces = []
    for batch in batches:
        inventory, ids = {}, set()
        for i, doc in batch.items():
            require(set(doc) == {"item_id", "question", "answers"} and string(doc["question"]), "Unexpected packet")
            q = qhash(doc["question"])
            require(q not in inventory, "Duplicate question")
            answers = index(doc["answers"], "answer_id")
            inventory[q] = {visible(a) for a in answers.values()}
            require(len(inventory[q]) == len(answers), "Non-deduplicated answer")
            require(not ids.intersection(answers), "Answer ID reused across questions")
            ids.update(answers)
        require(expected is None or set(inventory) == set(expected), "Wrong panel or missing questions")
        require(not ids.intersection(batch), "Item and answer ID overlap")
        require(not prior or prior == inventory, "Readers received different content")
        prior = inventory
        namespaces.append(ids | set(batch))
    require(not namespaces[0].intersection(namespaces[1]), "Reader ID overlap")
    return batches


def first_answer(entry, count):
    required = {"answer_id", "rank", "sentences", "relation", "why"} | DIM
    require(set(entry) in (required, required | {"content_group"}) and string(entry["why"]), "Whole-answer ballot")
    require(entry.get("content_group") is None or valid_id(entry["content_group"]), "Invalid content group")
    require(entry["rank"] is None or (type(entry["rank"]) is int and entry["rank"] > 0), "Invalid rank")
    require(all(entry[d] is None or (type(entry[d]) is int and 0 <= entry[d] <= 2) for d in DIM), "Invalid ratings")
    require(entry["relation"] in ("valid", "invalid", "missing", "na", "uncertain"), "Relationship")
    require(type(entry["sentences"]) is list and len(entry["sentences"]) == count, "Incomplete sentence ballot")
    if not count:
        require(entry["direct"] == entry["coverage"] == 0 and
                all(entry[d] is None for d in ("order", "reference", "concise")), "Invalid empty answer")
    for s in entry["sentences"]:
        require(set(s) == {"support", "misbound", "overreach", "why"} and string(s["why"])
                and s["support"] in ("full", "partial", "none", "contradicted", "uncertain")
                and type(s["misbound"]) is bool and type(s["overreach"]) is bool, "Invalid sentence ballot")


def second_answer(entry, count, order):
    require(set(entry) == {"answer_id", "targets"}, "Unexpected target ballot fields")
    votes = index(entry["targets"], "target_id", order)
    out = []
    for k, tid in enumerate(order, 1):
        vote = votes[tid]
        require(set(vote) == {"target_id", "groups", "why"} and string(vote["why"]), "Missing target rationale")
        groups = vote["groups"]
        if groups is not None:
            require(type(groups) is list and all(type(g) is list and g and
                    all(type(i) is int and 1 <= i <= count for i in g) and sorted(set(g)) == g for g in groups),
                    "Invalid local group")
            require(not any(set(g) <= set(h) for j, g in enumerate(groups)
                            for l, h in enumerate(groups) if j != l), "Duplicate or non-minimal group")
        if not count:
            require(groups == [], "Empty answers have no group")
        out.append(dict(vote, target_id=f"t{k}"))
    return out


def ballot(batch, path, order=None):
    votes = read_rows(path, expected=batch)
    parsed = {}
    for pid, doc in batch.items():
        require(set(votes[pid]) == {"item_id", "answers"}, "Extra ballot keys")
        a = index(doc["answers"], "answer_id")
        b = index(votes[pid]["answers"], "answer_id", a)
        parsed[pid] = {}
        for aid, entry in b.items():
            n = len(a[aid]["sentences"])
            if order is None:
                first_answer(entry, n)
                parsed[pid][aid] = entry
            else:
                parsed[pid][aid] = second_answer(entry, n, order[pid])
    return parsed


def targets():
    # No targets, scores or attached evidence are needed at the whole-answer stage.
    from scripts import p1_blind, p2_blind, p3_blind
    result = {}
    for mod in (p1_blind, p2_blind, p3_blind):
        raw = mod.GOLD.read_bytes()
        require(sha256(raw).hexdigest() == mod.GOLD_SHA, "Reference digest")
        for b in raw.splitlines():
            row = json.loads(b, object_pairs_hook=unique)
            require([g["id"] for g in row["nuggets"]] == ["n1", "n2", "n3", "n4"], "Target membership")
            h = qhash(row["question"])
            require(h not in result, "Ambiguous question")
            result[h] = [g["text"] for g in row["nuggets"]]
    return result


def stage1(root, batches, check=False, *, commitments=None, arms=None):
    lock = root / "packets.lock"
    if check and commitments is None:
        record = load(lock)
        commitments, arms = record["keys"], record["arms"]
    require(commitments and len(commitments) == len(set(commitments)) == 2
            and all(len(k) == 64 and all(c in "0123456789abcdef" for c in k) for k in commitments),
            "Two distinct precommitted crosswalk hashes required")
    require(arms and len(arms) == len(set(arms)) and all(valid_id(a) for a in arms), "Arm names")
    digests = []
    for side, batch in zip(READERS, batches, strict=True):
        folder = root / "phase1" / side
        write(folder / "instructions.md", (PAPER / "phase1.md").read_bytes(), check)
        for n, doc in enumerate(batch.values(), 1):
            write(folder / f"item-{n:02}.txt", neutral(doc), check)
        require(len(list(folder.iterdir())) == len(batch) + 1, "Stale phase-one attachments")
        digests.append(signature(list(batch.values())))
    seal(lock, dict(packets=digests, keys=commitments, arms=sorted(arms),
                    prompt=signature((PAPER / "phase1.md").read_text())), check)


def stage2(root, batches, first_paths, check=False, source=targets):
    stage1(root, batches, True)
    require(not first_paths[0].samefile(first_paths[1]), "Same reader ballot file")
    first = [ballot(b, path) for b, path in zip(batches, first_paths, strict=True)]
    seal(root / "first.lock", file_hashes(first_paths), check or (root / "first.lock").exists())
    reference = source()
    secret = root / "order.private.json"
    seed = load(secret)["seed"] if check else secrets.token_hex(32)
    orders = []
    for side, batch in zip(READERS, batches, strict=True):
        rng = random.Random(seed + side)
        folder = root / "phase2" / side
        write(folder / "instructions.md", (PAPER / "phase2.md").read_bytes(), check)
        orders.append({})
        files = []
        for n, (pid, doc) in enumerate(batch.items(), 1):
            text = reference[qhash(doc["question"])]
            order = ["t" + format(rng.getrandbits(96), "024x") for _ in text]
            orders[-1][pid] = order
            extra = [dict(target_id=t, text=s) for t, s in zip(order, text, strict=True)]
            rng.shuffle(extra)
            rows = dict(**doc, targets=extra)
            files.append(line(rows))
            payload = neutral(doc).decode() + "\nTargets\n" + "\n".join(
                t["target_id"] + "  " + line(t["text"]) for t in extra) + "\n"
            write(folder / f"item-{n:02}.txt", payload.encode(), check)
        write(folder / "items.jsonl", ("\n".join(files) + "\n").encode(), check)
        require(len(list(folder.iterdir())) == len(batch) + 2, "Stale phase-two attachments")
    seal(secret, dict(seed=seed, orders=orders, targets=signature(reference),
                      prompt=signature((PAPER / "phase2.md").read_text())), check)
    return first, orders




def decode(root, batches, first_paths, second_paths, keys, arms, check=False, source=targets):
    first, order = stage2(root, batches, first_paths, True, source)
    require(len({(p.stat().st_dev, p.stat().st_ino) for p in first_paths + second_paths}) == 4,
            "Four independent votes required")
    second = [ballot(b, path, o) for b, path, o in zip(batches, second_paths, order, strict=True)]
    seal(root / "second.lock", file_hashes(second_paths), check or (root / "second.lock").exists())
    # The crosswalk is consulted for the first time after all four ballots are immutable.
    lock = load(root / "packets.lock")
    require(sorted(arms) == lock["arms"] and file_hashes(keys) == lock["keys"], "Crosswalk commitment mismatch")
    expected = {qhash(d["question"]) for d in batches[0].values()}
    codes = [read_rows(p, "question_sha256", expected) for p in keys]
    result = {q: dict(question_sha256=q, arms={}) for q in sorted(expected)}
    for k, batch in enumerate(batches):
        for pid, doc in batch.items():
            q = qhash(doc["question"])
            by_id = index(doc["answers"], "answer_id")
            require(set(codes[k][q]) == {"question_sha256", "arms"}, "Extra crosswalk fields")
            mapping = codes[k][q]["arms"]
            require(set(mapping) == set(arms) and set(mapping.values()) == set(by_id), "Arm or answer membership")
            for arm, aid in mapping.items():
                a = by_id[aid]
                item = result[q]["arms"].setdefault(arm, dict(visible=visible(a),
                    prose=signature([s["text"] for s in a["sentences"]]), first=[], second=[]))
                require(visible(a) == item["visible"], "Inconsistent crosswalk")
                item["first"].append(first[k][pid][aid])
                item["second"].append(second[k][pid][aid])
    seal(root / "keys.lock", file_hashes(keys), check or (root / "keys.lock").exists())
    return list(result.values())


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("phase1", "phase2", "score"))
    parser.add_argument("--packets", nargs=2, type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--first", nargs=2, type=Path)
    parser.add_argument("--second", nargs=2, type=Path)
    parser.add_argument("--keys", nargs=2, type=Path)
    parser.add_argument("--panel", choices=("S", "M"), default="S")
    parser.add_argument("--key-sha256", nargs=2)
    parser.add_argument("--arms", nargs="+")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    b = packets(args.packets, panel(args.panel))
    require((args.step == "phase1") == bool(args.key_sha256), "Commit hashes only for phase1")
    require(not args.arms or args.panel == "M" and args.step == "phase1", "Custom labels only for M phase1")
    require(args.step != "phase1" or args.panel == "S" or args.arms, "Specify all M labels before review")
    require((args.step != "phase1") == bool(args.first), "Phase-one files only for phase2 and score")
    require((args.step == "score") == bool(args.keys) == bool(args.second), "Keys and phase-two files only for score")
    if args.step == "phase1":
        stage1(args.root, b, args.check, commitments=args.key_sha256, arms=args.arms or S_ARMS)
    elif args.step == "phase2":
        stage2(args.root, b, args.first, args.check)
    else:
        from scripts.p5_metrics import evaluate
        items = decode(args.root, b, args.first, args.second, args.keys,
                       load(args.root / "packets.lock")["arms"], args.check)
        seal(args.root / "metrics.json", evaluate(items), args.check)
    print(args.step, "validated for both readers", len(b[0]), "items each")


if __name__ == "__main__":
    main()
