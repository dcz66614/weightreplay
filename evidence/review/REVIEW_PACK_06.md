# P054 WeightReplay — Review Pack 06 of 06

- Source tree at commit `7dfa4480058711424483fa0c5a88d01d7325aa45`. Each file is reproduced verbatim between START/END FILE markers with its SHA-256.
- Files in this pack: 5 (tests/test_replay.py … tests/test_witness.py).

<!-- START FILE: tests/test_replay.py sha256=20d467772383f057aca4ffe9e6eaab5c787c93b9dfd3f230474bf0622aeb2e7f bytes=8083 -->
## tests/test_replay.py

`````text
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
`````
<!-- END FILE: tests/test_replay.py -->

<!-- START FILE: tests/test_review_regressions.py sha256=de35f8743034d7e2ff85d1b8bf5686abe262833c2b679c7588853e0dcfb0aa23 bytes=15517 -->
## tests/test_review_regressions.py

`````text
"""Regressions for independent-review findings R-P0-1 and R-P1-1..R-P1-3.

Each test reproduces the reviewer's concrete case from
evidence/review/INDEPENDENT_REVIEW.md and asserts the spec-correct outcome.
The final-review R1 regressions (blockers 1-2, Gemini 2026-12-20) and the
R2 regression (blocker 1) live at the end of this file; the verdicts are
archived in evidence/review/FINAL_REVIEW_R1.md and
evidence/review/FINAL_REVIEW_R2.md.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from tests.oracle_reference import oracle_replay
from weightreplay.cli import main as cli_main
from weightreplay.contracts import (
    InvariantError,
    PriceBar,
    RunConfig,
    TargetRecord,
    TargetSchedule,
    canonical_decimal_str,
)
from weightreplay.engine.replay import replay
from weightreplay.validation import build_price_calendar

D = Decimal


def _days(count: int) -> list[date]:
    return [date(2026, 1, 1) + timedelta(days=i) for i in range(count)]


def _single_asset(closes: list[str], opens: list[str] | None = None):
    days = _days(len(closes))
    opens = opens or ["1"] * len(closes)
    bars = [
        PriceBar(days[i], "A", D(opens[i]), D(closes[i])) for i in range(len(closes))
    ]
    return days, build_price_calendar(bars)


def _schedule(pairs: list[tuple[date, dict[str, str]]]) -> TargetSchedule:
    return TargetSchedule(
        "USD",
        tuple(TargetRecord(d, {s: D(w) for s, w in weights.items()}) for d, weights in pairs),
    )


def test_r_p0_1_partial_sale_preserves_tiny_residual_position():
    # Closes [1, 1, 1e60]; buy 100 shares day 2, sell down to 1e-58 shares
    # day 3. The residual is worth 100 at the day-3 close, so equity is 200.
    days, calendar = _single_asset(["1", "1", "1e60"])
    schedule = _schedule([(days[0], {"A": "1"}), (days[1], {"A": "1e-60"})])
    config = RunConfig(D(100), D(0), D(0))

    result = replay(calendar, schedule, config)
    day3 = next(p for p in result.positions if p.date == days[2])
    assert day3.shares_close == D("1e-58")
    assert canonical_decimal_str(result.summary.final_equity) == "200"
    assert result.daily_ledger[2].cash_close > 0

    oracle = oracle_replay(calendar, schedule, config)
    oracle_day3 = next(p for p in oracle["positions"] if p["date"] == days[2])
    assert oracle_day3["shares_close"] == D("1e-58")
    assert abs(oracle["daily"][2]["equity_close"] - result.summary.final_equity) <= D("1e-30")


def test_r_p0_1_buy_side_magnitude_gap_preserves_shares():
    # Tiny holding first (1e-58 shares), then a full-weight target at a huge
    # price: q* = 200 / 1e60 = 2e-58 shares exactly.
    days, calendar = _single_asset(
        ["1", "1e60", "1e60"], opens=["1", "1", "1e60"]
    )
    schedule = _schedule([(days[0], {"A": "1e-60"}), (days[1], {"A": "1"})])
    config = RunConfig(D(100), D(0), D(0))

    result = replay(calendar, schedule, config)
    day3 = next(p for p in result.positions if p.date == days[2])
    assert day3.shares_close == D("2e-58")
    assert canonical_decimal_str(result.summary.final_equity) == "200"


def test_r_p1_1_extreme_growth_cagr_is_finite_and_cli_succeeds(tmp_path):
    days, calendar = _single_asset(["1", "20"])
    schedule = _schedule([(days[0], {"A": "1"})])
    result = replay(calendar, schedule, RunConfig(D(100), D(0), D(0)))
    assert result.summary.final_equity == D(2000)
    assert result.summary.total_return == D(19)
    assert result.summary.cagr is not None
    assert result.summary.cagr > D("1e300")  # 20^252 - 1 ~ 10^327
    assert result.summary.volatility is None
    assert result.summary.sharpe is None

    (tmp_path / "prices.csv").write_text(
        "date,symbol,open,close\n2026-01-01,A,1,1\n2026-01-02,A,1,20\n"
    )
    (tmp_path / "targets.json").write_text(
        '{"schema":"weightreplay.targets/v1","base_currency":"USD",'
        '"schedule":[{"decision_date":"2026-01-01","weights":{"A":"1"}}]}'
    )
    (tmp_path / "config.json").write_text(
        '{"initial_capital":"100","commission_bps":"0","slippage_bps":"0"}'
    )
    out = tmp_path / "out"
    code = cli_main(
        [
            "replay",
            "--prices", str(tmp_path / "prices.csv"),
            "--targets", str(tmp_path / "targets.json"),
            "--config", str(tmp_path / "config.json"),
            "--out", str(out),
        ]
    )
    assert code == 0
    assert (out / "result.json").exists()


def test_r_p1_1_unrepresentable_returns_make_risk_metrics_unavailable():
    # A 1e400 daily return cannot enter binary float; volatility/Sharpe
    # must degrade to None instead of raising or producing inf/nan.
    days, calendar = _single_asset(["1", "1e400", "1e400"])
    schedule = _schedule([(days[0], {"A": "1"})])
    result = replay(calendar, schedule, RunConfig(D(100), D(0), D(0)))
    assert result.summary.volatility is None
    assert result.summary.sharpe is None
    assert result.summary.cagr is not None


def test_r_p1_2_zero_equity_day_has_undefined_return():
    days, calendar = _single_asset(["1", "1", "1", "1"])
    schedule = _schedule([(days[0], {"A": "1"}), (days[1], {})])
    result = replay(calendar, schedule, RunConfig(D(100), D(10000), D(0)))
    equities = [row.equity_close for row in result.daily_ledger]
    assert equities[2] == 0  # liquidation commission consumes all proceeds
    assert result.daily_ledger[3].daily_return is None
    assert result.summary.return_count == 2  # days 2 and 3 only; day 4 undefined
    assert result.summary.final_equity == 0
    assert result.summary.cagr == D(-1)


def test_r_p1_3_commission_above_100pct_affordable_buy_succeeds():
    days, calendar = _single_asset(["1", "1"])
    schedule = _schedule([(days[0], {"A": "0.1"})])
    result = replay(calendar, schedule, RunConfig(D(100), D(10001), D(0)))
    # Buy 10 shares at 1, commission 10.001 -> cash 79.999.
    assert result.daily_ledger[1].cash_close == D("79.999")
    assert result.trades[0].commission == D("10.001")


def test_r_p1_3_sell_commissions_exceeding_cash_fail_closed():
    days, calendar = _single_asset(["1", "1", "1"])
    schedule = _schedule([(days[0], {"A": "1"}), (days[1], {})])
    # Entry at 20000 bps: lambda scales the buy; then the exit sell's
    # commission (200% of proceeds) exceeds available cash -> fail closed.
    with pytest.raises(InvariantError, match="sell commissions exceed available cash"):
        replay(calendar, schedule, RunConfig(D(100), D(20000), D(0)))


def test_dust_retarget_records_no_spurious_cash_constraint():
    # Re-targeting 100% after a price fall with only rounding-residue cash
    # left must not manufacture a dust buy scaled by lambda: the delta is
    # division residue (<=1e-40 relative), treated as no trade.
    days, calendar = _single_asset(
        ["100", "110", "90", "95"], opens=["100", "100", "110", "90"]
    )
    schedule = _schedule(
        [(days[0], {"A": "1"}), (days[1], {"A": "1"}), (days[2], {"A": "1"})]
    )
    result = replay(calendar, schedule, RunConfig(D(10000), D(10), D(5)))
    for row in result.daily_ledger[2:]:
        assert row.lambda_applied == D(1)
        assert not row.cash_constraint
        assert row.buy_notional == 0 and row.sell_notional == 0
    assert result.summary.cash_constraint_days == 1  # only the initial entry


def test_r_p1_3_sell_with_ample_cash_and_150pct_commission():
    days, calendar = _single_asset(["1", "1", "1"])
    schedule = _schedule([(days[0], {"A": "0.1"}), (days[1], {})])
    result = replay(calendar, schedule, RunConfig(D(100), D(15000), D(0)))
    # Day 2: buy 10 @1, fee 15 -> cash 75. Day 3: sell 10 @1, fee 15,
    # net proceeds -5 -> cash 70, shares 0.
    assert result.daily_ledger[1].cash_close == D(75)
    assert result.daily_ledger[2].cash_close == D(70)
    assert result.positions[-1].shares_close == 0


def _two_assets_flat():
    days = _days(3)
    bars = [
        PriceBar(day, symbol, D(1), D(1)) for day in days for symbol in ("AAA", "BBB")
    ]
    return days, build_price_calendar(bars)


def test_r1_blocker1_zero_buy_scale_emits_no_phantom_trade():
    # Final review R1 blocker 1: at 10000 bps commission the day-3 sell's
    # commission consumes all proceeds, buy_scale is exactly 0, and the
    # engine must not emit a zero-quantity BUY row (BOOK sections 5.4,
    # 6.4, 9.2). The day still records lambda 0 + CASH_CONSTRAINT
    # (section 5.7 invariant 7).
    days, calendar = _two_assets_flat()
    schedule = _schedule(
        [(days[0], {"AAA": "1"}), (days[1], {"AAA": "0.5", "BBB": "0.5"})]
    )
    config = RunConfig(D(100), D(10000), D(0))
    result = replay(calendar, schedule, config)

    assert [(t.side, t.symbol) for t in result.trades] == [
        ("BUY", "AAA"),
        ("SELL", "AAA"),
    ]
    assert result.summary.trade_count == 2
    assert all(t.executed_qty != 0 for t in result.trades)
    day3 = result.daily_ledger[2]
    assert day3.lambda_applied == D(0)
    assert day3.cash_constraint is True
    assert day3.cash_close == D(0)

    oracle = oracle_replay(calendar, schedule, config)
    assert len(oracle["trades"]) == len(result.trades)
    assert oracle["daily"][2]["lambda_applied"] == D(0)
    assert oracle["daily"][2]["cash_constraint"] is True


def test_r1_blocker1_zero_buy_scale_above_100pct_commission():
    # Same zero-scale path at 20000 bps: the exit sell's 200% commission
    # exactly consumes the cash left after entry.
    days, calendar = _two_assets_flat()
    schedule = _schedule([(days[0], {"AAA": "0.25"}), (days[1], {"BBB": "0.5"})])
    config = RunConfig(D(100), D(20000), D(0))
    result = replay(calendar, schedule, config)

    assert [(t.side, t.symbol) for t in result.trades] == [
        ("BUY", "AAA"),
        ("SELL", "AAA"),
    ]
    assert result.summary.trade_count == 2
    assert all(t.executed_qty != 0 for t in result.trades)
    assert result.daily_ledger[2].lambda_applied == D(0)
    assert result.daily_ledger[2].cash_constraint is True

    oracle = oracle_replay(calendar, schedule, config)
    assert len(oracle["trades"]) == len(result.trades)


def test_r1_blocker2_dust_rotation_records_no_spurious_cash_constraint():
    # Final review R1 blocker 2: a zero-cost rotation of 1e-45 of equity
    # from a full position into a new asset. The sell is position-relative
    # dust (1e-43 of a 100-share holding) but the buy is an opening trade;
    # the funding guard restores the sell because the kept buy cannot be
    # funded without it, so the rotation executes in full and no
    # CASH_CONSTRAINT is manufactured (BOOK sections 5.3, 5.4, 5.7, 9.2).
    days, calendar = _two_assets_flat()
    schedule = _schedule(
        [
            (days[0], {"AAA": "1"}),
            (days[1], {"AAA": "0." + "9" * 45, "BBB": "0." + "0" * 44 + "1"}),
        ]
    )
    config = RunConfig(D(100), D(0), D(0))
    result = replay(calendar, schedule, config)

    day3 = result.daily_ledger[2]
    assert day3.lambda_applied == D(1)
    assert day3.cash_constraint is False
    assert result.summary.cash_constraint_days == 0
    assert [(t.side, t.symbol) for t in result.trades] == [
        ("BUY", "AAA"),
        ("SELL", "AAA"),
        ("BUY", "BBB"),
    ]
    final = {p.symbol: p.shares_close for p in result.positions if p.date == days[2]}
    assert final["BBB"] == D("1e-43")
    # AAA settles at the prec-50 target quantity (100 - 1e-43 rounded).
    assert abs(final["AAA"] - (D(100) - D("1e-43"))) <= D("1e-40")

    oracle = oracle_replay(calendar, schedule, config)
    assert oracle["daily"][2]["lambda_applied"] == D(1)
    assert oracle["daily"][2]["cash_constraint"] is False
    assert len(oracle["trades"]) == len(result.trades)


def _three_assets_r2():
    # Final review R2 blocker 1 geometry: AAA reprices 3 -> 2 on day 3 so
    # its prec-50 target quantity lands a rounding residue below the
    # 20/3-share holding while the exact-math delta is zero.
    days = _days(3)
    prices = {
        "AAA": [(3, 3), (3, 3), (2, 2)],
        "BBB": [(1, 1), (1, 1), (1, 1)],
        "CCC": [(1, 1), (1, 1), (1, 1)],
    }
    bars = [
        PriceBar(day, symbol, D(o), D(c))
        for symbol, series in prices.items()
        for day, (o, c) in zip(days, series, strict=True)
    ]
    return days, build_price_calendar(bars)


def test_r2_blocker1_residue_sell_not_restored_at_200pct_commission():
    # Final review R2 blocker 1 (reviewer's reproducer): at 20000 bps the
    # funding guard restored AAA's -2E-49 prec-50 residue sell; its net
    # proceeds are -4E-49 (commission 200%), driving cash_available
    # negative and aborting a ledger that is solvent in exact math
    # (cash_available == 0, lambda 0, exit 0). At commission_rate >= 1 a
    # sell cannot fund buys (BOOK section 5.4), so the residue sell must
    # stay suppressed (sections 5.7 invariant 1, 6.3, 9.2, 12).
    days, calendar = _three_assets_r2()
    schedule = _schedule(
        [
            (days[0], {"AAA": "0.2", "BBB": "0.1"}),
            (days[1], {"AAA": "0.4", "BBB": "0", "CCC": "0.6"}),
        ]
    )
    config = RunConfig(D(100), D(20000), D(0))
    result = replay(calendar, schedule, config)

    assert [(t.side, t.symbol) for t in result.trades] == [
        ("BUY", "AAA"),
        ("BUY", "BBB"),
        ("SELL", "BBB"),
    ]
    assert all(t.executed_qty != 0 for t in result.trades)
    day3 = result.daily_ledger[2]
    assert day3.lambda_applied == D(0)
    assert day3.cash_constraint is True
    assert day3.cash_close == D(0)
    aaa = {p.date: p.shares_close for p in result.positions if p.symbol == "AAA"}
    assert aaa[days[2]] == aaa[days[1]]

    oracle = oracle_replay(calendar, schedule, config)
    assert [(t["side"], t["symbol"]) for t in oracle["trades"]] == [
        (t.side, t.symbol) for t in result.trades
    ]
    assert oracle["daily"][2]["lambda_applied"] == D(0)
    assert oracle["daily"][2]["cash_constraint"] is True
    assert oracle["daily"][2]["cash_close"] == D(0)


def test_r2_blocker1_no_phantom_sell_at_100pct_commission():
    # Boundary case commission_rate == 1: day-1 buys cost 2x notional, so
    # cash 20 remains; day-3 pretrade equity is 160/3 and AAA's 0.25
    # target is exactly its 20/3 holding. The prec-50 residue sell
    # (-2E-49) nets zero proceeds at c == 1; restoring it would emit a
    # phantom SELL row on an unchanged asset. It must stay suppressed.
    days, calendar = _three_assets_r2()
    schedule = _schedule(
        [
            (days[0], {"AAA": "0.2", "BBB": "0.2"}),
            (days[1], {"AAA": "0.25", "BBB": "0", "CCC": "0.75"}),
        ]
    )
    config = RunConfig(D(100), D(10000), D(0))
    result = replay(calendar, schedule, config)

    assert [(t.side, t.symbol) for t in result.trades] == [
        ("BUY", "AAA"),
        ("BUY", "BBB"),
        ("SELL", "BBB"),
        ("BUY", "CCC"),
    ]
    assert all(t.executed_qty != 0 for t in result.trades)
    day3 = result.daily_ledger[2]
    assert day3.lambda_applied == D("0.25")
    assert day3.cash_constraint is True
    assert day3.cash_close == D(0)
    aaa = {p.date: p.shares_close for p in result.positions if p.symbol == "AAA"}
    assert aaa[days[2]] == aaa[days[1]]

    oracle = oracle_replay(calendar, schedule, config)
    assert [(t["side"], t["symbol"]) for t in oracle["trades"]] == [
        (t.side, t.symbol) for t in result.trades
    ]
    assert oracle["daily"][2]["lambda_applied"] == D("0.25")
    assert oracle["daily"][2]["cash_constraint"] is True
`````
<!-- END FILE: tests/test_review_regressions.py -->

