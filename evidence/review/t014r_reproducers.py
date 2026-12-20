"""T014R closure reproducers: one behavioral check per T014 finding.

Run from the repo root with .venv python. Prints one line per finding and
exits nonzero if any check fails. Written by the coordinator after the
Codex re-review route returned a credits error; see RE_REVIEW_R1.md.
"""

import json
import sys
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from weightreplay.cli import main as cli_main
from weightreplay.contracts import (
    InputValidationError,
    InvariantError,
    PriceBar,
    RunConfig,
    TargetRecord,
    TargetSchedule,
    canonical_decimal_str,
)
from weightreplay.engine.replay import replay
from weightreplay.io import exports, load_and_validate, replay_files
from weightreplay.io.prices_csv import parse_prices_csv_text
from weightreplay.io.targets_json import (
    load_run_config_json,
    parse_run_config_json_text,
    parse_targets_json_text,
)
from weightreplay.ui.charts import equity_curve
from weightreplay.validation import build_price_calendar

D = Decimal
RESULTS: list[tuple[str, bool, str]] = []


def check(finding: str, ok: bool, observed: str) -> None:
    RESULTS.append((finding, ok, observed))
    print(f"{finding} {'CLOSED' if ok else 'OPEN'} :: {observed}")


def _days(count: int) -> list[date]:
    return [date(2026, 1, 1) + timedelta(days=i) for i in range(count)]


def _single_asset(closes: list[str], opens: list[str] | None = None):
    days = _days(len(closes))
    opens = opens or ["1"] * len(closes)
    bars = [PriceBar(days[i], "A", D(opens[i]), D(closes[i])) for i in range(len(closes))]
    return days, build_price_calendar(bars)


def _schedule(pairs: list[tuple[date, dict[str, str]]]) -> TargetSchedule:
    return TargetSchedule(
        "USD",
        tuple(TargetRecord(d, {s: D(w) for s, w in weights.items()}) for d, weights in pairs),
    )


# R-P0-1: partial sale preserves tiny residual (BOOK §5.4/§5.7)
days, calendar = _single_asset(["1", "1", "1e60"])
result = replay(calendar, _schedule([(days[0], {"A": "1"}), (days[1], {"A": "1e-60"})]), RunConfig(D(100), D(0), D(0)))
day3 = next(p for p in result.positions if p.date == days[2])
check(
    "R-P0-1",
    day3.shares_close == D("1e-58") and canonical_decimal_str(result.summary.final_equity) == "200",
    f"shares_day3={canonical_decimal_str(day3.shares_close)} final_equity={canonical_decimal_str(result.summary.final_equity)}",
)

# R-P1-1: extreme CAGR finite, no raise (BOOK §5.9)
days, calendar = _single_asset(["1", "20"])
result = replay(calendar, _schedule([(days[0], {"A": "1"})]), RunConfig(D(100), D(0), D(0)))
check(
    "R-P1-1",
    result.summary.cagr is not None and result.summary.cagr > D("1e300") and result.summary.volatility is None,
    f"cagr>1e300={result.summary.cagr is not None and result.summary.cagr > D('1e300')} volatility={result.summary.volatility} sharpe={result.summary.sharpe}",
)

# R-P1-2: zero-equity day undefined return, no crash (BOOK §5.3/§5.9)
days, calendar = _single_asset(["1", "1", "1", "1"])
result = replay(calendar, _schedule([(days[0], {"A": "1"}), (days[1], {})]), RunConfig(D(100), D(10000), D(0)))
check(
    "R-P1-2",
    result.daily_ledger[2].equity_close == 0 and result.daily_ledger[3].daily_return is None and result.summary.return_count == 2,
    f"equity_day3={canonical_decimal_str(result.daily_ledger[2].equity_close)} return_day4={result.daily_ledger[3].daily_return} return_count={result.summary.return_count}",
)

# R-P1-3: commission ceiling removed, slippage still capped, fail-closed (BOOK §6.3)
config_ok = parse_run_config_json_text('{"initial_capital":"100","commission_bps":"15000","slippage_bps":"5"}')
try:
    parse_run_config_json_text('{"initial_capital":"100","commission_bps":"10","slippage_bps":"10000"}')
    slippage_rejected = False
except InputValidationError:
    slippage_rejected = True
days, calendar = _single_asset(["1", "1", "1"])
result = replay(calendar, _schedule([(days[0], {"A": "0.1"}), (days[1], {})]), RunConfig(D(100), D(15000), D(0)))
try:
    replay(calendar, _schedule([(days[0], {"A": "1"}), (days[1], {})]), RunConfig(D(100), D(20000), D(0)))
    fail_closed = False
