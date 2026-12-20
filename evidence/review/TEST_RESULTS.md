# P054 WeightReplay — T018 Test Results (BOOK §12), RC3

- **Task:** P054-T018 RC3 evidence after final-review R2 fixes
  (FIX-P054-09/10/11).
- **Source commit:** `7dfa448` (FIX-P054-11; FIX-P054-09 `01fc751`,
  FIX-P054-10 `43104ff`). This evidence is committed in the RC3
  content commit; the content commit, freeze commit, and per-file
  hashes are recorded in `release/RELEASE_MANIFEST.json` and
  `release/FREEZE_RECORD.md`.
- **Environment:** Linux x86_64, Python 3.12.3, 4 CPUs, pytest 9.2.0
  (repo `.venv`). Full environment header:
  `evidence/test-logs/T018.log`; original probe:
  `evidence/environment/T001_ENV.md`.
- **Spec:** PROJECT_BOOK.md 1.0.0 (§12 acceptance), IMPLEMENTATION_PLAN.md §6.

## Gate results (logged with exit codes in `evidence/test-logs/T018.log`)

| # | Command | Exit | Result |
|---|---|---:|---|
| 1 | `.venv/bin/python -m pytest -q` | 0 | 282 passed |
| 2 | `.venv/bin/python -m ruff check src tests app.py scripts` | 0 | All checks passed |
| 3 | `.venv/bin/python scripts/verify_release.py` | 0 | 8/8 gates PASS (pytest; presets vs oracle; determinism 20×; BOOK §7 example; performance ≤5 s; no-network + offline report; docs/links/honesty; packaging metadata) |
| 4 | `.venv/bin/python -m pytest tests/test_oracle.py::test_seeded_field_comparison tests/test_oracle.py::test_high_commission_oracle_parity -q -s` | 0 | Base: 240 scenarios, 85,433 field comparisons, 6,117 exact mismatches, max magnitude 1E-44, 0 tolerance mismatches. High-commission: 120 scenarios (39 fail-closed parity, 9 lambda==0 days, 8 residue trade rows, max residue notional 2.0702390018315903026959554565120831556125316276776E-46), 21,128 comparisons, 3,463 exact mismatches, max magnitude 3E-45, 0 tolerance mismatches |
| 5 | `.venv/bin/python evidence/review/t014r_reproducers.py` | 0 | ALL_CLOSED True (R-P0-1, R-P1-1…R-P1-6, R-P2-1, BOOK §7, exit codes 2/3/4) |
| 6 | `.venv/bin/python evidence/review/r1_reproducers.py` | 0 | R1-B1 CLOSED (engine 2 trades = oracle 2, lambda 0), R1-B2 CLOSED (lambda 1, no cash constraint), ALL_CLOSED True |
| 7 | `.venv/bin/python evidence/review/r2_reproducers.py` | 0 | R2-B1-20000 CLOSED (3 trades = oracle 3, lambda 0, cash_close 0), R2-B1-10000 CLOSED (0 phantom AAA sells, lambda 0.25), R2-P2-1 CLOSED (positional trade parity, sells [AAA, BBB] in both ledgers), ALL_CLOSED True |
| 8 | `.venv/bin/python scripts/benchmark_replay.py` (via gate e) | 0 | 10×1000 best_elapsed_s=1.724589, median_elapsed_s=1.898944, target_5s=PASS (exact figures from T018.log; the VM was under parallel load during T018 — T013 record: best 0.155118 s, 20×2500 0.830773 s; T017: best 0.219672 s) |

BOOK §12 checklist: data validation rejects illegal inputs with
file/line/field errors (gates 1/3, `tests/test_import_lines.py`,
including exact `YYYY-MM-DD` decision dates); oracle ≥200 seeded
scenarios with all ledger fields agreeing within the §5.7 tolerance
(gate 4, plus the high-commission batch covering buy_scale == 0 and
fail-closed parity at commission up to 30000 bps, and positional
trade-order parity on restored-sell days); accounting invariants
hold across the suite (cash/holdings non-negative, equity identity,
executed ≤ requested, λ<1 ⇒ cash-constraint event; residue-sell
restoration gated to commission < 100% so a solvent ledger is never
aborted by residue treatment); determinism — identical canonical
result SHA-256 across runs (gate 3c); execution semantics — targets
apply only at the next trading day's open (suite + BOOK §7 gate 3d);
three-track reconciliation per day/asset (`positions.csv` gaps,
gate 3b); first-divergence witness correct on planted
cash-constraint/cost-drag cases (suite, WR-D preset); performance
≤5 s on the recorded VM (gate 8); UI core flows pass via Streamlit
AppTest with offline evidence substitutes (screenshots NOT_TESTED,
below); privacy — no non-loopback network, no telemetry, no
full-input logging (gate 3f); release completeness — MIT,
dependency lock, notices, source zip, hash lists, runbook (freeze
artifacts under `release/`).

