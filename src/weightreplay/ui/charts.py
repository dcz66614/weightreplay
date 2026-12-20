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
