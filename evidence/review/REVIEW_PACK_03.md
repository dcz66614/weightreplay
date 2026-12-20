# P054 WeightReplay — Review Pack 03 of 06

- Source tree at commit `7dfa4480058711424483fa0c5a88d01d7325aa45`. Each file is reproduced verbatim between START/END FILE markers with its SHA-256.
- Files in this pack: 7 (src/weightreplay/io/targets_json.py … tests/test_accounting.py).

<!-- START FILE: src/weightreplay/io/targets_json.py sha256=b24dcbceaab3610d1bfc623168e7deb8aea9cf317aff5def0a5562873c6aeb58 bytes=9331 -->
## src/weightreplay/io/targets_json.py

`````text
"""Load target schedules and run configurations from local JSON."""

import json
from pathlib import Path
from typing import Never

from pydantic import BaseModel, ValidationError

from weightreplay.contracts import (
    InputValidationError,
    RunConfig,
    RunConfigModel,
    TargetSchedule,
    TargetsFileModel,
)
from weightreplay.io._input import read_utf8
from weightreplay.io.hashing import sha256_hex
from weightreplay.validation import parse_targets_model


def load_targets_json(path: str | Path) -> TargetSchedule:
    path = Path(path)
    return parse_targets_json_text(read_utf8(path), source=path.name)


def parse_targets_json_text(text: str, *, source: str = "targets.json") -> TargetSchedule:
    line_map = _scan_json_lines(text)
    model = _parse_json_model(text, TargetsFileModel, source, line_map=line_map)
    return parse_targets_model(model, source=source, record_lines=line_map["records"])


def load_run_config_json(path_or_text: str | Path) -> RunConfig:
    """Load a path or inline JSON starting with an object or array delimiter.

    Use Path for an ambiguous filename and parse_run_config_json_text for explicit text.
    """
    if isinstance(path_or_text, str) and path_or_text.lstrip().startswith(("{", "[")):
        return parse_run_config_json_text(path_or_text)
    path = Path(path_or_text)
    return parse_run_config_json_text(read_utf8(path), source=path.name)


def parse_run_config_json_text(text: str, *, source: str = "config.json") -> RunConfig:
    line_map = _scan_json_lines(text)
    model = _parse_json_model(text, RunConfigModel, source, line_map=line_map)
    try:
        return model.to_run_config()
    except InputValidationError as exc:
        line = line_map["top"].get(exc.field or "")
        raise InputValidationError(exc.message, source=source, line=line, field=exc.field) from exc


def _parse_json_model[Model: BaseModel](
    text: str, model: type[Model], source: str, *, line_map: dict | None = None
) -> Model:
    def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result = {}
        for key, value in pairs:
            if key in result:
                line = None
                if line_map:
                    line = next(
                        (ln for dup_key, ln in line_map.get("duplicates", []) if dup_key == key),
                        None,
                    )
                raise InputValidationError(
                    "duplicate JSON key", source=source, line=line, field=_field_part(key)
                )
            result[key] = value
        return result

    def reject_constant(_value: str) -> Never:
        raise InputValidationError("invalid JSON constant", source=source, field="json")

    try:
        data = json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except json.JSONDecodeError as exc:
        raise InputValidationError(
            f"malformed JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}",
            source=source,
            line=exc.lineno,
            field="json",
        ) from None
    except (RecursionError, ValueError):
        raise InputValidationError(
            "JSON exceeds decoder limits", source=source, field="json"
        ) from None

    try:
        return model.model_validate(data)
    except ValidationError as exc:
        error = exc.errors(include_url=False, include_context=False, include_input=False)[0]
        field = _format_loc(error["loc"])
        line = _line_for_loc(error["loc"], line_map)
        raise InputValidationError(error["msg"], source=source, line=line, field=field) from None


def _format_loc(loc: tuple) -> str:
    """Format a pydantic location as schedule[0].weights.AAA style."""
    if not loc:
        return "json"
    parts: list[str] = []
    for part in loc:
        if isinstance(part, int):
            if parts:
                parts[-1] = f"{parts[-1]}[{part}]"
            else:
                parts.append(f"[{part}]")
        else:
            parts.append(_field_part(part))
    return ".".join(parts)


def _line_for_loc(loc: tuple, line_map: dict | None) -> int | None:
    if not line_map or not loc:
        return None
    top = line_map.get("top", {})
    records = line_map.get("records", [])
    if loc[0] == "schedule" and len(loc) >= 2 and isinstance(loc[1], int):
        index = loc[1]
        if index >= len(records):
            return top.get("schedule")
        record = records[index]
        if len(loc) >= 4 and loc[2] == "weights":
            return record.get("weights_symbols", {}).get(str(loc[3]), record.get("weights"))
        if len(loc) >= 3 and loc[2] in ("decision_date", "weights"):
            return record.get(str(loc[2]))
        return record.get("decision_date") or record.get("weights")
    return top.get(str(loc[0]))


def _scan_json_lines(text: str) -> dict:
    """Locate 1-based lines of JSON keys for precise error reporting.

    Returns {"top": {key: line}, "records": [{"decision_date": line,
    "weights": line, "weights_symbols": {symbol: line}}, ...],
    "duplicates": [(key, line), ...]} aligned with schedule order;
    duplicates records each repeated key's second-occurrence line.
    Best-effort on malformed JSON; semantic errors only occur after a
    successful parse, where the scan is exact.
    """
    tokens = _json_tokens(text)
    line_map: dict = {"top": {}, "records": [], "duplicates": []}
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else (None, None, None)

    def parse_value(role: str, record_index: int | None) -> None:
        nonlocal pos
        kind, _value, _line = peek()
        if kind == "{":
            parse_object(role, record_index)
        elif kind == "[":
            parse_array(role, record_index)
        else:
            pos += 1

    def parse_object(role: str, record_index: int | None) -> None:
        nonlocal pos
        pos += 1  # consume {
        seen: set[str] = set()
        while True:
            kind, value, line = peek()
            if kind == "}":
                pos += 1
                return
            if kind is None:
                return
            if kind == ",":
                pos += 1
                continue
            if kind != "string":
                pos += 1
                continue
            key = value
            if key in seen:
                line_map["duplicates"].append((key, line))
            seen.add(key)
            pos += 1
            if peek()[0] == ":":
                pos += 1
            child_role, child_index = role, record_index
            if role == "top":
                line_map["top"][key] = line
                if key == "schedule":
                    child_role = "schedule"
            elif role == "record" and record_index is not None:
                if key in ("decision_date", "weights"):
                    line_map["records"][record_index][key] = line
                if key == "weights":
                    child_role = "weights"
            elif role == "weights" and record_index is not None:
                line_map["records"][record_index]["weights_symbols"][key] = line
            parse_value(child_role, child_index)

    def parse_array(role: str, record_index: int | None) -> None:
        nonlocal pos
        pos += 1  # consume [
        while True:
            kind = peek()[0]
            if kind == "]":
                pos += 1
                return
            if kind is None:
                return
            if kind == ",":
                pos += 1
                continue
            if role == "schedule" and kind == "{":
                line_map["records"].append({"weights_symbols": {}})
                parse_object("record", len(line_map["records"]) - 1)
            else:
                parse_value(role, record_index)

    if tokens:
        parse_value("top", None)
    return line_map


def _json_tokens(text: str) -> list[tuple[str, str | None, int]]:
    tokens: list[tuple[str, str | None, int]] = []
    i, line, n = 0, 1, len(text)
    while i < n:
        char = text[i]
        if char == "\n":
            line += 1
            i += 1
        elif char in " \t\r":
            i += 1
        elif char in "{}[]:,":
            tokens.append((char, None, line))
            i += 1
        elif char == '"':
            start, start_line = i, line
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                if text[i] == "\n":
                    line += 1
                i += 1
            raw = text[start:i]
            try:
                value = json.loads(raw)
            except ValueError:
                value = raw[1:-1]
            tokens.append(("string", value, start_line))
        else:
            start_line = line
            while i < n and text[i] not in ' \t\r\n{}[]:,"':
                i += 1
            tokens.append(("literal", None, start_line))
    return tokens


def _field_part(part: str | int) -> str:
    text = str(part)
    return text if len(text) <= 64 else f"{text[:61]}..."


def targets_sha256_of_bytes(data: bytes) -> str:
    return sha256_hex(data)
`````
<!-- END FILE: src/weightreplay/io/targets_json.py -->

