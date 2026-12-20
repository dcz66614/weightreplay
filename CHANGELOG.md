# Changelog

## 1.0.0 — 2026-12-20

First release. WeightReplay replays externally supplied daily target
weights into a continuous, auditable portfolio ledger.

### Fixed after RC2 final review (RC3)

- The funding-aware dust guard no longer restores residue sells at
  commission ≥ 10000 bps: at commission ≥ 100% a sell cannot add
  funding, and restoring a rounding-residue sell could abort a
  solvent ledger or emit a phantom SELL row.
- The independent oracle emits trades in canonical symbol order, so
  positional engine/oracle trade comparison holds on days with both
  restored and kept sells.
- Release hygiene: the review index lists exactly the
  source-release.zip contents; documentation test counts updated;
  standalone wheel/sdist install-smoke re-run for RC3.

### Fixed after RC1 final review (RC2)

- Zero-quantity BUY rows are no longer emitted when the buy scale is
  exactly 0 (commission ≥ 10000 bps with no cash available for buys);
  `trade_count` and `trades.csv` now count executed trades only.
- Dust suppression is funding-aware: a residue sell is restored when
  kept buys cannot be funded without it, so a fully funded dust
  rotation no longer records a spurious `CASH_CONSTRAINT`.
- `targets.json` decision dates must use the exact `YYYY-MM-DD` form.
- The UI downloads row includes `run_manifest.json`.

### Capabilities

- Deterministic Decimal replay (precision 50, ROUND_HALF_EVEN):
  next-trading-day-open execution, sells before buys, uniform bps
  commission/slippage, λ cash-constraint scaling of buys, fractional
  long-only holdings, cash never negative (fail-closed).
- Three-track reconciliation per day and asset — target, executed,
  drifted weights with cash complements — plus engine-produced
  execution/drift gaps, running drawdown, and normalized equity.
- First-divergence witness: first execution day where
  |executed − target| > 1e-9, with reason `CASH_CONSTRAINT` or
  `COST_DRAG`, λ, and ledger position.
- Summary metrics: total return, CAGR (Decimal ln/exp), volatility,
  Sharpe, maximum drawdown, cost and notional totals; undefined
  metrics reported as N/A.
- Strict local inputs: `prices.csv` (exact header, identical daily
  asset set, ≤20 assets / ≤2,500 days / ≤50,000 rows) and
  `weightreplay.targets/v1` JSON (string weights, sum ≤ 1); every
  validation error names file, line, and field.
- CLI (`replay`, `validate`, `presets`, `replay-preset`) with exit
  codes 0/2/3/4, and a loopback-only Streamlit UI with equity
  Currency/Normalized toggle, three-track charts, drill-down tables,
  and bundle downloads.
- Deterministic export bundle: `result.json`, `summary.json`,
  `daily_ledger.csv`, `positions.csv`, `trades.csv`, offline
  `report.html`, `run_manifest.json`; canonical JSON with SHA-256
  run/result identities.
- Six synthetic presets (WR-A…WR-F) and an independent oracle
  reference verified over 240 seeded scenarios (85,433 field
  comparisons, 0 tolerance mismatches).

### Build history (task cards)

- T001 environment probe + skeleton; T002 contracts/validation;
  T003 state/replay skeleton; T004 execution, costs, λ;
  T005 metrics + first-divergence witness; T006 independent oracle
  (FIX-P054-01: 1e-30 tolerance with max-magnitude assertion);
  T007 CSV/JSON import; T008 deterministic exports + manifest;
  T009 Streamlit UI + six fixtures; T010 three-track charts and
  drill-down; T011 CLI; T012 end-to-end integration regression;
  T013 performance gate and limits (10×1000 ≈ 0.16 s on the
  reference VM).
- T014 independent review (FAIL: 1 P0, 6 P1, 1 P2, 1 P3), closed by
  FIX-P054-02 (exact share arithmetic, CAGR, zero-equity, commission
  ceiling), FIX-P054-03 (JSON error lines, streaming row ceiling),
  FIX-P054-04 (engine display series, equity normalization),
  FIX-P054-05 (duplicate-key error lines).
- T014R re-review: PASS (coordinator re-verification with
  reviewer-case reproducers; independence limitation disclosed in
  `evidence/review/RE_REVIEW_R1.md`).
- T015 documentation, release gates (`scripts/verify_release.py`),
  review-pack generation, and packaging verification.
