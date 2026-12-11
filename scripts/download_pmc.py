#!/usr/bin/env python3
"""Fetch JATS XML + metadata JSON for the challenge PMCIDs from the PMC Article Datasets on AWS.

Version choice: the latest version listed in the S3 inventory (all versions are recorded).
Integrity: XML md5 is checked against the md5 carried in the metadata JSON's xml_url.
"""
import argparse
import concurrent.futures as cf
import csv
import gzip
import hashlib
import io
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

S3 = "https://pmc-oa-opendata.s3.amazonaws.com/"
INV = "inventory-reports/pmc-oa-opendata/metadata/"
LOCK = threading.Lock()


def get(url, retries=5):
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            err = e
        except Exception as e:
            err = e
        time.sleep(min(30, 2 ** attempt))
    raise RuntimeError(f"{url}: {err}")


def inventory(out, date):
    """pmcid -> sorted list of versions, from the S3 inventory snapshot."""
    cache = out / f"inventory_{date}.json"
    if cache.exists():
        return {k: v for k, v in json.loads(cache.read_text()).items()}
    manifest = json.loads(get(f"{S3}{INV}{date}/manifest.json"))
    versions = {}
    for f in manifest["files"]:
        blob = get(S3 + f["key"])
        if hashlib.md5(blob).hexdigest() != f["MD5checksum"]:
            raise IOError(f"inventory md5 mismatch {f['key']}")
        for row in csv.reader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(blob)), "utf-8")):
            m = re.fullmatch(r"metadata/(PMC\d+)\.(\d+)\.json", urllib.parse.unquote(row[1]))
            if m:
                versions.setdefault(m[1], []).append(int(m[2]))
    versions = {k: sorted(v) for k, v in versions.items()}
    cache.write_text(json.dumps(versions))
    return versions


def fetch(pmcid, versions, out, manifest):
    rec = dict(pmcid=pmcid, versions_available=versions)
    if not versions:
        rec["status"] = "missing_in_inventory"
    else:
        v = versions[-1]
        key = f"{pmcid}.{v}"
        dest = out / "xml" / pmcid[-3:] / f"{key}.xml"
        meta = json.loads(get(f"{S3}metadata/{key}.json"))
        md5 = urllib.parse.parse_qs(urllib.parse.urlparse(meta["xml_url"]).query).get("md5", [None])[0]
        blob = get(f"{S3}{key}/{key}.xml")
        if md5 and hashlib.md5(blob).hexdigest() != md5:
            raise IOError(f"{key} xml md5 mismatch")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".part")
        tmp.write_bytes(blob)
        tmp.replace(dest)
        rec.update(status="ok", version=v, path=str(dest.relative_to(out)), xml_bytes=len(blob), xml_md5=md5,
                   **{k: meta.get(k) for k in ("pmid", "doi", "license_code", "is_pmc_openaccess",
                                               "is_manuscript", "is_retracted", "is_historical_ocr")})
    with LOCK, open(manifest, "a") as m:
        m.write(json.dumps(rec) + "\n")
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pmcids", default="data/raw/Challenge_PMCIDs.txt")
    ap.add_argument("--out", default="data/raw/pmc")
    ap.add_argument("--inventory-date", default="2026-12-10T01-00Z")
    ap.add_argument("--workers", type=int, default=96)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    wanted = [l.strip() for l in open(a.pmcids) if l.strip()]
    versions = inventory(out, a.inventory_date)
    manifest = out / "manifest.jsonl"
    done = set()
    if manifest.exists():
        for line in manifest.read_text().splitlines():
            try:
                done.add(json.loads(line)["pmcid"])
            except (ValueError, KeyError):
                continue
    todo = [p for p in wanted if p not in done][: a.limit or None]
    print(f"{len(wanted)} wanted, {len(versions)} in inventory, {len(done)} done, {len(todo)} to fetch", flush=True)
    failed, t0 = 0, time.time()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(fetch, p, versions.get(p, []), out, manifest): p for p in todo}
        for i, fut in enumerate(cf.as_completed(futs), 1):
            try:
                fut.result()
            except Exception as e:  # recorded and retried on the next invocation
                failed += 1
                print(f"FAILED {futs[fut]}: {e}", flush=True)
            if i % 5000 == 0:
                print(f"[{i}/{len(todo)}] {time.time()-t0:.0f}s failed={failed}", flush=True)
    print(f"done: {len(todo)-failed} recorded, {failed} failed (rerun to retry)", flush=True)


if __name__ == "__main__":
    main()