except InvariantError:
    fail_closed = True
check(
    "R-P1-3",
    config_ok.commission_bps == D(15000) and slippage_rejected and result.daily_ledger[1].cash_close == D(75) and result.daily_ledger[2].cash_close == D(70) and fail_closed,
    f"commission_15000_accepted={config_ok.commission_bps == D(15000)} slippage_10000_rejected={slippage_rejected} cash_day2={canonical_decimal_str(result.daily_ledger[1].cash_close)} cash_day3={canonical_decimal_str(result.daily_ledger[2].cash_close)} sell_exceeds_cash_fail_closed={fail_closed}",
)

# R-P1-4: semantic JSON errors carry line/field (BOOK §12)
with tempfile.TemporaryDirectory() as tmp:
    tmp_path = Path(tmp)
    (tmp_path / "prices.csv").write_text(
        "date,symbol,open,close\n2026-01-01,A,1,1\n2026-01-02,A,1,1\n2026-01-03,A,1,1\n"
    )
    targets_text = json.dumps(
        {
            "schema": "weightreplay.targets/v1",
            "base_currency": "USD",
            "schedule": [{"decision_date": "2026-01-01", "weights": {"A": "1.01"}}],
        },
        indent=2,
    )
    (tmp_path / "targets.json").write_text(targets_text)
    try:
        load_and_validate(tmp_path / "prices.csv", tmp_path / "targets.json")
        line = field = None
    except InputValidationError as exc:
        line, field = exc.line, exc.field
duplicate_text = (
    "{\n"
    '  "schema": "weightreplay.targets/v1",\n'
    '  "base_currency": "USD",\n'
    '  "schedule": [\n'
    "    {\n"
    '      "decision_date": "2026-01-01",\n'
    '      "weights": {\n'
    '        "A": "0.5",\n'
    '        "A": "0.7"\n'
    "      }\n"
    "    }\n"
    "  ]\n"
    "}\n"
)
try:
    parse_targets_json_text(duplicate_text)
    dup_line = dup_field = None
except InputValidationError as exc:
    dup_line, dup_field = exc.line, exc.field
check(
    "R-P1-4",
    line == 8 and field == "schedule[0].weights.A" and dup_line == 9 and dup_field == "A",
    f"line={line} field={field} duplicate_line={dup_line} duplicate_field={dup_field}",
)

# R-P1-5 + R-P1-6: engine display series and normalization (BOOK §4.2/§5.5)
preset = ROOT / "fixtures" / "WR-E-drawdown"
config = load_run_config_json(preset / "config.json")
result = replay_files(preset / "prices.csv", preset / "targets.json", config)
gaps_ok = all(
    p.execution_gap == p.executed_weight - p.target_weight
    and p.drift_gap == p.drifted_weight - p.executed_weight
    for p in result.positions
)
_, drawdown_trace = equity_curve(result).data
check(
    "R-P1-5",
    result.summary.max_drawdown == min(row.drawdown for row in result.daily_ledger)
    and gaps_ok
    and result.summary.total_traded_notional == result.summary.total_buy_notional + result.summary.total_sell_notional
    and list(drawdown_trace.y) == [float(row.drawdown) for row in result.daily_ledger],
    f"max_drawdown={canonical_decimal_str(result.summary.max_drawdown)} min_engine_drawdown={canonical_decimal_str(min(row.drawdown for row in result.daily_ledger))} gaps_stored={gaps_ok} total_traded={canonical_decimal_str(result.summary.total_traded_notional)} chart_uses_engine_drawdown={list(drawdown_trace.y) == [float(row.drawdown) for row in result.daily_ledger]}",
)
normalized_trace, _ = equity_curve(result, normalized=True).data
ledger_header = exports.daily_ledger_csv_bytes(result).decode().splitlines()[0]
positions_header = exports.positions_csv_bytes(result).decode().splitlines()[0]
views_text = (ROOT / "src" / "weightreplay" / "ui" / "views.py").read_text()
check(
    "R-P1-6",
    normalized_trace.name == "Normalized equity"
    and list(normalized_trace.y) == [float(row.equity_normalized) for row in result.daily_ledger]
    and normalized_trace.y[0] == 1.0
    and "equity_normalized" in ledger_header
    and "drawdown" in ledger_header
    and "execution_gap" in positions_header
    and "drift_gap" in positions_header
    and '"Equity units"' in views_text
    and 'normalized=equity_units == "Normalized"' in views_text,
    f"normalized_first={normalized_trace.y[0]} normalized_series={[canonical_decimal_str(row.equity_normalized) for row in result.daily_ledger]} ledger_header_has_series={'equity_normalized' in ledger_header and 'drawdown' in ledger_header} positions_header_has_gaps={'execution_gap' in positions_header and 'drift_gap' in positions_header} ui_toggle={'\"Equity units\"' in views_text}",
)

