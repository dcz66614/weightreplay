# P054 WeightReplay — Review Pack 02 of 06

- Source tree at commit `7dfa4480058711424483fa0c5a88d01d7325aa45`. Each file is reproduced verbatim between START/END FILE markers with its SHA-256.
- Files in this pack: 11 (src/weightreplay/engine/execution.py … src/weightreplay/io/prices_csv.py).

<!-- START FILE: src/weightreplay/engine/execution.py sha256=860d1715659b666aa1372da670686b8406d1e494054bcc2c28fa94fa5c4a682b bytes=11376 -->
## src/weightreplay/engine/execution.py

`````text
"""Execute target rebalances at the open with costs and a cash constraint."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from weightreplay.contracts import DECIMAL_PRECISION, InvariantError, RunConfig, TradeRecord
from weightreplay.engine.state import PortfolioState, equity

__all__ = ["ExecutionOutcome", "execute_day"]

ZERO = Decimal(0)
ONE = Decimal(1)
CASH_ROUNDING_TOLERANCE = Decimal("1e-30")
# A rebalance delta at or below this fraction of the position is Decimal
# rounding residue from the prec-50 target-quantity division (BOOK
# section 5.3), not an economic trade (e.g. re-targeting 100% with dust
# cash left). Treating it as no trade keeps lambda and the
# cash-constraint flag meaningful; the relative bound caps any equity
# effect at 1e-40 relative at any price. Suppression is funding-aware:
# a suppressed sell is restored when kept buys cannot be funded without
# it, so residue treatment can never manufacture a CASH_CONSTRAINT
# (final review R1, blocker 2; BOOK sections 5.4, 5.7). Restoration
# only applies when the commission rate is below 100%: net sell cash is
# |delta| * open * (1 - s) * (1 - c) (section 5.4), so at c >= 1 a
# restored residue sell cannot fund buys -- at c == 1 it would emit a
# phantom zero-proceeds SELL row, and at c > 1 it subtracts cash and
# can abort a solvent ledger (final review R2, blocker 1; sections
# 5.7 invariant 1, 6.3).
DUST_RELATIVE_TOLERANCE = Decimal("1e-40")


def _exact_precision(a: Decimal, b: Decimal) -> int:
    """Precision that makes a+b / a-b exact for the given operands.

    Decimal addition/subtraction rounds when the result needs more digits
    than the context precision. A tiny residual position (e.g. 1e-58 shares)
    minus a large balance (100 shares) needs 61 digits; at the engine's
    50-digit context the difference rounds and the residual is destroyed
    (review finding R-P0-1). Share and cash-balance arithmetic therefore
    runs at a precision spanning both operands.
    """
    high = max(a.adjusted(), b.adjusted())
    low = min(a.as_tuple().exponent, b.as_tuple().exponent)
    return max(DECIMAL_PRECISION, high - low + 2)


def _exact_add(a: Decimal, b: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = _exact_precision(a, b)
        return a + b


def _exact_sub(a: Decimal, b: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = _exact_precision(a, b)
        return a - b


def _exact_mul(a: Decimal, b: Decimal) -> Decimal:
    """Exact product: precision covering both operands' digit counts.

    An exact delta can carry more digits than the 50-digit context; a
    context-rounded delta * lambda could then round UP past the requested
    quantity and break the executed <= requested invariant.
    """
    prec = len(a.as_tuple().digits) + len(b.as_tuple().digits) + 2
    with localcontext() as ctx:
        ctx.prec = max(DECIMAL_PRECISION, prec)
        return a * b


def _settle_cash(cash_available: Decimal, buy_cost: Decimal, day: date) -> Decimal:
    """Cash after buys, clamping only sub-tolerance rounding residue.

    Repricing scaled buys at Decimal precision can overshoot available cash
    by a few last-digit units; residues in (-1e-30, 0) clamp to zero. A
    shortfall at or beyond the tolerance is a genuine negative balance.
    """
    cash_after = _exact_sub(cash_available, buy_cost)
    if cash_available >= ZERO and -CASH_ROUNDING_TOLERANCE < cash_after < ZERO:
        return ZERO
    if cash_after < ZERO:
        raise InvariantError(f"{day}: cash balance is negative")
    return cash_after


@dataclass
class ExecutionOutcome:
    trades: list[TradeRecord]
    cash_after: Decimal
    shares_after: dict[str, Decimal]
    buy_notional: Decimal
    sell_notional: Decimal
    commission_total: Decimal
    slippage_total: Decimal
    lambda_applied: Decimal | None
    cash_constraint: bool


def execute_day(
    state: PortfolioState,
    target_weights: dict[str, Decimal] | None,
    opens: dict[str, Decimal],
    config: RunConfig,
    day: date,
) -> ExecutionOutcome:
    shares_after = state.shares.copy()
    trades: list[TradeRecord] = []
    requested: dict[str, Decimal] = {}
    target_quantities: dict[str, Decimal] = {}
    residue_sells: list[str] = []
    if target_weights is not None and (pretrade_equity := equity(state, opens)) != ZERO:
        for symbol in sorted(state.shares):
            quantity = target_weights.get(symbol, ZERO) * pretrade_equity / opens[symbol]
            target_quantities[symbol] = quantity
            delta = _exact_sub(quantity, state.shares[symbol])
            reference = max(abs(state.shares[symbol]), abs(quantity))
            if delta and abs(delta) <= reference * DUST_RELATIVE_TOLERANCE:
                if delta < ZERO:
                    residue_sells.append(symbol)
                delta = ZERO
            requested[symbol] = delta

    commission_rate = config.commission_rate
    slippage_rate = config.slippage_rate
    commission_multiplier = ONE + commission_rate
    buys = {
        symbol: (delta, opens[symbol] * (ONE + slippage_rate))
        for symbol, delta in requested.items()
        if delta > ZERO
    }
    required_buy_cash = sum(
        (delta * price * commission_multiplier for delta, price in buys.values()), ZERO
    )
    if residue_sells and required_buy_cash and commission_rate < ONE:
        # Funding guard (final review R1, blocker 2): residue suppression
        # must never strand a kept buy. When cash plus kept sells cannot
        # fund the kept buys, the suppressed sells are needed funding,
        # not residue in effect, and execute at their full section 5.3
        # delta. Without this, suppressing a dust sell out of a large
        # holding while keeping the equal-notional buy into a new asset
        # manufactures a zero-cash CASH_CONSTRAINT (sections 5.4, 5.7).
        # The commission_rate < ONE condition (final review R2, blocker
        # 1): at c >= 1 net sell proceeds are <= 0 (section 5.4), so a
        # restored residue sell can never add funding; restoring it at
        # c == 1 emits a phantom SELL row and at c > 1 drains cash,
        # which can drive cash_available negative and abort a ledger
        # that is solvent in exact math (sections 5.7 invariant 1, 6.3
        # sets no commission ceiling).
        kept_proceeds = ZERO
        for symbol, delta in requested.items():
            if delta >= ZERO:
                continue
            proceeds = -delta * (opens[symbol] * (ONE - slippage_rate))
            kept_proceeds = _exact_add(
                kept_proceeds, _exact_sub(proceeds, proceeds * commission_rate)
            )
        if required_buy_cash > _exact_add(state.cash, kept_proceeds):
            for symbol in residue_sells:
                requested[symbol] = _exact_sub(
                    target_quantities[symbol], state.shares[symbol]
                )
    sell_proceeds = ZERO
    sell_notional = ZERO
    for symbol, delta in requested.items():
        if delta >= ZERO:
            continue
        reference_price = opens[symbol]
        execution_price = reference_price * (ONE - slippage_rate)
        notional_reference = -delta * reference_price
        proceeds = -delta * execution_price
        commission = proceeds * commission_rate
        sell_proceeds = _exact_add(sell_proceeds, _exact_sub(proceeds, commission))
        sell_notional += notional_reference
        # A sell moves the balance to the target quantity itself; adding the
        # (possibly rounded) delta back could erase a tiny residual holding.
        shares_after[symbol] = target_quantities[symbol]
        trades.append(
            TradeRecord(
                date=day,
                symbol=symbol,
                side="SELL",
                requested_qty=delta,
                executed_qty=delta,
                reference_price=reference_price,
                execution_price=execution_price,
                notional_reference=notional_reference,
                commission=commission,
                slippage_cost=notional_reference * slippage_rate,
                lambda_applied=None,
            )
        )

    cash_available = _exact_add(state.cash, sell_proceeds)
    if cash_available < ZERO:
        # Only reachable when the commission rate exceeds 100% (accepted
        # per BOOK section 6.3, which sets no commission ceiling) and the
        # sell commissions exceed cash plus gross proceeds. Fail closed
        # rather than let cash go negative (BOOK section 5.7 invariant 1).
        raise InvariantError(
            f"{day}: sell commissions exceed available cash; "
            "refusing to let cash go negative"
        )
    if required_buy_cash:
        buy_scale = min(ONE, max(ZERO, cash_available / required_buy_cash))
    else:
        buy_scale = ONE

    buy_notional = ZERO
    buy_cost = ZERO
    for symbol, (delta, execution_price) in buys.items():
        executed_qty = _exact_mul(delta, buy_scale)
        if executed_qty == ZERO:
            # buy_scale == 0 (no cash available for any buy): nothing
            # executed, so no trade row. BOOK section 6.4 defines
            # trades.csv as one row per executed trade, and the section
            # 9.2 oracle skips zero fills the same way (final review R1,
            # blocker 1). The day still records lambda 0 and the
            # CASH_CONSTRAINT event per sections 5.4 and 5.7 invariant 7.
            continue
        reference_price = opens[symbol]
        notional_reference = executed_qty * reference_price
        execution_notional = executed_qty * execution_price
        buy_cost += execution_notional * commission_multiplier
        buy_notional += notional_reference
        shares_after[symbol] = _exact_add(state.shares[symbol], executed_qty)
        trades.append(
            TradeRecord(
                date=day,
                symbol=symbol,
                side="BUY",
                requested_qty=delta,
                executed_qty=executed_qty,
                reference_price=reference_price,
                execution_price=execution_price,
                notional_reference=notional_reference,
                commission=execution_notional * commission_rate,
                slippage_cost=notional_reference * slippage_rate,
                lambda_applied=buy_scale,
            )
        )

    cash_after = _settle_cash(cash_available, buy_cost, day)
    if any(quantity < ZERO for quantity in shares_after.values()):
        raise InvariantError(f"{day}: share balance is negative")
    for trade in trades:
        lower = min(ZERO, trade.requested_qty)
        upper = max(ZERO, trade.requested_qty)
        if not lower <= trade.executed_qty <= upper:
            raise InvariantError(f"{day}: executed quantity exceeds or opposes the request")

    return ExecutionOutcome(
        trades=trades,
        cash_after=cash_after,
        shares_after=shares_after,
        buy_notional=buy_notional,
        sell_notional=sell_notional,
        commission_total=sum((trade.commission for trade in trades), ZERO),
        slippage_total=sum((trade.slippage_cost for trade in trades), ZERO),
        lambda_applied=buy_scale if target_weights is not None else None,
        cash_constraint=buy_scale < ONE,
    )
`````
<!-- END FILE: src/weightreplay/engine/execution.py -->

