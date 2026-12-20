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
