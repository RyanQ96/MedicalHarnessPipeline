"""Post hoc probe of trial names in questions. No answer, gold or verifier input goes into generation."""
import argparse
import json
from pathlib import Path
import re

from medharness import registry, report_reader
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.study_reader import _ask


_LABEL = r"[A-Z][A-Z0-9]{2,}(?:-[A-Z0-9]+)*(?: \d+)?"
_PAIR = re.compile(r"(?<![\w-])(" + _LABEL + r") (and|versus|vs\.?) (" + _LABEL + r")(?![\w-])")


def variants(question, lines):
    for match in _PAIR.finditer(question):
        names = [match[1], match[3]]
        hits = {name: [i for i, text in lines.items()
                       if re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", text)]
                for name in names}
        if sum(bool(ids) for ids in hits.values()) != 1:
            continue
        named = next(name for name in names if hits[name])
        if not any(registry._CODE.search(lines[i]) for i in hits[named]):
            continue
        start, end = question[:match.start()], question[match.end():]
        yield named, names, {"original": question,
                             "reversed": start + match[3] + " " + match[2] + " " + match[1] + end,
                             "neutral": start + "the two trials" + end}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("arm", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    llm = LLM(**load_config("configs/w10_candidate.toml")["llm"])
    records = []
    for f in sorted((args.arm / "traces").glob("*.json")):
        t = json.loads(f.read_text())
        for event in t["events"]:
            if event["stage"] != "report_read":
                continue
            lines = {i: t["spans"][sid]["text"] for i, sid in enumerate(event["sources"], 1)}
            for named, names, qs in variants(t["question"], lines):
                item = dict(qid=t["qid"], key=event["key"], explicit=named, source_count=len(lines),
                            lines=lines, recorded=[e["candidate"]["text"] for e in t["events"]
                                                  if e["stage"] == "report_check" and e["key"] == event["key"]],
                            probes={})
                for variant, question in qs.items():
                    prompt = json.dumps(dict(question=question, lines=lines), ensure_ascii=False)
                    out, usage, error = _ask(llm, report_reader._READ, prompt, report_reader._SCHEMA, 1600)
                    texts = [v["text"] for v in out.get("findings", [])]
                    item["probes"][variant] = dict(question=question, texts=texts, error=error,
                                                   labels=[n for n in names if any(n in row for row in texts)],
                                                   tokens=sum((usage or {}).get(k, 0) for k in ("prompt", "completion")))
                records.append(item)
                print(item["qid"], named, item["key"], {k: v["labels"] for k, v in item["probes"].items()})
    args.out.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
