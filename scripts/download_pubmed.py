#!/usr/bin/env python3
"""Mirror the SPARK PubMed snapshot: resumable, md5-verified, SHA-256 manifest (stdlib only)."""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://ftp.ncbi.nlm.nih.gov/pubmed/.pubmed-spark/"
LOCK = threading.Lock()


def get(url, headers=None):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=120)


def digest(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(name, out, base, manifest, retries=6):
    expected = get(base + name + ".md5").read().decode().split("=")[-1].strip()
    part, final = out / (name + ".part"), out / name
    err = None
    for attempt in range(retries):
        try:
            have = part.stat().st_size if part.exists() else 0
            try:
                with get(base + name, {"Range": f"bytes={have}-"} if have else None) as r, \
                        open(part, "ab" if have and r.status == 206 else "wb") as f:
                    while chunk := r.read(1 << 20):
                        f.write(chunk)
            except urllib.error.HTTPError as e:
                if e.code != 416:  # 416: .part already complete
                    raise
            md5 = digest(part, "md5")
            if md5 != expected:
                part.unlink()
                raise IOError(f"md5 {md5} != {expected}")
            os.replace(part, final)
            rec = dict(name=name, bytes=final.stat().st_size, md5=md5, sha256=digest(final, "sha256"),
                       source=base + name, fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            with LOCK, open(manifest, "a") as m:
                m.write(json.dumps(rec) + "\n")
            return rec
        except Exception as e:  # network blips: back off and resume from .part
            err = e
            time.sleep(min(60, 2 ** attempt))
    raise RuntimeError(f"{name}: {err}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="data/raw/pubmed")
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0, help="only the first N shards (smoke test)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / "manifest.jsonl"
    names = sorted(set(re.findall(r'href="(pubmed\d+n\d+\.xml\.gz)"', get(a.base).read().decode())))
    (out / "listing.txt").write_text("\n".join(names) + "\n")
    done = set()
    if manifest.exists():
        for line in manifest.read_text().splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if (out / rec["name"]).exists() and (out / rec["name"]).stat().st_size == rec["bytes"]:
                done.add(rec["name"])
    todo = [n for n in names if n not in done][: a.limit or None]
    print(f"{len(names)} shards listed, {len(done)} verified, {len(todo)} to fetch", flush=True)
    failed, t0 = [], time.time()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(fetch, n, out, a.base, manifest): n for n in todo}
        for i, fut in enumerate(cf.as_completed(futs), 1):
            try:
                rec = fut.result()
                print(f"[{i}/{len(todo)}] {rec['name']} {rec['bytes']/1e6:.1f}MB ok ({time.time()-t0:.0f}s)", flush=True)
            except Exception as e:
                failed.append(futs[fut])
                print(f"[{i}/{len(todo)}] FAILED {e}", flush=True)
    print(f"done: {len(todo)-len(failed)} fetched, {len(failed)} failed {failed}", flush=True)
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
