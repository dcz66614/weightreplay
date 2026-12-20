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
