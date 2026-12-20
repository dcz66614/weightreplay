# P054-T014 independent review · frozen 1.0.0

Reviewer session label supplied for this task — Codex gpt-6.3-astra, independent session (runtime identifies as Codex GPT-6, exact variant unverified).  
Date — 2026-12-20 UTC  
Reviewed commit — e9ed31421540ff9a83b8f05026e4672ad7b48a2e

REVIEW_VERDICT: FAIL

Blockers — R-P0-1, R-P1-1, R-P1-2, R-P1-3, R-P1-4, R-P1-5, R-P1-6. Counts — P0 1, P1 6, P2 1, P3 1.

## Independent runs

Repository root, .venv Python 3.12.3, Linux 7.0.0-58-generic x86_64, glibc 2.39, 4 reported CPUs. Read BOOK §§5–6, 9–12 and PLAN T014, §§9.2–9.3, 11 before code. Compared prior T006/T012 logs with fresh runs.

| Command | Exit | Evidence |
|---|---:|---|
| git rev-parse HEAD and git status --short | 0 each | Above revision, initially clean |
| .venv/bin/python -m pytest -q | 0 | 253 passed in 13.41 s |
| python -m pytest tests/test_oracle.py -qs | 0 | 9 passed in 1.10 s, comparison details below |
| python scripts/benchmark_replay.py | 0 | Seed 54013, 10 × 1000, 100 decisions, 299 trades each, 0.392769 / 0.324649 / 0.407779 s, median 0.392769 s. All below 5 s. Export 2.077440 s. 20 × 2500, 250 decisions, 749 trades, 1.694578 s. Checked printed results because script catches errors. |
| python scripts/verify_release.py | 2 | Script absent at HEAD. PLAN T014 verification could not run. Restore before T015 release check. |
| python -m pip check | 0 | No broken requirements |
| python /tmp/wr14.py | 0 | Six validate/replay subprocess pairs and WR-E chart inspection. Child exits below, flat control 0/0. |
| python /tmp/wrfixtures.py | 0 | Replayed six presets with own configs |
| python /tmp/wrcheck.py | 0 | Installed versions and license metadata, oversized CSV cases |

Probes are temporary. All source paths below starting with engine/, io/, ui/ or a module filename are relative to src/weightreplay/ except root app.py.

## Coverage matrix

| Scope | Reviewed | Method |
|---|---|---|
| engine/state.py, execution.py, replay.py | Y | Traced balances, day loop, scaling and checks, compared tests and custom ledgers |
| engine/metrics.py, witness.py | Y | Formula, ordering and boundary inspection, growth and zero-equity probes |
| contracts.py, validation.py | Y | Types, Decimal contexts, limits, schedule expansion, sum and config checks |
| io/_input.py, prices_csv.py, targets_json.py | Y | UTF-8, CSV strictness, JSON hooks, error locations and size probes |
| io/loading.py, hashing.py, exports.py, package exports | Y | Raw bytes through IDs, serializers, manifest and offline markup |
| cli.py, __main__.py | Y | Handler mapping, subprocess exits, test_cli and integration runs |
| app.py, ui/__init__.py, charts.py, views.py | Y | Inputs through session state, charts, tables, downloads, AppTest suite and WR-E |
| tests/oracle_reference.py, test_oracle.py | Y | Imports, independent calculations, comparison loop and rerun |
| WR-A through WR-F | Y | README claims against inputs, actual outputs and fixture tests |
| Privacy | Y | Config, app code, error paths and HTML inspection, no network capture |
| Dependencies and licensing | Y | pyproject, requirements.in, lock, installed metadata, LICENSE and pip check |
| README | Y | Compared commands, defaults and overwrite policy to CLI and tests |

## Findings

### Reproduction convention

For the CLI cases use BOOK §6 headers and schema weightreplay.targets/v1, USD, one symbol A, consecutive dates starting 2026-01-01, one row per listed close, every open 1. Capital "100", annualization 252, both bps "0" unless specified. Each listed weight is a decimal string for A on successive decision dates starting day 1. An empty object means liquidation. Run both commands with a fresh output directory.

