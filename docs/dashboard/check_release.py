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
    # Keep the W17 and W18 forms intact alongside the optional W19 review.
    for review in sorted({active, 17, 18}):
        run("-m", f"scripts.w{review}_review", "--check")

    html = (DOCS / "dashboard/index.html").read_text()
    fields = json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])
    if str(week) not in fields["rounds"] or str(week) not in fields["books"]:
        raise SystemExit(f"Missing {marker} in the dashboard")
    for number, cohort in fields["rounds"].items():
        if cohort.get("kind") != "component":
            continue
        library = [q for q in fields["library"] if q["cohort"] == f"W{number}"]
        if (
            not all(q.get("component") and not q["control"] for q in library)
            or [q["id"] for q in library] != [r["qid"] for r in cohort["rows"]]
            or any(q["total"] != 1 + len(cohort["arms"]) for q in library)
        ):
            raise SystemExit(
                f"W{number} component study missing from its own library section"
            )
    if week == 19 and (
        active != 19
        or any(
            fields["rounds"].get(k, {}).get("kind") != "component"
            or k not in fields["books"]
            for k in ("19", "19B")
        )
    ):
        raise SystemExit("W19 needs both verification panels and the W19 citation packet")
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
