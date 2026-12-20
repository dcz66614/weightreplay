# P054 WeightReplay — Review Pack 05 of 06

- Source tree at commit `7dfa4480058711424483fa0c5a88d01d7325aa45`. Each file is reproduced verbatim between START/END FILE markers with its SHA-256.
- Files in this pack: 4 (tests/test_integration.py … tests/test_oracle.py).

<!-- START FILE: tests/test_integration.py sha256=dc38ede87a9120d83eda4d708eeb63ee04330aba24e9b241094666cbaf565fe4 bytes=16233 -->
## tests/test_integration.py

`````text
"""Exercise the frozen replay contract through files, exports, CLI, and Streamlit."""

import csv
import hashlib
import json
from dataclasses import asdict, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.oracle_reference import oracle_replay
from weightreplay import cli
from weightreplay.contracts import DECIMAL_PRECISION, InputValidationError
from weightreplay.io import load_and_validate, replay_files
from weightreplay.io.exports import export_result_bundle, load_result_json, result_sha256
from weightreplay.io.targets_json import load_run_config_json

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
PRESETS = (
    "WR-A-flat",
    "WR-B-drift",
    "WR-C-rotation",
    "WR-D-cash-constraint",
    "WR-E-drawdown",
    "WR-F-cash-only",
)
ROTATION = FIXTURES / "WR-C-rotation"
BUNDLE_FILES = {
    "result.json",
    "summary.json",
    "daily_ledger.csv",
    "positions.csv",
    "trades.csv",
    "report.html",
}
DAYS = tuple(date(2026, 1, 5) + timedelta(days=i) for i in range(8))
ENTRY_WEIGHTS = {"AAA": "0.3", "BBB": "0.2", "CCC": "0.1"}


def _preset_files(folder):
    return folder / "prices.csv", folder / "targets.json", folder / "config.json"


def _write_prices(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("date", "symbol", "open", "close"))
        writer.writerows(rows)


def _write_targets(path, decisions):
    data = {
        "schema": "weightreplay.targets/v1",
        "base_currency": "USD",
        "schedule": [
            {"decision_date": day.isoformat(), "weights": weights} for day, weights in decisions
        ],
    }
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def imported_files(tmp_path):
    prices, targets, config = _preset_files(tmp_path)
    _write_prices(
        prices,
        [
            (day, symbol, base + index, base + 2 * index)
            for index, day in enumerate(DAYS)
            for symbol, base in (("AAA", 53), ("BBB", 71), ("CCC", 97))
        ],
    )
    _write_targets(targets, [(DAYS[0], ENTRY_WEIGHTS), (DAYS[4], {})])
    config.write_text(
        json.dumps({"initial_capital": "7532.19", "commission_bps": "7", "slippage_bps": "13"}),
        encoding="utf-8",
    )
    return prices, targets, config


def _replay(files):
    prices, targets, config = files
    return replay_files(prices, targets, load_run_config_json(config))


def _cli_replay(files, out):
    prices, targets, config = map(str, files)
    return cli.main(
        ["replay", "--prices", prices, "--targets", targets, "--config", config, "--out", str(out)]
    )


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _ledger_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.mark.parametrize("preset", PRESETS)
def test_preset_bundle_integrity_and_oracle(preset, tmp_path):
    files = _preset_files(FIXTURES / preset)
    prices, targets, config = files
    result = _replay(files)
    export_result_bundle(result, tmp_path)

    manifest = _read_json(tmp_path / "run_manifest.json")
    assert set(manifest["files"]) == BUNDLE_FILES
    assert {path.name for path in tmp_path.iterdir()} == BUNDLE_FILES | {"run_manifest.json"}
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest, name
    assert (
        manifest["input_hashes"]["prices_sha256"] == hashlib.sha256(prices.read_bytes()).hexdigest()
    )
    assert (
        manifest["input_hashes"]["targets_sha256"]
        == hashlib.sha256(targets.read_bytes()).hexdigest()
    )

    exported = load_result_json(tmp_path / "result.json")
    assert exported["run_id"] == manifest["run_id"] == result.run_id
    assert exported["input_hashes"] == manifest["input_hashes"] == result.input_hashes
    canonical_json = json.dumps(exported, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert manifest["result_sha256"] == hashlib.sha256(canonical_json.encode()).hexdigest()
    oracle = oracle_replay(*load_and_validate(prices, targets), load_run_config_json(config))

    # BOOK §5.7 permits residue from independently ordered Decimal operations.
    with localcontext(prec=DECIMAL_PRECISION):
        for actual, expected in zip(exported["daily_ledger"], oracle["daily"], strict=True):
            assert date.fromisoformat(actual["date"]) == expected["date"]
            for field in ("cash_close", "pretrade_equity", "post_trade_equity", "equity_close"):
                assert abs(Decimal(actual[field]) - expected[field]) <= Decimal("1e-30"), (
                    preset,
                    actual["date"],
                    field,
                    actual[field],
                    expected[field],
                )
        for actual, expected in zip(exported["positions"], oracle["positions"], strict=True):
            assert (date.fromisoformat(actual["date"]), actual["symbol"]) == (
                expected["date"],
                expected["symbol"],
            )
            assert abs(Decimal(actual["shares_close"]) - expected["shares_close"]) <= Decimal(
                "1e-30"
            ), (
                preset,
                actual["date"],
                actual["symbol"],
                actual["shares_close"],
                expected["shares_close"],
            )


def test_user_import_exports_engine_ledger_and_report(imported_files, tmp_path):
    out = tmp_path / "cli"
    assert _cli_replay(imported_files, out) == 0
    result = _replay(imported_files)
    assert len(result.daily_ledger) == 8
    assert {position.symbol for position in result.positions} == {"AAA", "BBB", "CCC"}
    assert [(trade.date, trade.side) for trade in result.trades] == [
        (DAYS[1], "BUY"),
    ] * 3 + [(DAYS[5], "SELL")] * 3

    for cells, row in zip(_ledger_csv(out / "daily_ledger.csv"), result.daily_ledger, strict=True):
        expected = asdict(row)
        assert cells.keys() == expected.keys()
        for field, value in expected.items():
            cell = cells[field]
            if isinstance(value, Decimal):
                assert Decimal(cell) == value, (row.date, field)
            elif isinstance(value, date):
                assert date.fromisoformat(cell) == value
            elif isinstance(value, bool):
                assert cell == str(value).lower(), (row.date, field)
            else:
                assert value is None and cell == "", (row.date, field)
    assert result.run_id in (out / "report.html").read_text(encoding="utf-8")


def test_api_and_cli_bundles_are_byte_identical(imported_files, tmp_path, capsys):
    api_out, cli_out = tmp_path / "api", tmp_path / "cli"
    result = _replay(imported_files)
    api_manifest = export_result_bundle(result, api_out)
    assert _cli_replay(imported_files, cli_out) == 0
    cli_manifest = _read_json(cli_out / "run_manifest.json")
    assert cli_manifest["run_id"] == result.run_id
    assert cli_manifest["result_sha256"] == api_manifest["result_sha256"] == result_sha256(result)
    stdout = capsys.readouterr().out.splitlines()
    assert f"run_id: {result.run_id}" in stdout
    assert f"result_sha256: {api_manifest['result_sha256']}" in stdout
    files = BUNDLE_FILES | {"run_manifest.json"}
    assert {path.name for path in api_out.iterdir()} == files
    assert {path.name for path in cli_out.iterdir()} == files
    for name in files:
        assert (api_out / name).read_bytes() == (cli_out / name).read_bytes(), name


def test_future_prices_do_not_change_past_execution(tmp_path):
    prices, _, config = _preset_files(ROTATION)
    targets = tmp_path / "targets.json"
    rows = list(csv.reader(prices.read_text(encoding="utf-8").splitlines()[1:]))
    days = sorted({date.fromisoformat(row[0]) for row in rows})
    # Rotate on the final open so its trades must be independent of its close.
    _write_targets(targets, [(days[0], {"AAA": "0.8"}), (days[-2], {"BBB": "0.8"})])
    baseline = _replay((prices, targets, config))
    last_day = baseline.daily_ledger[-1].date
    assert baseline.trades[-1].date == last_day

    changed_close = tmp_path / "changed_close.csv"
    _write_prices(
        changed_close,
        [
            (day, symbol, opening, "250" if day == last_day.isoformat() else closing)
            for day, symbol, opening, closing in rows
        ],
    )
    close_replay = _replay((changed_close, targets, config))
    assert close_replay.daily_ledger[:-1] == baseline.daily_ledger[:-1]
    assert close_replay.trades == baseline.trades
    assert close_replay.daily_ledger[-1].equity_close != baseline.daily_ledger[-1].equity_close

    changed_open = tmp_path / "changed_open.csv"
    _write_prices(
        changed_open,
        [
            (
                day,
                symbol,
                "150" if (day, symbol) == (last_day.isoformat(), "BBB") else opening,
                closing,
            )
            for day, symbol, opening, closing in rows
        ],
    )
    open_replay = _replay((changed_open, targets, config))
    past_trades = tuple(trade for trade in baseline.trades if trade.date < last_day)
    assert past_trades
    assert tuple(trade for trade in open_replay.trades if trade.date < last_day) == past_trades
    assert open_replay.trades[-1].reference_price == Decimal(150)
    assert open_replay.trades[-1].executed_qty != baseline.trades[-1].executed_qty


@pytest.mark.parametrize("bbb_weight", ["0.4", "0.399999", "0.400001"])
def test_weight_sum_boundaries(imported_files, bbb_weight):
    prices, targets, _config = imported_files
    weights = {"AAA": "0.6", "BBB": bbb_weight}
    _write_targets(targets, [(DAYS[0], weights)])
    if bbb_weight == "0.400001":
        with pytest.raises(InputValidationError, match="weights must sum to at most 1"):
            load_and_validate(prices, targets)
    else:
        result = _replay(imported_files)
        assert result.daily_ledger[1].target_executed
        target_cash = Decimal("0.4") - Decimal(bbb_weight)
        assert result.daily_ledger[1].target_cash_weight == target_cash


def test_empty_target_liquidates_while_missing_target_holds(imported_files):
    _prices, targets, _config = imported_files
    liquidated = _replay(imported_files)
    _write_targets(targets, [(DAYS[0], ENTRY_WEIGHTS)])
    held = _replay(imported_files)

    exit_day = DAYS[5]
    assert liquidated.trades[:3] == held.trades
    assert len(liquidated.trades) == 6
    assert len(held.trades) == 3
    assert [(trade.date, trade.symbol, trade.side) for trade in liquidated.trades[3:]] == [
        (exit_day, symbol, "SELL") for symbol in ENTRY_WEIGHTS
    ]
    assert all(
        position.shares_close == 0 for position in liquidated.positions if position.date >= exit_day
    )
    assert liquidated.daily_ledger[5].target_executed
    assert not held.daily_ledger[5].target_executed


def test_calendar_rejects_missing_bar_and_invalid_decisions(imported_files):
    prices, targets, _config = imported_files
    _write_targets(targets, [(DAYS[-1], ENTRY_WEIGHTS)])
    with pytest.raises(InputValidationError, match="date has no next trading day"):
        load_and_validate(prices, targets)

    _write_targets(targets, [(DAYS[0], ENTRY_WEIGHTS)])
    rows = [line.split(",") for line in prices.read_text(encoding="utf-8").splitlines()[1:]]
    missing_day = DAYS[1].isoformat()
    _write_prices(prices, [row for row in rows if row[:2] != [missing_day, "BBB"]])
    with pytest.raises(InputValidationError, match="asset set must match on every date"):
        load_and_validate(prices, targets)

    _write_prices(prices, [row for row in rows if row[0] != missing_day])
    result = _replay(imported_files)
    assert tuple(row.date for row in result.daily_ledger) == (DAYS[0], *DAYS[2:])
    assert {trade.date for trade in result.trades} == {DAYS[2]}

    _write_targets(targets, [(DAYS[1], ENTRY_WEIGHTS)])
    with pytest.raises(InputValidationError, match="date is outside the trading calendar"):
        load_and_validate(prices, targets)


def test_zero_and_extreme_execution_costs():
    prices, targets, config_path = _preset_files(FIXTURES / "WR-D-cash-constraint")
    zero_cost = replace(
        load_run_config_json(config_path), commission_bps=Decimal(0), slippage_bps=Decimal(0)
    )
    free = replay_files(prices, targets, zero_cost)
    execution_days = {row.date for row in free.daily_ledger if row.target_executed}
    assert len(execution_days) == 2
    with localcontext(prec=DECIMAL_PRECISION):
        for position in free.positions:
            if position.date in execution_days:
                assert abs(position.executed_weight - position.target_weight) < Decimal("1e-40")
    assert free.first_divergence is None
    assert all(row.commission_total == row.slippage_total == 0 for row in free.daily_ledger)

    extreme = replay_files(prices, targets, replace(zero_cost, commission_bps=Decimal(9999)))
    _entry, rebalance = [row for row in extreme.daily_ledger if row.target_executed]
    # This rebalance keeps part of AAA, so only the net sale proceeds can buy BBB.
    assert rebalance.cash_constraint
    assert 0 < rebalance.lambda_applied < Decimal("0.0001")
    assert all(row.cash_close >= 0 for row in extreme.daily_ledger)
    assert extreme.first_divergence is not None
    assert extreme.first_divergence.reason == "CASH_CONSTRAINT"
    assert extreme.first_divergence.date == rebalance.date


def test_streamlit_rotation_run_matches_replay_api():
    app = AppTest.from_file(str(ROOT / "app.py")).run()
    assert not app.exception
    app.selectbox(key="preset").select(ROTATION.name).run()
    app.button(key="replay").click().run()
    assert not app.exception
    assert app.session_state["result"].run_id == _replay(_preset_files(ROTATION)).run_id


def test_exported_equity_rebuilds_summary_exactly(tmp_path):
    result = _replay(_preset_files(FIXTURES / "WR-E-drawdown"))
    export_result_bundle(result, tmp_path)
    exported = load_result_json(tmp_path / "result.json")
    summary = _read_json(tmp_path / "summary.json")
    assert summary["run_id"] == exported["run_id"] == result.run_id
    assert summary["summary"] == exported["summary"]
    equities = [Decimal(row["equity_close"]) for row in _ledger_csv(tmp_path / "daily_ledger.csv")]
    assert equities == [Decimal(row["equity_close"]) for row in exported["daily_ledger"]]

    with localcontext(prec=DECIMAL_PRECISION, rounding=ROUND_HALF_EVEN):
        peak = equities[0]
        drawdown = Decimal(0)
        for equity in equities:
            peak = max(peak, equity)
            drawdown = min(drawdown, equity / peak - 1)
        reconstructed = {
            "final_equity": equities[-1],
            "total_return": equities[-1] / equities[0] - 1,
            "max_drawdown": drawdown,
        }
    assert drawdown < 0
    assert reconstructed == {field: Decimal(summary["summary"][field]) for field in reconstructed}


@pytest.mark.parametrize("bad_input", ["prices", "targets"])
def test_cli_validation_errors_leave_no_partial_bundle(imported_files, tmp_path, capsys, bad_input):
    prices, targets, _config = imported_files
    if bad_input == "prices":
        lines = prices.read_text(encoding="utf-8").splitlines()
        index = len(lines) // 2
        lines[index] = lines[index].rsplit(",", 1)[0] + ",not-a-price"
        prices.write_text("\n".join(lines) + "\n", encoding="utf-8")
        expected_error = f"prices.csv line {index + 1} field 'close'"
    else:
        _write_targets(targets, [(DAYS[0], {"AAA": "0.6", "BBB": "0.400001"})])
        expected_error = "targets.json line 1 field 'schedule[0].weights': weights must sum to at most 1"

    out = tmp_path / "invalid"
    assert _cli_replay(imported_files, out) == 2
    captured = capsys.readouterr()
    assert expected_error in captured.err
    assert not captured.out
    assert not out.exists() or not list(out.iterdir())
`````
<!-- END FILE: tests/test_integration.py -->

