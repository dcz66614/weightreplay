"""Qualitative accounting checks for the six static presets."""

from decimal import Decimal
from pathlib import Path

import pytest

from weightreplay.io import replay_files
from weightreplay.io.targets_json import load_run_config_json

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def load_preset():
    def load(name):
        preset = FIXTURES / name
        config = load_run_config_json(preset / "config.json")
        return replay_files(preset / "prices.csv", preset / "targets.json", config)

    return load


def test_flat_loses_only_day_one_costs(load_preset):
    result = load_preset("WR-A-flat")
    before, execution, *later = result.daily_ledger
    assert len(result.daily_ledger) == 6
    assert len(result.trades) == 2
    assert {trade.date for trade in result.trades} == {execution.date}
    assert execution.commission_total > 0 and execution.slippage_total > 0
    assert execution.equity_close == (
        before.equity_close - execution.commission_total - execution.slippage_total
    )
    assert all(row.equity_close == execution.equity_close for row in later)


def test_rising_asset_drifts_above_executed_weight(load_preset):
    result = load_preset("WR-B-drift")
    aaa = [row for row in result.positions if row.symbol == "AAA"]
    assert aaa[1].executed_weight == aaa[1].target_weight == Decimal("0.5")
    assert aaa[-1].drifted_weight > aaa[-1].executed_weight > Decimal("0.5")


def test_rotation_sells_before_buying_at_full_scale(load_preset):
    result = load_preset("WR-C-rotation")
    rotation = result.daily_ledger[3]
    trades = [(trade.symbol, trade.side) for trade in result.trades if trade.date == rotation.date]
    assert trades == [("AAA", "SELL"), ("BBB", "BUY")]
    assert rotation.buy_notional > result.daily_ledger[2].cash_close
    assert rotation.lambda_applied == 1


def test_cash_constraint_scales_buys_and_creates_witness(load_preset):
    result = load_preset("WR-D-cash-constraint")
    witness = result.first_divergence
    assert result.config.commission_bps == result.config.slippage_bps == 800
    assert witness is not None
    assert witness.reason == "CASH_CONSTRAINT"
    day = result.daily_ledger[witness.ledger_index]
    assert day.date == witness.date
    assert day.cash_constraint and 0 < day.lambda_applied < 1
    assert sum(row.target_weight for row in result.positions if row.date == day.date) == 1
    assert all(row.cash_close >= 0 for row in result.daily_ledger)


def test_drawdown_peaks_then_recovers_partially(load_preset):
    result = load_preset("WR-E-drawdown")
    assert result.summary.max_drawdown < Decimal("-0.1")
    _, _, peak, trough, final = result.daily_ledger
    assert peak.equity_close == max(row.equity_close for row in result.daily_ledger)
    assert trough.equity_close == peak.equity_close * Decimal("0.70")
    assert trough.equity_close < final.equity_close < peak.equity_close


def test_empty_target_exits_and_cash_stays_flat(load_preset):
    result = load_preset("WR-F-cash-only")
    buy, sell = result.trades
    assert buy.side == "BUY" and buy.date == result.daily_ledger[1].date
    assert sell.side == "SELL" and sell.date == result.daily_ledger[4].date
    assert all(row.shares_close == 0 for row in result.positions if row.date >= sell.date)
    exit_day, *later = result.daily_ledger[4:]
    assert all(row.cash_close == exit_day.cash_close and row.daily_return == 0 for row in later)
