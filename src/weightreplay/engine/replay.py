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