<!-- START FILE: src/weightreplay/ui/__init__.py sha256=f2291e433afead99c5defd100df20a7d25e3a79e8b9b0c74a2a3e396be57dae7 bytes=346 -->
## src/weightreplay/ui/__init__.py

`````text
"""Streamlit views and Plotly figures for WeightReplay."""

from weightreplay.ui.charts import equity_curve, three_track_weights, turnover_cost_chart
from weightreplay.ui.views import render_result, render_results

__all__ = [
    "equity_curve",
    "render_result",
    "render_results",
    "three_track_weights",
    "turnover_cost_chart",
]
`````
<!-- END FILE: src/weightreplay/ui/__init__.py -->

<!-- START FILE: src/weightreplay/ui/charts.py sha256=6bf2c8438d6bff9f288ffcdb30326a2b363c3905d974f7ec29da8482dbfca645 bytes=6521 -->
## src/weightreplay/ui/charts.py

`````text
"""Build offline Plotly figures from completed replay results."""

from collections import defaultdict
from decimal import Decimal
from typing import Literal

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from weightreplay.contracts import PositionRow, ReplayResult, canonical_decimal_str

type WeightTrack = Literal["target", "executed", "drifted"]

DEVIATION_THRESHOLD = Decimal("0.01")


def equity_curve(result: ReplayResult, normalized: bool = False) -> go.Figure:
    rows = result.daily_ledger
    dates = [row.date for row in rows]
    if normalized:
        equity_name = "Normalized equity"
        equity_values = [float(row.equity_normalized) for row in rows]
        equity_title = "Equity (initial capital = 1)"
        equity_hover = (
            "%{x|%Y-%m-%d}<br>Normalized equity %{y:.4f}<br>Daily return %{customdata[0]}<br>"
            "Cash %{customdata[1]}<br>Holdings %{customdata[2]}<extra></extra>"
        )
    else:
        equity_name = "Closing equity"
        equity_values = [float(row.equity_close) for row in rows]
        equity_title = f"Closing equity ({result.base_currency})"
        equity_hover = (
            "%{x|%Y-%m-%d}<br>Equity %{y:,.2f}<br>Daily return %{customdata[0]}<br>"
            "Cash %{customdata[1]}<br>Holdings %{customdata[2]}<extra></extra>"
        )

    figure = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.7, 0.3])
    figure.add_trace(
        go.Scatter(
            name=equity_name,
            x=dates,
            y=equity_values,
            customdata=[
                [
                    "—" if row.daily_return is None else f"{row.daily_return:.2%}",
                    f"{row.cash_close:,.2f}",
                    f"{row.holdings_value_close:,.2f}",
                ]
                for row in rows
            ],
            mode="lines+markers",
            hovertemplate=equity_hover,
        ),
        row=1,
        col=1,
    )
    figure.add_trace(
        go.Scatter(
            name="Drawdown",
            x=dates,
            y=[float(row.drawdown) for row in rows],
            mode="lines",
            fill="tozeroy",
            hovertemplate="%{x|%Y-%m-%d}<br>Drawdown %{y:.2%}<extra></extra>",
        ),
        row=2,
        col=1,
    )
    figure.update_yaxes(title_text=equity_title, row=1, col=1)
    figure.update_yaxes(title_text="Drawdown", tickformat=".0%", row=2, col=1)
    return figure


def three_track_weights(result: ReplayResult, track: WeightTrack) -> go.Figure:
    weight_field = f"{track}_weight"
    cash_field = f"{track}_cash_weight"
    by_symbol: dict[str, list[PositionRow]] = defaultdict(list)
    for position in result.positions:
        by_symbol[position.symbol].append(position)

    figure = go.Figure()
    for symbol, positions in sorted(by_symbol.items()):
        figure.add_scatter(
            name="CASH (asset)" if symbol == "CASH" else symbol,
            x=[position.date for position in positions],
            y=[float(getattr(position, weight_field)) for position in positions],
            mode="lines",
            stackgroup="weights",
        )

    dates = [row.date for row in result.daily_ledger]
    figure.add_scatter(
        name="CASH",
        x=dates,
        y=[float(getattr(row, cash_field)) for row in result.daily_ledger],
        mode="lines",
        stackgroup="weights",
    )
    if track == "executed":
        deviations = [
            (position, position.execution_gap)
            for position in result.positions
            if abs(position.execution_gap) > DEVIATION_THRESHOLD
        ]
        if deviations:
            figure.add_scatter(
                name="Deviation > 1 pp",
                x=[position.date for position, _ in deviations],
                y=[float(position.executed_weight) for position, _ in deviations],
                customdata=[
                    [
                        position.symbol,
                        f"{position.target_weight:.2%}",
                        f"{position.executed_weight:.2%}",
                        f"{gap:+.2%}",
                    ]
                    for position, gap in deviations
                ],
                mode="markers",
                marker={"symbol": "diamond", "size": 9, "color": "#ae431c"},
                cliponaxis=False,
                hovertemplate=(
                    "%{x|%Y-%m-%d}<br>Asset %{customdata[0]}<br>Target %{customdata[1]}<br>"
                    "Executed %{customdata[2]}<br>Gap %{customdata[3]}<extra></extra>"
                ),
            )
    figure.update_layout(hovermode="closest")
    figure.update_yaxes(title_text=f"{track.title()} weight", tickformat=".0%", range=[0, 1])
    return figure


def turnover_cost_chart(result: ReplayResult) -> go.Figure:
    rows = result.daily_ledger
    dates = [row.date for row in rows]
    figure = make_subplots(specs=[[{"secondary_y": True}]])
    figure.add_bar(
        name="Buy notional",
        x=dates,
        y=[float(row.buy_notional) for row in rows],
        customdata=[f"{row.gross_turnover:.2%}" for row in rows],
        hovertemplate="Buy %{y:,.2f}<br>Gross turnover %{customdata}<extra></extra>",
    )
    figure.add_bar(name="Sell notional", x=dates, y=[float(row.sell_notional) for row in rows])
    figure.add_scatter(
        name="Commission",
        x=dates,
        y=[float(row.commission_total) for row in rows],
        mode="lines",
        secondary_y=True,
    )
    figure.add_scatter(
        name="Slippage",
        x=dates,
        y=[float(row.slippage_total) for row in rows],
        mode="lines",
        secondary_y=True,
    )
    constrained = [row for row in rows if row.lambda_applied is not None and row.lambda_applied < 1]
    if constrained:
        figure.add_scatter(
            name="CASH_CONSTRAINT",
            x=[row.date for row in constrained],
            y=[float(row.buy_notional) for row in constrained],
            customdata=[canonical_decimal_str(row.lambda_applied) for row in constrained],
            mode="markers",
            marker={"symbol": "diamond", "size": 9, "color": "#ae431c"},
            hovertemplate="CASH_CONSTRAINT<br>Lambda %{customdata}<extra></extra>",
        )
    figure.update_layout(barmode="group", hovermode="x unified")
    figure.update_yaxes(title_text=f"Notional ({result.base_currency})", secondary_y=False)
    figure.update_yaxes(title_text=f"Costs ({result.base_currency})", secondary_y=True)
    return figure
`````
<!-- END FILE: src/weightreplay/ui/charts.py -->