<!-- START FILE: src/weightreplay/engine/metrics.py sha256=2546a5a47a4274654b52d8393371377834936595acfd2f46aa7bc5464836043d bytes=3863 -->
## src/weightreplay/engine/metrics.py

`````text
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
`````
<!-- END FILE: src/weightreplay/engine/metrics.py -->

<!-- START FILE: src/weightreplay/engine/replay.py sha256=7a181c16639d5183d60df4ea036ede66f1f638bdf7c66ea0b57e9a4208f5da19 bytes=10985 -->
## src/weightreplay/engine/replay.py

`````text
"""Advance portfolio state through the common trading calendar."""

import hashlib
import json
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext

from weightreplay.contracts import (
    DECIMAL_PRECISION,
    TARGETS_SCHEMA,
    DailyLedgerRow,
    InvariantError,
    PositionRow,
    PriceCalendar,
    ReplayResult,
    RunConfig,
    TargetSchedule,
    TradeRecord,
    canonical_decimal_str,
    default_assumptions,
)
from weightreplay.engine.execution import ExecutionOutcome, execute_day
from weightreplay.engine.metrics import summarize
from weightreplay.engine.state import PortfolioState, equity, holdings_value, initial_state
from weightreplay.engine.witness import find_first_divergence
from weightreplay.validation import validate_target_schedule

__all__ = [
    "canonical_config",
    "canonical_input_hashes",
    "canonical_prices",
    "canonical_targets",
    "replay",
]

ZERO = Decimal(0)
ONE = Decimal(1)
ACCOUNTING_TOLERANCE = Decimal("1e-30")
INPUT_HASH_KEYS = ("config_sha256", "prices_sha256", "targets_sha256")


def canonical_prices(calendar: PriceCalendar) -> str:
    return "\n".join(
        f"{day.isoformat()},{symbol},{canonical_decimal_str(bar.open)},"
        f"{canonical_decimal_str(bar.close)}"
        for (day, symbol), bar in sorted(calendar.bars.items())
    )


def canonical_targets(schedule: TargetSchedule) -> str:
    return json.dumps(
        {
            "schema": TARGETS_SCHEMA,
            "base_currency": schedule.base_currency,
            "schedule": [
                {
                    "decision_date": record.decision_date.isoformat(),
                    "weights": {
                        symbol: canonical_decimal_str(weight)
                        for symbol, weight in record.weights.items()
                    },
                }
                for record in schedule.records
            ],
        },
        sort_keys=True,
    )


def canonical_config(config: RunConfig) -> str:
    return json.dumps(
        {
            "initial_capital": canonical_decimal_str(config.initial_capital),
            "commission_bps": canonical_decimal_str(config.commission_bps),
            "slippage_bps": canonical_decimal_str(config.slippage_bps),
            "annualization_days": config.annualization_days,
        },
        sort_keys=True,
    )


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_input_hashes(
    calendar: PriceCalendar, schedule: TargetSchedule, config: RunConfig
) -> dict[str, str]:
    return {
        "prices_sha256": _sha256(canonical_prices(calendar)),
        "targets_sha256": _sha256(canonical_targets(schedule)),
        "config_sha256": _sha256(canonical_config(config)),
    }


def _ratio(numerator: Decimal, denominator: Decimal) -> Decimal:
    return numerator / denominator if denominator else ZERO


def _check_invariants(row: DailyLedgerRow, outcome: ExecutionOutcome, cash_before: Decimal) -> None:
    if row.cash_close < ZERO:
        raise InvariantError(f"{row.date}: cash balance is negative")
    if any(quantity < ZERO for quantity in outcome.shares_after.values()):
        raise InvariantError(f"{row.date}: share balance is negative")
    expected_close = row.cash_close
    if row.holdings_value_close:
        expected_close += row.holdings_value_close
    if row.equity_close != expected_close:
        raise InvariantError(f"{row.date}: closing equity does not match cash and holdings")
    expected_post_trade = row.pretrade_equity
    if row.commission_total or row.slippage_total:
        expected_post_trade = expected_post_trade - row.commission_total - row.slippage_total
    if abs(row.post_trade_equity - expected_post_trade) > ACCOUNTING_TOLERANCE:
        raise InvariantError(f"{row.date}: post-trade equity does not reconcile with costs")
    net_proceeds = row.sell_notional - row.buy_notional - row.commission_total - row.slippage_total
    if abs((row.cash_close - cash_before) - net_proceeds) > ACCOUNTING_TOLERANCE:
        raise InvariantError(f"{row.date}: cash change does not reconcile with execution")
    for trade in outcome.trades:
        lower = min(ZERO, trade.requested_qty)
        upper = max(ZERO, trade.requested_qty)
        if not lower <= trade.executed_qty <= upper:
            raise InvariantError(f"{row.date}: executed quantity exceeds or opposes the request")
    if row.lambda_applied is not None and row.lambda_applied < ONE and not row.cash_constraint:
        raise InvariantError(f"{row.date}: reduced lambda requires a cash constraint")
    if not row.target_executed and outcome.trades:
        raise InvariantError(f"{row.date}: trades require an execution target")


def replay(
    calendar: PriceCalendar,
    schedule: TargetSchedule,
    config: RunConfig,
    *,
    input_hashes: dict[str, str] | None = None,
) -> ReplayResult:
    """Derive the ID from SHA-256 of the three input hashes in sorted-key JSON.

    The JSON uses the default separators. Supplied hashes replace the canonical input hashes.
    """
    validate_target_schedule(schedule, calendar)

    with localcontext(Context(prec=DECIMAL_PRECISION, rounding=ROUND_HALF_EVEN)):
        state = initial_state(calendar, config)
        execution_targets = schedule.execution_targets(calendar)
        target_weights = dict.fromkeys(calendar.symbols, ZERO)
        ledger: list[DailyLedgerRow] = []
        positions: list[PositionRow] = []
        trades: list[TradeRecord] = []
        peak_equity = ZERO

        for day in calendar.dates:
            opens = {symbol: calendar.open_price(day, symbol) for symbol in calendar.symbols}
            closes = {symbol: calendar.close_price(day, symbol) for symbol in calendar.symbols}
            cash_before = state.cash
            target = execution_targets.get(day) if ledger else None

            if ledger:
                pretrade_equity = equity(state, opens)
                outcome = execute_day(state, target, opens, config, day)
                state = PortfolioState(outcome.cash_after, outcome.shares_after)
                post_trade_equity = equity(state, opens)
                holdings_close = holdings_value(state, closes)
                equity_close = state.cash + holdings_close if holdings_close else state.cash
                previous_equity = ledger[-1].equity_close
                # A zero previous equity (reachable when a 100% commission
                # liquidation consumes all proceeds) has no defined return;
                # record None and exclude the day from return observations
                # (review finding R-P1-2).
                daily_return = (
                    equity_close / previous_equity - ONE if previous_equity != ZERO else None
                )
            else:
                # Initial capital enters at the first close, before any target can execute.
                outcome = ExecutionOutcome(
                    trades=[],
                    cash_after=state.cash,
                    shares_after=state.shares,
                    buy_notional=ZERO,
                    sell_notional=ZERO,
                    commission_total=ZERO,
                    slippage_total=ZERO,
                    lambda_applied=None,
                    cash_constraint=False,
                )
                pretrade_equity = post_trade_equity = equity_close = state.cash
                holdings_close = ZERO
                daily_return = None

            if target is not None:
                target_weights = target

            peak_equity = max(peak_equity, equity_close)
            drawdown = equity_close / peak_equity - ONE if peak_equity else ZERO
            equity_normalized = equity_close / config.initial_capital

            row = DailyLedgerRow(
                date=day,
                pretrade_equity=pretrade_equity,
                post_trade_equity=post_trade_equity,
                cash_close=state.cash,
                holdings_value_close=holdings_close,
                equity_close=equity_close,
                daily_return=daily_return,
                buy_notional=outcome.buy_notional,
                sell_notional=outcome.sell_notional,
                buy_turnover=_ratio(outcome.buy_notional, pretrade_equity),
                sell_turnover=_ratio(outcome.sell_notional, pretrade_equity),
                gross_turnover=_ratio(
                    outcome.buy_notional + outcome.sell_notional, pretrade_equity
                ),
                commission_total=outcome.commission_total,
                slippage_total=outcome.slippage_total,
                lambda_applied=outcome.lambda_applied,
                cash_constraint=outcome.cash_constraint,
                target_executed=target is not None,
                target_cash_weight=ONE - sum(target_weights.values(), ZERO),
                executed_cash_weight=_ratio(state.cash, post_trade_equity),
                drifted_cash_weight=_ratio(state.cash, equity_close),
                drawdown=drawdown,
                equity_normalized=equity_normalized,
            )
            _check_invariants(row, outcome, cash_before)
            ledger.append(row)
            trades.extend(outcome.trades)

            for symbol in calendar.symbols:
                shares = state.shares[symbol]
                market_value = shares * closes[symbol]
                target_weight = target_weights[symbol]
                executed_weight = _ratio(shares * opens[symbol], post_trade_equity)
                drifted_weight = _ratio(market_value, equity_close)
                positions.append(
                    PositionRow(
                        date=day,
                        symbol=symbol,
                        open=opens[symbol],
                        close=closes[symbol],
                        shares_close=shares,
                        market_value_close=market_value,
                        target_weight=target_weight,
                        executed_weight=executed_weight,
                        drifted_weight=drifted_weight,
                        execution_gap=executed_weight - target_weight,
                        drift_gap=drifted_weight - executed_weight,
                    )
                )

        if input_hashes is None:
            input_hashes = canonical_input_hashes(calendar, schedule, config)
        run_hashes = {key: input_hashes[key] for key in INPUT_HASH_KEYS}
        run_id = _sha256(json.dumps(run_hashes, sort_keys=True))
        return ReplayResult(
            run_id=run_id,
            input_hashes=input_hashes,
            config=config,
            base_currency=schedule.base_currency,
            summary=summarize(ledger, trades, config),
            daily_ledger=tuple(ledger),
            positions=tuple(positions),
            trades=tuple(trades),
            first_divergence=find_first_divergence(positions, ledger),
            assumptions=default_assumptions(),
        )
`````
<!-- END FILE: src/weightreplay/engine/replay.py -->

