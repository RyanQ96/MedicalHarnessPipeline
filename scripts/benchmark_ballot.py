"""Standalone blind reviewer helper for B1 (b122226). Python 3 standard library only.

  python -B benchmark_ballot.py view REQUESTS.jsonl
  python -B benchmark_ballot.py form REQUESTS.jsonl > my.jsonl
  # Fill every null in my.jsonl. Preserve request_id and numbered targets.
  python -B benchmark_ballot.py expand REQUESTS.jsonl my.jsonl > judgments.jsonl

Use exactly one masked batch and phase per room. Read the rubric in 'view'. The
compact form replaces only the output syntax; no decisions are filled in for you.
Use one JSON object per line. Empty lists are explicit none. Never infer absent
information. Return only judgments.jsonl after successful expansion.
"""
import argparse
import hashlib
import json
import re


# SHA-256 of [system message, schema]. No repo, crosswalk or other phase needed.
STAGES = {"7bc40a951efc78241181f5520ae2cff9d76216d89feb55f1256c883cfb43a383": 1,
          "ed4d49505ab2a85821bf26fc70f535f1d25b82b4f61ba880be60961f97608572": 2}
GUIDE = {
    1: """claims: [id, "sentence:first-last", "standalone proposition", duplicate_of, "Y" or "N", ["ref:first-last", ...], "why"]
nonclaims: [sentence, "why no assertion"]   events: [id, "sentence:first-last", "specific contrast", duplicate_of, [claim IDs]]
Each field is a LIST of rows. Use [] explicitly for none. IDs start at 1 in answer order; 0 means not a duplicate.
Word numbers are whitespace-delimited, 1-based and inclusive. Use 2:4-4 for word 4, 2:* for the entire text.
Expand ambiguous windows. Use separate rows for independent assertions even within a single long sentence:
keep each study, arms, outcome, numbers and qualifiers together. Never transfer support across assertions.
Y requires exact evidence windows from that sentence's linked refs. N requires [] and a gap. Inventory events separately.""",
    2: """facts: [target, [["SQM", [claim IDs]], ...], "why"]   conflicts: [target, event ID or 0, "why"]
Keep every target row. SQM explicitly certifies Same study (or inapplicable), all Qualifiers, and Minimality.
Only certify fully entailing groups. Enter [] for no complete group and explain the gap. Never merge unrelated
studies or accept partial compounds. Use only original (duplicate_of=0) IDs. For no explicit event enter 0.""",
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()


def unique(pairs):
    check(len(dict(pairs)) == len(pairs), "duplicate JSON key")
    return dict(pairs)


def read(path):
    rows = {}
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            if line.strip():
                row = json.loads(line, object_pairs_hook=unique)
                rid = row["request_id"]
                check(type(rid) is str and rid not in rows, f"line {i}: bad or repeated request_id")
                rows[rid] = row
    return rows


def batch(path):
    requests, stage, rubric = {}, None, ""
    for rid, row in sorted(read(path).items()):
        check(row.keys() == {"request_id", "messages", "schema"}, "not a masked request")
        system, user = row["messages"]
        check(rid == digest([row["messages"], row["schema"]]), "request checksum mismatch")
        phase = STAGES.get(digest([system, row["schema"]]))
        check(phase and stage in (None, phase) and user["role"] == "user", "mixed or incompatible requests")
        stage, rubric = phase, system["content"]
        data = json.loads(user["content"], object_pairs_hook=unique)
        keys = {"excerpts"} if stage == 1 else {"claims", "events", "facts", "conflicts"}
        check(data.keys() == keys | {"question", "sentences"}, "unexpected payload")
        if stage == 2:
            frozen = {"id", "sentence", "text", "quote", "duplicate_of"}
            allowed = dict(sentences={"sentence", "text"}, claims=frozen, events=frozen | {"claims"},
                           facts={"target", "text"}, conflicts={"target", "text"})
            for key, fields in allowed.items():
                check(all(item.keys() == fields for item in data[key]), "unexpected frozen fields")
        requests[rid] = data
    check(stage, "empty batch")
    return stage, rubric, requests


def tokens(text):
    return list(re.finditer(r"\S+", text))


def window(spec, sources):
    match = re.fullmatch(r"([1-9]\d*):(?:\*|([1-9]\d*)-([1-9]\d*))", spec)
    check(match, f"bad window {spec}")
    key, start, end = match.groups()
    key = int(key)
    check(key in sources, f"unavailable source {key}")
    text = sources[key]
    if start is None:
        return key, text
    words = tokens(text)
    a, b = int(start), int(end)
    check(1 <= a <= b <= len(words), f"out of bounds {spec}")
    quote = text[words[a-1].start():words[b-1].end()]
    check(text.find(quote) == text.rfind(quote), f"ambiguous {spec}; expand window")
    return key, quote


def view(stage, rid, data):
    lines = [f"\n{rid}  {encode(data['question'])}"]
    if stage == 1:
        for s in data["sentences"] + data["excerpts"]:
            label = f"S{s['sentence']} refs={s['refs']}" if "sentence" in s else f"R{s['ref']}"
            lines.append(label + "  " + " ".join(f"{i}:{w.group()}" for i, w in enumerate(tokens(s["text"]), 1)))
    else:
        for key in ("sentences", "claims", "events", "facts", "conflicts"):
            lines.append(key + ":")
            lines.extend(encode(item) for item in data[key])
    return "\n".join(lines)


def form(stage, rid, data):
    if stage == 1:
        return dict(request_id=rid, claims=None, nonclaims=None, events=None)
    return dict(request_id=rid, **{k: [[t["target"], None, None] for t in data[k]] for k in ("facts", "conflicts")})


def text(value):
    check(type(value) is str and value.strip(), "expected nonblank text")
    return value


def array(value):
    check(type(value) is list, "expected list or explicit []")
    return value


def ids(value, allowed):
    check(array(value) and all(type(i) is int and i in allowed for i in value)
          and len(set(value)) == len(value), "bad, duplicate or empty ID list")
    return value


def first(data, ballot):
    sentences = {s["sentence"]: s["text"] for s in data["sentences"]}
    links = {s["sentence"]: s["refs"] for s in data["sentences"]}
    refs = {r["ref"]: r["text"] for r in data["excerpts"]}
    result = dict(claims=[], events=[], nonclaims=[])
    locations = {}
    for kind in ("claims", "events"):
        roots, seen, last = set(), {}, 0
        for n, row in enumerate(array(ballot[kind]), 1):
            i, anchor, meaning, dup, *rest = array(row)
            sid, quote = window(anchor, sentences)
            check(type(i) is int and i == n and sid >= last, f"{kind}: wrong ID or sentence order")
            last = sid
            check(type(dup) is int and (dup == 0 or dup in roots), f"{kind} {i}: invalid duplicate")
            roots.add(dup or i)
            check(seen.setdefault(" ".join(text(meaning).split()), dup or i) == (dup or i), "unmarked repetition")
            item = dict(id=i, sentence=sid, quote=quote, text=meaning, duplicate_of=dup)
            if kind == "claims":
                verdict, windows, reason = rest
                check(verdict in ("Y", "N") and bool(array(windows)) == (verdict == "Y"), "support needs Y + evidence or N + []")
                evidence = []
                for spec in windows:
                    ref, excerpt = window(spec, refs)
                    ev = dict(ref=ref, quote=excerpt)
                    check(ref in links[sid] and ev not in evidence, "unlinked or repeated evidence")
                    evidence.append(ev)
                item.update(supported=verdict == "Y", evidence=evidence, reason=text(reason))
                locations[i] = sid
            else:
                linked, = rest
                item["claims"] = ids(linked, locations)
                check(any(locations[c] == sid for c in linked), "event needs a local claim")
            result[kind].append(item)
    covered = set(locations.values())
    for row in array(ballot["nonclaims"]):
        sid, why = array(row)
        check(type(sid) is int and sid in sentences and sid not in covered, "bad nonclaim sentence")
        covered.add(sid)
        result["nonclaims"].append(dict(sentence=sid, reason=text(why)))
    check(covered == sentences.keys(), f"unclassified sentences {sentences.keys() - covered}")
    return result


def second(data, ballot):
    claims = {c["id"] for c in data["claims"] if not c["duplicate_of"]}
    events = {e["id"] for e in data["events"] if not e["duplicate_of"]}
    result = dict(facts=[], conflicts=[])
    for kind in result:
        for target, row in zip(data[kind], array(ballot[kind]), strict=True):
            tid, decision, reason = array(row)
            check(type(tid) is int and tid == target["target"], "bad or reordered target")
            item = dict(target=tid, reason=text(reason))
            if kind == "facts":
                groups = []
                for entry in array(decision):
                    cert, members = array(entry)
                    check(cert == "SQM", "explicit SQM certification required")
                    current = set(ids(members, claims))
                    check(not any(current <= set(g["claims"]) or current >= set(g["claims"]) for g in groups),
                          "redundant group")
                    groups.append(dict(claims=members, same_study=True, all_qualifiers=True, minimal=True))
                item["groups"] = groups
            else:
                check(type(decision) is int and (decision == 0 or decision in events), "invalid or reused event")
                events.discard(decision)
                item["event"] = decision
            result[kind].append(item)
    return result


def expand(stage, requests, ballots):
    check(requests.keys() == ballots.keys(), "missing or foreign request_id")
    rows = []
    for rid, data in requests.items():
        try:
            ballot = ballots[rid]
            check(ballot.keys() == form(stage, rid, data).keys(), "missing or extra ballot fields")
            judgment = (first if stage == 1 else second)(data, ballot)
            rows.append(encode(dict(request_id=rid, judgment=judgment)))
        except (TypeError, ValueError, KeyError) as exc:
            raise ValueError(f"{rid}: {exc}") from exc
    return "\n".join(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=("view", "form", "expand"))
    p.add_argument("requests")
    p.add_argument("ballots", nargs="?")
    args = p.parse_args()
    try:
        check(bool(args.ballots) == (args.action == "expand"), "only expand takes a ballot file")
        stage, rubric, requests = batch(args.requests)
        if args.action == "expand":
            print(expand(stage, requests, read(args.ballots)))  # validate whole batch before stdout
        elif args.action == "form":
            for rid, data in requests.items():
                print(encode(form(stage, rid, data)))
        else:
            print(rubric, "\n\nCOMPACT BALLOT FORMAT:\n" + GUIDE[stage])
            for rid, data in requests.items():
                print(view(stage, rid, data))
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
