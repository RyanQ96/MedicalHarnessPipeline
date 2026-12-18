"""Build two network-free documents. The review document never contains the key."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def must(ok, reason):
    if not ok:
        raise ValueError(reason)


def render(check):
    data = json.loads((HERE / "pilot.json").read_text())
    rules = json.loads((HERE / "rubric.json").read_text())
    cases = data["cases"]
    must(
        data["snapshot"]
        == sha256((HERE.parent / "dashboard/src/w11.json").read_bytes()).hexdigest(),
        "Study changed",
    )
    items = [c["item"] for c in cases]
    must(
        Counter(x["task"] for x in items)
        == dict(gate=8, support=8, coverage=8, scope=6),
        "Wrong sample",
    )
    must(len({x["id"] for x in items}) == 30, "Duplicate items")
    for i, c in enumerate(cases):
        x, key = c["item"], c["key"]
        task = x["task"]
        must((i < 16) == (task in ("gate", "support")), "Blind items must come first")
        fields = {"id", "task", "text"} | (
            {"sentences", "question"} if task == "coverage" else {"excerpts"}
        )
        if task == "scope":
            fields |= {"report", "question"}
            must(
                set(x["report"]) == {"pmid", "title", "year"} and key["label"] is None,
                "Invalid scope record",
            )
        else:
            must(key["label"] in rules[task]["labels"], "Invalid decision")
        if task == "coverage":
            must(
                all(set(s) == {"text", "excerpts"} for s in x["sentences"]),
                "Unexpected coverage metadata",
            )
        must(set(x) == fields and x["text"], "Unexpected reviewer fields")
    sha = sha256(json.dumps([items, rules], sort_keys=True).encode()).hexdigest()
    for mode in ["review", "compare"]:
        packet = dict(items=items, rules=rules, batch=sha)
        if mode == "compare":
            packet["keys"] = [c["key"] for c in cases]
        html = (
            (HERE / "shell.html")
            .read_text()
            .replace("@@CSS@@", (HERE / "style.css").read_text())
            .replace("@@JS@@", (HERE / "app.js").read_text())
            .replace(
                "@@DATA@@",
                json.dumps(packet, ensure_ascii=False).replace("<", "\\u003c"),
            )
        )
        if mode == "review":
            must(
                not any(
                    s in html
                    for s in (
                        "W11_EXT_",
                        '"keys":',
                        '"reason":',
                        '"trace":',
                        '"label":',
                    )
                ),
                "Key leak",
            )
        path = HERE / (mode + ".html")
        if check:
            must(path.read_text() == html, "Stale " + path.name)
        else:
            path.write_text(html)
    print("Verified separate offline forms, 30 items, batch", sha[:12])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    render(parser.parse_args().check)