<!-- START FILE: src/weightreplay/engine/state.py sha256=f13810d4af37f505a7c023aaca70ba37f85018ad85443258b090582becaaf261 bytes=868 -->
## src/weightreplay/engine/state.py

`````text
"""Portfolio balances and valuation."""

from dataclasses import dataclass
from decimal import Decimal

from weightreplay.contracts import PriceCalendar, RunConfig

__all__ = ["PortfolioState", "equity", "holdings_value", "initial_state"]


@dataclass
class PortfolioState:
    cash: Decimal
    shares: dict[str, Decimal]


def initial_state(calendar: PriceCalendar, config: RunConfig) -> PortfolioState:
    return PortfolioState(config.initial_capital, dict.fromkeys(calendar.symbols, Decimal(0)))


def holdings_value(state: PortfolioState, prices: dict[str, Decimal]) -> Decimal:
    return sum((quantity * prices[symbol] for symbol, quantity in state.shares.items()), Decimal(0))


def equity(state: PortfolioState, prices: dict[str, Decimal]) -> Decimal:
    holdings = holdings_value(state, prices)
    return state.cash + holdings if holdings else state.cash
`````
<!-- END FILE: src/weightreplay/engine/state.py -->

<!-- START FILE: src/weightreplay/engine/witness.py sha256=12aefa33016d057decef00b5916749b5f10f41375267608947be99c0fb221cdf bytes=1469 -->
## src/weightreplay/engine/witness.py

