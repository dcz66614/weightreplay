from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal, localcontext

import pytest

from weightreplay.contracts import (
    DECIMAL_PRECISION,
    DIVERGENCE_TOLERANCE,
    PriceBar,
    ReplayResult,
    RunConfig,
    TargetRecord,
    TargetSchedule,
)
from weightreplay.engine.replay import replay
from weightreplay.engine.witness import find_first_divergence
from weightreplay.validation import build_price_calendar

D = Decimal
ZERO = D(0)
ONE = D(1)
HALF = D("0.5")
FIRST_DAY = date(2026, 1, 5)
NO_COSTS = RunConfig(D(10000), ZERO, ZERO)
BOOK_COSTS = RunConfig(D(10000), D(10), D(5))
HIGH_COSTS = RunConfig(D(10000), D(500), D(500))


def _replay(
    daily_prices: list[dict[str, tuple[int, int]]],
    decisions: list[dict[str, Decimal]],
    config: RunConfig,
) -> ReplayResult:
    calendar = build_price_calendar(
        [
            PriceBar(FIRST_DAY + timedelta(days=index), symbol, D(open_price), D(close_price))
            for index, prices in enumerate(daily_prices)
            for symbol, (open_price, close_price) in prices.items()
        ]
    )
    schedule = TargetSchedule(
        "USD",
        tuple(TargetRecord(day, weights) for day, weights in zip(calendar.dates, decisions)),
    )
    return replay(calendar, schedule, config)


def test_cash_constraint_witness_records_negative_gap_and_scale():
    result = _replay(
        [{"AAA": (100, 100), "BBB": (50, 50)}] * 3,
        [{"BBB": ONE}, {"AAA": HALF, "BBB": HALF}],
        HIGH_COSTS,
    )

    # Buying only BBB reaches a 100% weight even when scaled. The rotation into AAA falls short.
    day = result.daily_ledger[2]
    witness = result.first_divergence
    assert day.target_executed and day.cash_constraint
    assert witness is not None
    assert (witness.date, witness.symbol, witness.ledger_index) == (day.date, "AAA", 2)
    assert witness.reason == "CASH_CONSTRAINT"
    assert witness.target_weight == HALF
    assert witness.execution_gap < -DIVERGENCE_TOLERANCE
    assert witness.lambda_applied == day.lambda_applied
    assert witness.lambda_applied is not None and witness.lambda_applied < ONE


def test_book_cost_drag_witness_separates_execution_and_drift_gaps():
    result = _replay([{"AAA": (100, 100)}, {"AAA": (100, 110)}], [{"AAA": HALF}], BOOK_COSTS)

    witness = result.first_divergence
    assert witness is not None
    assert (witness.date, witness.symbol, witness.ledger_index) == (
        result.daily_ledger[1].date,
        "AAA",
        1,
    )
    assert witness.reason == "COST_DRAG"
    assert witness.lambda_applied == ONE
    assert witness.target_weight == HALF
    assert D("0.000375") < witness.execution_gap < D("0.000376")
    with localcontext(prec=DECIMAL_PRECISION):
        executed_weight = D(5000) / D("9992.4975")
        drifted_weight = D(5500) / D("10492.4975")
        assert witness.executed_weight == executed_weight
        assert witness.drifted_weight == drifted_weight
        assert witness.execution_gap == executed_weight - HALF
        assert witness.drift_gap == drifted_weight - executed_weight


def test_zero_cost_exact_execution_has_no_witness():
    result = _replay([{"AAA": (100, 100)}] * 2, [{"AAA": HALF}], NO_COSTS)

    assert result.daily_ledger[1].target_executed
    assert result.positions[-1].executed_weight == result.positions[-1].target_weight == HALF
    assert result.first_divergence is None


def test_first_execution_date_and_first_stored_symbol_win():
    result = _replay(
        [{"BBB": (50, 50), "AAA": (100, 100)}] * 3,
        [{"BBB": D("0.2"), "AAA": HALF}, {"BBB": HALF, "AAA": D("0.2")}],
        BOOK_COSTS,
    )

    first_day, second_day = result.daily_ledger[1:]
    assert first_day.target_executed and second_day.target_executed
    for day in (first_day, second_day):
        positions = [position for position in result.positions if position.date == day.date]
        assert len(positions) == 2
        assert all(
            abs(position.executed_weight - position.target_weight) > DIVERGENCE_TOLERANCE
            for position in positions
        )

    first_position = next(
        position for position in result.positions if position.date == first_day.date
    )
    witness = result.first_divergence
    assert witness is not None
    assert (witness.date, witness.symbol, witness.ledger_index) == (
        first_day.date,
        first_position.symbol,
        1,
    )


def test_market_drift_has_no_witness():
    result = _replay(
        [{"AAA": (100, 100)}, {"AAA": (100, 110)}, {"AAA": (120, 130)}],
        [{"AAA": HALF}],
        NO_COSTS,
    )

    _, execution_position, later_position = result.positions
    assert execution_position.executed_weight == execution_position.target_weight
    assert execution_position.drifted_weight != execution_position.executed_weight
    assert not result.daily_ledger[2].target_executed
    assert abs(later_position.executed_weight - later_position.target_weight) > DIVERGENCE_TOLERANCE
    assert later_position.drifted_weight != later_position.executed_weight
    assert result.first_divergence is None


@pytest.mark.parametrize("sign", [-1, 1])
def test_execution_gap_equal_to_tolerance_has_no_witness(sign):
    result = _replay([{"AAA": (100, 100)}] * 2, [{"AAA": HALF}], NO_COSTS)
    initial, executed = result.positions
    at_tolerance = replace(
        executed,
        executed_weight=HALF + sign * DIVERGENCE_TOLERANCE,
        execution_gap=sign * DIVERGENCE_TOLERANCE,
        drift_gap=-sign * DIVERGENCE_TOLERANCE,
    )

    assert find_first_divergence((initial, at_tolerance), result.daily_ledger) is None
