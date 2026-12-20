# P054 WeightReplay — Final Review R1 (Gemini) and Closure Record

- **Reviewer:** Gemini conversation version, Neon model + Thinking High
  (verified on screen before sending), fresh conversation
  `https://gemini.google.com/app/d0508d8e05711726`, 2026-12-20.
- **Reviewed freeze:** RC1, freeze commit `6976a1a`, content commit
  `9fac9e2`, source commit `381b953`; `source-release.zip` SHA-256
  `a6718c7a…` (17,852,166 B, 117 files).
- **Attachments:** 10 files attached directly (package, PROJECT_BOOK,
  IMPLEMENTATION_PLAN, REVIEW_INDEX, REVIEW_PACK_01..06); the reviewer
  additionally read TEST_RESULTS, INDEPENDENT_REVIEW, RE_REVIEW_R1,
  RELEASE_MANIFEST and SHA256SUMS via Google Drive. Coverage boundary
  stated by the reviewer: binary archives and raw fixtures were
  hash-cross-checked, not unpacked; no live code execution.
- **Verdict:** `FINAL_VERDICT: FAIL` — 2 P1 blockers, 8 P2
  non-blocking items. The reviewer independently audited all T014
  findings (R-P0-1, R-P1-1..6, R-P2-1, R-P3-1) as genuinely closed for
  their reproducers, except that the FIX-P054-02 area exposed the two
  P1s below.

## Blocker 1 [P1] — phantom zero-quantity BUY record (FIX-P054-06)

`engine/execution.py` appended a `TradeRecord` for every requested buy
without checking `executed_qty == 0`. At `buy_scale == 0` (reachable
at commission ≥ 10000 bps, valid per BOOK §6.3) the engine emitted a
zero-quantity BUY row, inflating `summary.trade_count` and breaking
engine-vs-oracle parity (BOOK §§5.4, 6.4, 9.2, 12).

Reproducer: AAA/BBB flat at 1, `RunConfig(100, 10000, 0)`, schedule
AAA=1 then AAA=0.5/BBB=0.5 → engine 3 trades (incl. BUY BBB exec 0)
vs oracle 2.

Closure: the BUY loop skips zero fills (the day still records
lambda 0 + CASH_CONSTRAINT, §5.7 invariant 7). Regression tests at
10000 and 20000 bps plus a 120-scenario seeded high-commission
oracle-parity batch (commission up to 30000 bps) now cover the path
the base `_scenario` (0..300 bps) never sampled.

## Blocker 2 [P1] — asymmetric dust filter (FIX-P054-07)

The FIX-P054-02 dust rule compared each delta to its own position:
a sell of `d` from a large holding was suppressed when
`d <= shares * 1e-40`, while the equal-notional buy into a new asset
(`reference == quantity == d`) never was. A zero-cost rotation of
1e-45 of equity therefore produced `buy_scale = 0`,
`cash_constraint = True` on a fully funded rebalance (BOOK §§5.3,
5.4, 5.7, 9.2).

Closure: suppression is funding-aware. Residue sells are restored at
their full §5.3 delta when cash plus kept sells cannot fund the kept
buys, so residue treatment can never change the funding outcome.
Position-relative residue detection is unchanged, preserving the
R-P0-1 tiny-position behavior (a genuine 1e-60-weight opening buy
still executes; a portfolio-notional threshold would have suppressed
it). The oracle mirrors the guard with its own arithmetic. The
reviewer's rotation now executes both legs with lambda 1.

## Non-blocking items — disposition

1. Freeze benchmark figure (≈0.18 s vs logged 0.196551 s) — corrected
   in RC2 evidence with the exact measured figure.
2. `targets.json` date parser accepted basic/week ISO forms —
   fixed (FIX-P054-08): exact `YYYY-MM-DD` round-trip required.
3. UI downloads omitted `run_manifest.json`; divergence card omits
   input hash — download added (FIX-P054-08); card layout unchanged
   (hash shown in the metrics row), disclosed in README limitations.
4. UI chart deviation markers include non-rebalance days — disclosed
   as a known limitation (README); engine data is unaffected.
5. Unsorted `targets.json` error index is post-sort; NaN/Infinity
   line is None — disclosed as a known limitation (README).
6. Absolute 1e-30 tolerance at extreme equity scales; extreme-exponent
   decimal expansion; `_cagr` DefaultContext reliance — disclosed as
   known limitations (README); fail-closed behavior is preserved.
7. `requirements.lock` lacks per-package hashes; P0003 dedup
   follow-up unrecorded — disclosed (README); versions are pinned
   and the verified environment is recorded in `evidence/package/`.
8. Accepted limits (T014R independence, live-browser screenshots
   NOT_TESTED, Windows NOT_TESTED) — unchanged, disclosed.

## RC2

RC2 freezes the FIX-P054-06/07/08 tree. Gate evidence:
`evidence/test-logs/T017.log`, `evidence/review/TEST_RESULTS.md`.
R2 final review continues in the same Gemini conversation (round 2).
