# WeightReplay — 权重回放

Your AI gave you weights. What did the portfolio actually hold?

WeightReplay replays an externally supplied sequence of daily target weights — from an LLM agent, a research notebook, or any strategy process — into the continuous portfolio state those weights actually produce: holdings, cash, turnover, trading costs, and returns, day by day. Every day it reconciles three weight tracks so intent and reality can be audited side by side: **target** (what the strategy asked for), **executed** (what the portfolio held at the execution open after costs and cash constraints), and **drifted** (what those holdings became by the close as prices moved). When execution first diverges from intent beyond tolerance, WeightReplay names the day, the asset, the gap, and the reason (cash constraint or cost drag).

WeightReplay does not generate signals, fetch market data, or place orders. It is a deterministic local audit tool: same inputs, same ledger, byte for byte.

## Worked example

Initial capital 10000. On 2001-01-02 the strategy targets 50% in AAA. The target executes at the next trading day's open (100), with 10 bps commission and 5 bps slippage. AAA closes that day at 110.

| Quantity | Value |
|---|---:|
| Shares bought | 50 |
| Execution price (open × 1.0005) | 100.05 |
| Commission | 5.0025 |
| Slippage cost | 2.5 |
| Cash at close | 4992.4975 |
| Equity at close | 10492.4975 |
| Daily return | 0.04924975 |
| Buy turnover | 0.5 |

The executed AAA weight at the open is 5000/9992.4975 ≈ 50.04%, not 50% — costs moved it. By the close, drift takes it to 5500/10492.4975 ≈ 52.42%. That three-way gap between 50% target, ~50.04% executed, and ~52.42% drifted is exactly what WeightReplay exists to expose.

## Install

Requires Python 3.12.

```sh
pip install -e .          # core engine + CLI (only dependency: pydantic)
pip install -e ".[ui]"    # adds the Streamlit UI (streamlit, plotly, pandas)
```

The wheel/sdist provide the library and the `weightreplay` CLI. The Streamlit UI (`app.py`) runs from a repository checkout, where the synthetic presets under `fixtures/` also live.

## Quickstart

```sh
weightreplay presets
weightreplay replay-preset WR-C-rotation --out /tmp/wr-c
weightreplay replay --prices fixtures/WR-B-drift/prices.csv \
  --targets fixtures/WR-B-drift/targets.json \
  --config fixtures/WR-B-drift/config.json --out /tmp/wr-b
weightreplay validate --prices prices.csv --targets targets.json
```

`python -m weightreplay` accepts the same commands. `replay` and `validate` accept `--config PATH`; defaults are initial capital `10000.00`, commission `10` bps, slippage `5` bps, 252 annualization days. Replay commands require `--force` to write into a non-empty output directory.

For the UI, from a checkout with the `ui` extra installed:

```sh
streamlit run app.py
```

The bundled `.streamlit/config.toml` binds the server to `127.0.0.1` and disables usage statistics. The UI offers the six presets or file upload, an equity curve with a Currency/Normalized toggle and engine drawdown, the three weight tracks with deviation markers, turnover/cost charts, a first-divergence card, ledger drill-down tables, and bundle downloads.

## Inputs

**`prices.csv`** — exact header `date,symbol,open,close`. One row per trading day and asset; every asset must appear on every day; prices must be positive finite decimals. Limits: at most 20 assets, 2,500 trading days, 50,000 rows.

**`targets.json`** — schema `weightreplay.targets/v1`. Weights are JSON strings (JSON numbers are rejected, so no binary float ever enters the accounting path), each in `[0, 1]`, summing to at most 1. An empty `weights` object means all cash; a missing record means no trade that day. A decision dated day *d* executes at the next trading day's open.

```json
{
  "schema": "weightreplay.targets/v1",
  "base_currency": "USD",
  "schedule": [
    {"decision_date": "2026-01-05", "weights": {"AAA": "0.50", "BBB": "0.25"}},
    {"decision_date": "2026-01-12", "weights": {}}
  ]
}
```

**`config.json`** (optional) — `initial_capital`, `commission_bps`, `slippage_bps` as decimal strings, plus optional `annualization_days` (252). Commission has no upper bound; slippage must be in `[0, 10000)` bps.

Validation failures report the file, line, and field (for example `targets.json line 8 field 'schedule[0].weights.A'`) without echoing file contents.

## Outputs

Each replay writes a bundle:

| File | Contents |
|---|---|
| `result.json` | Full canonical result: summary, daily ledger, positions, trades, first divergence, input hashes, assumptions |
| `summary.json` | Summary metrics and first-divergence witness only |
| `daily_ledger.csv` | One row per day: equities, cash, returns, notionals, turnovers, costs, λ, cash weights, drawdown, normalized equity |
| `positions.csv` | One row per day×asset: shares, market value, target/executed/drifted weights, execution and drift gaps |
| `trades.csv` | One row per executed trade: requested/executed quantity, prices, notional, commission, slippage, λ |
| `report.html` | Self-contained offline report (no external resources) |
| `run_manifest.json` | Run identity: input hashes, per-file SHA-256, result SHA-256 |

Exit codes: `0` success, `2` input validation error, `3` invariant/internal arithmetic error (fail-closed), `4` usage or I/O error.

## Semantics