<!-- START FILE: src/weightreplay/ui/views.py sha256=fffdae5bba609de2e26b16fcb1e0a77646e46221490b789f254781206e73994a bytes=6686 -->
## src/weightreplay/ui/views.py

`````text
"""Render replay results with Streamlit."""

from collections.abc import Iterable
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from functools import partial

import pandas as pd
import streamlit as st

from weightreplay.contracts import (
    DailyLedgerRow,
    PositionRow,
    ReplayResult,
    TradeRecord,
    canonical_decimal_str,
)
from weightreplay.io import exports
from weightreplay.ui.charts import equity_curve, three_track_weights, turnover_cost_chart

_DOWNLOADS = (
    ("result.json", "application/json", exports.result_json_bytes),
    ("summary.json", "application/json", exports.summary_json_bytes),
    ("daily_ledger.csv", "text/csv", exports.daily_ledger_csv_bytes),
    ("positions.csv", "text/csv", exports.positions_csv_bytes),
    ("trades.csv", "text/csv", exports.trades_csv_bytes),
    ("report.html", "text/html", exports.report_html_bytes),
    ("run_manifest.json", "application/json", exports.run_manifest_json_bytes),
)


def _table(
    rows: Iterable[DailyLedgerRow | PositionRow | TradeRecord], columns: tuple[str, ...]
) -> pd.DataFrame:
    return pd.DataFrame(
        (
            [
                canonical_decimal_str(value) if isinstance(value, Decimal) else value
                for value in (getattr(row, column) for column in columns)
            ]
            for row in rows
        ),
        columns=columns,
    )


def ledger_frame(result: ReplayResult, date: date | None = None) -> pd.DataFrame:
    rows = (row for row in result.daily_ledger if date is None or row.date == date)
    return _table(rows, exports.LEDGER_COLUMNS)


def positions_frame(
    result: ReplayResult, date: date | None = None, symbols: Iterable[str] | None = None
) -> pd.DataFrame:
    selected = None if symbols is None else set(symbols)
    rows = (
        row
        for row in result.positions
        if (date is None or row.date == date) and (selected is None or row.symbol in selected)
    )
    return _table(rows, exports.POSITION_COLUMNS)


def trades_frame(result: ReplayResult, date: date | None = None) -> pd.DataFrame:
    rows = (row for row in result.trades if date is None or row.date == date)
    return _table(rows, exports.TRADE_COLUMNS)


def divergence_card_data(result: ReplayResult) -> dict | None:
    witness = result.first_divergence
    return None if witness is None else asdict(witness)


def render_summary(result: ReplayResult) -> None:
    summary = result.summary
    currency = result.base_currency
    short_hashes = " · ".join(
        f"{name.removesuffix('_sha256')} {digest[:12]}"
        for name, digest in sorted(result.input_hashes.items())
    )
    st.text(f"Run {result.run_id[:12]} · {short_hashes}")
    metrics = (
        ("Initial capital", f"{summary.initial_capital:,.2f} {currency}"),
        ("Final equity", f"{summary.final_equity:,.2f} {currency}"),
        ("Total return", f"{summary.total_return:.2%}"),
        ("Max drawdown", f"{summary.max_drawdown:.2%}"),
        ("Total commission", f"{summary.total_commission:,.2f} {currency}"),
        ("Total slippage", f"{summary.total_slippage_cost:,.2f} {currency}"),
        ("Total traded notional", f"{summary.total_traded_notional:,.2f} {currency}"),
    )
    for column, (label, value) in zip(st.columns(len(metrics)), metrics, strict=True):
        column.metric(label, value)


def render_first_divergence(result: ReplayResult) -> None:
    witness = divergence_card_data(result)
    with st.container(border=True):
        st.subheader("First divergence")
        if witness is None:
            st.write("No execution divergence within tolerance")
            return

        st.text(f"{witness['date']} · {witness['symbol']} · {witness['reason']}")
        metrics = (
            ("Target", f"{witness['target_weight']:.4%}"),
            ("Executed", f"{witness['executed_weight']:.4%}"),
            ("Drifted", f"{witness['drifted_weight']:.4%}"),
            ("Execution gap", f"{witness['execution_gap']:+.8%}"),
            ("Drift gap", f"{witness['drift_gap']:+.8%}"),
        )
        for column, (label, value) in zip(st.columns(len(metrics)), metrics, strict=True):
            column.metric(label, value)
        scale = witness["lambda_applied"]
        scale_text = "—" if scale is None else canonical_decimal_str(scale)
        st.text(f"Lambda {scale_text} · Ledger row {witness['date']} / {witness['ledger_index']}")


def render_audit_tables(result: ReplayResult) -> None:
    st.subheader("Ledger drill-down")
    day = st.selectbox(
        "Ledger date", [row.date for row in result.daily_ledger], format_func=str, key="ledger_date"
    )
    ledger, trades, positions = st.tabs(("Daily ledger", "Trades", "Positions"))
    with ledger:
        st.dataframe(ledger_frame(result, day), hide_index=True)
    with trades:
        day_trades = trades_frame(result, day)
        if day_trades.empty:
            st.write("No trades on this date.")
        st.dataframe(day_trades, hide_index=True)
    with positions:
        symbols = st.multiselect(
            "Assets", sorted({row.symbol for row in result.positions}), placeholder="All assets"
        )
        st.dataframe(positions_frame(result, day, symbols or None), hide_index=True)


def render_downloads(result: ReplayResult) -> None:
    st.subheader("Downloads")
    for column, (filename, mime, serialize) in zip(
        st.columns(len(_DOWNLOADS)), _DOWNLOADS, strict=True
    ):
        column.download_button(
            filename,
            data=partial(serialize, result),
            file_name=filename,
            mime=mime,
            on_click="ignore",
        )


def render_result(result: ReplayResult) -> None:
    render_summary(result)
    with st.expander("Input fingerprints"):
        st.text(
            "\n".join(f"{name}  {digest}" for name, digest in sorted(result.input_hashes.items()))
        )

    st.subheader("Equity curve")
    equity_units = st.radio(
        "Equity units",
        ("Currency", "Normalized"),
        horizontal=True,
        key="equity_units",
    )
    st.plotly_chart(equity_curve(result, normalized=equity_units == "Normalized"))
    st.subheader("Portfolio weights")
    track = st.radio(
        "Weight track",
        ("target", "executed", "drifted"),
        index=1,
        format_func=str.title,
        horizontal=True,
        key="weight_track",
    )
    st.plotly_chart(three_track_weights(result, track))
    st.subheader("Trading and costs")
    st.plotly_chart(turnover_cost_chart(result))
    render_first_divergence(result)
    render_audit_tables(result)
    render_downloads(result)


render_results = render_result
`````
<!-- END FILE: src/weightreplay/ui/views.py -->

