#!/usr/bin/env python3
"""Verify the P054 RC3 freeze: zip contents and artifacts vs manifest hashes.

Usage: python3 release/verify_manifest.py [repo_root]
Exit 0 = every hash matches; exit 1 = mismatch (tamper/corruption).
"""
import hashlib, json, sys, zipfile
from pathlib import Path

root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
rel = root / "release"
manifest = json.loads((rel / "RELEASE_MANIFEST.json").read_text())
failures = []

def sha(b): return hashlib.sha256(b).hexdigest()

expected = {f["path"]: f for f in manifest["files"]}
with zipfile.ZipFile(rel / "source-release.zip") as z:
    names = z.namelist()
    if sorted(names) != sorted(expected):
        failures.append("zip file list != manifest file list")
    for name in names:
        data = z.read(name)
        exp = expected.get(name)
        if exp is None:
            failures.append(f"{name}: in zip but not in manifest")
        elif len(data) != exp["bytes"] or sha(data) != exp["sha256"]:
            failures.append(f"{name}: HASH MISMATCH (tamper or corruption)")

for art in manifest["artifacts"] + [manifest["source_release_zip"]]:
    p = root / art["path"]
    if not p.exists():
        failures.append(f"{art['path']}: missing")
    elif sha(p.read_bytes()) != art["sha256"]:
        failures.append(f"{art['path']}: HASH MISMATCH")

if failures:
    print("MANIFEST CHECK: FAIL")
    for f in failures: print(" -", f)
    raise SystemExit(1)
print(f"MANIFEST CHECK: PASS ({len(expected)} files, "
      f"{len(manifest['artifacts'])} artifacts, zip {manifest['source_release_zip']['sha256'][:16]}...)")