<!-- START FILE: tests/test_limits.py sha256=649833439faa0f6f020c5de1facd9ea2f40d0275cb75f0bebc97c3955c3dd2ac bytes=7722 -->
## tests/test_limits.py

`````text
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from time import perf_counter

import pytest

from scripts.benchmark_replay import GATE_SECONDS, build_scenario
from weightreplay.contracts import (
    InputValidationError,
    PriceBar,
    RunConfig,
    TargetRecord,
    TargetSchedule,
)
from weightreplay.engine.replay import replay
from weightreplay.io.exports import result_sha256
from weightreplay.io.loading import load_and_validate
from weightreplay.io.targets_json import load_run_config_json
from weightreplay.validation import build_price_calendar

D = Decimal
FLAT_PRICE = D("100")
NO_COSTS = RunConfig(D("10000"), D("0"), D("0"))
ROTATION = Path(__file__).resolve().parents[1] / "fixtures" / "WR-C-rotation"


def _flat_bars(assets, days, price=FLAT_PRICE):
    dates = [date(2015, 1, 5) + timedelta(days=index) for index in range(days)]
    symbols = [f"ASSET{index:02d}" for index in range(assets)]
    return [PriceBar(day, symbol, price, price) for day in dates for symbol in symbols]


def test_asset_limit_rejects_21_assets():
    with pytest.raises(InputValidationError, match="at most 20 assets") as caught:
        build_price_calendar(_flat_bars(21, 1))
    assert caught.value.field == "symbol"


def test_calendar_accepts_20_assets_and_2500_days():
    calendar = build_price_calendar(_flat_bars(20, 2500))
    assert (len(calendar.symbols), len(calendar.dates), len(calendar.bars)) == (20, 2500, 50000)


@pytest.mark.parametrize(
    ("assets", "field", "message"),
    [(19, "date", "at most 2500 dates"), (20, "rows", "at most 50000 rows")],
)
def test_calendar_rejects_2501_days(assets, field, message):
    # Nineteen assets stay below the row cap. Twenty hit it before dates are checked.
    with pytest.raises(InputValidationError, match=message) as caught:
        build_price_calendar(_flat_bars(assets, 2501))
    assert caught.value.field == field


def test_row_limit_rejects_50001_rows_before_duplicate_check():
    bars = _flat_bars(20, 2500)
    bars.append(bars[0])
    with pytest.raises(InputValidationError, match="at most 50000 rows") as caught:
        build_price_calendar(bars)
    assert caught.value.field == "rows"


def test_one_day_has_no_returns_or_return_based_metrics():
    calendar = build_price_calendar(_flat_bars(1, 1))
    result = replay(calendar, TargetSchedule("USD", ()), NO_COSTS)
    (row,) = result.daily_ledger
    assert row.daily_return is None
    assert row.cash_close == row.equity_close == NO_COSTS.initial_capital
    assert result.trades == ()
    assert result.summary.return_count == 0
    assert result.summary.cagr is result.summary.volatility is result.summary.sharpe is None
    assert result.summary.total_return == result.summary.max_drawdown == 0


def test_one_day_rejects_even_an_empty_target_record():
    calendar = build_price_calendar(_flat_bars(1, 1))
    schedule = TargetSchedule("USD", (TargetRecord(calendar.dates[0], {}),))
    with pytest.raises(InputValidationError, match="date has no next trading day") as caught:
        replay(calendar, schedule, NO_COSTS)
    assert caught.value.field == "schedule[0].decision_date"


def test_empty_weight_records_keep_portfolio_in_cash():
    calendar = build_price_calendar(_flat_bars(2, 3))
    schedule = TargetSchedule("USD", tuple(TargetRecord(day, {}) for day in calendar.dates[:-1]))
    result = replay(calendar, schedule, RunConfig(D("100000"), D("10"), D("5")))
    assert result.trades == ()
    assert [row.target_executed for row in result.daily_ledger] == [False, True, True]
    assert [row.daily_return for row in result.daily_ledger] == [None, 0, 0]
    for row in result.daily_ledger:
        assert row.holdings_value_close == row.commission_total == row.slippage_total == 0
        assert row.cash_close == row.equity_close == result.config.initial_capital
        assert row.target_cash_weight == row.executed_cash_weight == row.drifted_cash_weight == 1
    assert all(position.shares_close == 0 for position in result.positions)


@pytest.mark.parametrize(
    ("price", "capital", "weight", "expected_shares"),
    [
        pytest.param("100", "10000", "0.50", "50", id="ordinary"),
        pytest.param("0.0001", "10000", "0.50", "50000000", id="tiny-price"),
        pytest.param("1e9", "10000", "0.50", "0.000005", id="huge-price"),
        pytest.param("100", "0.01", "0.50", "0.00005", id="small-capital"),
        pytest.param("100", "10000", "0.000001", "0.0001", id="dust-position"),
    ],
)
def test_two_day_single_asset_replay(price, capital, weight, expected_shares):
    calendar = build_price_calendar(_flat_bars(1, 2, D(price)))
    first, second = calendar.dates
    (symbol,) = calendar.symbols
    schedule = TargetSchedule("USD", (TargetRecord(first, {symbol: D(weight)}),))
    config = RunConfig(D(capital), D("0"), D("0"))
    result = replay(calendar, schedule, config)
    (trade,) = result.trades
    assert (trade.date, trade.symbol, trade.side) == (second, symbol, "BUY")
    assert trade.requested_qty == trade.executed_qty == D(expected_shares)
    assert trade.reference_price == trade.execution_price == D(price)
    assert result.positions[0].shares_close == 0
    assert result.positions[1].shares_close == D(expected_shares)
    assert result.positions[1].drifted_weight == D(weight)
    assert result.daily_ledger[1].cash_close == D(capital) * (1 - D(weight))
    assert result.daily_ledger[1].daily_return == 0
    assert result.summary.final_equity == D(capital)
    assert result.summary.return_count == 1
    assert result.summary.volatility is result.summary.sharpe is None


@pytest.mark.parametrize("costs", [False, True], ids=["zero-costs", "with-costs"])
def test_consecutive_identical_targets_trade_only_the_nonzero_delta(costs):
    calendar = build_price_calendar(_flat_bars(1, 3))
    (symbol,) = calendar.symbols
    schedule = TargetSchedule(
        "USD",
        tuple(TargetRecord(day, {symbol: D("0.50")}) for day in calendar.dates[:-1]),
    )
    config = RunConfig(D("10000"), D("10"), D("5")) if costs else NO_COSTS
    result = replay(calendar, schedule, config)
    _, first, second = result.daily_ledger
    assert first.target_executed and second.target_executed
    buy, *later_trades = result.trades
    assert (buy.date, buy.side, buy.executed_qty) == (first.date, "BUY", D("50"))
    if costs:
        (sell,) = later_trades
        assert (sell.date, sell.side) == (second.date, "SELL")
        assert sell.requested_qty == sell.executed_qty == D("-0.0375125")
        assert second.commission_total == sell.commission == D("0.003749374375")
        assert second.slippage_total == sell.slippage_cost == D("0.001875625")
    else:
        assert later_trades == []
        assert second.commission_total == second.slippage_total == second.gross_turnover == 0
        assert result.positions[-1].shares_close == result.positions[-2].shares_close == D("50")


def test_wr_c_result_hash_is_identical_across_50_replays():
    calendar, schedule = load_and_validate(ROTATION / "prices.csv", ROTATION / "targets.json")
    config = load_run_config_json(ROTATION / "config.json")
    hashes = [result_sha256(replay(calendar, schedule, config)) for _ in range(50)]
    assert len(set(hashes)) == 1


@pytest.mark.performance
def test_10_assets_by_1000_days_core_replay_under_five_seconds():
    inputs = build_scenario(10, 1000)
    start = perf_counter()
    result = replay(*inputs)
    elapsed = perf_counter() - start
    print(f"core_replay_elapsed_s={elapsed:.6f}")
    assert elapsed < GATE_SECONDS, f"10×1000 replay took {elapsed:.6f}s (limit {GATE_SECONDS}s)"
    assert (result.summary.trading_days, len(result.positions)) == (1000, 10000)
`````
<!-- END FILE: tests/test_limits.py -->