```sh
python -m weightreplay validate --prices prices.csv --targets targets.json --config config.json
python -m weightreplay replay --prices prices.csv --targets targets.json --config config.json --out out
```

### R-P0-1 · P0 · A partial sale can erase the remaining position

engine/execution.py:40–44,61 · BOOK §§5.3–5.5, 5.8, 12. Closes [1,1,1e60], weights ["1","1e-60"]. Exits 0/0. Day 3 should retain 1e-58 shares worth 100 at close, plus 100 minus 1e-58 cash. Rounded final equity should be 200. Actual shares 0E-47, final equity 100, return zero. Subtracting 100 from the tiny target rounds the delta to −100 at precision 50. Adding it back loses the target. The close identity still passes because it uses the damaged quantity. The oracle uses the same subtraction. Preserve the target balance directly on full sells and retain sufficient precision for the corresponding delta and proceeds. Add an independent high-precision regression. These magnitudes are extreme but accepted without a range restriction.

### R-P1-1 · P1 · Annualization aborts a valid ledger

engine/metrics.py:28–34, cli.py:148–157 · BOOK §§5.9, 6.4, PLAN T011 and CLI help. Closes [1,20], weight ["1"]. Exits 0/1. Expected equity 2000, total return 19, finite CAGR 20^252 − 1 and unavailable volatility/Sharpe. Actual float exponentiation raises OverflowError and no bundle is written. Use a bounded Decimal calculation with a defined unavailable result for unrepresentable metrics. Translate residual arithmetic failures to documented internal exit 3 without traceback.

### R-P1-2 · P1 · Zero capital breaks the following day

engine/replay.py:162, cli.py:148–157 · BOOK §§5.1, 5.5, 5.9, 6.4. Closes [1,1,1,1], weights ["1",{}], commission "10000". Exits 0/1. Entry buys 50 units and pays 50. Liquidation consumes all proceeds as commission. Day 4 should hold zero with no trades and an undefined return excluded from valid observations. Actual 0/0 raises decimal.InvalidOperation (DivisionUndefined) and loses the bundle. Guard previous equity and specify the undefined-return convention in the result contract. The book gives no numerical value for 0/0.

### R-P1-3 · P1 · Commission ceiling conflicts with the frozen config

contracts.py:156–162, tests/test_contracts.py:106 · BOOK §6.3. Closes [1,1], weight ["0.1"], commission "10001". Expected acceptance under the nonnegative commission rule. This affordable purchase costs 10 plus 10.001, leaving 79.999. Both commands exit 2 with a 10000 ceiling. Align validation and tests with §6.3 and separately define handling of unaffordable net-negative sales under §5.4. A universal ceiling needs a spec decision.

### R-P1-4 · P1 · Semantic JSON errors omit the offending line

validation.py:86–115, io/targets_json.py:43–47,78–84 · BOOK §12 validation. Closes [1,1], weight ["1.01"], serialize targets with json.dumps using indent=2 and schema, base_currency, schedule in that order, decision_date before weights. Expected targets.json, line 8, weights and range error. Both exits 2 report only targets.json field 'weights' and the range. No record index either. Preserve source locations through model and schedule validation, including sorting, without echoing values.

### R-P1-5 · P1 · UI derives performance and accounting values

ui/charts.py:25–30,98–103, ui/views.py:78–79 · PLAN T010 prohibition, BOOK §§4.2, 5.5, 5.9. Replay WR-E and inspect equity_curve(result).data[1].y. Expected display conversion of an engine series. Actual chart computes running peaks and ratios locally, yielding [0,0,0,−0.3,−0.19230769230769232]. DailyLedgerRow has no drawdown field. The UI also subtracts weights and adds buy/sell totals. Values agree on this case. Move these calculations into the engine result, leaving formatting, filtering and the 1 pp marker rule in the UI.

### R-P1-6 · P1 · Missing equity normalization control

