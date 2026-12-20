from datetime import date, timedelta
from decimal import Decimal, localcontext

import pytest

from weightreplay.contracts import (
    InvariantError,
    PriceBar,
    ReplayResult,
    RunConfig,
    TargetRecord,
    TargetSchedule,
)
from weightreplay.engine.execution import _settle_cash, execute_day
from weightreplay.engine.replay import replay
from weightreplay.engine.state import PortfolioState
from weightreplay.validation import build_price_calendar

D = Decimal
ZERO = D(0)
ONE = D(1)
FIRST_DAY = date(2026, 1, 5)
NO_COSTS = RunConfig(D(10000), ZERO, ZERO)
BOOK_COSTS = RunConfig(D(10000), D(10), D(5))
HIGH_COSTS = RunConfig(D(10000), D(500), D(500))


def _replay(
    daily_prices: list[dict[str, tuple[int, int]]],
    decisions: dict[int, dict[str, Decimal]],
    config: RunConfig,
) -> ReplayResult:
    days = [FIRST_DAY + timedelta(days=index) for index in range(len(daily_prices))]
    calendar = build_price_calendar(
        [
            PriceBar(day, symbol, D(open_price), D(close_price))
            for day, prices in zip(days, daily_prices, strict=True)
            for symbol, (open_price, close_price) in prices.items()
        ]
    )
    schedule = TargetSchedule(
        "USD", tuple(TargetRecord(days[index], weights) for index, weights in decisions.items())
    )
    return replay(calendar, schedule, config)


def test_book_canonical_example():
    result = _replay(
        [{"AAA": (100, 100)}, {"AAA": (100, 110)}],
        {0: {"AAA": D("0.50")}},
        BOOK_COSTS,
    )

    (trade,) = result.trades
    assert trade.requested_qty == trade.executed_qty == D(50)
    assert trade.reference_price == D(100)
    assert trade.execution_price == D("100.05")
    assert trade.notional_reference == D(5000)
    assert trade.commission == D("5.0025")
    assert trade.slippage_cost == D("2.50")
    row = result.daily_ledger[1]
    assert row.cash_close == D("4992.4975")
    assert row.equity_close == D("10492.4975")
    assert row.daily_return == D("0.04924975")
    assert row.buy_turnover == row.gross_turnover == D("0.5")
    assert row.sell_turnover == ZERO


def test_sell_proceeds_fund_full_buy():
    result = _replay(
        [{"BBB": (50, 50), "AAA": (100, 100)}] * 3,
        {0: {"AAA": D("0.8")}, 1: {"BBB": ONE}},
        NO_COSTS,
    )

    assert result.daily_ledger[1].cash_close == D(2000)
    row = result.daily_ledger[2]
    sell, buy = [trade for trade in result.trades if trade.date == row.date]
    assert (sell.symbol, sell.side, buy.symbol, buy.side) == ("AAA", "SELL", "BBB", "BUY")
    assert sell.requested_qty == sell.executed_qty == D(-80)
    assert sell.lambda_applied is None
    assert buy.requested_qty == buy.executed_qty == D(200)
    assert buy.notional_reference == D(10000)
    assert buy.lambda_applied == row.lambda_applied == ONE
    assert not row.cash_constraint
    assert row.cash_close == ZERO