<!-- START FILE: src/weightreplay/validation.py sha256=730c30a45c2d51d2025cd4be254fddb3c31493e93bd64f02d6e134ec6d3657d8 bytes=7826 -->
## src/weightreplay/validation.py

`````text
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
`````
<!-- END FILE: src/weightreplay/validation.py -->

<!-- START FILE: tests/oracle_reference.py sha256=1a6ce7341d54bc6326a0f223ca11e8dabf45254344dac4edd90f76e52fcfe704 bytes=11620 -->
## tests/oracle_reference.py

`````text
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
`````
<!-- END FILE: tests/oracle_reference.py -->

<!-- START FILE: tests/test_accounting.py sha256=9a89cb8b4023b3c0617c47ef2887638db1cd1e821ca378d6cbce51bde9d7e235 bytes=10959 -->
## tests/test_accounting.py

`````text
from datetime import date, timedelta
from decimal import Decimal, localcontext

import pytest

from weightreplay.contracts import (
    InvariantError,
    PriceBar,
    ReplayResult,
    RunConfig,
    TargetRecord,
    TargetSchedule,
)
from weightreplay.engine.execution import _settle_cash, execute_day
from weightreplay.engine.replay import replay
from weightreplay.engine.state import PortfolioState
from weightreplay.validation import build_price_calendar

D = Decimal
ZERO = D(0)
ONE = D(1)
FIRST_DAY = date(2026, 1, 5)
NO_COSTS = RunConfig(D(10000), ZERO, ZERO)
BOOK_COSTS = RunConfig(D(10000), D(10), D(5))
HIGH_COSTS = RunConfig(D(10000), D(500), D(500))


def _replay(
    daily_prices: list[dict[str, tuple[int, int]]],
    decisions: dict[int, dict[str, Decimal]],
    config: RunConfig,
) -> ReplayResult:
    days = [FIRST_DAY + timedelta(days=index) for index in range(len(daily_prices))]
    calendar = build_price_calendar(
        [
            PriceBar(day, symbol, D(open_price), D(close_price))
            for day, prices in zip(days, daily_prices, strict=True)
            for symbol, (open_price, close_price) in prices.items()
        ]
    )
    schedule = TargetSchedule(
        "USD", tuple(TargetRecord(days[index], weights) for index, weights in decisions.items())
    )
    return replay(calendar, schedule, config)


def test_book_canonical_example():
    result = _replay(
        [{"AAA": (100, 100)}, {"AAA": (100, 110)}],
        {0: {"AAA": D("0.50")}},
        BOOK_COSTS,
    )

    (trade,) = result.trades
    assert trade.requested_qty == trade.executed_qty == D(50)
    assert trade.reference_price == D(100)
    assert trade.execution_price == D("100.05")
    assert trade.notional_reference == D(5000)
    assert trade.commission == D("5.0025")
    assert trade.slippage_cost == D("2.50")
    row = result.daily_ledger[1]
    assert row.cash_close == D("4992.4975")
    assert row.equity_close == D("10492.4975")
    assert row.daily_return == D("0.04924975")
    assert row.buy_turnover == row.gross_turnover == D("0.5")
    assert row.sell_turnover == ZERO


def test_sell_proceeds_fund_full_buy():
    result = _replay(
        [{"BBB": (50, 50), "AAA": (100, 100)}] * 3,
        {0: {"AAA": D("0.8")}, 1: {"BBB": ONE}},
        NO_COSTS,
    )

    assert result.daily_ledger[1].cash_close == D(2000)
    row = result.daily_ledger[2]
    sell, buy = [trade for trade in result.trades if trade.date == row.date]
    assert (sell.symbol, sell.side, buy.symbol, buy.side) == ("AAA", "SELL", "BBB", "BUY")
    assert sell.requested_qty == sell.executed_qty == D(-80)
    assert sell.lambda_applied is None
    assert buy.requested_qty == buy.executed_qty == D(200)
    assert buy.notional_reference == D(10000)
    assert buy.lambda_applied == row.lambda_applied == ONE
    assert not row.cash_constraint
    assert row.cash_close == ZERO


def test_expensive_buys_share_one_cash_constraint_scale():
    result = _replay(
        [{"AAA": (100, 100), "BBB": (50, 50), "CCC": (25, 25)}] * 3,
        {0: {"AAA": D("0.6")}, 1: {"CCC": D("0.4"), "BBB": D("0.4"), "AAA": D("0.2")}},
        HIGH_COSTS,
    )

    row = result.daily_ledger[2]
    sell, buy_bbb, buy_ccc = [trade for trade in result.trades if trade.date == row.date]
    assert [trade.symbol for trade in (sell, buy_bbb, buy_ccc)] == ["AAA", "BBB", "CCC"]
    assert sell.requested_qty == sell.executed_qty == D("-41.23")
    assert sell.execution_price == D(95)
    assert sell.commission == D("195.8425")
    assert sell.slippage_cost == D("206.15")
    # Day 1 cash is 10000 - 6000 * 1.05² = 3385. Selling 4123 at reference prices
    # nets 4123 * 0.95² = 3721.0075. Requested buys cost 7508 * 1.05² = 8277.57.
    with localcontext(prec=50):
        expected_scale = D("7106.0075") / D("8277.57")
        assert buy_bbb.requested_qty == D("75.08")
        assert buy_ccc.requested_qty == D("150.16")
        # Executed quantities use exact multiplication; compare to the
        # prec-50 hand product within rounding residue.
        assert abs(buy_bbb.executed_qty - D("75.08") * expected_scale) <= D("1e-40")
        assert buy_bbb.executed_qty <= buy_bbb.requested_qty
        assert abs(buy_ccc.executed_qty - D("150.16") * expected_scale) <= D("1e-40")
    assert buy_bbb.lambda_applied == buy_ccc.lambda_applied == row.lambda_applied == expected_scale
    assert row.lambda_applied < ONE
    assert row.cash_constraint
    assert ZERO <= row.cash_close < D("1e-30")
    for position in result.positions:
        if position.date == row.date and position.symbol in {"BBB", "CCC"}:
            assert position.executed_weight < position.target_weight == D("0.4")


def test_zero_costs_hit_targets_and_keep_residual_cash():
    weights = {"AAA": D("0.25"), "BBB": D("0.35")}
    result = _replay(
        [{"AAA": (3, 3), "BBB": (8, 8)}] * 3,
        {0: weights, 1: weights},
        RunConfig(D(1200), ZERO, ZERO),
    )

    day_one, day_two = result.daily_ledger[1:]
    assert day_one.cash_close == D(480)  # 1200 - 300 - 420
    assert day_one.commission_total == day_one.slippage_total == ZERO
    with localcontext(prec=50):
        assert day_one.cash_close == (ONE - sum(weights.values())) * day_one.pretrade_equity
        for position in result.positions:
            if position.date == day_one.date:
                assert abs(position.executed_weight - weights[position.symbol]) < D("1e-40")
    assert day_two.target_executed
    assert day_two.lambda_applied == ONE
    assert day_two.cash_close == day_one.cash_close
    assert len(result.trades) == 2
    assert all(trade.date == day_one.date for trade in result.trades)


def test_empty_target_exits_all_holdings():
    result = _replay(
        [{"AAA": (100, 100)}, {"AAA": (100, 110)}, {"AAA": (120, 120)}],
        {0: {"AAA": D("0.5")}, 1: {}},
        BOOK_COSTS,
    )

    row = result.daily_ledger[2]
    sell = result.trades[-1]
    assert sell.side == "SELL"
    assert sell.requested_qty == sell.executed_qty == D(-50)
    assert sell.execution_price == D("119.94")
    assert sell.notional_reference == D(6000)
    assert sell.commission == D("5.997")
    assert sell.slippage_cost == D(3)
    assert result.positions[-1].shares_close == ZERO
    assert row.pretrade_equity == D("10992.4975")
    assert row.cash_close == D("10983.5005")  # 10992.4975 - 5.997 - 3
    assert row.buy_turnover == ZERO
    assert row.lambda_applied == ONE
    assert not row.cash_constraint
    with localcontext(prec=50):
        assert row.sell_turnover == D(6000) / D("10992.4975")


def test_day_without_target_keeps_shares_and_charges_no_fees():
    result = _replay(
        [{"AAA": (100, 100)}, {"AAA": (100, 110)}, {"AAA": (105, 120)}],
        {0: {"AAA": D("0.5")}},
        BOOK_COSTS,
    )

    day_one, day_two = result.daily_ledger[1:]
    assert not day_two.target_executed
    assert day_two.lambda_applied is None
    assert not day_two.cash_constraint
    assert [position.shares_close for position in result.positions] == [ZERO, D(50), D(50)]
    assert day_two.cash_close == day_one.cash_close
    assert day_two.commission_total == day_two.slippage_total == ZERO
    assert all(trade.date != day_two.date for trade in result.trades)


def test_accounting_identities_across_rebalances_and_price_changes():
    result = _replay(
        [
            {"AAA": (11, 12), "BBB": (19, 18), "CCC": (34, 32), "DDD": (45, 48)},
            {"AAA": (14, 15), "BBB": (19, 20), "CCC": (31, 29), "DDD": (46, 45)},
            {"AAA": (15, 13), "BBB": (17, 21), "CCC": (32, 34), "DDD": (49, 50)},
            {"AAA": (14, 15), "BBB": (25, 22), "CCC": (30, 28), "DDD": (51, 52)},
            {"AAA": (16, 17), "BBB": (23, 20), "CCC": (28, 31), "DDD": (53, 54)},
        ],
        {0: {"AAA": D("0.3"), "BBB": D("0.5")}, 1: {"DDD": D("0.5"), "CCC": D("0.5")}, 3: {}},
        BOOK_COSTS,
    )

    rotation = result.daily_ledger[2]
    assert [
        (trade.side, trade.symbol) for trade in result.trades if trade.date == rotation.date
    ] == [
        ("SELL", "AAA"),
        ("SELL", "BBB"),
        ("BUY", "CCC"),
        ("BUY", "DDD"),
    ]
    with localcontext(prec=50):
        for row in result.daily_ledger:
            positions = [position for position in result.positions if position.date == row.date]
            closing_holdings = sum(position.shares_close * position.close for position in positions)
            expected_post_trade = row.pretrade_equity - row.commission_total - row.slippage_total
            assert abs(row.post_trade_equity - expected_post_trade) <= D("1e-30")
            # Exact share arithmetic can carry balances past 50 digits; the
            # recomputed sum at context precision may differ in last digits.
            assert abs(row.equity_close - (row.cash_close + closing_holdings)) <= D("1e-30")
            assert row.cash_close >= ZERO


def test_partial_target_leaves_cash_less_execution_costs():
    result = _replay(
        [{"AAA": (100, 100), "BBB": (50, 50)}] * 2,
        {0: {"AAA": D("0.4"), "BBB": D("0.2")}},
        BOOK_COSTS,
    )

    row = result.daily_ledger[1]
    assert row.target_cash_weight == D("0.4")
    assert row.cash_close == D("3990.997")  # 4000 - 3 slippage - 6.003 commission
    with localcontext(prec=50):
        assert row.executed_cash_weight == D("3990.997") / D("9990.997")


def test_cash_constraint_clamps_negative_rounding_residue():
    result = _replay([{"AAA": (1, 1)}] * 2, {0: {"AAA": ONE}}, RunConfig(D(200), D(500), D(500)))

    row = result.daily_ledger[1]
    with localcontext(prec=50):
        expected_scale = D(200) / D("220.5")
        raw_cash = D(200) - (D(200) * expected_scale) * D("1.05") * D("1.05")
        assert -D("1e-30") < raw_cash < ZERO
    assert row.lambda_applied == expected_scale
    assert row.cash_constraint
    assert row.cash_close == ZERO


def test_cash_settle_clamps_only_sub_tolerance_residue():
    # Boundary contract of the cash-residue clamp: shortfalls strictly
    # inside (-1e-30, 0) clamp to zero; at or beyond -1e-30 they raise.
    with localcontext(prec=60):
        assert _settle_cash(D(100), D(100) + D("5e-31"), FIRST_DAY) == ZERO
        with pytest.raises(InvariantError, match="cash balance is negative"):
            _settle_cash(D(100), D(100) + D("1e-30"), FIRST_DAY)
        with pytest.raises(InvariantError, match="cash balance is negative"):
            _settle_cash(D(100), D(100) + D("2e-30"), FIRST_DAY)
        assert _settle_cash(D(100), D(40), FIRST_DAY) == D(60)


def test_zero_pretrade_equity_skips_a_nonzero_target():
    state = PortfolioState(ZERO, {"AAA": ZERO})
    with localcontext(prec=50):
        outcome = execute_day(state, {"AAA": ONE}, {"AAA": ONE}, BOOK_COSTS, FIRST_DAY)

    assert outcome.trades == []
    assert outcome.lambda_applied == ONE
    assert not outcome.cash_constraint
    assert outcome.cash_after == ZERO
    assert outcome.shares_after == {"AAA": ZERO}
`````
<!-- END FILE: tests/test_accounting.py -->

