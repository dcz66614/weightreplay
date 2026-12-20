"""Summary metrics available from the daily ledger and trades."""

from collections.abc import Sequence
from decimal import Decimal, DecimalException, localcontext
from math import isfinite, sqrt
from statistics import StatisticsError, mean, stdev

from weightreplay.contracts import (
    DECIMAL_PRECISION,
    DailyLedgerRow,
    RunConfig,
    SummaryMetrics,
    TradeRecord,
)

__all__ = ["summarize"]

# Returns beyond this magnitude cannot be represented in binary float;
# volatility/Sharpe are then reported as unavailable (None) instead of
# overflowing (review finding R-P1-1).
_FLOAT_SAFE_RETURN = Decimal("1e300")


def _cagr(equity_ratio: Decimal, annualization_days: int, return_count: int) -> Decimal | None:
    """CAGR via Decimal ln/exp so extreme growth stays representable.

    float ** overflows for ratios like 20 ** 126 (review finding R-P1-1);
    Decimal exp() handles exponents up to the context Emax. Anything still
    unrepresentable is reported as None (N/A), never an exception.
    """
    if equity_ratio <= 0:
        return Decimal(-1)
    try:
        with localcontext() as ctx:
            ctx.prec = DECIMAL_PRECISION
            exponent = Decimal(annualization_days) / Decimal(return_count)
            return (equity_ratio.ln() * exponent).exp() - 1
    except (DecimalException, OverflowError, ValueError):
        return None


def _risk_metrics(
    decimal_returns: list[Decimal], annualization_days: int
) -> tuple[Decimal | None, Decimal | None]:
    """Annualized volatility and Sharpe; (None, None) when undefined."""
    if len(decimal_returns) < 2:
        return None, None
    if any(abs(r) > _FLOAT_SAFE_RETURN for r in decimal_returns):
        return None, None
    try:
        returns = [float(r) for r in decimal_returns]
        sample_stdev = stdev(returns)
        if not sample_stdev or not isfinite(sample_stdev):
            return None, None
        factor = sqrt(annualization_days)
        volatility = sample_stdev * factor
        sharpe = mean(returns) / sample_stdev * factor
        if not (isfinite(volatility) and isfinite(sharpe)):
            return None, None
        return Decimal(repr(volatility)), Decimal(repr(sharpe))
    except (StatisticsError, OverflowError, ValueError):
        return None, None


def summarize(
    ledger: Sequence[DailyLedgerRow], trades: Sequence[TradeRecord], config: RunConfig
) -> SummaryMetrics:
    zero = Decimal(0)
    max_drawdown = zero
    for row in ledger:
        max_drawdown = min(max_drawdown, row.drawdown)
    total_buy_notional = sum((row.buy_notional for row in ledger), zero)
    total_sell_notional = sum((row.sell_notional for row in ledger), zero)

    final_equity = ledger[-1].equity_close
    equity_ratio = final_equity / config.initial_capital
    decimal_returns = [row.daily_return for row in ledger if row.daily_return is not None]
    return_count = len(decimal_returns)
    cagr = _cagr(equity_ratio, config.annualization_days, return_count) if return_count else None
    volatility, sharpe = _risk_metrics(decimal_returns, config.annualization_days)

    return SummaryMetrics(
        initial_capital=config.initial_capital,
        final_equity=final_equity,
        total_return=equity_ratio - 1,
        cagr=cagr,
        volatility=volatility,
        sharpe=sharpe,
        max_drawdown=max_drawdown,
        total_commission=sum((row.commission_total for row in ledger), zero),
        total_slippage_cost=sum((row.slippage_total for row in ledger), zero),
        total_buy_notional=total_buy_notional,
        total_sell_notional=total_sell_notional,
        total_traded_notional=total_buy_notional + total_sell_notional,
        trading_days=len(ledger),
        return_count=return_count,
        trade_count=len(trades),
        cash_constraint_days=sum(row.cash_constraint for row in ledger),
    )