def test_expensive_buys_share_one_cash_constraint_scale():
    result = _replay(
        [{"AAA": (100, 100), "BBB": (50, 50), "CCC": (25, 25)}] * 3,
        {0: {"AAA": D("0.6")}, 1: {"CCC": D("0.4"), "BBB": D("0.4"), "AAA": D("0.2")}},
        HIGH_COSTS,
    )

    row = result.daily_ledger[2]
    sell, buy_bbb, buy_ccc = [trade for trade in result.trades if trade.date == row.date]
    assert [trade.symbol for trade in (sell, buy_bbb, buy_ccc)] == ["AAA", "BBB", "CCC"]
    assert sell.requested_qty == sell.executed_qty == D("-41.23")
    assert sell.execution_price == D(95)
    assert sell.commission == D("195.8425")
    assert sell.slippage_cost == D("206.15")
    # Day 1 cash is 10000 - 6000 * 1.05² = 3385. Selling 4123 at reference prices
    # nets 4123 * 0.95² = 3721.0075. Requested buys cost 7508 * 1.05² = 8277.57.
    with localcontext(prec=50):
        expected_scale = D("7106.0075") / D("8277.57")
        assert buy_bbb.requested_qty == D("75.08")
        assert buy_ccc.requested_qty == D("150.16")
        # Executed quantities use exact multiplication; compare to the
        # prec-50 hand product within rounding residue.
        assert abs(buy_bbb.executed_qty - D("75.08") * expected_scale) <= D("1e-40")
        assert buy_bbb.executed_qty <= buy_bbb.requested_qty
        assert abs(buy_ccc.executed_qty - D("150.16") * expected_scale) <= D("1e-40")
    assert buy_bbb.lambda_applied == buy_ccc.lambda_applied == row.lambda_applied == expected_scale
    assert row.lambda_applied < ONE
    assert row.cash_constraint
    assert ZERO <= row.cash_close < D("1e-30")
    for position in result.positions:
        if position.date == row.date and position.symbol in {"BBB", "CCC"}:
            assert position.executed_weight < position.target_weight == D("0.4")


def test_zero_costs_hit_targets_and_keep_residual_cash():
    weights = {"AAA": D("0.25"), "BBB": D("0.35")}
    result = _replay(
        [{"AAA": (3, 3), "BBB": (8, 8)}] * 3,
        {0: weights, 1: weights},
        RunConfig(D(1200), ZERO, ZERO),
    )

    day_one, day_two = result.daily_ledger[1:]
    assert day_one.cash_close == D(480)  # 1200 - 300 - 420
    assert day_one.commission_total == day_one.slippage_total == ZERO
    with localcontext(prec=50):
        assert day_one.cash_close == (ONE - sum(weights.values())) * day_one.pretrade_equity
        for position in result.positions:
            if position.date == day_one.date:
                assert abs(position.executed_weight - weights[position.symbol]) < D("1e-40")
    assert day_two.target_executed
    assert day_two.lambda_applied == ONE
    assert day_two.cash_close == day_one.cash_close
    assert len(result.trades) == 2
    assert all(trade.date == day_one.date for trade in result.trades)


def test_empty_target_exits_all_holdings():
    result = _replay(
        [{"AAA": (100, 100)}, {"AAA": (100, 110)}, {"AAA": (120, 120)}],
        {0: {"AAA": D("0.5")}, 1: {}},
        BOOK_COSTS,
    )

    row = result.daily_ledger[2]
    sell = result.trades[-1]
    assert sell.side == "SELL"
    assert sell.requested_qty == sell.executed_qty == D(-50)
    assert sell.execution_price == D("119.94")
    assert sell.notional_reference == D(6000)
    assert sell.commission == D("5.997")
    assert sell.slippage_cost == D(3)
    assert result.positions[-1].shares_close == ZERO
    assert row.pretrade_equity == D("10992.4975")
    assert row.cash_close == D("10983.5005")  # 10992.4975 - 5.997 - 3
    assert row.buy_turnover == ZERO
    assert row.lambda_applied == ONE
    assert not row.cash_constraint
    with localcontext(prec=50):
        assert row.sell_turnover == D(6000) / D("10992.4975")


def test_day_without_target_keeps_shares_and_charges_no_fees():
    result = _replay(
        [{"AAA": (100, 100)}, {"AAA": (100, 110)}, {"AAA": (105, 120)}],
        {0: {"AAA": D("0.5")}},
        BOOK_COSTS,
    )

    day_one, day_two = result.daily_ledger[1:]
    assert not day_two.target_executed
    assert day_two.lambda_applied is None
    assert not day_two.cash_constraint
    assert [position.shares_close for position in result.positions] == [ZERO, D(50), D(50)]
    assert day_two.cash_close == day_one.cash_close
    assert day_two.commission_total == day_two.slippage_total == ZERO
    assert all(trade.date != day_two.date for trade in result.trades)