<!-- START FILE: tests/test_metrics.py sha256=2924ccc4a02ae9117a9911793523c16d0f7d791fa699c7dec031b71b09983e06 bytes=4963 -->
## tests/test_metrics.py

`````text
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from math import sqrt

import pytest

from weightreplay.contracts import DailyLedgerRow, RunConfig, TradeRecord
from weightreplay.engine.metrics import summarize

D = Decimal
ZERO = D(0)
ONE = D(1)
CONFIG = RunConfig(D(100), ZERO, ZERO)
FIRST_DAY = date(2026, 1, 5)


def _ledger(*equities: int | str) -> list[DailyLedgerRow]:
    rows = []
    peak = ZERO
    for index, amount in enumerate(equities):
        equity = D(amount)
        peak = max(peak, equity)
        rows.append(
            DailyLedgerRow(
                date=FIRST_DAY + timedelta(days=index),
                pretrade_equity=equity,
                post_trade_equity=equity,
                cash_close=equity,
                holdings_value_close=ZERO,
                equity_close=equity,
                daily_return=equity / rows[-1].equity_close - ONE if rows else None,
                buy_notional=ZERO,
                sell_notional=ZERO,
                buy_turnover=ZERO,
                sell_turnover=ZERO,
                gross_turnover=ZERO,
                commission_total=ZERO,
                slippage_total=ZERO,
                lambda_applied=None,
                cash_constraint=False,
                target_executed=False,
                target_cash_weight=ONE,
                executed_cash_weight=ONE,
                drifted_cash_weight=ONE,
                drawdown=equity / peak - ONE if peak else ZERO,
                equity_normalized=equity / CONFIG.initial_capital,
            )
        )
    return rows


def test_flat_all_cash_ledger():
    summary = summarize(_ledger(100, 100, 100, 100, 100), (), CONFIG)

    assert summary.total_return == summary.cagr == summary.max_drawdown == ZERO
    assert summary.volatility is summary.sharpe is None


def test_two_returns_use_sample_standard_deviation():
    summary = summarize(_ledger(100, 110, "104.5"), (), CONFIG)

    sample_stdev = sqrt((0.075**2 + (-0.075) ** 2) / 1)
    assert summary.total_return == D("0.045")
    assert summary.volatility is not None
    assert float(summary.volatility) == pytest.approx(sample_stdev * sqrt(252), rel=1e-12, abs=0)
    assert summary.sharpe is not None
    assert float(summary.sharpe) == pytest.approx(
        0.025 / sample_stdev * sqrt(252), rel=1e-12, abs=0
    )
    assert summary.cagr is not None
    assert float(summary.cagr) == pytest.approx((1.10 * 0.95) ** (252 / 2) - 1, rel=1e-12, abs=0)


@pytest.mark.parametrize(
    ("equities", "expected"), [((100, 120, 90, 110), "-0.25"), ((100, 80), "-0.2")]
)
def test_max_drawdown_tracks_closing_equity_peaks(equities, expected):
    assert summarize(_ledger(*equities), (), CONFIG).max_drawdown == D(expected)


def test_single_return_defines_cagr_only_among_annualized_metrics():
    summary = summarize(_ledger(100, 101), (), CONFIG)

    assert summary.return_count == 1
    assert summary.cagr is not None
    assert float(summary.cagr) == pytest.approx(1.01**252 - 1, rel=1e-12, abs=0)
    assert summary.volatility is summary.sharpe is None


def test_zero_returns_leaves_annualized_metrics_undefined():
    summary = summarize(_ledger(100), (), CONFIG)

    assert summary.return_count == 0
    assert summary.cagr is summary.volatility is summary.sharpe is None
    assert summary.max_drawdown == ZERO


def test_zero_final_equity_has_exact_negative_one_cagr():
    summary = summarize(_ledger(100, 0), (), CONFIG)

    assert summary.cagr == summary.total_return == summary.max_drawdown == D(-1)


def test_totals_aggregate_ledger_values_and_trade_count():
    ledger = _ledger(100, 98, 95)
    ledger[1] = replace(
        ledger[1],
        buy_notional=D(20),
        commission_total=D("1.25"),
        slippage_total=D("0.75"),
        target_executed=True,
    )
    ledger[2] = replace(
        ledger[2],
        buy_notional=D(30),
        sell_notional=D(10),
        commission_total=D("1.80"),
        slippage_total=D("1.20"),
        target_executed=True,
        cash_constraint=True,
    )
    trade = TradeRecord(
        date=ledger[1].date,
        symbol="AAA",
        side="BUY",
        requested_qty=D(20),
        executed_qty=D(20),
        reference_price=ONE,
        execution_price=D("1.0375"),
        notional_reference=D(20),
        commission=D("1.25"),
        slippage_cost=D("0.75"),
        lambda_applied=ONE,
    )

    summary = summarize(ledger, [trade], CONFIG)

    assert summary.initial_capital == D(100)
    assert summary.final_equity == D(95)
    assert summary.total_commission == D("3.05")
    assert summary.total_slippage_cost == D("1.95")
    assert summary.total_buy_notional == D(50)
    assert summary.total_sell_notional == D(10)
    assert summary.total_traded_notional == D(60)
    assert summary.trading_days == 3
    assert summary.return_count == 2
    assert summary.trade_count == 1
    assert summary.cash_constraint_days == 1
`````
<!-- END FILE: tests/test_metrics.py -->

