"""Verify the English dashboard and current blind packet together, without publishing."""

import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"


def run(*command):
    subprocess.run([sys.executable, *command], cwd=ROOT, check=True)


def main():
    reports = {}
    for path in (DOCS / "results").glob("*-w*.md"):
        match = re.fullmatch(r"\d{4}-\d{2}-\d{2}-w(\d+)\.md", path.name)
        if match:
            reports[int(match[1])] = path
    week = max(reports)
    marker = f"W{week}"
    hub = (DOCS / "calibration/README.md").read_text()
    packet = re.search(r"/w(\d+)_review/review.html", hub)
    if f"Current round · {marker}**" not in hub or not packet:
        raise SystemExit(
            f"Review the current expert intake for {marker} before release"
        )
    run("docs/dashboard/build.py", "--refresh-books", "--check")
    run("docs/dashboard/github_view.py", "--check")
    run("docs/dashboard/catalog.py", "--check")
    active = int(packet.group(1))
    run("-m", f"scripts.w{active}_review", "--check")

    html = (DOCS / "dashboard/index.html").read_text()
    fields = json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])
    if str(week) not in fields["rounds"] or str(week) not in fields["books"]:
        raise SystemExit(f"Missing {marker} in the dashboard")
    if reports[week].name not in (DOCS / "README.md").read_text():
        raise SystemExit("Missing report link in the GitHub reading view")
    for path in (
        ROOT / "README.md",
        DOCS / "README.md",
        DOCS / "calibration/README.md",
        DOCS / "dashboard/README.md",
        DOCS / f"w{active}_feedback.md",
    ):
        for link in re.findall(r"\]\(([^)]+)\)", path.read_text()):
            target = link.split("#", 1)[0]
            if target and "://" not in target and not (path.parent / target).exists():
                raise SystemExit(f"Broken relative link in {path.name} to {link}")
    print(f"{marker} report, HTML, blind form and relative links agree.")


if __name__ == "__main__":
    main()
