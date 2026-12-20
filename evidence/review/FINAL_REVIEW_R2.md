# P054 WeightReplay — Final Review R2 (Gemini) and Closure Record

- **Reviewer:** Gemini conversation version, Neon model + Thinking High
  (verified on screen before sending), same conversation as R1
  `https://gemini.google.com/app/d0508d8e05711726` (round 2 of 5),
  2026-12-20.
- **Reviewed freeze:** RC2, freeze commit `141df3b`, content commit
  `0ed34ff`, source commit `cdac86e`; `source-release.zip` SHA-256
  `3bbdf1f5…` (17,867,108 B, 120 files).
- **Attachments:** 10 files attached directly (R2 package,
  FINAL_REVIEW_R1.md, REVIEW_INDEX, REVIEW_PACK_01..06,
  TEST_RESULTS); the reviewer additionally read T017.log, the
  manifest/SHA256SUMS, FREEZE_RECORD and README/CHANGELOG via Google
  Drive. Coverage boundary stated by the reviewer: binary archives
  and raw fixtures were hash-cross-checked, not unpacked; no live
  code execution; all findings proven statically.
- **Verdict:** `FINAL_VERDICT: FAIL` — 1 P1 blocker, 6 P2
  non-blocking items. R1 blocker 1 and FIX-P054-08 were confirmed
  closed; R1 blocker 2 was confirmed closed for commission_rate < 1
  but its fix (FIX-P054-07) introduced the P1 regression below; all
  disclosed R1 P2 limitations were judged non-blocking under BOOK
  §12.

## Blocker 1 [P1] — residue-sell restoration at commission_rate >= 1 (FIX-P054-09)

The FIX-P054-07 funding guard restored suppressed residue sells
whenever kept buys could not be funded, without checking the
commission rate. Net sell cash is `|Δq|·O·(1−s)·(1−c)` (BOOK §5.4),
so at `c >= 1` (valid per §6.3, which sets no commission ceiling) a
restored residue sell cannot add funding: at `c == 1` it emits a
phantom zero-proceeds SELL row, and at `c > 1` it subtracts cash,
which can drive `cash_available` negative and abort a ledger that is
solvent in exact math (§5.7 invariant 1).

Reviewer reproducer: `RunConfig(100, 20000, 0)`; AAA (3,3)/(3,3)/(2,2),
BBB/CCC flat 1; schedule {AAA 0.2, BBB 0.1} → {AAA 0.4, BBB 0,
CCC 0.6}. Exact math: AAA delta 0, cash_available 0, lambda 0,
solvent. RC2 restored AAA's −2E-49 prec-50 residue sell, netting
−4E-49 and raising `InvariantError` (RC1 completed the case cleanly).

Closure: restoration requires `commission_rate < ONE` in both the
engine (`execution.py`) and the §9.2 oracle (`oracle_reference.py`).
Regression tests cover the reviewer's 20000-bps reproducer
(cash_available == 0, lambda 0, CASH_CONSTRAINT, no AAA sell,
engine/oracle parity) and a 10000-bps boundary case whose exact-math
AAA delta is zero (no phantom SELL, lambda 0.25). Behavior at
`c < 1` is unchanged: the R1-B2 rotation and R-P0-1 tiny-position
tests pass unmodified, and restoration there only adds positive
proceeds, so it cannot drive cash negative.

## Non-blocking items — disposition

1. Oracle restored-sell ordering (`oracle_reference.py` appended
   restored sells out of alphabetical order, breaking positional
   trade comparison) — fixed (FIX-P054-10): sells and buys iterate
   in canonical symbol order; a multi-sell parity test asserts
   identical positional trade sequences.
2. `REVIEW_INDEX.md` listed 8 stale RC1 `release/*` files (128 rows
   vs 120 in the zip) — fixed (FIX-P054-11): `make_review_packs.py`
   excludes `release/`, so the index lists exactly the
   source-release.zip contents.
3. Stale RC2 docs — fixed: README test/oracle counts updated to the
   RC3 suite; `default_assumptions()["dust_rebalance"]` now
   describes the funding-aware guard including the
   commission_rate < 100% condition; standalone wheel/sdist
   install-smoke re-run for RC3 (`evidence/package/`), with
   TEST_RESULTS stating precisely what was smoked.
4. RC2 git bundle withheld vs `FREEZE_RECORD.md` item 4 wording —
   resolved consistently: no bundle is created for RC3 and the RC2
   bundle remains withheld pending owner decision; the RC3 freeze
   record and R3 package state this identically, and the
   zip/manifest path is complete without it.
5. `_trades_parity` assertion tightness — fixed (FIX-P054-11): key
   uniqueness is asserted per ledger and the maximum accepted
   residue-row notional is recorded, printed, and asserted against
   the 1e-30 tolerance.
6. Previously disclosed R1 limitations (UI markers, error-index
   details, extreme scales, lock hashes, T014R independence,
   screenshots/Windows NOT_TESTED) — verified non-blocking by the
   reviewer; unchanged, disclosed in README limitations.

## RC3

RC3 freezes the FIX-P054-09/10/11 tree. Gate evidence:
`evidence/test-logs/T018.log`, `evidence/review/TEST_RESULTS.md`,
`evidence/review/r2_reproducers.py`. R3 final review continues in
the same Gemini conversation (round 3).