`````text
"""First-divergence interface for the replay result."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date

from weightreplay.contracts import (
    DIVERGENCE_TOLERANCE,
    DailyLedgerRow,
    FirstDivergence,
    PositionRow,
)

__all__ = ["find_first_divergence"]


def find_first_divergence(
    positions: Sequence[PositionRow], ledger: Sequence[DailyLedgerRow]
) -> FirstDivergence | None:
    positions_by_date: defaultdict[date, list[PositionRow]] = defaultdict(list)
    for position in positions:
        positions_by_date[position.date].append(position)

    for index, day in enumerate(ledger):
        if not day.target_executed:
            continue
        for position in positions_by_date.get(day.date, ()):
            if abs(position.execution_gap) > DIVERGENCE_TOLERANCE:
                return FirstDivergence(
                    date=position.date,
                    symbol=position.symbol,
                    target_weight=position.target_weight,
                    executed_weight=position.executed_weight,
                    drifted_weight=position.drifted_weight,
                    execution_gap=position.execution_gap,
                    drift_gap=position.drift_gap,
                    reason="CASH_CONSTRAINT" if day.cash_constraint else "COST_DRAG",
                    lambda_applied=day.lambda_applied,
                    ledger_index=index,
                )
    return None
`````
<!-- END FILE: src/weightreplay/engine/witness.py -->

