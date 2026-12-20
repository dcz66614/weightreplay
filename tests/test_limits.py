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
