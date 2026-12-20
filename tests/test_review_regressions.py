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