def test_accounting_identities_across_rebalances_and_price_changes():
    result = _replay(
        [
            {"AAA": (11, 12), "BBB": (19, 18), "CCC": (34, 32), "DDD": (45, 48)},
            {"AAA": (14, 15), "BBB": (19, 20), "CCC": (31, 29), "DDD": (46, 45)},
            {"AAA": (15, 13), "BBB": (17, 21), "CCC": (32, 34), "DDD": (49, 50)},
            {"AAA": (14, 15), "BBB": (25, 22), "CCC": (30, 28), "DDD": (51, 52)},
            {"AAA": (16, 17), "BBB": (23, 20), "CCC": (28, 31), "DDD": (53, 54)},
        ],
        {0: {"AAA": D("0.3"), "BBB": D("0.5")}, 1: {"DDD": D("0.5"), "CCC": D("0.5")}, 3: {}},
        BOOK_COSTS,
    )

    rotation = result.daily_ledger[2]
    assert [
        (trade.side, trade.symbol) for trade in result.trades if trade.date == rotation.date
    ] == [
        ("SELL", "AAA"),
        ("SELL", "BBB"),
        ("BUY", "CCC"),
        ("BUY", "DDD"),
    ]
    with localcontext(prec=50):
        for row in result.daily_ledger:
            positions = [position for position in result.positions if position.date == row.date]
            closing_holdings = sum(position.shares_close * position.close for position in positions)
            expected_post_trade = row.pretrade_equity - row.commission_total - row.slippage_total
            assert abs(row.post_trade_equity - expected_post_trade) <= D("1e-30")
            # Exact share arithmetic can carry balances past 50 digits; the
            # recomputed sum at context precision may differ in last digits.
            assert abs(row.equity_close - (row.cash_close + closing_holdings)) <= D("1e-30")
            assert row.cash_close >= ZERO


def test_partial_target_leaves_cash_less_execution_costs():
    result = _replay(
        [{"AAA": (100, 100), "BBB": (50, 50)}] * 2,
        {0: {"AAA": D("0.4"), "BBB": D("0.2")}},
        BOOK_COSTS,
    )

    row = result.daily_ledger[1]
    assert row.target_cash_weight == D("0.4")
    assert row.cash_close == D("3990.997")  # 4000 - 3 slippage - 6.003 commission
    with localcontext(prec=50):
        assert row.executed_cash_weight == D("3990.997") / D("9990.997")


def test_cash_constraint_clamps_negative_rounding_residue():
    result = _replay([{"AAA": (1, 1)}] * 2, {0: {"AAA": ONE}}, RunConfig(D(200), D(500), D(500)))

    row = result.daily_ledger[1]
    with localcontext(prec=50):
        expected_scale = D(200) / D("220.5")
        raw_cash = D(200) - (D(200) * expected_scale) * D("1.05") * D("1.05")
        assert -D("1e-30") < raw_cash < ZERO
    assert row.lambda_applied == expected_scale
    assert row.cash_constraint
    assert row.cash_close == ZERO


def test_cash_settle_clamps_only_sub_tolerance_residue():
    # Boundary contract of the cash-residue clamp: shortfalls strictly
    # inside (-1e-30, 0) clamp to zero; at or beyond -1e-30 they raise.
    with localcontext(prec=60):
        assert _settle_cash(D(100), D(100) + D("5e-31"), FIRST_DAY) == ZERO
        with pytest.raises(InvariantError, match="cash balance is negative"):
            _settle_cash(D(100), D(100) + D("1e-30"), FIRST_DAY)
        with pytest.raises(InvariantError, match="cash balance is negative"):
            _settle_cash(D(100), D(100) + D("2e-30"), FIRST_DAY)
        assert _settle_cash(D(100), D(40), FIRST_DAY) == D(60)


def test_zero_pretrade_equity_skips_a_nonzero_target():
    state = PortfolioState(ZERO, {"AAA": ZERO})
    with localcontext(prec=50):
        outcome = execute_day(state, {"AAA": ONE}, {"AAA": ONE}, BOOK_COSTS, FIRST_DAY)

    assert outcome.trades == []
    assert outcome.lambda_applied == ONE
    assert not outcome.cash_constraint
    assert outcome.cash_after == ZERO
    assert outcome.shares_after == {"AAA": ZERO}
