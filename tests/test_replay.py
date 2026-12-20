import hashlib
import json
from datetime import date
from decimal import ROUND_UP, Decimal, localcontext
from unittest.mock import patch

import pytest

from weightreplay.contracts import (
    InputValidationError,
    InvariantError,
    PriceBar,
    PriceCalendar,
    RunConfig,
    TargetRecord,
    TargetSchedule,
)
from weightreplay.engine.execution import ExecutionOutcome
from weightreplay.engine.replay import canonical_prices, replay
from weightreplay.validation import build_price_calendar

ZERO = Decimal(0)
ONE = Decimal(1)
CONFIG = RunConfig(Decimal(1000), Decimal(10), Decimal(5))
EMPTY_SCHEDULE = TargetSchedule("USD", ())


@pytest.fixture
def calendar() -> PriceCalendar:
    dates = (date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7))
    bars = [
        PriceBar(day, symbol, Decimal(base + index), Decimal(base + 2 * index + 1))
        for index, day in enumerate(dates)
        for symbol, base in (("BBB", 30), ("AAA", 10))
    ]
    return build_price_calendar(bars)


def test_first_close_establishes_cash(calendar):
    first_day = calendar.dates[0]
    first_day_calendar = build_price_calendar(
        [calendar.bars[first_day, symbol] for symbol in calendar.symbols]
    )
    with patch("weightreplay.engine.replay.execute_day") as execute:
        result = replay(first_day_calendar, EMPTY_SCHEDULE, CONFIG)

    execute.assert_not_called()
    (row,) = result.daily_ledger
    assert row.date == first_day
    assert (
        row.pretrade_equity == row.post_trade_equity == row.equity_close == CONFIG.initial_capital
    )
    assert row.cash_close == CONFIG.initial_capital
    assert row.holdings_value_close == ZERO
    assert row.daily_return is None
    assert row.buy_notional == row.sell_notional == ZERO
    assert row.buy_turnover == row.sell_turnover == row.gross_turnover == ZERO
    assert row.commission_total == row.slippage_total == ZERO
    assert row.lambda_applied is None
    assert not row.cash_constraint
    assert not row.target_executed
    assert row.target_cash_weight == row.executed_cash_weight == row.drifted_cash_weight == ONE
    assert result.trades == ()
    assert [position.symbol for position in result.positions] == list(calendar.symbols)
    for position in result.positions:
        assert position.shares_close == position.market_value_close == ZERO
        assert position.target_weight == position.executed_weight == position.drifted_weight == ZERO


def test_target_executes_on_next_trading_day_and_carries_forward(calendar):
    schedule = TargetSchedule("USD", (TargetRecord(calendar.dates[0], {}),))
    result = replay(calendar, schedule, CONFIG)

    assert [row.target_executed for row in result.daily_ledger] == [False, True, False, False]
    assert [row.lambda_applied for row in result.daily_ledger] == [None, ONE, None, None]
    assert all(row.target_cash_weight == ONE for row in result.daily_ledger)
    assert all(position.target_weight == ZERO for position in result.positions)
    assert result.trades == ()


def test_nonzero_target_trades_at_the_next_open(calendar):
    schedule = TargetSchedule("USD", (TargetRecord(calendar.dates[0], {"AAA": Decimal("0.55")}),))
    result = replay(calendar, schedule, CONFIG)

    (trade,) = result.trades
    assert (trade.date, trade.symbol, trade.side) == (calendar.dates[1], "AAA", "BUY")
    assert trade.reference_price == Decimal(11)
    assert trade.requested_qty == trade.executed_qty == Decimal(50)
    assert trade.lambda_applied == ONE
    assert [row.target_executed for row in result.daily_ledger] == [False, True, False, False]
    assert [position.shares_close for position in result.positions if position.symbol == "AAA"] == [
        ZERO,
        Decimal(50),
        Decimal(50),
        Decimal(50),
    ]


