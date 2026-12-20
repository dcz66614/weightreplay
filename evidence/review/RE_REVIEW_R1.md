# P054 WeightReplay — T014R re-review (closure verification)

- Date: 2026-12-20
- HEAD reviewed: `567e6c8` (FIX-P054-05), on top of T014 report commit `a81981c`
- Fix commits reviewed: `5eb9422` FIX-P054-02, `f0f9d51` FIX-P054-03, `9582d72` FIX-P054-04, `567e6c8` FIX-P054-05
- Frozen spec: PROJECT_BOOK.md / IMPLEMENTATION_PLAN.md SPEC 1.0.0; section citations below are BOOK sections unless marked PLAN.

## Reviewer route and independence disclosure

The planned independent re-review by Codex `gpt-6.3-astra` was attempted first and returned `ERROR: Your workspace is out of credits.` (exit 1, no review produced). The opencode gateway fallback was unreachable (`RemoteDisconnected` on health and models). A WorkBuddy reverse-proxy probe reached health/models, but the `minimax-m4` completion returned HTTP 429, which is a hard stop for that provider in this task, so no retry was made.

This re-review is therefore a coordinator re-verification (Muse Spark), with a real independence limitation: the fix implementer and the re-verifier are the same agent. Mitigations applied: every closure was checked with behavioral reproducers built from the original T014 reviewer cases (not the fix authors' assertions), the independent oracle reference was re-run over 240 seeded scenarios, all gates were re-run at the reviewed HEAD, and the fix diffs were regression-scanned. The final dot review owned by the main chat remains the independent backstop and should treat this report as evidence to audit, not as a substitute verdict.

## Gate results (re-run at HEAD 567e6c8)

- `.venv/bin/python -m pytest -q` → `272 passed in 10.08s`
- `.venv/bin/python -m ruff check src tests app.py scripts` → `All checks passed!`
- Oracle seeded comparison → `240 scenarios, 85433 field comparisons, 6117 exact mismatches, maximum exact-mismatch magnitude 1E-44, 0 tolerance mismatches`
- Closure reproducers (`evidence/review/t014r_reproducers.py`, output in `evidence/review/T014R_REPRODUCERS.md`) → exit 0, `ALL_CLOSED True`

## Closure table

| Finding | Status | Evidence |
|---|---|---|
| R-P0-1 partial sale erases residual (BOOK §5.4/§5.7) | CLOSED | Reproducer: closes `[1, 1, 1e60]`, weights `["1", "1e-60"]` → day-3 shares `1e-58`, final equity `200`. Exact span-precision share/cash arithmetic and sell-to-target quantity in `src/weightreplay/engine/execution.py:38` (`_exact_add`), `:63` (`_settle_cash`), dust bound `:20`. Oracle agrees within 1e-30. |
| R-P1-1 CAGR float overflow (BOOK §5.9) | CLOSED | Reproducer: closes `[1, 20]` → CAGR finite and `> 1e300` (20^252 scale), volatility/Sharpe `None`, no exception. Decimal ln/exp CAGR in `src/weightreplay/engine/metrics.py:24`; float risk metrics guarded at `metrics.py:21,48` (`1e300`). |
| R-P1-2 zero-equity 0/0 crash (BOOK §5.3/§5.9) | CLOSED | Reproducer: 10000 bps liquidation → day-3 equity `0`, day-4 `daily_return=None`, `return_count=2`, CAGR `-1`. Zero-previous-equity guard in `src/weightreplay/engine/replay.py:169`. |
| R-P1-3 commission ceiling vs spec (BOOK §6.3) | CLOSED | Reproducer: `commission_bps=15000` accepted by config parsing; `slippage_bps=10000` still rejected (`src/weightreplay/contracts.py:176`, `[0, 10000)`); 150% commission path yields cash `75 → 70`; sell commissions exceeding cash fail closed with `InvariantError` (CLI exit 3 verified). |
| R-P1-4 semantic JSON errors omit line (BOOK §12) | CLOSED | Reproducer: indent=2 weight `"1.01"` → `line=8 field=schedule[0].weights.A`; duplicate weight key → `duplicate_line=9 duplicate_field=A`. Key-line scanner in `src/weightreplay/io/targets_json.py:132`; duplicate second-occurrence lines at `targets_json.py:63,178`. |
| R-P1-5 UI derives performance values (BOOK §4.2/§5.5) | CLOSED | Engine series: `drawdown`/`equity_normalized` in `src/weightreplay/engine/replay.py:192-193,218-219`; position gaps at `replay.py:242-243`; `total_traded_notional` at `src/weightreplay/engine/metrics.py:94`; summary max drawdown is the minimum engine drawdown (`metrics.py:69-71`). Reproducer on WR-E: `max_drawdown=-0.3` equals minimum engine drawdown, stored gaps equal recomputed gaps for every position, chart drawdown trace equals engine drawdown (`src/weightreplay/ui/charts.py:61,101-103`). |
| R-P1-6 missing equity normalization (BOOK §4.2 view A) | CLOSED | Streamlit `Equity units` Currency/Normalized radio in `src/weightreplay/ui/views.py`; normalized trace starts at `1.0` with WR-E series `['1', '1.1', '1.3', '0.91', '1.05']` (`src/weightreplay/ui/charts.py:22`); `daily_ledger.csv` carries `drawdown,equity_normalized` and `positions.csv` carries `execution_gap,drift_gap`. AppTest exercises the toggle. |
| R-P2-1 row ceiling after materialization (BOOK §6.1) | CLOSED | Reproducer: 50001 valid rows + malformed line → `field=rows line=50002` (ceiling fires at first excess row, `src/weightreplay/io/prices_csv.py:57`); exactly 50000 rows (20×2500) still loads. |
| R-P3-1 stale README status | OPEN-BY-PLAN | Scheduled for T015 documentation task; not a blocker for this re-review. |

## Regression scan of the fix diffs

Diff `a81981c..HEAD` over `src tests scripts app.py`: 25 files, 1029 insertions, 174 deletions.

- Semantics vs frozen BOOK: no formula changes beyond the reviewed fixes. The dust rule (≤1e-40 relative) only suppresses division-residue deltas; the oracle implements the same rule independently and 85433 field comparisons show 0 tolerance mismatches (max residue 1E-44, inside the BOOK §5.7 1e-30 tolerance).
- Validation: the only relaxation is removal of the commission ceiling, which BOOK §6.3 requires; slippage remains `[0, 10000)`, weights remain JSON strings in `[0, 1]` with sum ≤ 1, and the CSV row ceiling now triggers earlier (stricter, not weaker).
- Determinism: no `random`, UUID, wall-clock or timestamp inputs were introduced in `src` (diff scan); byte-identical export tests pass in the full suite. New export columns (`drawdown`, `equity_normalized`, `execution_gap`, `drift_gap`, `total_traded_notional`) are deterministic functions of the ledger and are covered by updated header tests.
- Float use: `float(` in the diff is confined to (a) guarded volatility/Sharpe conversion in metrics (returns beyond `1e300` degrade to `None`) and (b) Plotly display conversion in UI charts. The accounting path remains Decimal-only; the prior float CAGR path was removed.
- Exit codes: reproducer verifies validation=2, invariant=3, IO=4 through the CLI; success=0 is covered by the suite.
- BOOK §7 hand example: exact match (qty 50, exec 100.05, commission 5.0025, slippage 2.5, cash 4992.4975, equity 10492.4975, return 0.04924975, buy turnover 0.5).
- One residual gap was found during this re-verification and fixed before verdict: duplicate JSON key errors carried a field but no line. FIX-P054-05 (`567e6c8`) reports the second-occurrence line; covered by new tests in `tests/test_import_lines.py` and the reproducer above.

## New findings

No new P0/P1 findings. No new P2 findings. R-P3-1 remains OPEN-BY-PLAN for T015.

REVIEW_VERDICT: PASS