<!-- START FILE: src/weightreplay/io/__init__.py sha256=f323f3b5bafe39936a11bd89ca857f9f04a38472b89e30c34a5588c650903418 bytes=165 -->
## src/weightreplay/io/__init__.py

`````text
"""Local input and output for WeightReplay."""

from weightreplay.io.loading import load_and_validate, replay_files

__all__ = ["load_and_validate", "replay_files"]
`````
<!-- END FILE: src/weightreplay/io/__init__.py -->

<!-- START FILE: src/weightreplay/io/_input.py sha256=ac2a3a8a121ac626711987436131a7f98ca8fe89debb2eba4dbe685e8224367d bytes=918 -->
## src/weightreplay/io/_input.py

`````text
"""Shared handling of local UTF-8 input files."""

from pathlib import Path

from weightreplay.contracts import InputValidationError


class InputFileError(InputValidationError):
    """An input file could not be read."""


def read_input_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise InputFileError("could not read input file", source=path.name, field="file") from None


def decode_utf8(data: bytes, *, source: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        prefix = data[: exc.start]
        line = 1 + prefix.count(b"\n") + prefix.count(b"\r") - prefix.count(b"\r\n")
        raise InputValidationError(
            "expected UTF-8 text", source=source, line=line, field="file"
        ) from None


def read_utf8(path: Path) -> str:
    return decode_utf8(read_input_bytes(path), source=path.name)
`````
<!-- END FILE: src/weightreplay/io/_input.py -->

<!-- START FILE: src/weightreplay/io/exports.py sha256=a8d828aea988262ba79f06c21a6f0702410cdf3ef1dc21630a8019ccd8259443 bytes=10876 -->
## src/weightreplay/io/exports.py

