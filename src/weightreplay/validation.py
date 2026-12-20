"""Validation of the price calendar and target schedule."""

from datetime import date
from decimal import MAX_EMAX, MIN_EMIN, Context, Decimal, localcontext

from weightreplay.contracts import (
    MAX_ASSETS,
    MAX_PRICE_ROWS,
    MAX_TRADING_DAYS,
    InputValidationError,
    PriceBar,
    PriceCalendar,
    TargetRecord,
    TargetSchedule,
    TargetsFileModel,
    parse_decimal_string,
)


def build_price_calendar(bars: list[PriceBar], *, source: str = "prices.csv") -> PriceCalendar:
    if not bars:
        raise InputValidationError(
            "at least one price row is required", source=source, field="rows"
        )
    if len(bars) > MAX_PRICE_ROWS:
        raise InputValidationError(f"at most {MAX_PRICE_ROWS} rows", source=source, field="rows")

    bars_by_key: dict[tuple[date, str], PriceBar] = {}
    symbols_by_date: dict[date, set[str]] = {}
    for bar in bars:
        if not isinstance(bar.symbol, str) or not bar.symbol:
            raise InputValidationError("must be a nonempty string", source=source, field="symbol")
        for field, price in (("open", bar.open), ("close", bar.close)):
            if not isinstance(price, Decimal) or not price.is_finite() or price <= 0:
                raise InputValidationError(
                    "must be a finite positive decimal", source=source, field=field
                )
        key = (bar.date, bar.symbol)
        if key in bars_by_key:
            raise InputValidationError("duplicate symbol on a date", source=source, field="symbol")
        bars_by_key[key] = bar
        symbols_by_date.setdefault(bar.date, set()).add(bar.symbol)

    dates = tuple(sorted(symbols_by_date))
    symbols = symbols_by_date[dates[0]]
    if any(day_symbols != symbols for day_symbols in symbols_by_date.values()):
        raise InputValidationError(
            "asset set must match on every date", source=source, field="symbol"
        )
    if len(symbols) > MAX_ASSETS:
        raise InputValidationError(f"at most {MAX_ASSETS} assets", source=source, field="symbol")
    if len(dates) > MAX_TRADING_DAYS:
        raise InputValidationError(f"at most {MAX_TRADING_DAYS} dates", source=source, field="date")
    return PriceCalendar(dates, tuple(sorted(symbols)), bars_by_key)


def _weights_exceed_one(weights: dict[str, Decimal]) -> bool:
    """Compare the exact sum to one by subtracting from the remaining weight."""
    positive_weights = sorted((weight for weight in weights.values() if weight), reverse=True)
    count_digits = len(str(len(positive_weights)))
    remaining = Decimal(1)
    with localcontext(Context(Emin=MIN_EMIN, Emax=MAX_EMAX)) as context:
        for weight in positive_weights:
            if weight > remaining:
                return True
            # The remaining weights all fit if even their upper bound fits. This
            # avoids allocating precision across a large gap in decimal exponents.
            if remaining.adjusted() >= weight.adjusted() + 1 + count_digits:
                return False
            exponent = min(remaining.as_tuple().exponent, weight.as_tuple().exponent)
            context.prec = remaining.adjusted() - exponent + 1
            remaining -= weight
    return False


def validate_target_schedule(
    schedule: TargetSchedule, calendar: PriceCalendar, *, source: str = "targets.json"
) -> None:
    if not isinstance(schedule.base_currency, str) or not schedule.base_currency:
        raise InputValidationError(
            "must be a nonempty string", source=source, field="base_currency"
        )

    decision_dates: set[date] = set()
    calendar_dates = set(calendar.dates)
    symbols = set(calendar.symbols)
    for index, record in enumerate(schedule.records):
        day = record.decision_date
        date_field = f"schedule[{index}].decision_date"
        if day in decision_dates:
            raise InputValidationError(
                "duplicate decision date", source=source, line=record.source_line, field=date_field
            )
        if day not in calendar_dates:
            raise InputValidationError(
                "date is outside the trading calendar",
                source=source,
                line=record.source_line,
                field=date_field,
            )
        if day == calendar.dates[-1]:
            raise InputValidationError(
                "date has no next trading day",
                source=source,
                line=record.source_line,
                field=date_field,
            )
        decision_dates.add(day)

        for symbol, weight in record.weights.items():
            weight_field = f"schedule[{index}].weights.{symbol}"
            weight_line = record.weight_lines.get(symbol, record.weights_line)
            if symbol not in symbols:
                raise InputValidationError(
                    "unknown calendar symbol", source=source, line=weight_line, field=weight_field
                )
            if not isinstance(weight, Decimal) or not weight.is_finite() or not (0 <= weight <= 1):
                raise InputValidationError(
                    "weights must be finite decimals in [0, 1]",
                    source=source,
                    line=weight_line,
                    field=weight_field,
                )
        if _weights_exceed_one(record.weights):
            raise InputValidationError(
                "weights must sum to at most 1",
                source=source,
                line=record.weights_line,
                field=f"schedule[{index}].weights",
            )


def parse_targets_model(
    model: TargetsFileModel,
    *,
    source: str = "targets.json",
    record_lines: list[dict] | None = None,
) -> TargetSchedule:
    """Build a TargetSchedule, attaching JSON source lines when available.

    ``record_lines`` (from the io layer's JSON scanner) is a per-record list
    of {"decision_date": line, "weights": line, "weights_symbols": {sym: line}}
    aligned with ``model.schedule`` order.
    """
    records = []
    for index, record in enumerate(model.schedule):
        lines = record_lines[index] if record_lines and index < len(record_lines) else {}
        decision_line = lines.get("decision_date")
        weights_line = lines.get("weights")
        weight_lines = dict(lines.get("weights_symbols") or {})
        try:
            decision_date = date.fromisoformat(record.decision_date)
            if str(decision_date) != record.decision_date:
                # fromisoformat also accepts basic (20260105) and week
                # (2026-W01-1) forms; BOOK section 6.2 fixes YYYY-MM-DD,
                # matching the prices.csv date rule.
                raise ValueError("not a YYYY-MM-DD date")
        except ValueError as exc:
            raise InputValidationError(
                "expected a YYYY-MM-DD date",
                source=source,
                line=decision_line,
                field=f"schedule[{index}].decision_date",
            ) from exc
        weights = {}
        for symbol, value in record.weights.items():
            field = f"schedule[{index}].weights.{symbol}"
            try:
                weights[symbol] = parse_decimal_string(value, field=field, source=source)
            except InputValidationError as exc:
                raise InputValidationError(
                    exc.message,
                    source=source,
                    line=weight_lines.get(symbol, weights_line),
                    field=field,
                ) from exc
        records.append(
            TargetRecord(
                decision_date,
                weights,
                source_line=decision_line,
                weights_line=weights_line,
                weight_lines=weight_lines,
            )
        )
    return TargetSchedule(model.base_currency, tuple(records))