ui/views.py:162–173, ui/charts.py:22–68 · BOOK §4.2 main view A. Replay WR-E and inspect the equity controls. Expected a switch to initial-capital units [1,1.1,1.3,0.91,1.05]. Only currency equity and drawdown are rendered. The radio selects weight tracks. Provide a toggle backed by an engine-produced normalized series. This concerns display of equity, independent of target validation.

### R-P2-1 · P2 · Row ceiling applied after materializing excess rows

io/_input.py:12–16, io/prices_csv.py:39–78, validation.py:25 · BOOK §§6.1, 12, robustness of the input limit. Generate 50,001 rows indexed from zero with date 2026-01-01 plus floor(i/20) days, symbol A followed by i modulo 20 and both prices 1. Parser rejects line 50002 for excess rows. Append a line containing BAD and it instead reports column count on line 50003. Expected early stop at first excess row for bounded processing. Rejection itself works, but all valid rows accumulate first. I/O maintainer should check while reading and stream where practical. Workaround is to precheck file size and row count locally.

### R-P3-1 · P3 · Stale implementation status

README.md:5 · PLAN §9.3 scope accuracy and T015 documentation. Compare “T001 skeleton” with the passing preset replay and UI tests at this commit. Expected current pre-release status. Update the status and document remaining release checks during T015.

## Verified correct behavior and limits of evidence

### BOOK §5 formula audit

* §§5.1–5.2. state.initial_state initializes cash and zero shares. replay establishes first close with null return. TargetSchedule.execution_targets uses the next sorted common date. Missing records preserve shares, explicit {} zeros all targets. test_replay and test_integration mutate future bars without changing earlier events. No same-close execution found.
* §5.3. equity adds cash to sum(q × open). execute_day computes w × E− / open minus old shares, with omitted symbols zero. No normalization. Validation subtracts sorted weights from remaining capacity with precision chosen for the operands. See R-P0-1 for cancellation.
* §5.4. Sells use O(1−s), buys O(1+s). Commission uses absolute fill × execution price × c, slippage absolute fill × O × s. Net sales precede buy sizing. One min(1,available/required) applies to every buy including fees. No buy demand skips division and records 1 on update. test_accounting checks multiple expensive buys and funded rotation. Only negative cash residues strictly within 1e-30 are clamped.
* §5.5. Post-trade equity uses updated balances at open, V uses close, return V/previous V−1 for positive denominator. Stored target persists, executed and drifted weights use qO/E+ and qP/V with corresponding cash ratios. Witness subtracts target from executed and executed from drifted, scans execution days in calendar and symbol order, strictly above 1e-9 absolute. test_witness covers both equality signs, cost drag, constraints and drift alone. WR-D distinguishes reduced quantity from an actual weight gap.
* §5.6. Open notionals B and S produce B/E−, S/E− and (B+S)/E−. No halving. Checked against independent turnover helper.
* §§5.8–5.9. Decimal strings enter directly, replay context uses 50 digits and half-even. Rates divide Decimal by integer. No binary cash, fee or quantity arithmetic found. Float use in metrics covers returns, CAGR and risk, with chart coordinates also converted. Total return uses final/initial−1, drawdown uses running peak minimum, sample stdev scales by √252 and zero-rate Sharpe uses mean/stdev × √252. test_metrics and test_limits cover zero observations, single return and zero variance. Undefined risk fields serialize as null and HTML N/A. See arithmetic exceptions above.

### BOOK §5.7 invariant evidence

| # | Check | Enforcement or test |
|---|---|---|
| 1 | Nonnegative close cash | execute_day and replay._check_invariants, negative cash and residue tests |
| 2 | Nonnegative shares | Both guards and seeded per-position assertions |
| 3 | V = cash + closing holdings | Exact row guard, seeded reconstruction from positions |
| 4 | E+ = E− − fees − slip | Daily guard within absolute 1e-30 and seeded identities |
| 5 | Cash delta = net sales − all buy debits | Daily guard using S−B−fees−slip within 1e-30, rotation tests |
| 6 | Signed fill within request | Both guards bound by zero and signed request, cash scaling tests |
| 7 | λ below one implies constraint | Execution flag and row guard, WR-D |
| 8 | No update means no trades | Row guard, missing versus empty test and WR-A |
| 9 | Repeat output digest | Run-level test_limits repeats WR-C 50 times, integration compares API/CLI bytes. No per-day rerun. |