## Dist artifacts

Standalone wheel/sdist install-smoke was re-run for RC3
(final-review R2 P2-3): artifacts built from the source-commit tree
(wheel SHA-256 `af6ad917…`, sdist `4b2248ca…`) were installed into
fresh venvs and passed import + CLI preset smoke, all exit 0
(`evidence/package/install-smoke-rc3.log`). At freeze, wheel/sdist
are rebuilt from the content-commit tree and copied under
`release/`; the freeze artifacts are re-smoke-tested post-freeze and
recorded in `release/FREEZE_RECORD.md`. `release/SHA256SUMS.txt`
and `release/RELEASE_MANIFEST.json` are the authoritative hash
records. The T015 packaging record remains in `evidence/package/`
for the RC1-era build.

## Review state

- T014 independent review: FAIL (1 P0, 6 P1, 1 P2, 1 P3).
  FIX-P054-02…05 close all T014 P0/P1/P2 findings; R-P3-1 closed by
  the T015 README rewrite. T014R re-review: PASS by coordinator
  re-verification (independence limitation disclosed in
  `evidence/review/RE_REVIEW_R1.md`).
- Final review R1 (Gemini Neon High, 2026-12-20): FAIL, 2 P1
  blockers + 8 P2. Both P1s closed by FIX-P054-06/07; three P2s
  fixed by FIX-P054-08, the rest disclosed. Full record:
  `evidence/review/FINAL_REVIEW_R1.md`.
- Final review R2 (same conversation, round 2): FAIL, 1 P1 + 6 P2.
  The P1 (residue-sell restoration at commission ≥ 100%) is closed
  by FIX-P054-09 with regression tests at 20000 and 10000 bps;
  P2-1 (oracle trade ordering) by FIX-P054-10; P2-2/3/5 hygiene by
  FIX-P054-11 and the T018 evidence; P2-4 (bundle wording) resolved
  by consistent disclosure (no RC3 bundle; RC2 bundle withheld
  pending owner decision). Full record:
  `evidence/review/FINAL_REVIEW_R2.md`.
- No open P0/P1 findings are known at freeze. R3 final review
  continues in the same Gemini conversation.

## Known limitations (accepted, non-blocking)

1. **Live-browser screenshots: NOT_TESTED.** Offline Plotly/report
   evidence substitutes are in `evidence/screenshots/`; the UI is
   verified by Streamlit AppTest smoke tests. No screenshot is faked.
2. **Windows: NOT_TESTED.** All gates ran on Linux/Python 3.12.3.
3. **Price-return only.** No dividends/splits/FX/tax (`PRICE_RETURN_ONLY`);
   open-price execution and uniform bps costs are modeling
   assumptions, not fill or impact models. No look-ahead detection
   of target generation. Performance measured only on the recorded
   reference VM.
4. **UI display details (R1 P2):** stacked-area deviation markers
   also flag non-rebalance drift days; the divergence card's input
   hash is shown in the metrics row.
5. **Error attribution details (R1 P2):** unsorted `targets.json`
   reports the post-sort schedule index (file line exact);
   NaN/Infinity literals report no line.
6. **Extreme numeric scales (R1 P2):** the absolute 1e-30 tolerance
   can fail closed above ~1e20 equity; canonical decimal
   serialization expands extreme exponents; `requirements.lock`
   pins versions without per-package hashes.

## Freeze verification

Recorded in `release/FREEZE_RECORD.md` after the freeze commit:
source-release.zip extracted to a temp dir with the full suite
re-run in a fresh venv, standalone wheel/sdist install-smoke on the
freeze artifacts, a 1-byte tamper check proving manifest
verification catches modification, a determinism rebuild of the zip,
and `sha256sum -c` over `release/SHA256SUMS.txt`.
