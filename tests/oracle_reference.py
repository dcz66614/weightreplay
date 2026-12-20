"""Independent reference ledger for the frozen BOOK §5 accounting formulas.

Precision-50 Decimal division rounds target quantities and the buy scale. With
independent operation orderings, the resulting values can differ in the last
digits, so bit-exact agreement is impossible to guarantee. The 1e-30 absolute
tolerance matches the engine's BOOK §5.7 invariant tolerance. It is 28 orders of
magnitude below one cent at 1e5 capital and about 15 orders above the observed
rounding residue. Semantic errors such as a wrong formula, wrong execution
timing, or a missing fee produce macroscopic differences that still fail.

Share balances are updated exactly: a sale sets the balance to the target
quantity itself, and additions/subtractions run at a precision spanning
both operands, so a tiny residual holding next to a large balance is never
rounded away (review finding R-P0-1; the reference previously shared that
flaw with the engine). A day whose previous equity is zero has an undefined
return (None), mirroring the documented zero-equity convention.
"""

from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from weightreplay.contracts import PriceCalendar, RunConfig, TargetSchedule

ZERO = Decimal(0)
ONE = Decimal(1)


def _span_precision(*values: Decimal) -> int:
    """Digits needed to add/subtract the operands without rounding."""
    top = max(v.adjusted() for v in values)
    bottom = min(v.as_tuple().exponent for v in values)
    return max(50, top - bottom + 2)


def _add(a: Decimal, b: Decimal) -> Decimal:
    with localcontext(prec=_span_precision(a, b)):
        return a + b


def _sub(a: Decimal, b: Decimal) -> Decimal:
    with localcontext(prec=_span_precision(a, b)):
        return a - b