### Interfaces, oracle and counterexamples

BOOK §§6, 9.3. Found tests for every listed category. test_integration covers 0.999999, 1 and 1.000001, missing versus empty, last date, incomplete calendar, future mutation and extreme costs. test_contracts, test_import and test_accounting cover zero weights, duplicate and nonpositive prices, absent bars, decimal text, zero costs, sales and scaling. Oracle rotation and WR-E exercise gaps and large moves. The exact cases in R-P0-1 and R-P1-1/2 are missing. CSV enforces canonical dates and no fill. JSON duplicate hooks, rejected constants, finite Decimal checks and string fields reject duplicates, NaN/Inf variants and numeric weights. test_limits covers 21 assets, 2501 days and 50001 rows.

BOOK §9.2. Reference imports only Decimal facilities and three contract types. It indexes the previous date directly, applies separate cash flows and reads bars directly. Six hand cases exceed 30 assertions. test_oracle.py:350–409 adds three turnovers to expected daily fields and compares cash, equity, shares, weights, commission, slippage, notionals and fills with row alignment and scenario/date/symbol/field diagnostics for the first failure. Seeds 20261220 and 20261221 yield 240 scenarios, 70,247 comparisons, 1,362 exact differences, maximum 4e-45, zero above absolute 1e-30. Operation ordering explains last-digit variation at precision 50. Tolerance matches accounting guards and is tiny against fixture money. This is tolerance agreement only. Shared precision can mask shared errors.

BOOK §§5.7.9, 6.4, 10. File and upload paths digest original bytes and canonical config, then sorted JSON of three hashes. Direct replay without supplied hashes uses canonical objects. No clocks, UUIDs or source paths in IDs. Canonical result SHA excludes file newline. Manifest separately hashes written bytes. HTML escapes values and embeds CSS/SVG with no remote references. Streamlit repo config binds 127.0.0.1 and disables usage stats. No application telemetry, remote imports of assets, automatic upload persistence or whole-row/document error dumps observed. CLI tests cover success 0, validation 2, invariant 3, usage/I/O 4. README examples, defaults and force rule match handlers.

### BOOK §9.1 fixture checks

| Case | Observed with fixture config |
|---|---|
| A | Two Jan 6 buys, constant prices, loss equals costs, then flat across six-day run |
| B | Both enter at 50%, final AAA open 54.55% and close 55.56% approximately |
| C | Jan 8 AAA sale before BBB buy larger than prior cash, λ=1 |
| D | 800/800 bps. Jan 6 λ≈0.85734, effectively 100% AAA within tolerance. Jan 7 half sale, BBB λ≈0.72565, first gap AAA +0.07949, nonnegative cash |
| E | Jan 7 peak 13000, trough 9100 (−30%), ends 10500 |
| F | Jan 6 entry, Jan 8 empty decision sells Jan 9, zero shares and flat cash thereafter |

All six support their README claims at accounting precision. D alone cannot prove uniform scaling across multiple simultaneous buys. test_accounting supplies that case.

### Dependencies and release boundary

Only Pydantic is mandatory at runtime. Streamlit, Plotly and pandas are UI extras. All seven direct pins including dev match requirements.in and the lock. Installed versions matched every lock entry. Setuptools is a separate build requirement. Project LICENSE is MIT. Inspected installed license declarations including certifi MPL-2.0 and NumPy's combined terms. THIRD_PARTY_NOTICES.md, SOURCE.zip and SHA256SUMS.txt are absent at root and assigned to T015. These pending packaging deliverables are outside the defect counts.

## NOT_TESTED

No live browser, packet capture, framework telemetry measurement, alternate launch directory binding check, Windows run, clean offline installation, license legal review or release archive verification. Did not certify the eight live UI flows or screenshots. No unbounded memory stress test. Oracle author/session provenance cannot be established from imports alone. Performance applies to this host. PLAN §11 and T014 require fixes and independent re-review before sign-off.