`````text
"""Deterministic local exports of completed replays."""

import csv
import json
from collections.abc import Iterable, Iterator
from dataclasses import fields
from datetime import date
from decimal import MAX_EMAX, MIN_EMIN, ROUND_HALF_EVEN, Context, Decimal, localcontext
from html import escape
from io import StringIO
from pathlib import Path

from weightreplay.contracts import (
    DECIMAL_PRECISION,
    RESULT_SCHEMA,
    DailyLedgerRow,
    FirstDivergence,
    PositionRow,
    ReplayResult,
    RunConfig,
    SummaryMetrics,
    TradeRecord,
    canonical_decimal_str,
)
from weightreplay.io.hashing import sha256_hex

RUN_MANIFEST_SCHEMA = "weightreplay.run_manifest/v1"
LEDGER_COLUMNS = tuple(field.name for field in fields(DailyLedgerRow))
POSITION_COLUMNS = tuple(field.name for field in fields(PositionRow))
TRADE_COLUMNS = tuple(field.name for field in fields(TradeRecord))

type Row = DailyLedgerRow | PositionRow | TradeRecord
type Record = Row | FirstDivergence | RunConfig | SummaryMetrics
type Scalar = str | int | bool | None


def _canonical_value(value: Decimal | date | Scalar) -> Scalar:
    if isinstance(value, Decimal):
        return canonical_decimal_str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def _record_dict(record: Record) -> dict[str, Scalar]:
    return {field.name: _canonical_value(getattr(record, field.name)) for field in fields(record)}


def _summary_dict(result: ReplayResult) -> dict:
    witness = result.first_divergence
    return {
        "schema": RESULT_SCHEMA,
        "run_id": result.run_id,
        "summary": _record_dict(result.summary),
        "first_divergence": _record_dict(witness) if witness is not None else None,
        "assumptions": dict(result.assumptions),
    }


def result_to_canonical_dict(result: ReplayResult) -> dict:
    """Convert every result field to its JSON representation."""
    return {
        **_summary_dict(result),
        "input_hashes": dict(result.input_hashes),
        "base_currency": result.base_currency,
        "config": _record_dict(result.config),
        "daily_ledger": [_record_dict(row) for row in result.daily_ledger],
        "positions": [_record_dict(row) for row in result.positions],
        "trades": [_record_dict(row) for row in result.trades],
    }


def canonical_json_bytes(obj: object) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def result_sha256(result: ReplayResult) -> str:
    return sha256_hex(canonical_json_bytes(result_to_canonical_dict(result)))


def _json_file_bytes(obj: object) -> bytes:
    return canonical_json_bytes(obj) + b"\n"


def result_json_bytes(result: ReplayResult) -> bytes:
    return _json_file_bytes(result_to_canonical_dict(result))


def write_result_json(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(result_json_bytes(result))


def load_result_json(path: str | Path) -> dict:
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def summary_json_bytes(result: ReplayResult) -> bytes:
    return _json_file_bytes(_summary_dict(result))


def write_summary_json(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(summary_json_bytes(result))


def _text_cell(value: Scalar, *, missing: str) -> str:
    if value is None:
        return missing
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _csv_bytes(columns: tuple[str, ...], rows: Iterable[Row]) -> bytes:
    with StringIO(newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(
            [_text_cell(_canonical_value(getattr(row, column)), missing="") for column in columns]
            for row in rows
        )
        return stream.getvalue().encode("utf-8")


def daily_ledger_csv_bytes(result: ReplayResult) -> bytes:
    return _csv_bytes(LEDGER_COLUMNS, result.daily_ledger)


def write_daily_ledger_csv(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(daily_ledger_csv_bytes(result))


def positions_csv_bytes(result: ReplayResult) -> bytes:
    return _csv_bytes(POSITION_COLUMNS, result.positions)


def write_positions_csv(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(positions_csv_bytes(result))


def trades_csv_bytes(result: ReplayResult) -> bytes:
    return _csv_bytes(TRADE_COLUMNS, result.trades)


def write_trades_csv(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(trades_csv_bytes(result))


def _html_value(value: Scalar) -> str:
    return escape(_text_cell(value, missing="N/A"))


def _key_value_table(values: dict[str, Scalar]) -> str:
    rows = "".join(
        f'<tr><th scope="row">{escape(key)}</th><td>{_html_value(value)}</td></tr>'
        for key, value in values.items()
    )
    return f"<table><tbody>{rows}</tbody></table>"


def _html_table(columns: tuple[str, ...], rows: Iterable[Row]) -> str:
    headings = "".join(f'<th scope="col">{escape(column)}</th>' for column in columns)
    body = []
    for row in rows:
        cells = "".join(
            f"<td>{_html_value(_canonical_value(getattr(row, column)))}</td>" for column in columns
        )
        body.append(f"<tr>{cells}</tr>")
    return (
        f'<div class="table-scroll"><table><thead><tr>{headings}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def _equity_curve(ledger: tuple[DailyLedgerRow, ...]) -> str:
    equities = [row.equity_close for row in ledger]
    high, low = max(equities), min(equities)
    intervals = max(1, len(equities) - 1)
    with localcontext(
        Context(prec=DECIMAL_PRECISION, rounding=ROUND_HALF_EVEN, Emin=MIN_EMIN, Emax=MAX_EMAX)
    ):
        span = high - low
        points = [
            f"{16 + 608 * index / intervals:.2f},"
            f"{16 + 168 * (float((high - equity) / span) if span else 0.5):.2f}"
            for index, equity in enumerate(equities)
        ]
    marker = '<circle cx="16" cy="100" r="3" />' if len(points) == 1 else ""
    return (
        '<svg viewBox="0 0 640 200" role="img" aria-label="Closing equity by trading day">'
        f'<polyline points="{escape(" ".join(points))}" />{marker}</svg>'
    )


def render_report_html(result: ReplayResult) -> str:
    """Render an offline HTML report from the result's existing accounting fields."""
    input_hashes = _key_value_table(dict(sorted(result.input_hashes.items())))
    summary = _key_value_table(_record_dict(result.summary))
    assumptions = "".join(
        f"<li><strong>{escape(key)}</strong> {escape(value)}</li>"
        for key, value in sorted(result.assumptions.items())
    )
    witness = result.first_divergence
    divergence = _key_value_table(_record_dict(witness)) if witness is not None else "<p>none</p>"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WeightReplay Report</title>
<style>
body {{ font: 1rem/1.5 system-ui, sans-serif; color: #182535; margin: 2rem auto;
        padding: 0 1rem; max-width: 90rem; }}
section {{ margin-block: 2rem; }}
table {{ border-collapse: collapse; font-variant-numeric: tabular-nums; }}
th, td {{ padding: .35rem .65rem; text-align: left; border-bottom: 1px solid #d8e0e8; }}
th {{ background: #f2f5f8; }}
code {{ overflow-wrap: anywhere; }}
.table-scroll {{ overflow-x: auto; }}
.table-scroll td {{ white-space: nowrap; }}
#first-divergence {{ border: 1px solid #d8e0e8; border-radius: .5rem; padding: 0 1rem 1rem; }}
svg {{ display: block; width: 100%; max-width: 40rem; background: #f2f5f8; }}
polyline {{ fill: none; stroke: #225da9; stroke-width: 2; }}
circle {{ fill: #225da9; }}
</style>
</head>
<body>
<main>
<h1>WeightReplay Report</h1>
<p>Run ID <code>{escape(result.run_id)}</code></p>
<p>Base currency {escape(result.base_currency)}</p>
<section><h2>Input hashes</h2><div class="table-scroll">{input_hashes}</div></section>
<section><h2>Summary metrics</h2>{summary}</section>
<section><h2>Assumptions</h2><ul>{assumptions}</ul></section>
<section id="first-divergence"><h2>First divergence</h2>{divergence}</section>
<section><h2>Equity curve</h2>{_equity_curve(result.daily_ledger)}</section>
<section><h2>Daily ledger</h2>{_html_table(LEDGER_COLUMNS, result.daily_ledger)}</section>
<section><h2>Trades</h2>{_html_table(TRADE_COLUMNS, result.trades)}</section>
</main>
</body>
</html>
"""


def report_html_bytes(result: ReplayResult) -> bytes:
    return render_report_html(result).encode("utf-8")


def write_report_html(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(report_html_bytes(result))


def _bundle_contents(result: ReplayResult) -> Iterator[tuple[str, bytes]]:
    yield "result.json", result_json_bytes(result)
    yield "summary.json", _json_file_bytes(_summary_dict(result))
    yield "daily_ledger.csv", daily_ledger_csv_bytes(result)
    yield "positions.csv", positions_csv_bytes(result)
    yield "trades.csv", trades_csv_bytes(result)
    yield "report.html", report_html_bytes(result)


def _run_manifest(result: ReplayResult, files: dict[str, str]) -> dict:
    return {
        "schema": RUN_MANIFEST_SCHEMA,
        "run_id": result.run_id,
        "result_sha256": result_sha256(result),
        "input_hashes": dict(result.input_hashes),
        "config": _record_dict(result.config),
        "files": files,
    }


def build_run_manifest(result: ReplayResult, *, prices_name: str, targets_name: str) -> dict:
    """Build the expected manifest from the bytes each export would write.

    Input provenance uses content digests. The supplied source names are omitted.
    """
    files = {name: sha256_hex(data) for name, data in _bundle_contents(result)}
    return _run_manifest(result, files)


def run_manifest_json_bytes(result: ReplayResult) -> bytes:
    """Serialize the run manifest exactly as export_result_bundle writes it."""
    manifest = build_run_manifest(result, prices_name="prices.csv", targets_name="targets.json")
    return _json_file_bytes(manifest)


def export_result_bundle(result: ReplayResult, out_dir: str | Path) -> dict:
    """Write all artifacts and publish their on-disk digests in the manifest."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "run_manifest.json"
    manifest_path.unlink(missing_ok=True)
    files = {}
    for name, data in _bundle_contents(result):
        path = out_dir / name
        path.write_bytes(data)
        files[name] = sha256_hex(path.read_bytes())
    manifest = _run_manifest(result, files)
    manifest_path.write_bytes(_json_file_bytes(manifest))
    return manifest
`````
<!-- END FILE: src/weightreplay/io/exports.py -->

