# P054 WeightReplay 1.0.0 — Release Candidate 3

Frozen at RC3 after final-review R2 fixes (FIX-P054-09/10/11) and
the T018 release gates. Contents:

- `RELEASE_MANIFEST.json` — content commit, per-file SHA-256 + sizes for
  every file in the source zip, dist artifact hashes, test counts.
  Per the P052 pattern the manifest's commit field is the *content*
  commit; the freeze commit hash is recorded in `FREEZE_RECORD.md`.
- `source-release.zip` — deterministic zip of tracked files at the
  content commit (sorted names, fixed 1980-01-01 timestamps, deflate-9).
- `weightreplay-1.0.0-py3-none-any.whl`, `weightreplay-1.0.0.tar.gz` —
  dist artifacts rebuilt from the content-commit tree (copies of `dist/`).
- `SHA256SUMS.txt` — hashes of the zip, wheel, sdist, manifest and
  review packs.
- `verify_manifest.py` — `python3 release/verify_manifest.py` exits 0
  only if every zip entry and artifact matches the manifest.
- `FREEZE_RECORD.md` — freeze commit hash and post-freeze verification
  (fresh-venv unzip test + 1-byte tamper check).

Evidence: `evidence/review/` (index, packs, test results, R1/R2
records), `evidence/test-logs/T018.log`, `evidence/package/`
(incl. the standalone RC3 wheel/sdist install-smoke log).
Known limitations: README "Known limitations" and
`evidence/review/TEST_RESULTS.md`. No git bundle accompanies
RC3 (the RC2 bundle remains withheld pending owner decision);
the zip/manifest path is complete without it. Nothing here has
been uploaded; Drive/GitHub/final review are handled outside
this freeze.
