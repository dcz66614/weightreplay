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