<!-- START FILE: src/weightreplay/io/hashing.py sha256=dad5c72503b9f580991e36da112515a097435589f7aebd6bbbe62f05def24522 bytes=141 -->
## src/weightreplay/io/hashing.py

`````text
"""Digests of the original input bytes."""

import hashlib


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
`````
<!-- END FILE: src/weightreplay/io/hashing.py -->

<!-- START FILE: src/weightreplay/io/loading.py sha256=94d1276645e7d4a1b2eb0e86b8407988adc252273ea75d71e79239bf005642a4 bytes=2877 -->
## src/weightreplay/io/loading.py

`````text
"""Validate local input files and replay the exact bytes used for provenance."""

from pathlib import Path

from weightreplay.contracts import PriceCalendar, ReplayResult, RunConfig, TargetSchedule
from weightreplay.engine.replay import canonical_config, replay
from weightreplay.io._input import decode_utf8, read_input_bytes
from weightreplay.io.hashing import sha256_hex
from weightreplay.io.prices_csv import load_prices_csv, parse_prices_csv_text
from weightreplay.io.targets_json import load_targets_json, parse_targets_json_text
from weightreplay.validation import validate_target_schedule


def load_and_validate(
    prices_path: str | Path, targets_path: str | Path
) -> tuple[PriceCalendar, TargetSchedule]:
    calendar = load_prices_csv(prices_path)
    schedule = load_targets_json(targets_path)
    validate_target_schedule(schedule, calendar, source=Path(targets_path).name)
    return calendar, schedule


def replay_files(
    prices_path: str | Path, targets_path: str | Path, config: RunConfig
) -> ReplayResult:
    """Use raw file digests and the engine's canonical config digest as inputs."""
    prices_path, targets_path = Path(prices_path), Path(targets_path)
    prices_bytes = read_input_bytes(prices_path)
    calendar = parse_prices_csv_text(
        decode_utf8(prices_bytes, source=prices_path.name), source=prices_path.name
    )
    targets_bytes = read_input_bytes(targets_path)
    schedule = parse_targets_json_text(
        decode_utf8(targets_bytes, source=targets_path.name), source=targets_path.name
    )
    validate_target_schedule(schedule, calendar, source=targets_path.name)
    return replay_loaded(calendar, schedule, config, prices_bytes, targets_bytes)


def load_and_validate_bytes(
    prices_bytes: bytes,
    targets_bytes: bytes,
    *,
    prices_name: str = "prices.csv",
    targets_name: str = "targets.json",
) -> tuple[PriceCalendar, TargetSchedule]:
    """Validate in-memory inputs using the same parsers as local files."""
    calendar = parse_prices_csv_text(
        decode_utf8(prices_bytes, source=prices_name), source=prices_name
    )
    schedule = parse_targets_json_text(
        decode_utf8(targets_bytes, source=targets_name), source=targets_name
    )
    validate_target_schedule(schedule, calendar, source=targets_name)
    return calendar, schedule


def replay_loaded(
    calendar: PriceCalendar,
    schedule: TargetSchedule,
    config: RunConfig,
    prices_bytes: bytes,
    targets_bytes: bytes,
) -> ReplayResult:
    """Replay parsed inputs with digests of their original bytes."""
    return replay(
        calendar,
        schedule,
        config,
        input_hashes={
            "prices_sha256": sha256_hex(prices_bytes),
            "targets_sha256": sha256_hex(targets_bytes),
            "config_sha256": sha256_hex(canonical_config(config).encode("utf-8")),
        },
    )
`````
<!-- END FILE: src/weightreplay/io/loading.py -->

