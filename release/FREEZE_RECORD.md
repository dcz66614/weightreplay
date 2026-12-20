# P054 WeightReplay 1.0.0 RC3 — Freeze Record

- **Freeze commit:** `3495007` ("P054-RC3: freeze 1.0.0 release
  candidate 3") — this record is committed immediately after it.
  Per the P052 pattern, `RELEASE_MANIFEST.json` records the
  *content* commit (`74c86305af5dd4b2f231ad51a40e88712f4f5930`,
  T018 content: RC3 evidence, review packs and test-results); the
  source commit with the R2 fixes is
  `7dfa448` (FIX-P054-09 `01fc751`, FIX-P054-10 `43104ff`,
  FIX-P054-11 `7dfa448`).
- **Frozen artifacts:**
  - `release/source-release.zip` — 17,879,697 bytes, 124 tracked
    files (release/ excluded so prior freeze artifacts are not
    embedded; `evidence/review/REVIEW_INDEX.md` lists exactly
    these 124 files), SHA-256
    `3da85aaa118f86207021dd8d4d907c83feeba834e26110ead30406234c02b2f4`
    (sorted names, fixed 1980-01-01 timestamps, deflate-9; size is
    dominated by the offline Plotly evidence HTML under
    `evidence/screenshots/`)
  - `release/weightreplay-1.0.0-py3-none-any.whl` — 36,188 bytes,
    SHA-256 `0acc390e7b04986f066c954f9c411ab272df7785f51e71ee066e033901a95587`
  - `release/weightreplay-1.0.0.tar.gz` — 212,839 bytes,
    SHA-256 `46d5c74a4c5cf9bec85de95e72fcaff820ec357c9217239fc6504bf912c208c5`
  - `release/RELEASE_MANIFEST.json` — SHA-256
    `65195175e7032b3142dfd0a753aa5a19452abfa4d19cd678068e5a0acbd76121`
- **Gate results at freeze** (`evidence/test-logs/T018.log`):
  pytest 282 passed; ruff clean; `verify_release.py` 8/8 gates PASS
  (presets vs oracle 976 fields / 0 mismatches; WR-C determinism
  20× identical `result_sha256`; BOOK §7 example exact; performance
  best_elapsed_s=1.724589, median_elapsed_s=1.898944 vs 5 s gate —
  measured under parallel VM load; T013 record best 0.155118 s);
  oracle seeded comparison 240 scenarios / 85,433 comparisons / 0
  tolerance mismatches (max residue 1E-44) plus high-commission
  batch 120 scenarios / 21,128 comparisons / 0 tolerance mismatches
  (max residue 3E-45; 39 fail-closed parity, 9 lambda==0 days,
  8 residue trade rows, max residue notional 2.07E-46);
  T014R reproducers ALL_CLOSED; R1 reproducers ALL_CLOSED;
  R2 reproducers ALL_CLOSED (20000-bps solvent case completes with
  lambda 0 / cash_close 0; 10000-bps boundary emits no phantom
  SELL; positional trade parity on restored-sell days).

## Post-freeze verification (run after the freeze commit)

1. **Unzip + fresh-venv test:** `source-release.zip` extracted to a
   temp directory on persistent disk; fresh venv;
   `pip install -r requirements.lock`, editable install `--no-deps`.
   Result: **282 passed**, exit 0; installed CLI lists presets.
2. **Tamper check:** a copy of the zip with 1 byte flipped in
   `src/weightreplay/engine/execution.py` was checked with
   `release/verify_manifest.py`: **MANIFEST CHECK: FAIL** (exit 1),
   naming the tampered file and the zip hash mismatch. The
   untouched freeze passes (exit 0), and
   `sha256sum -c release/SHA256SUMS.txt` is all-OK.
3. **Determinism:** rebuilding the zip from the content commit with
   the same procedure reproduces SHA-256 `3da85aaa…` exactly
   (17,879,697 bytes).
4. **Freeze wheel/sdist standalone smoke:** the freeze artifacts
   (`0acc390e…` wheel, `46d5c74a…` sdist) were installed into fresh
   venvs (`pip install --no-deps` + declared `pydantic==2.14.4`):
   import OK, `weightreplay presets` exit 0 for both. A standalone
   smoke on artifacts built from the source commit is logged in
   `evidence/package/install-smoke-rc3.log`.
5. **Git bundle:** none was created for RC3. The RC2 bundle remains
   withheld pending owner decision (its creation result carried a
   system execution-risk notice); the freeze chain is verifiable
   via the content commit and the manifest's per-file hashes. The
   zip/manifest path is complete without a bundle. This record,
   `RELEASE_MANIFEST.json`, `release/README.md`, and the R3 review
   package state this identically (final review R2, non-blocking 4).

## Review state

T014 independent review: FAIL (1 P0, 6 P1, 1 P2, 1 P3), closed by
FIX-P054-02…05 + T015; T014R PASS (coordinator re-verification,
independence limitation disclosed in
`evidence/review/RE_REVIEW_R1.md`). Final review R1 (Gemini Neon
High, 2026-12-20): FAIL (2 P1, 8 P2), closed by FIX-P054-06/07/08
with the remainder disclosed (`evidence/review/FINAL_REVIEW_R1.md`).
Final review R2 (same conversation, round 2): FAIL (1 P1, 6 P2) —
the P1 (residue-sell restoration at commission ≥ 100%) closed by
FIX-P054-09, oracle trade ordering by FIX-P054-10, hygiene items by
FIX-P054-11 and T018 evidence (`evidence/review/FINAL_REVIEW_R2.md`).
R3 continues in the same Gemini conversation (round 3). Accepted
non-blocking: live-browser screenshots NOT_TESTED (offline
substitutes), Windows NOT_TESTED, price-return-only modeling
limits.

Nothing has been uploaded or published at freeze time. Drive
archival and the final review are handled by the main chat;
GitHub publication only after `FINAL_VERDICT: PASS` and owner
approval.