<!-- START FILE: tests/test_smoke.py sha256=2bfd47cb04e2c46156a360469fa1e4697bd5818da2b9d8743764750ce427022e bytes=235 -->
## tests/test_smoke.py

`````text
from decimal import Decimal


def test_package_import_and_version():
    import weightreplay

    assert weightreplay.__version__ == "1.0.0"


def test_decimal_arithmetic():
    assert Decimal("0.1") + Decimal("0.2") == Decimal("0.3")
`````
<!-- END FILE: tests/test_smoke.py -->

<!-- START FILE: tests/test_ui_smoke.py sha256=f90560b0d94e8b6d57a08322ffa8d823b305ab1e8e4928f46bc0baabd8adbd5a bytes=9304 -->
## tests/test_ui_smoke.py

`````text
"""Exercise the real Streamlit widgets with AppTest, including replay and file uploads."""

import csv
import json
from dataclasses import asdict, replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from weightreplay.contracts import InvariantError, canonical_decimal_str
from weightreplay.io import exports, loading, replay_files
from weightreplay.io.targets_json import load_run_config_json
from weightreplay.ui import equity_curve, three_track_weights, turnover_cost_chart
from weightreplay.ui.views import divergence_card_data, ledger_frame, positions_frame, trades_frame

ROOT = Path(__file__).resolve().parents[1]
PRESET = ROOT / "fixtures" / "WR-D-cash-constraint"
ROTATION = "WR-C-rotation"


def replay_preset(name, *, zero_cost=False):
    preset = ROOT / "fixtures" / name
    config = load_run_config_json(preset / "config.json")
    if zero_cost:
        config = replace(config, commission_bps=Decimal(0), slippage_bps=Decimal(0))
    return replay_files(preset / "prices.csv", preset / "targets.json", config)


def test_ui_replays_cash_constraint_and_offers_downloads():
    app = AppTest.from_file(str(ROOT / "app.py")).run()
    assert not app.exception
    assert app.title[0].value == "WeightReplay — 权重回放"

    app.selectbox(key="preset").select(PRESET.name).run()
    assert not app.button(key="replay").proto.disabled
    app.button(key="replay").click().run()
    assert not app.exception
    result = app.session_state["result"]
    assert result.first_divergence.reason == "CASH_CONSTRAINT"
    assert {button.proto.label for button in app.get("download_button")} == {
        "result.json",
        "summary.json",
        "daily_ledger.csv",
        "positions.csv",
        "trades.csv",
        "report.html",
        "run_manifest.json",
    }
    assert app.dataframe[0].value["equity_close"].map(type).eq(str).all()
    assert app.dataframe[0].value["equity_close"].iloc[0] == "10000"
    assert app.dataframe[0].value["equity_normalized"].iloc[0] == "1"

    app.radio(key="equity_units").set_value("Normalized").run()
    assert not app.exception
    assert app.session_state["result"] == result

    app.text_input(key=f"{PRESET.name}:commission_bps").set_value("not a decimal").run()
    assert app.button(key="replay").proto.disabled
    assert "field 'commission_bps'" in app.error[0].value
    assert app.session_state["result"] == result


def test_ui_uploads_validate_and_share_file_replay_provenance():
    app = AppTest.from_file(str(ROOT / "app.py")).run()
    app.selectbox(key="preset").select("Upload files").run()
    assert app.button(key="replay").proto.disabled

    preset = ROOT / "fixtures" / "WR-A-flat"
    prices_path, targets_path = preset / "prices.csv", preset / "targets.json"
    prices, targets = app.file_uploader
    prices.upload(prices_path.name, prices_path.read_bytes(), "text/csv")
    targets.upload(targets_path.name, b'{"schema": "unsupported"}', "application/json")
    app.run()
    assert not app.exception
    assert app.button(key="replay").proto.disabled
    assert "targets.json line 1 field 'schema'" in app.error[0].value

    app.file_uploader[1].set_value(
        (targets_path.name, targets_path.read_bytes(), "application/json")
    )
    app.run()
    assert not app.button(key="replay").proto.disabled
    app.button(key="replay").click().run()
    assert not app.exception
    config = load_run_config_json(preset / "config.json")
    assert app.session_state["result"] == replay_files(prices_path, targets_path, config)


@pytest.mark.parametrize("preset", ["WR-B-drift", PRESET.name])
def test_chart_traces_use_replay_weights_and_deviations(preset):
    result = replay_preset(preset)
    equity, drawdown = equity_curve(result).data
    assert equity.name == "Closing equity"
    assert list(equity.y) == [float(row.equity_close) for row in result.daily_ledger]
    assert drawdown.name == "Drawdown"
    assert drawdown.yaxis == "y2"
    assert list(drawdown.y) == [float(row.drawdown) for row in result.daily_ledger]
    assert min(drawdown.y) == pytest.approx(float(result.summary.max_drawdown))
    normalized_equity, normalized_drawdown = equity_curve(result, normalized=True).data
    assert normalized_equity.name == "Normalized equity"
    assert list(normalized_equity.y) == [
        float(row.equity_normalized) for row in result.daily_ledger
    ]
    assert normalized_equity.y[0] == pytest.approx(1.0)
    assert list(normalized_drawdown.y) == list(drawdown.y)
    deviations = [
        (row.date, row.symbol)
        for row in result.positions
        if abs(row.execution_gap) > Decimal("0.01")
    ]
    if preset == PRESET.name:
        assert deviations == [
            (day, symbol)
            for day in (date(2026, 1, 7), date(2026, 1, 8))
            for symbol in ("AAA", "BBB")
        ]
    for track in ("target", "executed", "drifted"):
        figure = three_track_weights(result, track)
        assert [trace.name for trace in figure.data[:3]] == ["AAA", "BBB", "CASH"]
        assert all(trace.stackgroup == "weights" for trace in figure.data[:3])
        assert tuple(figure.layout.yaxis.range) == (0, 1)
        assert list(figure.data[2].y) == [
            float(getattr(row, f"{track}_cash_weight")) for row in result.daily_ledger
        ]
        if track == "executed" and deviations:
            marker = figure.data[3]
            assert marker.name == "Deviation > 1 pp"
            assert marker.mode == "markers"
            assert list(zip(marker.x, (item[0] for item in marker.customdata), strict=True)) == (
                deviations
            )
            assert all(
                label in marker.hovertemplate for label in ("Asset", "Target", "Executed", "Gap")
            )
        else:
            assert len(figure.data) == 3

    costs = turnover_cost_chart(result)
    buy, sell, commission, slippage, *constraints = costs.data
    assert [buy.name, sell.name, commission.name, slippage.name] == [
        "Buy notional",
        "Sell notional",
        "Commission",
        "Slippage",
    ]
    assert buy.type == sell.type == "bar"
    assert costs.layout.barmode == "group"
    assert commission.yaxis == slippage.yaxis == "y2"
    if preset == PRESET.name:
        (marker,) = constraints
        assert marker.name == "CASH_CONSTRAINT"
        assert list(marker.x) == [row.date for row in result.daily_ledger[1:3]]
    else:
        assert not constraints


def test_ledger_drill_down_matches_result_and_csv():
    result = replay_preset(ROTATION)
    equity = ledger_frame(result)["equity_close"].tolist()
    assert equity == [canonical_decimal_str(row.equity_close) for row in result.daily_ledger]
    csv_rows = csv.DictReader(exports.daily_ledger_csv_bytes(result).decode().splitlines())
    assert equity == [row["equity_close"] for row in csv_rows]

    day = date(2026, 1, 8)
    assert ledger_frame(result, day)["date"].tolist() == [day]
    trades = trades_frame(result, day)
    assert list(trades[["side", "symbol"]].itertuples(index=False, name=None)) == [
        ("SELL", "AAA"),
        ("BUY", "BBB"),
    ]
    assert trades["executed_qty"].tolist() == [
        canonical_decimal_str(trade.executed_qty) for trade in result.trades if trade.date == day
    ]
    (position,) = [row for row in result.positions if row.date == day and row.symbol == "BBB"]
    filtered = positions_frame(result, day, ["BBB"])
    assert list(filtered["symbol"]) == ["BBB"]
    for field in ("target_weight", "executed_weight", "drifted_weight"):
        assert filtered[field].tolist() == [canonical_decimal_str(getattr(position, field))]


def test_divergence_card_uses_replay_witness():
    result = replay_preset(PRESET.name)
    assert divergence_card_data(result) == asdict(result.first_divergence)
    assert divergence_card_data(replay_preset("WR-A-flat", zero_cost=True)) is None


def test_ui_rotation_track_and_drill_down_preserve_previous_result_on_failure(monkeypatch):
    app = AppTest.from_file(str(ROOT / "app.py")).run()
    app.selectbox(key="preset").select(ROTATION).run()
    app.button(key="replay").click().run()
    assert not app.exception
    result = app.session_state["result"]
    assert result == replay_preset(ROTATION)

    app.radio(key="weight_track").set_value("drifted").run()
    assert not app.exception
    weight_figure = json.loads(app.get("plotly_chart")[1].proto.spec)
    assert weight_figure["layout"]["yaxis"]["title"]["text"] == "Drifted weight"

    app.selectbox(key="ledger_date").select(date(2026, 1, 8)).run()
    app.multiselect[0].select("BBB").run()
    assert not app.exception
    assert app.dataframe[1].value["side"].tolist() == ["SELL", "BUY"]
    assert app.dataframe[2].value["symbol"].tolist() == ["BBB"]

    def fail_replay(*args):
        raise InvariantError("test replay failure")

    monkeypatch.setattr(loading, "replay_loaded", fail_replay)
    app.selectbox(key="preset").select(PRESET.name).run()
    app.button(key="replay").click().run()
    assert not app.exception
    assert "Replay failed (test replay failure)" in app.error[0].value
    assert app.session_state["result"] == result
    assert app.dataframe[1].value["side"].tolist() == ["SELL", "BUY"]
`````
<!-- END FILE: tests/test_ui_smoke.py -->

<!-- START FILE: tests/test_witness.py sha256=b376b4a96cf9050e5fb307763bb0738e3b9f3ab9731fcf0a9f3f0b3c804d7add bytes=5650 -->
## tests/test_witness.py

`````text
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
`````
<!-- END FILE: tests/test_witness.py -->