<!-- START FILE: src/weightreplay/io/prices_csv.py sha256=2ba2a9a1f8cc1cd627fc9d2a3a961838a6a6622577321c4f10e28897fb6c9709 bytes=4833 -->
## src/weightreplay/io/prices_csv.py

`````text
"""Load price bars from the frozen CSV format."""

import csv
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path

from weightreplay.contracts import (
    MAX_ASSETS,
    MAX_PRICE_ROWS,
    MAX_TRADING_DAYS,
    InputValidationError,
    PriceBar,
    PriceCalendar,
    parse_decimal_string,
)
from weightreplay.io._input import read_utf8
from weightreplay.io.hashing import sha256_hex
from weightreplay.validation import build_price_calendar

_HEADER = "date,symbol,open,close"


def load_prices_csv(path: str | Path) -> PriceCalendar:
    path = Path(path)
    return parse_prices_csv_text(read_utf8(path), source=path.name)


def parse_prices_csv_text(text: str, *, source: str = "prices.csv") -> PriceCalendar:
    stream = StringIO(text.removeprefix("\ufeff"), newline="")
    if stream.readline().rstrip("\r\n") != _HEADER:
        raise InputValidationError(f"expected header {_HEADER}", source, 1, "header")

    bars = []
    lines: dict[tuple[date, str], int] = {}
    blank_line = None
    reader = csv.reader(stream, strict=True)
    while True:
        line = reader.line_num + 2  # The reader starts after the physical header line.
        try:
            row = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            if blank_line is not None:
                raise InputValidationError(
                    "blank row before end of file", source, blank_line, "row"
                ) from None
            raise InputValidationError("invalid CSV row", source, line, "row") from exc
        if not row:
            if blank_line is None:
                blank_line = line
            continue
        if blank_line is not None:
            raise InputValidationError("blank row before end of file", source, blank_line, "row")
        if len(bars) >= MAX_PRICE_ROWS:
            # Stop at the first excess data row instead of materializing the
            # whole file before enforcing the ceiling (review finding R-P2-1).
            raise InputValidationError(f"at most {MAX_PRICE_ROWS} rows", source, line, "rows")
        if len(row) != 4:
            raise InputValidationError("expected exactly four columns", source, line, "row")

        raw_date, symbol, raw_open, raw_close = row
        day = _parse_date(raw_date, source, line)
        if not symbol or "," in symbol or any(char.isspace() for char in symbol):
            raise InputValidationError(
                "expected a symbol without whitespace or commas", source, line, "symbol"
            )
        open_price = _parse_price(raw_open, "open", source, line)
        close_price = _parse_price(raw_close, "close", source, line)

        key = day, symbol
        if key in lines:
            raise InputValidationError(
                f"duplicate price on lines {lines[key]} and {line}", source, line, "symbol"
            )
        lines[key] = line
        bars.append(PriceBar(day, symbol, open_price, close_price))

    try:
        return build_price_calendar(bars, source=source)
    except InputValidationError as exc:
        line = _calendar_error_line(exc.field, lines)
        raise InputValidationError(exc.message, exc.source, line, exc.field) from exc


def _parse_date(raw: str, source: str, line: int) -> date:
    try:
        day = date.fromisoformat(raw)
        if str(day) == raw:
            return day
    except ValueError:
        pass
    raise InputValidationError("expected a YYYY-MM-DD date", source, line, "date")


def _parse_price(raw: str, field: str, source: str, line: int) -> Decimal:
    try:
        price = parse_decimal_string(raw, field=field, source=source)
    except InputValidationError as exc:
        raise InputValidationError(exc.message, source, line, field) from exc
    if price <= 0:
        raise InputValidationError("must be positive", source, line, field)
    return price


def _calendar_error_line(field: str | None, lines: dict[tuple[date, str], int]) -> int:
    """Locate the first row affected by a calendar-level validation error."""
    if field == "rows":
        return list(lines.values())[MAX_PRICE_ROWS] if lines else 1

    by_date: dict[date, dict[str, int]] = {}
    for (day, symbol), line in lines.items():
        by_date.setdefault(day, {})[symbol] = line

    if field == "date":
        first_excess_day = list(by_date)[MAX_TRADING_DAYS]
        return next(iter(by_date[first_excess_day].values()))

    first_day, *later_days = sorted(by_date)
    reference = by_date[first_day]
    for day in later_days:
        observed = by_date[day]
        if observed.keys() != reference.keys():
            return next(iter(observed.values()))
    return list(reference.values())[MAX_ASSETS]


def prices_sha256_of_bytes(data: bytes) -> str:
    return sha256_hex(data)
`````
<!-- END FILE: src/weightreplay/io/prices_csv.py -->

