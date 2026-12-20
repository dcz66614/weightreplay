"""Exercise the real Streamlit widgets with AppTest, including replay and file uploads."""

import csv
import json
from dataclasses import asdict, replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from weightreplay.contracts import InvariantError, canonical_decimal_str
from weightreplay.io import exports, loading, replay_files
from weightreplay.io.targets_json import load_run_config_json
from weightreplay.ui import equity_curve, three_track_weights, turnover_cost_chart
from weightreplay.ui.views import divergence_card_data, ledger_frame, positions_frame, trades_frame

ROOT = Path(__file__).resolve().parents[1]
PRESET = ROOT / "fixtures" / "WR-D-cash-constraint"
ROTATION = "WR-C-rotation"


def replay_preset(name, *, zero_cost=False):
    preset = ROOT / "fixtures" / name
    config = load_run_config_json(preset / "config.json")
    if zero_cost:
        config = replace(config, commission_bps=Decimal(0), slippage_bps=Decimal(0))
    return replay_files(preset / "prices.csv", preset / "targets.json", config)


def test_ui_replays_cash_constraint_and_offers_downloads():
    app = AppTest.from_file(str(ROOT / "app.py")).run()
    assert not app.exception
    assert app.title[0].value == "WeightReplay — 权重回放"

    app.selectbox(key="preset").select(PRESET.name).run()
    assert not app.button(key="replay").proto.disabled
    app.button(key="replay").click().run()
    assert not app.exception
    result = app.session_state["result"]
    assert result.first_divergence.reason == "CASH_CONSTRAINT"
    assert {button.proto.label for button in app.get("download_button")} == {
        "result.json",
        "summary.json",
        "daily_ledger.csv",
        "positions.csv",
        "trades.csv",
        "report.html",
        "run_manifest.json",
    }
    assert app.dataframe[0].value["equity_close"].map(type).eq(str).all()
    assert app.dataframe[0].value["equity_close"].iloc[0] == "10000"
    assert app.dataframe[0].value["equity_normalized"].iloc[0] == "1"

    app.radio(key="equity_units").set_value("Normalized").run()
    assert not app.exception
    assert app.session_state["result"] == result

    app.text_input(key=f"{PRESET.name}:commission_bps").set_value("not a decimal").run()
    assert app.button(key="replay").proto.disabled
    assert "field 'commission_bps'" in app.error[0].value
    assert app.session_state["result"] == result


def test_ui_uploads_validate_and_share_file_replay_provenance():
    app = AppTest.from_file(str(ROOT / "app.py")).run()
    app.selectbox(key="preset").select("Upload files").run()
    assert app.button(key="replay").proto.disabled

    preset = ROOT / "fixtures" / "WR-A-flat"
    prices_path, targets_path = preset / "prices.csv", preset / "targets.json"
    prices, targets = app.file_uploader
    prices.upload(prices_path.name, prices_path.read_bytes(), "text/csv")
    targets.upload(targets_path.name, b'{"schema": "unsupported"}', "application/json")
    app.run()
    assert not app.exception
    assert app.button(key="replay").proto.disabled
    assert "targets.json line 1 field 'schema'" in app.error[0].value

    app.file_uploader[1].set_value(
        (targets_path.name, targets_path.read_bytes(), "application/json")
    )
    app.run()
    assert not app.button(key="replay").proto.disabled
    app.button(key="replay").click().run()
    assert not app.exception
    config = load_run_config_json(preset / "config.json")
    assert app.session_state["result"] == replay_files(prices_path, targets_path, config)


