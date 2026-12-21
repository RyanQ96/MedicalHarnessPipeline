"""Self-contained D1 ballot formatter. Run python3 -B ballot.py view, then fill my.json, then seal."""

import hashlib, json, sys, re, os
from pathlib import Path


def check(x, msg):
    if not x:
        raise ValueError(msg)


def unique(pairs):
    check(len(dict(pairs)) == len(pairs), "duplicate field")
    return dict(pairs)


def encode(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(x):
    return hashlib.sha256(x).hexdigest()


def validate(v, s):
    k = s["type"]
    check(
        type(v) is {"object": dict, "string": str, "integer": int, "boolean": bool, "array": list}[k],
        str(v)[:100] + " expected " + k,
    )
    if k == "object":
        check(v.keys() == s["properties"].keys(), "invalid keys")
        for key, t in s["properties"].items():
            validate(v[key], t)
    if k == "array":
        for x in v:
            validate(x, s["items"])
    if k == "string":
        check(v.strip(), "empty string")


GUIDE = {
    "units": "[claims,events,nonclaims,flags]. claim=[sentence,exact unique focus string,standalone text,duplicate_of]. event=[sentence,exact unique contrast quote,specific meaning,duplicate_of,[claim IDs]]. nonclaim=[sentence,reason]. IDs implicit by row ORDER, starting at 1. Keep disjoint foci; no shorthand numbers for sentence quotes.",
    "support": '[claims,flags]. One row per occurrence, in order: [duplicate_of, true/false, [[ref,exact excerpt quote],...], [[ref,exact identity label string],...], reason]. You may use "*" for the entire linked excerpt IF actually needed. No labels for negative decisions. Answer duplicate_of must be 0 or earliest equivalent answer claim ID, not evidence ID.',
    "precision": "[claims,flags]. One row for EACH canonical claim, in order: [claim ID, [[reference position,...],...], reason]. [] for no proof. No support or recall decision.",
    "recall": '[facts,conflicts,flags]. Each fact row=[target,[["SQM",[canonical claim IDs]],...],reason]; [] for no proof. SQM explicitly certifies same or correctly bound studies, all qualifiers, minimal proof. Each conflict row=[target,event ID or 0,reason]. Keep every target row and original order.',
}


def convert(task, request, a):
    data = json.loads(request["messages"][1]["content"])
    s = {x["sentence"]: x for x in data["sentences"]}

    def anchor(j, row):
        num, quote, text, dup = row[:4]
        check(
            0 <= dup < j
            and s[num]["text"].find(quote) >= 0
            and s[num]["text"].find(quote) == s[num]["text"].rfind(quote),
            "bad location " + quote,
        )
        return dict(id=j, sentence=num, quote=quote, text=text, duplicate_of=dup)

    def seq(rows, key, ids):
        check([r[key] for r in rows] == list(ids), "ID coverage")

    def groups(options, allowed):
        seen = []
        for g in options:
            check(
                g
                and set(g) <= allowed
                and len(g) == len(set(g))
                and not any(z <= set(g) or set(g) <= z for z in seen),
                "invalid proof",
            )
            seen.append(set(g))

    if task == "units":
        claims, events, nc, flags = a
        cs = [anchor(i, r) for i, r in enumerate(claims, 1)]
        es = [dict(anchor(i, r), claims=r[4]) for i, r in enumerate(events, 1)]
        used = set()
        roots = set()
        prev = 0
        end = 0
        anchor_text = {}
        for c in cs:
            sid = c["sentence"]
            used.add(sid)
            idx = s[sid]["text"].index(c["quote"])
            check(sid > prev or (sid == prev and idx >= end), "overlap/order")
            prev = sid
            end = idx + len(c["quote"])
            check(not c["duplicate_of"] or c["duplicate_of"] in roots, "duplicate must name canonical")
            if not c["duplicate_of"]:
                roots.add(c["id"])
            root = c["duplicate_of"] or c["id"]
            check(
                anchor_text.setdefault(" ".join(c["text"].split()), root) == root,
                "inconsistent repeated text",
            )
        check(
            used | {r[0] for r in nc} == s.keys() and len(used) + len(nc) == len(s), "sentence coverage"
        )
        for e in es:
            check(
                e["claims"]
                and all(1 <= k <= len(cs) for k in e["claims"])
                and any(cs[k - 1]["sentence"] == e["sentence"] for k in e["claims"]),
                "event location",
            )
        v = dict(
            claims=cs, events=es, nonclaims=[dict(sentence=i, reason=r) for i, r in nc], flags=flags
        )
    elif task == "support":
        rows, flags = a
        cs = []
        ex = {x["ref"]: x["text"] for x in data["excerpts"]}
        bib = {x["ref"]: (x["title"], str(x["year"] or "")) for x in data["bibliography"]}
        for c, (dup, yes, quotes, labels, why) in zip(data["claims"], rows, strict=True):
            check(
                0 <= dup < c["id"] and yes == bool(quotes) and (yes or not labels),
                "unsupported or dup error",
            )
            for k, q in quotes:
                check(k in s[c["sentence"]]["refs"] and (q == "*" or q in ex[k]), "bad source: " + q)
            for k, q in labels:
                check(k in {i for i, _ in quotes} and any(q in src for src in bib[k]), "bad label")
            cs.append(
                dict(
                    claim=c["id"],
                    duplicate_of=dup,
                    supported=yes,
                    evidence=[dict(ref=k, quote=ex[k] if q == "*" else q) for k, q in quotes],
                    labels=[dict(ref=k, quote=q) for k, q in labels],
                    reason=why,
                )
            )
        v = dict(claims=cs, flags=flags)
    else:
        ids = [c["id"] for c in data["claims"] if not c["duplicate_of"]]
        targets = [f["target"] for f in data["facts"]]
        if task == "precision":
            rows, flags = a
            cs = [dict(claim=i, groups=g, reason=r) for i, g, r in rows]
            seq(cs, "claim", ids)
            for c in cs:
                groups(c["groups"], set(targets))
            v = dict(claims=cs, flags=flags)
        else:
            rows, ev, flags = a
            fs = []
            for i, gs, r in rows:
                check(all(tag == "SQM" for tag, _ in gs), "uncertified proof")
                groups([g for _, g in gs], set(ids))
                fs.append(
                    dict(
                        target=i,
                        groups=[
                            dict(claims=g, same_study=True, minimal=True, all_qualifiers=True)
                            for _, g in gs
                        ],
                        reason=r,
                    )
                )
            es = [dict(target=i, event=e, reason=r) for i, e, r in ev]
            seq(fs, "target", targets)
            seq(es, "target", [x["target"] for x in data["conflicts"]])
            used = [x["event"] for x in es if x["event"]]
            check(
                len(used) == len(set(used))
                and set(used) <= {x["id"] for x in data["events"] if not x["duplicate_of"]},
                "invalid event id",
            )
            v = dict(facts=fs, conflicts=es, flags=flags)
    validate(v, request["schema"])
    return dict(request_id=request["request_id"], judgment=v)


def expand(task, requests, raw):
    arr = json.loads(raw, object_pairs_hook=unique)
    check(type(arr) is list and len(requests) == len(arr), "one array of votes in item order")
    return "".join(
        encode(convert(task, q, x)) + "\n" for q, x in zip(requests, arr, strict=True)
    ).encode()


def main():
    os.umask(0o077)
    task = Path("task.txt").read_text().strip()
    requests = [json.loads(x) for x in Path("requests.jsonl").read_text().splitlines()]
    if sys.argv[1] == "view":
        print(requests[0]["messages"][0]["content"])
        print(
            "Write my.json as one outer JSON array; one entry PER ITEM in numbered order. Within each entry:",
            GUIDE[task],
        )
        print("Lists always explicit. flags is a list of strings; [] if none. No missing rows.")
        for i, q in enumerate(requests, 1):
            print("ITEM", i, q["messages"][1]["content"])
        return
    check(sys.argv[1] == "seal", "expected view or seal")
    raw = Path("my.json").read_bytes()
    out = expand(task, requests, raw)
    with Path("judgments.jsonl").open("xb") as f:
        f.write(out)
    print("OK", len(requests), digest(raw), digest(out))


if __name__ == "__main__":
    main()
