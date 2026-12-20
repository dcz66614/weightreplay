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