def oracle_replay(calendar: PriceCalendar, schedule: TargetSchedule, config: RunConfig) -> dict:
    """Replay validated inputs using the previous close as the only portfolio state."""
    daily = []
    positions = []
    trades = []
    decisions = {record.decision_date: record.weights for record in schedule.records}
    symbols = calendar.symbols
    shares = dict.fromkeys(symbols, ZERO)
    intent = {}
    cash = config.initial_capital
    previous_close = None
    peak_close = ZERO

    with localcontext(prec=50, rounding=ROUND_HALF_EVEN):
        commission_rate = config.commission_bps / Decimal(10000)
        slippage_rate = config.slippage_bps / Decimal(10000)
        for index, day in enumerate(calendar.dates):
            opens = {symbol: calendar.bars[day, symbol].open for symbol in symbols}
            pretrade_equity = cash + sum(
                (shares[symbol] * opens[symbol] for symbol in symbols), ZERO
            )
            buy_notional = sell_notional = commission_total = slippage_total = ZERO
            scale = None

            previous_day = calendar.dates[index - 1] if index else None
            if previous_day in decisions:
                intent = decisions[previous_day]
                orders = {}
                targets = {}
                residue_sells = []
                for symbol in symbols:
                    target_shares = intent.get(symbol, ZERO) * pretrade_equity / opens[symbol]
                    targets[symbol] = target_shares
                    requested = _sub(target_shares, shares[symbol])
                    # Dust rule (math contract): deltas at or below 1e-40
                    # relative to the position are division rounding
                    # residue. A suppressed sell is restored when kept
                    # buys cannot be funded without it, so suppression
                    # never manufactures a cash constraint. Restoration
                    # requires commission_rate < 1: at c >= 1 net sell
                    # proceeds |delta| * open * (1 - s) * (1 - c) are
                    # <= 0, so a restored residue sell cannot fund buys
                    # and must stay suppressed (final review R2).
                    reference = max(abs(shares[symbol]), abs(target_shares))
                    if requested and abs(requested) <= reference * Decimal("1e-40"):
                        if requested < ZERO:
                            residue_sells.append(symbol)
                        requested = ZERO
                    if requested:
                        orders[symbol] = requested

                if residue_sells and commission_rate < ONE:
                    kept_buys = {s: q for s, q in orders.items() if q > ZERO}
                    required = sum(
                        (
                            qty * opens[s] * (ONE + slippage_rate) * (ONE + commission_rate)
                            for s, qty in kept_buys.items()
                        ),
                        ZERO,
                    )
                    if required:
                        kept_proceeds = ZERO
                        for symbol, qty in orders.items():
                            if qty < ZERO:
                                proceeds = -qty * (opens[symbol] * (ONE - slippage_rate))
                                kept_proceeds = _add(
                                    kept_proceeds, _sub(proceeds, proceeds * commission_rate)
                                )
                        if required > _add(cash, kept_proceeds):
                            for symbol in residue_sells:
                                orders[symbol] = _sub(targets[symbol], shares[symbol])

                # Finish the sale cash flows before sizing the purchases.
                # Iterate in canonical symbol order (not dict insertion
                # order): a restored residue sell is inserted into orders
                # after the kept sells, and positional trade comparison
                # requires the same alphabetical SELL order the engine
                # emits (final review R2, non-blocking 1).
                for symbol in symbols:
                    requested = orders.get(symbol, ZERO)
                    if requested < ZERO:
                        price = opens[symbol] * (ONE - slippage_rate)
                        proceeds = -requested * price
                        fee = proceeds * commission_rate
                        reference = -requested * opens[symbol]
                        slip = reference * slippage_rate
                        cash = _add(cash, _sub(proceeds, fee))
                        shares[symbol] = targets[symbol]
                        sell_notional += reference
                        commission_total += fee
                        slippage_total += slip
                        trades.append(
                            {
                                "date": day,
                                "symbol": symbol,
                                "side": "SELL",
                                "requested_qty": requested,
                                "executed_qty": requested,
                                "execution_price": price,
                                "commission": fee,
                                "slippage_cost": slip,
                            }
                        )

                buys = {symbol: qty for symbol, qty in orders.items() if qty > ZERO}
                required_buy_cash = sum(
                    (
                        qty * opens[symbol] * (ONE + slippage_rate) * (ONE + commission_rate)
                        for symbol, qty in buys.items()
                    ),
                    ZERO,
                )
                if cash < ZERO:
                    raise ValueError("sell commissions exceed available cash")
                scale = (
                    min(ONE, max(ZERO, cash / required_buy_cash)) if required_buy_cash else ONE
                )
                for symbol in symbols:
                    requested = buys.get(symbol, ZERO)
                    if requested <= ZERO:
                        continue
                    executed = requested * scale
                    if executed == ZERO:
                        continue
                    price = opens[symbol] * (ONE + slippage_rate)
                    debit = executed * price
                    fee = debit * commission_rate
                    reference = executed * opens[symbol]
                    slip = reference * slippage_rate
                    cash = _sub(cash, _add(debit, fee))
                    shares[symbol] = _add(shares[symbol], executed)
                    buy_notional += reference
                    commission_total += fee
                    slippage_total += slip
                    trades.append(
                        {
                            "date": day,
                            "symbol": symbol,
                            "side": "BUY",
                            "requested_qty": requested,
                            "executed_qty": executed,
                            "execution_price": price,
                            "commission": fee,
                            "slippage_cost": slip,
                        }
                    )
                # A fully funded buy can leave a negative Decimal rounding residue.
                if -Decimal("1e-30") < cash < ZERO:
                    cash = ZERO

            open_values = {symbol: shares[symbol] * opens[symbol] for symbol in symbols}
            close_values = {
                symbol: shares[symbol] * calendar.bars[day, symbol].close for symbol in symbols
            }
            post_trade_equity = cash + sum(open_values.values(), ZERO)
            equity_close = cash + sum(close_values.values(), ZERO)
            peak_close = max(peak_close, equity_close)
            drawdown = equity_close / peak_close - ONE if peak_close else ZERO
            equity_normalized = equity_close / config.initial_capital
            daily.append(
                {
                    "date": day,
                    "pretrade_equity": pretrade_equity,
                    "post_trade_equity": post_trade_equity,
                    "cash_close": cash,
                    "equity_close": equity_close,
                    "daily_return": equity_close / previous_close - ONE if previous_close else None,
                    "buy_notional": buy_notional,
                    "sell_notional": sell_notional,
                    "commission_total": commission_total,
                    "slippage_total": slippage_total,
                    "lambda_applied": scale,
                    "cash_constraint": scale is not None and scale < ONE,
                    "drawdown": drawdown,
                    "equity_normalized": equity_normalized,
                }
            )
            for symbol in symbols:
                target_weight = intent.get(symbol, ZERO)
                executed_weight = (
                    open_values[symbol] / post_trade_equity if post_trade_equity else ZERO
                )
                drifted_weight = close_values[symbol] / equity_close if equity_close else ZERO
                positions.append(
                    {
                        "date": day,
                        "symbol": symbol,
                        "shares_close": shares[symbol],
                        "target_weight": target_weight,
                        "executed_weight": executed_weight,
                        "drifted_weight": drifted_weight,
                        "execution_gap": executed_weight - target_weight,
                        "drift_gap": drifted_weight - executed_weight,
                    }
                )
            previous_close = equity_close
    return {"daily": daily, "positions": positions, "trades": trades}