def test_no_targets_keep_cash_equity_constant(calendar):
    result = replay(calendar, EMPTY_SCHEDULE, CONFIG)

    assert result.trades == ()
    assert [row.equity_close for row in result.daily_ledger] == [CONFIG.initial_capital] * 4
    assert [row.daily_return for row in result.daily_ledger] == [None, ZERO, ZERO, ZERO]
    assert all(
        not row.target_executed and row.lambda_applied is None for row in result.daily_ledger
    )
    summary = result.summary
    assert summary.initial_capital == summary.final_equity == CONFIG.initial_capital
    assert summary.total_return == summary.max_drawdown == ZERO
    assert summary.total_commission == summary.total_slippage_cost == ZERO
    assert summary.total_buy_notional == summary.total_sell_notional == ZERO
    assert summary.trading_days == 4
    assert summary.return_count == 3
    assert summary.trade_count == summary.cash_constraint_days == 0
    assert summary.cagr == ZERO
    assert summary.volatility is summary.sharpe is None
    assert result.first_divergence is None


def test_cash_weight_stays_one_as_prices_move(calendar):
    result = replay(calendar, EMPTY_SCHEDULE, CONFIG)
    first, second = [position for position in result.positions if position.symbol == "AAA"][:2]

    assert first.close != second.close
    assert all(row.drifted_cash_weight == ONE for row in result.daily_ledger)
    assert all(position.drifted_weight == ZERO for position in result.positions)


def test_replay_is_deterministic_under_caller_decimal_context(calendar):
    config = RunConfig(Decimal("1000.12345"), CONFIG.commission_bps, CONFIG.slippage_bps)
    first = replay(calendar, EMPTY_SCHEDULE, config)
    with localcontext() as context:
        context.prec = 3
        context.rounding = ROUND_UP
        second = replay(calendar, EMPTY_SCHEDULE, config)
        assert (context.prec, context.rounding) == (3, ROUND_UP)

    assert first.run_id == second.run_id
    assert first.daily_ledger == second.daily_ledger
    assert first == second


def test_supplied_hashes_determine_run_id(calendar):
    hashes = {
        "targets_sha256": "a" * 64,
        "prices_sha256": "b" * 64,
        "config_sha256": "c" * 64,
    }
    expected_id = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode("utf-8")).hexdigest()

    result = replay(calendar, EMPTY_SCHEDULE, CONFIG, input_hashes=hashes)

    assert result.input_hashes == hashes
    assert result.run_id == expected_id


def test_canonical_prices_sort_and_normalize_decimals():
    day = date(2026, 1, 2)
    calendar = build_price_calendar(
        [PriceBar(day, "BBB", Decimal("20.0"), ONE), PriceBar(day, "AAA", ONE, Decimal("2E+1"))]
    )

    assert canonical_prices(calendar) == "2026-01-02,AAA,1,20\n2026-01-02,BBB,20,1"


def test_negative_cash_raises_invariant_error(calendar):
    outcome = ExecutionOutcome(
        trades=[],
        cash_after=-ONE,
        shares_after=dict.fromkeys(calendar.symbols, ZERO),
        buy_notional=ZERO,
        sell_notional=ZERO,
        commission_total=ZERO,
        slippage_total=ZERO,
        lambda_applied=None,
        cash_constraint=False,
    )
    with (
        patch("weightreplay.engine.replay.execute_day", return_value=outcome),
        pytest.raises(InvariantError, match="cash balance is negative"),
    ):
        replay(calendar, EMPTY_SCHEDULE, CONFIG)


def test_last_day_decision_fails_validation_before_execution(calendar):
    schedule = TargetSchedule("USD", (TargetRecord(calendar.dates[-1], {}),))
    with (
        patch("weightreplay.engine.replay.execute_day") as execute,
        pytest.raises(InputValidationError, match="no next trading day"),
    ):
        replay(calendar, schedule, CONFIG)

    execute.assert_not_called()


def test_future_prices_do_not_change_earlier_ledger_rows(calendar):
    last_day = calendar.dates[-1]
    updated = build_price_calendar(
        [
            PriceBar(bar.date, bar.symbol, bar.open * 2, bar.close * 3)
            if bar.date == last_day
            else bar
            for bar in calendar.bars.values()
        ]
    )

    first = replay(calendar, EMPTY_SCHEDULE, CONFIG)
    second = replay(updated, EMPTY_SCHEDULE, CONFIG)

    assert first.daily_ledger[:3] == second.daily_ledger[:3]
    assert first.run_id != second.run_id
