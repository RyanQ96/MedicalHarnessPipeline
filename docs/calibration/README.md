# Independent medical evidence review · W11 pilot

Use **Download raw file** on each HTML file and open it locally. The files contain no remote scripts, tracking or network submission. No Pages, server, authentication or GitHub account is needed to use a downloaded form.

1. **Coordinator:** send only [review.html](review.html) as a file. The private repo, [comparison page](compare.html), source packet and main dashboard include system decisions; none should be given to a blinded reviewer. An external reviewer does not need repository access.
2. **Reviewer:** label items, add optional issue tags, comments and suggested corrections. The first 16 concern the source alone. The next 14 provide the question. Export JSONL before closing, and import it to resume. Return the file privately through the agreed channel. Do not use identifiable information.
3. **Coordinator:** open [compare.html](compare.html), load one returned JSONL file at a time and inspect the disagreements. Keep reviewer identities and returns outside Git; do not post them in Issues. A batch hash checks the packet version, not reviewer identity. Keep a separate, access-controlled record of who supplied each file.

This is a targeted sample from the retired W11 synthetic clinical questions. The eight gate decisions include rule checks and model verdicts. Eight support items use the original Qwen sentence screen. Eight targets compare a single answer to the two-reader consensus. The six scope annotations include publication metadata but have no W11 comparator. Pending and Unsure are separate from negative answers. No single accuracy estimate is implied. This is an offline presentation order, not an enforced two-stage blind: the question-based items are inside the same file. For a formal study, release separate packets and pre-register a fresh sample.

## Maintenance

From the repository root, run `python3 docs/calibration/build.py` and then `python3 docs/calibration/build.py --check`. The tracked `pilot.json` is a private, frozen source with answer keys. Do not replace it with reviewer submissions. Reproduce it only if the original W11 archives are available: `.venv/bin/python -B docs/calibration/extract.py data/w11 --check` needs the project environment and `zstd`. It reads selected D traces without unpacking the archive, verifies their SHA-256 digests and checks answer and support input identities. No inference is performed.
