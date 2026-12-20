"""P4a, single descriptive flag per sentence. No learned components or evaluation inputs."""
from hashlib import sha256
import json
from pathlib import Path
import re

WORD = re.compile(r"\d+(?:[.,]\d+)?%?|[^\W\d_]+", re.UNICODE)
STOP = frozenset("""
a an the and or but in on to at of for by from with as between against than into up after before
was were are be being had have has did does do not no it its their them that these those this there
each both same compared compare comparing how what which where when whether who why give report
reported result results trial trials study studies group groups patients treatment primary arm arms
versus relative effect effects outcome outcomes observed difference differences also among respectively
include including specify identify about describe over under between more less during while through
""".split())
EXTEND = re.compile(
    r"\s*(?:(?:of|at|above|below|under|over|greater than|more than|less than|at least|at most)\s+)?"
    r"(?:[<>≤≥]=?\s*)?\d+(?:\.\d+)?(?:%|\s*(?:years?|months?|weeks?|days?|hours?|mg|kg|ml)\b)"
    r"(?:\s+or\s+(?:less|more|greater|older|younger|lower|higher))?", re.I)


def tokens(text):
    return [(m.group().casefold(), m.start(), m.end()) for m in WORD.finditer(text)]


def phrases(text):
    words = tokens(text)
    for i, (first, start, _) in enumerate(words):
        if first in STOP:
            continue
        for j in range(i, min(i + 8, len(words))):
            word, pos, end = words[j]
            if j > i and re.search(r"[^\s\-–‑/]", text[words[j-1][2]:pos]):
                break
            if word not in STOP:
                yield tuple(t[0] for t in words[i:j+1]), start, end


def decide(question, sentence, single, evidence, proposals):
    broad = single and len(evidence) >= 2
    if not single:
        return dict(broad=broad, hit=None)
    already = {w for w, _, _ in tokens(sentence)}
    requests = {}
    for words, start, end in phrases(question):
        requests.setdefault(words, (start, end))
    mentioned = {words for text in proposals for words, _, _ in phrases(text)}
    choices = []
    for sid, line in evidence.items():
        for words, start, end in phrases(line):
            if words not in requests:
                continue
            content = {w for w in words if w.isalpha() and w not in STOP and len(w) >= 3}
            absent = content - already
            if not absent:
                continue
            assisted = words in mentioned
            if len(content) < 2 and not (assisted and max(map(len, absent)) >= 6):
                continue
            # Preserve directly adjacent numeric bounds as part of the evidence.
            bound = EXTEND.match(line, end)
            if bound:
                end = bound.end()
            span = line[start:end]
            if span.casefold() in sentence.casefold():
                continue
            a, b = requests[words]
            hit = dict(span=span, start=start, end=end, sid=sid, query=question[a:b],
                       question_start=a, question_end=b, proposal_overlap=assisted)
            # The sentence and the excerpt supply the signal. IDs break only
            # duplicate text ties after the exact same phrase and line match.
            rank = (-int(assisted), -len(absent), -len(content), -len(words), span.casefold(),
                    line, start, sid)
            choices.append((rank, hit))
    return dict(broad=broad, hit=min(choices, key=lambda item: item[0])[1] if choices else None)


def run():
    root = Path("data/p4a")
    raw = (root / "inputs.json").read_bytes()
    expected = {p: d for d, p in (s.split() for s in Path("docs/results/p4a/freeze.sha256").read_text().splitlines())}
    if sha256(raw).hexdigest() != expected["data/p4a/inputs.json"]:
        raise ValueError("Input mismatch")
    parsed = json.loads(raw)
    output = {}
    for tag, item in parsed.items():
        row = decide(**item)
        reversed_item = dict(item, evidence=dict(reversed(list(item["evidence"].items()))),
                             proposals=item["proposals"][::-1])
        if row != decide(**reversed_item):
            raise ValueError("Unstable flag")
        hit = row["hit"]
        if hit and (item["evidence"][hit["sid"]][hit["start"]:hit["end"]] != hit["span"]
                    or item["question"][hit["question_start"]:hit["question_end"]] != hit["query"]):
            raise ValueError("Span error")
        output[tag] = row
    payload = json.dumps(output, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    dest = root / "predictions.json"
    if dest.exists():
        if dest.read_bytes() != payload:
            raise ValueError("Changed predictions")
    else:
        with dest.open("xb") as sink:
            sink.write(payload)
    print(sha256(payload).hexdigest())


if __name__ == "__main__":
    run()