- **Timing.** Day 0 establishes cash at the first close with no trades. A decision dated *d* executes at the next trading day's open; there is no same-day close execution.
- **Execution.** Pre-trade equity E− is cash plus holdings at the open. Target shares q\* = w·E−/O. Sells execute first at O·(1−s), then buys at O·(1+s), where s is the slippage rate. Commission is |Δq|·P_exec·c; slippage cost is |Δq|·O·s. If cash after sells cannot fund all buys, buys scale by λ = min(1, available/required) and the day is flagged as a cash constraint. Shares are fractional; the portfolio is long-only and cash never goes negative (a sell whose commission would exceed available cash fails closed with exit 3).
- **Turnover.** Buy/sell/gross turnover are open notionals divided by E−. Gross turnover is buy + sell; it is never halved into a single "turnover" number.
- **Three tracks.** Target = in-force intent carried forward. Executed = q·O/E+ at the open after trading. Drifted = q·P/V at the close. Cash weights are the complements. The first divergence is the first execution day where |executed − target| > 1e-9, with reason `CASH_CONSTRAINT` (λ < 1) or `COST_DRAG`.
- **Metrics.** Total return, CAGR, volatility (sample stdev × √252), Sharpe (risk-free 0), and maximum drawdown, computed from closing equity. Undefined metrics are reported as N/A (`null`), never as fabricated numbers. Returns are `PRICE_RETURN_ONLY`: dividends, splits, FX, and taxes are not modeled.
- **No normalization.** Weights summing to less than 1 leave the remainder in cash. WeightReplay never rescales intent to 100%.

## Determinism and verification

All accounting uses `Decimal` at precision 50 with `ROUND_HALF_EVEN`; share and cash updates are exact at span precision so tiny residual holdings are never rounded away. Results serialize as canonical JSON (sorted keys, canonical decimal strings, no timestamps or paths). `run_id` is the SHA-256 of the canonical input-hash JSON; `result_sha256` hashes the canonical result. Re-running the same inputs produces byte-identical bundles.

The engine is verified against an independent oracle implementation (`tests/oracle_reference.py`) over 240 seeded scenarios: 85,433 field comparisons, 0 tolerance mismatches (maximum rounding residue 1E-44, inside the 1e-30 accounting tolerance), plus a 120-scenario high-commission batch (commission up to 30000 bps, covering the buy_scale == 0 and fail-closed paths): 21,128 comparisons, 0 tolerance mismatches. The full suite is 282 tests. Release gates in `scripts/verify_release.py` re-check the suite, preset/oracle agreement, 20× determinism, the worked example above, the performance gate, no-network behavior, documentation honesty, and packaging metadata.

Performance on the recorded reference VM (Linux x86_64, Python 3.12.3, 4 CPUs): 10 assets × 1,000 days replay in ~0.16 s (gate: ≤ 5 s); 20 × 2,500 in ~0.83 s. See [the T013 performance record](evidence/performance/T013_PERFORMANCE.md).

## Synthetic presets

| Preset | Behavior |
|---|---|
| WR-A-flat | Flat prices isolate the cost of opening trades |
| WR-B-drift | One rising asset drifts above its executed weight |
| WR-C-rotation | Selling one asset funds the purchase of another |
| WR-D-cash-constraint | High trading costs force the engine to scale buys |
| WR-E-drawdown | A price drop produces a drawdown followed by a partial recovery |
| WR-F-cash-only | An empty target liquidates the portfolio to cash |

All preset data is synthetic and generated for this project; no real market data is included. See [fixtures/README.md](fixtures/README.md).

## Known limitations

- `PRICE_RETURN_ONLY`: no dividends, splits, corporate actions, FX conversion, or taxes. Price returns will differ from total returns on real data.
- Open-price execution is a modeling assumption, not a fill guarantee. Uniform bps commission/slippage is a simplification, not a market-impact model.
- Fractional shares and proportional buy scaling do not match any specific broker's rules.
- WeightReplay replays weights as given; it does not detect look-ahead bias in how targets were generated.
- Live-browser screenshots of the Streamlit UI are `NOT_TESTED` on the build VM; offline Plotly/report evidence substitutes are provided under `evidence/screenshots/`, and the UI is covered by Streamlit AppTest smoke tests. Windows is `NOT_TESTED`.
- Performance figures were measured only on the recorded reference VM above; other hardware will differ.
- UI display details: the stacked-area deviation markers also flag non-rebalance days where the executed weight reflects market drift, and the first-divergence card shows the input hash in the metrics row rather than on the card itself. Ledger data is unaffected.
- Validation error attribution: for an unsorted `targets.json`, the reported `schedule[index]` is the post-sort index (the file line is exact); nonstandard `NaN`/`Infinity` literals report no line.
- Extreme numeric scales: the absolute 1e-30 accounting tolerance can fail closed at equity scales above ~1e20, and canonical decimal serialization expands extreme exponents (e.g. `1e-1000000000`) into very long strings. Inputs are validated and the ledger fails closed rather than corrupting balances.
- `requirements.lock` pins versions without per-package hashes; the verified environment record is under `evidence/package/`.

## Context

WeightReplay was seeded by the demand connection in TradingAgents issue #969 (created 2026-06-04), which linked single-day weight advice to continuous holdings tracking. That issue is closed — completed on 2026-09-15 — and is cited here as a demand seed, not as an open gap.

## Privacy

WeightReplay runs entirely locally. The core replay performs no network access and writes no telemetry; the UI binds to loopback only. Inputs, outputs, and deletion stay under the operator's control. Error messages name files, lines, and fields, never full input contents.

## Development

```sh
.venv/bin/python -m pytest -q
.venv/bin/python scripts/verify_release.py
.venv/bin/python scripts/benchmark_replay.py
.venv/bin/python scripts/make_review_packs.py
```

See [docs/RUNBOOK.md](docs/RUNBOOK.md) for environment setup, packaging, evidence regeneration, and troubleshooting. Review evidence lives under `evidence/review/` (see [RE_REVIEW_R1.md](evidence/review/RE_REVIEW_R1.md)).

## License

MIT — see [LICENSE](LICENSE). Third-party components are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Version history: [CHANGELOG.md](CHANGELOG.md).
