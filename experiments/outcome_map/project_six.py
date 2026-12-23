"""Forward projection only. No completion, scoring or use of any other data."""
import json
import os
from pathlib import Path

from outcome_bridge import prepare


SOURCE = Path("/tmp/morning-1223-97478af1/proxy/cases.json")
OUTPUT = Path(__file__).resolve().with_name("projection")


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "duplicate input key")
    return d


def reconstruct(packet, index):
    """SIDs are invented for this exercise. The original proxy keys are retained separately."""
    cards, sources, sid_for = [], {}, {}
    for card in packet["cards"]:
        report = card["report"]
        path = []
        for key, text in card["lines"].items():
            prefix, sep, suffix = key.partition("#")
            require(sep and suffix and prefix == report, "inconsistent proxy line owner")
            sid = sid_for.setdefault(key, f"P{index:02}S{len(sid_for)+1:03}")
            row = dict(record_id=report, title=card["publication"]["title"],
                       year=card["publication"]["year"], view=None,
                       section="title" if suffix == "t" else None, text=text)
            require(sources.setdefault(sid, row) == row, "conflicting proxy line content")
            path.append(sid)
        cards.append(dict(id=card["id"], text=card["statement"], source_ids=path))
    draft = dict(sentences=packet["draft"])
    require({k for s in packet["draft"] for k in s["uses"]} == {c["id"] for c in cards},
            "expected active-only packet")
    payload = dict(question=packet["question"], cards=cards, sources=sources)
    return dict(synthetic_sid_to_proxy_line={s: k for k, s in sid_for.items()},
                payload=payload, draft=draft)


def check_projection(packet, restored, user):
    """Invert the ID remap and compare all displayed fields in order."""
    case, = json.loads(user)["cases"]
    require(case["question"] == packet["question"] and case["draft"] == packet["draft"],
            "question or draft changed")
    keys = restored["synthetic_sid_to_proxy_line"]
    for shown in case["cards"]:
        shown["lines"] = {keys[s]: v for s, v in shown["lines"].items()}
    expected = [dict(c, lines={k: t for k, t in c["lines"].items() if not k.endswith("#t")})
                for c in packet["cards"]]
    require(compact(expected) == compact(case["cards"]), "unexpected evidence change")
    for original, p1 in zip(packet["cards"], restored["payload"]["cards"]):
        require([keys[s] for s in p1["source_ids"]] == list(original["lines"]),
                "path order changed")


def main():
    os.umask(0o077)
    packets = json.loads(SOURCE.read_text(encoding="utf-8"), object_pairs_hook=unique)
    require(len(packets) == 6 and sum(len(c["cards"]) for c in packets) == 31,
            "unexpected packet scope")
    files, dictionaries = {}, []
    table = ["case\tcards\tunique_sources\tuser_B\tschema_B\tmap_system_B\t"
             "witness_system_B\tmap_total_B\twitness_total_B\tdelta_B"]
    for i, packet in enumerate(packets, 1):
        rec = reconstruct(packet, i)
        dictionaries.append(rec)
        base, extra = [prepare(rec["payload"], rec["draft"], variant=v)
                       for v in ("map", "witness")]
        schema = compact(base.schema)
        require(base.user == extra.user and schema == compact(extra.schema),
                "variant inputs differ")
        require(extra.system.startswith(base.system) and extra.system != base.system, "unexpected system delta")
        check_projection(packet, rec, base.user)
        files[f"{i:02}.user.json"] = base.user
        files[f"{i:02}.schema.json"] = schema
        for name, req in [("map", base), ("witness", extra)]:
            require(files.setdefault(name + ".system.txt", req.system) == req.system,
                    "case-specific instructions")
        u, s, a, b = [len(v.encode("utf-8")) for v in (base.user, schema, base.system, extra.system)]
        counts = [i, len(packet["cards"]), len(rec["payload"]["sources"]),
                  u, s, a, b, u+s+a, u+s+b, b-a]
        table.append("\t".join(map(str, counts)))

    files["reconstructed.json"] = json.dumps(dictionaries, indent=2, ensure_ascii=False) + "\n"
    files["costs.tsv"] = "\n".join(table) + "\n"
    OUTPUT.mkdir(mode=0o700, exist_ok=True)
    for name, text in files.items():
        (OUTPUT / name).write_bytes(text.encode("utf-8"))
    print(files["costs.tsv"], end="")


if __name__ == "__main__":
    main()