@pytest.mark.parametrize("preset", ["WR-B-drift", PRESET.name])
def test_chart_traces_use_replay_weights_and_deviations(preset):
    result = replay_preset(preset)
    equity, drawdown = equity_curve(result).data
    assert equity.name == "Closing equity"
    assert list(equity.y) == [float(row.equity_close) for row in result.daily_ledger]
    assert drawdown.name == "Drawdown"
    assert drawdown.yaxis == "y2"
    assert list(drawdown.y) == [float(row.drawdown) for row in result.daily_ledger]
    assert min(drawdown.y) == pytest.approx(float(result.summary.max_drawdown))
    normalized_equity, normalized_drawdown = equity_curve(result, normalized=True).data
    assert normalized_equity.name == "Normalized equity"
    assert list(normalized_equity.y) == [
        float(row.equity_normalized) for row in result.daily_ledger
    ]
    assert normalized_equity.y[0] == pytest.approx(1.0)
    assert list(normalized_drawdown.y) == list(drawdown.y)
    deviations = [
        (row.date, row.symbol)
        for row in result.positions
        if abs(row.execution_gap) > Decimal("0.01")
    ]
    if preset == PRESET.name:
        assert deviations == [
            (day, symbol)
            for day in (date(2026, 1, 7), date(2026, 1, 8))
            for symbol in ("AAA", "BBB")
        ]
    for track in ("target", "executed", "drifted"):
        figure = three_track_weights(result, track)
        assert [trace.name for trace in figure.data[:3]] == ["AAA", "BBB", "CASH"]
        assert all(trace.stackgroup == "weights" for trace in figure.data[:3])
        assert tuple(figure.layout.yaxis.range) == (0, 1)
        assert list(figure.data[2].y) == [
            float(getattr(row, f"{track}_cash_weight")) for row in result.daily_ledger
        ]
        if track == "executed" and deviations:
            marker = figure.data[3]
            assert marker.name == "Deviation > 1 pp"
            assert marker.mode == "markers"
            assert list(zip(marker.x, (item[0] for item in marker.customdata), strict=True)) == (
                deviations
            )
            assert all(
                label in marker.hovertemplate for label in ("Asset", "Target", "Executed", "Gap")
            )
        else:
            assert len(figure.data) == 3

    costs = turnover_cost_chart(result)
    buy, sell, commission, slippage, *constraints = costs.data
    assert [buy.name, sell.name, commission.name, slippage.name] == [
        "Buy notional",
        "Sell notional",
        "Commission",
        "Slippage",
    ]
    assert buy.type == sell.type == "bar"
    assert costs.layout.barmode == "group"
    assert commission.yaxis == slippage.yaxis == "y2"
    if preset == PRESET.name:
        (marker,) = constraints
        assert marker.name == "CASH_CONSTRAINT"
        assert list(marker.x) == [row.date for row in result.daily_ledger[1:3]]
    else:
        assert not constraints


def test_ledger_drill_down_matches_result_and_csv():
    result = replay_preset(ROTATION)
    equity = ledger_frame(result)["equity_close"].tolist()
    assert equity == [canonical_decimal_str(row.equity_close) for row in result.daily_ledger]
    csv_rows = csv.DictReader(exports.daily_ledger_csv_bytes(result).decode().splitlines())
    assert equity == [row["equity_close"] for row in csv_rows]

    day = date(2026, 1, 8)
    assert ledger_frame(result, day)["date"].tolist() == [day]
    trades = trades_frame(result, day)
    assert list(trades[["side", "symbol"]].itertuples(index=False, name=None)) == [
        ("SELL", "AAA"),
        ("BUY", "BBB"),
    ]
    assert trades["executed_qty"].tolist() == [
        canonical_decimal_str(trade.executed_qty) for trade in result.trades if trade.date == day
    ]
    (position,) = [row for row in result.positions if row.date == day and row.symbol == "BBB"]
    filtered = positions_frame(result, day, ["BBB"])
    assert list(filtered["symbol"]) == ["BBB"]
    for field in ("target_weight", "executed_weight", "drifted_weight"):
        assert filtered[field].tolist() == [canonical_decimal_str(getattr(position, field))]


def test_divergence_card_uses_replay_witness():
    result = replay_preset(PRESET.name)
    assert divergence_card_data(result) == asdict(result.first_divergence)
    assert divergence_card_data(replay_preset("WR-A-flat", zero_cost=True)) is None


def test_ui_rotation_track_and_drill_down_preserve_previous_result_on_failure(monkeypatch):
    app = AppTest.from_file(str(ROOT / "app.py")).run()
    app.selectbox(key="preset").select(ROTATION).run()
    app.button(key="replay").click().run()
    assert not app.exception
    result = app.session_state["result"]
    assert result == replay_preset(ROTATION)

    app.radio(key="weight_track").set_value("drifted").run()
    assert not app.exception
    weight_figure = json.loads(app.get("plotly_chart")[1].proto.spec)
    assert weight_figure["layout"]["yaxis"]["title"]["text"] == "Drifted weight"

    app.selectbox(key="ledger_date").select(date(2026, 1, 8)).run()
    app.multiselect[0].select("BBB").run()
    assert not app.exception
    assert app.dataframe[1].value["side"].tolist() == ["SELL", "BUY"]
    assert app.dataframe[2].value["symbol"].tolist() == ["BBB"]

    def fail_replay(*args):
        raise InvariantError("test replay failure")

    monkeypatch.setattr(loading, "replay_loaded", fail_replay)
    app.selectbox(key="preset").select(PRESET.name).run()
    app.button(key="replay").click().run()
    assert not app.exception
    assert "Replay failed (test replay failure)" in app.error[0].value
    assert app.session_state["result"] == result
    assert app.dataframe[1].value["side"].tolist() == ["SELL", "BUY"]