<!-- START FILE: tests/test_oracle.py sha256=02a7322e2ea4d457ef8bda33b5fd9ae33803005ad35aced47030cda2673bbba8 bytes=28160 -->
## tests/test_oracle.py

`````text
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, localcontext
from itertools import zip_longest
from random import Random

import pytest
from oracle_reference import oracle_replay

from weightreplay.contracts import (
    InvariantError,
    PriceBar,
    RunConfig,
    TargetRecord,
    TargetSchedule,
    canonical_decimal_str,
)
from weightreplay.engine.replay import replay
from weightreplay.validation import build_price_calendar, validate_target_schedule

D = Decimal
ZERO = D(0)
ONE = D(1)
TOLERANCE = D("1e-30")
FIRST_DAY = date(2026, 1, 2)  # Friday, so the first execution can cross a weekend.
BOOK_COSTS = RunConfig(D(10000), D(10), D(5))
NO_COSTS = RunConfig(D(10000), ZERO, ZERO)
SEEDS = (20261220, 20261221)
BATCH_SIZE = 120


def _trading_days(count):
    days = []
    day = FIRST_DAY
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def _inputs(prices, decisions, config):
    days = _trading_days(len(prices))
    calendar = build_price_calendar(
        [
            PriceBar(day, symbol, D(open_price), D(close_price))
            for day, bars in zip(days, prices, strict=True)
            for symbol, (open_price, close_price) in bars.items()
        ]
    )
    schedule = TargetSchedule(
        "USD",
        tuple(
            TargetRecord(days[index], {symbol: D(weight) for symbol, weight in weights.items()})
            for index, weights in decisions.items()
        ),
    )
    validate_target_schedule(schedule, calendar)
    return calendar, schedule, config


def _turnovers(day):
    # BOOK §5.6 uses the open reference notionals and pretrade equity.
    equity = day["pretrade_equity"]
    buy = day["buy_notional"]
    sell = day["sell_notional"]
    return {
        "buy_turnover": buy / equity if equity else ZERO,
        "sell_turnover": sell / equity if equity else ZERO,
        "gross_turnover": (buy + sell) / equity if equity else ZERO,
    }


def test_book_example():
    ledger = oracle_replay(
        *_inputs([{"AAA": (95, 96)}, {"AAA": (100, 110)}], {0: {"AAA": "0.50"}}, BOOK_COSTS)
    )
    first, day = ledger["daily"]
    (trade,) = ledger["trades"]
    position = ledger["positions"][1]

    # BOOK §7. 50 shares at 100.05 cost 5002.50 before the 0.1% commission.
    assert first["cash_close"] == D(10000)
    assert first["equity_close"] == D(10000)
    assert first["daily_return"] is None
    assert first["lambda_applied"] is None
    assert ledger["positions"][0]["shares_close"] == ZERO
    assert trade["date"] == date(2026, 1, 5)
    assert trade["side"] == "BUY"
    assert trade["requested_qty"] == D(50)
    assert trade["executed_qty"] == D(50)
    assert trade["execution_price"] == D("100.05")
    assert trade["commission"] == D("5.0025")
    assert trade["slippage_cost"] == D("2.50")
    assert day["pretrade_equity"] == D(10000)
    assert day["post_trade_equity"] == D("9992.4975")
    assert day["cash_close"] == D("4992.4975")
    assert day["equity_close"] == D("10492.4975")
    assert day["daily_return"] == D("0.04924975")
    assert day["buy_notional"] == D(5000)
    assert day["sell_notional"] == ZERO
    assert day["commission_total"] == D("5.0025")
    assert day["slippage_total"] == D("2.50")
    assert day["lambda_applied"] == ONE
    assert day["cash_constraint"] is False
    assert position["target_weight"] == D("0.50")
    assert position["shares_close"] == D(50)
    with localcontext(prec=50):
        assert position["executed_weight"] == D(5000) / D("9992.4975")
        assert position["drifted_weight"] == D(5500) / D("10492.4975")
        turnover = _turnovers(day)
    assert turnover["buy_turnover"] == D("0.50")
    assert turnover["sell_turnover"] == ZERO
    assert turnover["gross_turnover"] == D("0.50")


def test_two_asset_rotation():
    ledger = oracle_replay(
        *_inputs(
            [
                {"AAA": (90, 95), "BBB": (48, 48)},
                {"AAA": (100, 110), "BBB": (49, 49)},
                {"AAA": (125, 130), "BBB": (50, 55)},
            ],
            {0: {"AAA": "0.60"}, 1: {"BBB": "0.80"}},
            NO_COSTS,
        )
    )
    first, entry, rotation = ledger["daily"]
    entry_buy, sell, rotation_buy = ledger["trades"]
    aaa, bbb = ledger["positions"][-2:]

    # Day 0: 10000 cash. Day 1: buy 10000 * 0.60 / 100 = 60 AAA.
    # Cash = 10000 - 6000 = 4000. Close = 4000 + 60 * 110 = 10600.
    assert first["cash_close"] == D(10000)
    assert entry_buy["executed_qty"] == D(60)
    assert entry["cash_close"] == D(4000)
    assert entry["equity_close"] == D(10600)
    assert entry["daily_return"] == D("0.06")

    # Day 2: sell 60 AAA at 125, giving 4000 + 7500 = 11500 cash.
    # Buy 11500 * 0.80 / 50 = 184 BBB. Cash = 11500 - 9200 = 2300.
    # Close = 2300 + 184 * 55 = 12420.
    assert (sell["side"], sell["symbol"]) == ("SELL", "AAA")
    assert sell["requested_qty"] == D(-60)
    assert sell["executed_qty"] == D(-60)
    assert (rotation_buy["side"], rotation_buy["symbol"]) == ("BUY", "BBB")
    assert rotation_buy["executed_qty"] == D(184)
    assert rotation["pretrade_equity"] == D(11500)
    assert rotation["post_trade_equity"] == D(11500)
    assert rotation["sell_notional"] == D(7500)
    assert rotation["buy_notional"] == D(9200)
    assert rotation["cash_close"] == D(2300)
    assert rotation["equity_close"] == D(12420)
    assert rotation["lambda_applied"] == ONE
    assert aaa["shares_close"] == ZERO
    assert aaa["target_weight"] == ZERO
    assert bbb["shares_close"] == D(184)
    assert bbb["executed_weight"] == D("0.80")
    with localcontext(prec=50):
        assert rotation["daily_return"] == D(12420) / D(10600) - ONE
        assert bbb["drifted_weight"] == D(10120) / D(12420)


def test_cash_constraint():
    ledger = oracle_replay(
        *_inputs(
            [{"AAA": (100, 100)}] * 2,
            {0: {"AAA": "1.00"}},
            RunConfig(D(10000), D(2500), D(2500)),
        )
    )
    day = ledger["daily"][1]
    (trade,) = ledger["trades"]

    # 100 requested shares * 125 execution price * 1.25 = 15625 required.
    # Lambda = 10000 / 15625 = 0.64. 64 shares cost 8000 + 2000 commission.
    assert trade["requested_qty"] == D(100)
    assert trade["execution_price"] == D(125)
    assert day["lambda_applied"] == D("0.64")
    assert day["cash_constraint"] is True
    assert trade["executed_qty"] == D(64)
    assert trade["commission"] == D(2000)
    assert trade["slippage_cost"] == D(1600)
    assert day["cash_close"] == ZERO
    assert day["post_trade_equity"] == D(6400)
    assert day["daily_return"] == D("-0.36")


def test_full_exit_to_cash():
    ledger = oracle_replay(
        *_inputs(
            [{"AAA": (100, 100)}, {"AAA": (100, 110)}, {"AAA": (120, 125)}, {"AAA": (130, 140)}],
            {0: {"AAA": "0.50"}, 1: {}},
            BOOK_COSTS,
        )
    )
    exit_day, later = ledger["daily"][-2:]
    _, sell = ledger["trades"]

    # Sell all 50 shares at 120 * 0.9995 = 119.94. Fees = 5997 * 0.001.
    # Cash = 4992.4975 + 5997 - 5.997 = 10983.5005.
    assert sell["side"] == "SELL"
    assert sell["executed_qty"] == D(-50)
    assert sell["execution_price"] == D("119.94")
    assert sell["commission"] == D("5.997")
    assert sell["slippage_cost"] == D(3)
    assert exit_day["cash_close"] == D("10983.5005")
    assert exit_day["equity_close"] == D("10983.5005")
    assert exit_day["lambda_applied"] == ONE
    assert ledger["positions"][2]["shares_close"] == ZERO
    assert ledger["positions"][2]["target_weight"] == ZERO
    assert later["daily_return"] == ZERO
    assert later["lambda_applied"] is None


def test_zero_cost_weights_and_carry_forward():
    ledger = oracle_replay(
        *_inputs(
            [
                {"AAA": (100, 100), "BBB": (50, 50)},
                {"AAA": (100, 100), "BBB": (50, 50)},
                {"AAA": (200, 200), "BBB": (50, 50)},
            ],
            {0: {"AAA": "0.20", "BBB": "0.40"}},
            NO_COSTS,
        )
    )
    entry_a, entry_b, later_a, later_b = ledger["positions"][2:]
    entry, later = ledger["daily"][1:]

    # At entry 20 * 100 = 2000, 80 * 50 = 4000, and 4000 stays in cash.
    # Next open AAA doubles. Each holding is worth 4000 of the new 12000 equity.
    assert entry_a["shares_close"] == D(20)
    assert entry_b["shares_close"] == D(80)
    assert entry_a["executed_weight"] == entry_a["target_weight"] == D("0.20")
    assert entry_b["executed_weight"] == entry_b["target_weight"] == D("0.40")
    assert entry["commission_total"] == ZERO
    assert entry["slippage_total"] == ZERO
    assert entry["cash_close"] == D(4000)
    assert later_a["target_weight"] == D("0.20")
    assert later_b["target_weight"] == D("0.40")
    assert later["equity_close"] == D(12000)
    assert later["buy_notional"] == ZERO
    assert later["sell_notional"] == ZERO
    with localcontext(prec=50):
        assert later_a["executed_weight"] == ONE / D(3)
        assert later_b["drifted_weight"] == ONE / D(3)


def test_close_equity_drawdown_and_recovery():
    ledger = oracle_replay(
        *_inputs(
            [{"AAA": (100, close)} for close in (100, 120, 90, 120)],
            {0: {"AAA": "1.00"}},
            NO_COSTS,
        )
    )
    _, peak, trough, recovery = ledger["daily"]

    # A 100-share holding falls from 12000 to 9000 and then recovers to 12000.
    assert peak["equity_close"] == D(12000)
    assert trough["equity_close"] == D(9000)
    assert trough["daily_return"] == D("-0.25")
    assert recovery["equity_close"] == D(12000)
    with localcontext(prec=50):
        assert recovery["daily_return"] == D(12000) / D(9000) - ONE


def test_cash_constraint_rounding_residue():
    inputs = _inputs(
        [{"AAA": (175, 175)}] * 2,
        {0: {"AAA": "1.00"}},
        RunConfig(D(89050), D(146), D(122)),
    )
    _, engine_day = replay(*inputs).daily_ledger
    _, oracle_day = oracle_replay(*inputs)["daily"]

    assert engine_day.date == oracle_day["date"] == date(2026, 1, 5)
    assert engine_day.cash_close == ZERO
    assert abs(oracle_day["cash_close"] - engine_day.cash_close) <= TOLERANCE
    assert engine_day.cash_constraint is oracle_day["cash_constraint"] is True
    assert engine_day.lambda_applied < ONE
    assert oracle_day["lambda_applied"] < ONE


def _fixed_point(units, places):
    scale = 10**places
    return f"{units // scale}.{units % scale:0{places}d}"


def _scenario(rng):
    symbols = [f"ASSET{index}" for index in range(rng.randint(1, 5))]
    last_close = {symbol: rng.randint(5000, 20000) for symbol in symbols}
    prices = []
    for _ in range(rng.randint(3, 12)):
        bars = {}
        for symbol in symbols:
            base = last_close[symbol]
            max_move = base * 8 // 100
            open_cents = base + rng.randint(-max_move, max_move)
            max_move = open_cents * 8 // 100
            close_cents = open_cents + rng.randint(-max_move, max_move)
            bars[symbol] = (_fixed_point(open_cents, 2), _fixed_point(close_cents, 2))
            last_close[symbol] = close_cents
        prices.append(bars)

    decisions = {}
    count = rng.randint(0, min(4, len(prices) - 1))
    for index in rng.sample(range(len(prices) - 1), count):
        places = rng.randint(2, 4)
        scale = 10**places
        budget = rng.choice((0, scale, rng.randrange(scale)))
        cuts = sorted(rng.randint(0, budget) for _ in symbols[1:])
        cuts = [0, *cuts, budget]
        decisions[index] = {
            symbol: _fixed_point(end - start, places)
            for symbol, start, end in zip(symbols, cuts[:-1], cuts[1:], strict=True)
            if end > start
        }

    config = RunConfig(D(rng.randint(1000, 100000)), D(rng.randint(0, 300)), D(rng.randint(0, 300)))
    return _inputs(prices, decisions, config)


@pytest.fixture(scope="module")
def scenario_results():
    results = []
    for seed in SEEDS:
        rng = Random(seed)
        for _ in range(BATCH_SIZE):
            inputs = _scenario(rng)
            oracle = oracle_replay(*inputs)
            result = replay(*inputs)
            engine = {
                "daily": result.daily_ledger,
                "positions": result.positions,
                "trades": result.trades,
            }
            results.append((inputs[0], oracle, engine))
    return results


def _difference(index, day, symbol, field, expected, actual):
    return (
        f"scenario {index}, date {day}, symbol {symbol}, field {field}: "
        f"oracle={expected!s}, engine={actual!s}"
    )


def _field_mismatches(index, oracle, engine):
    """Compare one oracle/engine pair field by field (BOOK section 9.2).

    Returns (compared, exact_mismatches, tolerance_mismatches,
    max_magnitude, first_mismatch).
    """
    compared = exact_mismatches = tolerance_mismatches = 0
    max_magnitude = ZERO
    first_mismatch = None
    for section, oracle_rows in oracle.items():
        for expected, actual in zip_longest(oracle_rows, engine[section]):
            if expected is None or actual is None:
                day = actual.date if expected is None else expected["date"]
                symbol = (
                    getattr(actual, "symbol", "(portfolio)")
                    if expected is None
                    else expected.get("symbol", "(portfolio)")
                )
                fields = [(f"{section} row", expected, actual)]
            else:
                day = expected["date"]
                symbol = expected.get("symbol", "(portfolio)")
                if section == "daily":
                    expected = {**expected, **_turnovers(expected)}
                fields = [
                    (field, value, getattr(actual, field)) for field, value in expected.items()
                ]
            for field, oracle_value, engine_value in fields:
                compared += 1
                if isinstance(oracle_value, Decimal) and isinstance(engine_value, Decimal):
                    if canonical_decimal_str(oracle_value) == canonical_decimal_str(engine_value):
                        continue
                    exact_mismatches += 1
                    magnitude = abs(oracle_value - engine_value)
                    max_magnitude = max(max_magnitude, magnitude)
                    if magnitude <= TOLERANCE:
                        continue
                else:
                    if type(oracle_value) is type(engine_value) and oracle_value == engine_value:
                        continue
                    exact_mismatches += 1

                tolerance_mismatches += 1
                if first_mismatch is None:
                    first_mismatch = _difference(
                        index, day, symbol, field, oracle_value, engine_value
                    )
    return compared, exact_mismatches, tolerance_mismatches, max_magnitude, first_mismatch


def test_seeded_field_comparison(scenario_results):
    compared = exact_mismatches = tolerance_mismatches = 0
    max_magnitude = ZERO
    first_mismatch = None
    with localcontext(prec=50):
        for index, (_, oracle, engine) in enumerate(scenario_results):
            c, e, t, m, first = _field_mismatches(index, oracle, engine)
            compared += c
            exact_mismatches += e
            tolerance_mismatches += t
            max_magnitude = max(max_magnitude, m)
            if first_mismatch is None:
                first_mismatch = first

    print(
        f"{len(scenario_results)} scenarios, {compared} field comparisons, "
        f"{exact_mismatches} exact mismatches, maximum exact-mismatch magnitude {max_magnitude}, "
        f"{tolerance_mismatches} tolerance mismatches"
    )
    assert tolerance_mismatches == 0, first_mismatch
    assert max_magnitude <= TOLERANCE


def _high_commission_scenario(rng):
    """Seeded scenarios at commission rates the base batch never samples.

    BOOK section 6.3 sets no commission ceiling; at >= 10000 bps the buy
    scale can reach exactly 0 (final review R1, blocker 1). Decisions are
    full rotations so sells fund buys and the zero-cash path is exercised.
    """
    symbols = [f"ASSET{index}" for index in range(rng.randint(2, 4))]
    last_close = {symbol: rng.randint(5000, 20000) for symbol in symbols}
    prices = []
    for _ in range(rng.randint(3, 8)):
        bars = {}
        for symbol in symbols:
            base = last_close[symbol]
            max_move = base * 8 // 100
            open_cents = base + rng.randint(-max_move, max_move)
            max_move = open_cents * 8 // 100
            close_cents = open_cents + rng.randint(-max_move, max_move)
            bars[symbol] = (_fixed_point(open_cents, 2), _fixed_point(close_cents, 2))
            last_close[symbol] = close_cents
        prices.append(bars)

    decisions = {}
    count = rng.randint(1, min(4, len(prices) - 1))
    for index in rng.sample(range(len(prices) - 1), count):
        places = rng.randint(2, 4)
        scale = 10**places
        budget = rng.choice((scale, scale, rng.randrange(scale)))
        cuts = sorted(rng.randint(0, budget) for _ in symbols[1:])
        cuts = [0, *cuts, budget]
        decisions[index] = {
            symbol: _fixed_point(end - start, places)
            for symbol, start, end in zip(symbols, cuts[:-1], cuts[1:], strict=True)
            if end > start
        }

    commission = rng.choice((0, 300, 5000, 9999, 10000, 10001, 15000, 20000, 30000))
    config = RunConfig(D(rng.randint(1000, 100000)), D(commission), D(rng.randint(0, 300)))
    return _inputs(prices, decisions, config)


def _trades_parity(index, oracle_trades, engine_trades):
    """Key-based trade comparison for residue-scale row flips.

    At extreme commission rates the two implementations' cash residues
    can land on opposite sides of zero (one clamps to exactly 0, the
    other keeps +4e-46), so a buy row with executed notional ~1e-47
    exists in one ledger only. That is rounding residue, not a semantic
    difference: matched rows are compared field by field, and a
    one-sided row is accepted only when its executed notional is at or
    below the 1e-30 tolerance. Trade keys must be unique per ledger
    (one row per date/side/symbol); a duplicate key would silently
    drop a row from the comparison. Returns (compared, exact,
    tolerance, max_magnitude, first_mismatch, residue_rows,
    max_residue_notional).
    """
    compared = exact_mismatches = tolerance_mismatches = 0
    max_magnitude = ZERO
    first_mismatch = None
    residue_rows = 0
    max_residue_notional = ZERO

    def key(row, is_oracle):
        if is_oracle:
            return (row["date"], row["side"], row["symbol"])
        return (row.date, row.side, row.symbol)

    oracle_by_key = {key(row, True): row for row in oracle_trades}
    engine_by_key = {key(row, False): row for row in engine_trades}
    assert len(oracle_by_key) == len(oracle_trades), (
        f"scenario {index}: duplicate oracle trade keys"
    )
    assert len(engine_by_key) == len(engine_trades), (
        f"scenario {index}: duplicate engine trade keys"
    )
    for trade_key in sorted(set(oracle_by_key) | set(engine_by_key), key=str):
        expected = oracle_by_key.get(trade_key)
        actual = engine_by_key.get(trade_key)
        if expected is None or actual is None:
            row = expected if actual is None else actual
            qty = row["executed_qty"] if actual is None else row.executed_qty
            price = row["execution_price"] if actual is None else row.execution_price
            compared += 1
            if abs(qty * price) <= TOLERANCE:
                residue_rows += 1
                max_residue_notional = max(max_residue_notional, abs(qty * price))
                continue
            tolerance_mismatches += 1
            if first_mismatch is None:
                first_mismatch = _difference(
                    index, trade_key[0], trade_key[2], "trades row", expected, actual
                )
            continue
        for field, oracle_value in expected.items():
            engine_value = getattr(actual, field)
            compared += 1
            if isinstance(oracle_value, Decimal) and isinstance(engine_value, Decimal):
                if canonical_decimal_str(oracle_value) == canonical_decimal_str(engine_value):
                    continue
                exact_mismatches += 1
                magnitude = abs(oracle_value - engine_value)
                max_magnitude = max(max_magnitude, magnitude)
                if magnitude <= TOLERANCE:
                    continue
            else:
                if type(oracle_value) is type(engine_value) and oracle_value == engine_value:
                    continue
                exact_mismatches += 1
            tolerance_mismatches += 1
            if first_mismatch is None:
                first_mismatch = _difference(
                    index, trade_key[0], trade_key[2], field, oracle_value, engine_value
                )
    return (
        compared,
        exact_mismatches,
        tolerance_mismatches,
        max_magnitude,
        first_mismatch,
        residue_rows,
        max_residue_notional,
    )


def test_high_commission_oracle_parity():
    compared = exact_mismatches = tolerance_mismatches = 0
    max_magnitude = ZERO
    first_mismatch = None
    fail_closed = 0
    zero_scale_days = 0
    residue_rows = 0
    max_residue_notional = ZERO
    scenarios = 0
    with localcontext(prec=50):
        for seed in (20261222, 20261223):
            rng = Random(seed)
            for index in range(60):
                inputs = _high_commission_scenario(rng)
                scenarios += 1
                try:
                    result = replay(*inputs)
                except InvariantError as error:
                    # Fail-closed parity: the oracle must reject the same
                    # input (sell commissions exceeding available cash).
                    assert "sell commissions exceed available cash" in str(error), (
                        f"seed {seed} scenario {index}: unexpected engine failure {error}"
                    )
                    with pytest.raises(ValueError, match="sell commissions exceed available cash"):
                        oracle_replay(*inputs)
                    fail_closed += 1
                    continue
                oracle = oracle_replay(*inputs)
                engine = {
                    "daily": result.daily_ledger,
                    "positions": result.positions,
                    "trades": result.trades,
                }
                assert all(trade.executed_qty != ZERO for trade in result.trades), (
                    f"seed {seed} scenario {index}: zero-quantity trade row emitted"
                )
                zero_scale_days += sum(
                    1 for row in result.daily_ledger if row.lambda_applied == ZERO
                )
                ledger_oracle = {"daily": oracle["daily"], "positions": oracle["positions"]}
                ledger_engine = {"daily": engine["daily"], "positions": engine["positions"]}
                c, e, t, m, first = _field_mismatches(index, ledger_oracle, ledger_engine)
                compared += c
                exact_mismatches += e
                tolerance_mismatches += t
                max_magnitude = max(max_magnitude, m)
                if first_mismatch is None:
                    first_mismatch = first
                c, e, t, m, first, residue, residue_notional = _trades_parity(
                    index, oracle["trades"], result.trades
                )
                compared += c
                exact_mismatches += e
                tolerance_mismatches += t
                max_magnitude = max(max_magnitude, m)
                residue_rows += residue
                max_residue_notional = max(max_residue_notional, residue_notional)
                if first_mismatch is None:
                    first_mismatch = first

    print(
        f"{scenarios} high-commission scenarios ({fail_closed} fail-closed parity, "
        f"{zero_scale_days} lambda==0 days, {residue_rows} residue trade rows, "
        f"max residue notional {max_residue_notional}), "
        f"{compared} field comparisons, {exact_mismatches} exact mismatches, "
        f"maximum exact-mismatch magnitude {max_magnitude}, "
        f"{tolerance_mismatches} tolerance mismatches"
    )
    assert max_residue_notional <= TOLERANCE
    assert tolerance_mismatches == 0, first_mismatch
    assert max_magnitude <= TOLERANCE
    # The batch must actually reach the buy_scale == 0 path it exists for.
    assert zero_scale_days > 0


def test_seeded_accounting_invariants(scenario_results):
    with localcontext(prec=50):
        for index, (calendar, oracle, engine) in enumerate(scenario_results):
            for name, daily, positions in (
                ("oracle", oracle["daily"], oracle["positions"]),
                (
                    "engine",
                    [vars(row) for row in engine["daily"]],
                    [vars(row) for row in engine["positions"]],
                ),
            ):
                close_values = defaultdict(list)
                for position in positions:
                    day, symbol = position["date"], position["symbol"]
                    shares = position["shares_close"]
                    assert shares >= ZERO, f"scenario {index}, {name}, {day}, {symbol}: {shares=}"
                    close_values[day].append(shares * calendar.bars[day, symbol].close)

                for row in daily:
                    day = row["date"]
                    location = f"scenario {index}, {name}, {day}"
                    cash = row["cash_close"]
                    assert cash >= ZERO, f"{location}: {cash=}"
                    expected_open = (
                        row["pretrade_equity"] - row["commission_total"] - row["slippage_total"]
                    )
                    post_trade = row["post_trade_equity"]
                    assert abs(post_trade - expected_open) <= TOLERANCE, (
                        f"{location}: {post_trade=}, {expected_open=}"
                    )
                    expected_close = cash + sum(close_values[day], ZERO)
                    # Exact share/cash arithmetic can carry balances past 50
                    # digits; recomputation may differ in last digits.
                    assert abs(row["equity_close"] - expected_close) <= TOLERANCE, (
                        f"{location}: equity_close={row['equity_close']}, {expected_close=}"
                    )


def test_restored_residue_sell_keeps_canonical_trade_order():
    # Final review R2 non-blocking 1: on a day with both a restored
    # residue sell (AAA) and a kept sell (BBB), the oracle appended the
    # restored sell at the end of its orders dict and emitted
    # [SELL BBB, SELL AAA] while the engine emits alphabetical
    # [SELL AAA, SELL BBB], breaking positional trade comparison. Both
    # ledgers must emit trades in canonical symbol order.
    prices = [{"AAA": ("1", "1"), "BBB": ("1", "1"), "CCC": ("1", "1")}] * 3
    decisions = {
        0: {"AAA": "0.5", "BBB": "0.5"},
        1: {"AAA": "0.4" + "9" * 44, "BBB": "0.4", "CCC": "0.1" + "0" * 43 + "1"},
    }
    calendar, schedule, config = _inputs(prices, decisions, RunConfig(D(100), ZERO, ZERO))
    result = replay(calendar, schedule, config)
    oracle = oracle_replay(calendar, schedule, config)

    engine_keys = [(t.date, t.side, t.symbol) for t in result.trades]
    oracle_keys = [(t["date"], t["side"], t["symbol"]) for t in oracle["trades"]]
    assert engine_keys == oracle_keys
    day3_sells = [symbol for _, side, symbol in engine_keys if side == "SELL"]
    assert day3_sells == ["AAA", "BBB"]
    for engine_trade, oracle_trade in zip(result.trades, oracle["trades"], strict=True):
        assert abs(engine_trade.executed_qty - oracle_trade["executed_qty"]) <= TOLERANCE
    assert result.daily_ledger[2].lambda_applied == ONE
    assert result.daily_ledger[2].cash_constraint is False
`````
<!-- END FILE: tests/test_oracle.py -->