# R-P2-1: streaming row ceiling (BOOK §6.1)
start = date(2026, 1, 1)
lines = ["date,symbol,open,close"]
for i in range(50001):
    day = start + timedelta(days=i // 20)
    lines.append(f"{day.isoformat()},A{i % 20},1,1")
lines.append("BAD")
try:
    parse_prices_csv_text("\n".join(lines) + "\n")
    row_field = row_line = None
except InputValidationError as exc:
    row_field, row_line = exc.field, exc.line
check(
    "R-P2-1",
    row_field == "rows" and row_line == 50002,
    f"field={row_field} line={row_line}",
)

# BOOK §7 hand example exactness
book_calendar = parse_prices_csv_text(
    "date,symbol,open,close\n2001-01-02,AAA,100,100\n2001-01-03,AAA,100,110\n"
)
book_schedule = parse_targets_json_text(
    '{"schema":"weightreplay.targets/v1","base_currency":"USD",'
    '"schedule":[{"decision_date":"2001-01-02","weights":{"AAA":"0.50"}}]}'
)
book = replay(book_calendar, book_schedule, RunConfig(D("10000.00"), D("10.0"), D("5")))
trade = book.trades[0]
row = book.daily_ledger[1]
check(
    "BOOK-7",
    trade.executed_qty == D(50)
    and trade.execution_price == D("100.05")
    and trade.commission == D("5.0025")
    and trade.slippage_cost == D("2.5")
    and row.cash_close == D("4992.4975")
    and row.equity_close == D("10492.4975")
    and row.daily_return == D("0.04924975")
    and row.buy_turnover == D("0.5"),
    f"qty={canonical_decimal_str(trade.executed_qty)} exec={canonical_decimal_str(trade.execution_price)} commission={canonical_decimal_str(trade.commission)} slippage={canonical_decimal_str(trade.slippage_cost)} cash={canonical_decimal_str(row.cash_close)} equity={canonical_decimal_str(row.equity_close)} return={canonical_decimal_str(row.daily_return)} buy_turnover={canonical_decimal_str(row.buy_turnover)}",
)

# CLI exit codes spot-check (BOOK §12): validation=2, invariant=3, IO=4
with tempfile.TemporaryDirectory() as tmp:
    tmp_path = Path(tmp)
    (tmp_path / "prices.csv").write_text(
        "date,symbol,open,close\n2026-01-01,A,1,1\n2026-01-02,A,1,1\n2026-01-03,A,1,1\n"
    )
    (tmp_path / "bad_targets.json").write_text(
        '{"schema":"weightreplay.targets/v1","base_currency":"USD",'
        '"schedule":[{"decision_date":"2026-01-01","weights":{"A":"1.01"}}]}'
    )
    (tmp_path / "targets.json").write_text(
        '{"schema":"weightreplay.targets/v1","base_currency":"USD",'
        '"schedule":[{"decision_date":"2026-01-01","weights":{"A":"1"}},'
        '{"decision_date":"2026-01-02","weights":{}}]}'
    )
    (tmp_path / "config.json").write_text(
        '{"initial_capital":"100","commission_bps":"20000","slippage_bps":"0"}'
    )
    base = ["replay", "--prices", str(tmp_path / "prices.csv"), "--out", str(tmp_path / "out")]
    code_validation = cli_main([*base, "--targets", str(tmp_path / "bad_targets.json"), "--config", str(tmp_path / "config.json")])
    code_invariant = cli_main([*base, "--targets", str(tmp_path / "targets.json"), "--config", str(tmp_path / "config.json")])
    code_io = cli_main(["replay", "--prices", str(tmp_path / "missing.csv"), "--targets", str(tmp_path / "targets.json"), "--config", str(tmp_path / "config.json"), "--out", str(tmp_path / "out2")])
check(
    "EXIT-CODES",
    (code_validation, code_invariant, code_io) == (2, 3, 4),
    f"validation={code_validation} invariant={code_invariant} io={code_io}",
)

failed = [name for name, ok, _ in RESULTS if not ok]
print(f"ALL_CLOSED {not failed} failed={failed}")
sys.exit(1 if failed else 0)
