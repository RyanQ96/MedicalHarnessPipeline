"""Embed self-contained, read-only versions of the experiment notebooks."""

from base64 import b64decode, b64encode
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

REPO = Path(__file__).resolve().parents[2]


def checked(raw, week):
    if not all(
        marker in raw for marker in (f"W{week}".encode(), b"<script>", b"</body>")
    ):
        raise ValueError(f"Incomplete notebook W{week}")
    if re.search(
        rb"/home/|/tmp/|127\.0\.0\.1|file:///|<script src=|internalmeta\.com", raw
    ):
        raise ValueError(f"Unexpected local dependency W{week}")
    return sha256(raw).hexdigest()


def verify(books, weeks):
    if books.keys() != weeks.keys():
        raise ValueError("Refresh the embedded study notebooks")
    for week, row in books.items():
        raw = gzip.decompress(b64decode(row["data"], validate=True))
        if checked(raw, week) != row["sha256"]:
            raise ValueError(f"Corrupt W{week} notebook")


def rebuild():
    # The policy modules imported by the original builders require the project venv.
    if Path.cwd().resolve() != REPO:
        raise ValueError("Run --refresh-books from the repository root")
    sys.path.insert(0, str(REPO))
    from docs.dashboard import drafts, verification
    from scripts import w12_page, w13_page, w14_page, w15_page, w16_page, w17_page

    def read(w, stem):
        return json.loads((REPO / f"docs/results/w{w}/{stem}.json").read_bytes())

    report = read(14, "w14")
    removed = read(14, "removed")
    for question in report["questions"]:
        for arm, panel in question["arms"].items():
            panel["removed"] = removed[question["id"]][arm]
    pages = {
        "12": w12_page.render(read(12, "w12"), read(12, "summary"), read(12, "notes")),
        "13": w13_page.render(read(13, "w13"), read(13, "notes")),
        "14": w14_page.render(report, read(14, "notes")),
        "15": w15_page.build(),
        "16": w16_page.build(),
        "17": w17_page.build(),
        "18": drafts.notebook(),
        **{panel: verification.notebook(panel) for panel in verification.PANELS},
    }
    books = {}
    for week, page in pages.items():
        raw = page.encode("utf8")
        books[week] = {
            "sha256": checked(raw, week),
            "data": b64encode(gzip.compress(raw, compresslevel=6, mtime=0)).decode(),
        }
    return books
