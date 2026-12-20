"""Exercise the frozen replay contract through files, exports, CLI, and Streamlit."""

import csv
import hashlib
import json
from dataclasses import asdict, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.oracle_reference import oracle_replay
from weightreplay import cli
from weightreplay.contracts import DECIMAL_PRECISION, InputValidationError
from weightreplay.io import load_and_validate, replay_files
from weightreplay.io.exports import export_result_bundle, load_result_json, result_sha256
from weightreplay.io.targets_json import load_run_config_json

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
PRESETS = (
    "WR-A-flat",
    "WR-B-drift",
    "WR-C-rotation",
    "WR-D-cash-constraint",
    "WR-E-drawdown",
    "WR-F-cash-only",
)
ROTATION = FIXTURES / "WR-C-rotation"
BUNDLE_FILES = {
    "result.json",
    "summary.json",
    "daily_ledger.csv",
    "positions.csv",
    "trades.csv",
    "report.html",
}
DAYS = tuple(date(2026, 1, 5) + timedelta(days=i) for i in range(8))
ENTRY_WEIGHTS = {"AAA": "0.3", "BBB": "0.2", "CCC": "0.1"}


def _preset_files(folder):
    return folder / "prices.csv", folder / "targets.json", folder / "config.json"


def _write_prices(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("date", "symbol", "open", "close"))
        writer.writerows(rows)


def _write_targets(path, decisions):
    data = {
        "schema": "weightreplay.targets/v1",
        "base_currency": "USD",
        "schedule": [
            {"decision_date": day.isoformat(), "weights": weights} for day, weights in decisions
        ],
    }
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def imported_files(tmp_path):
    prices, targets, config = _preset_files(tmp_path)
    _write_prices(
        prices,
        [
            (day, symbol, base + index, base + 2 * index)
            for index, day in enumerate(DAYS)
            for symbol, base in (("AAA", 53), ("BBB", 71), ("CCC", 97))
        ],
    )
    _write_targets(targets, [(DAYS[0], ENTRY_WEIGHTS), (DAYS[4], {})])
    config.write_text(
        json.dumps({"initial_capital": "7532.19", "commission_bps": "7", "slippage_bps": "13"}),
        encoding="utf-8",
    )
    return prices, targets, config


def _replay(files):
    prices, targets, config = files
    return replay_files(prices, targets, load_run_config_json(config))


def _cli_replay(files, out):
    prices, targets, config = map(str, files)
    return cli.main(
        ["replay", "--prices", prices, "--targets", targets, "--config", config, "--out", str(out)]
    )


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _ledger_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.mark.parametrize("preset", PRESETS)
def test_preset_bundle_integrity_and_oracle(preset, tmp_path):
    files = _preset_files(FIXTURES / preset)
    prices, targets, config = files
    result = _replay(files)
    export_result_bundle(result, tmp_path)

    manifest = _read_json(tmp_path / "run_manifest.json")
    assert set(manifest["files"]) == BUNDLE_FILES
    assert {path.name for path in tmp_path.iterdir()} == BUNDLE_FILES | {"run_manifest.json"}
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest, name
    assert (
        manifest["input_hashes"]["prices_sha256"] == hashlib.sha256(prices.read_bytes()).hexdigest()
    )
    assert (
        manifest["input_hashes"]["targets_sha256"]
        == hashlib.sha256(targets.read_bytes()).hexdigest()
    )

    exported = load_result_json(tmp_path / "result.json")
    assert exported["run_id"] == manifest["run_id"] == result.run_id
    assert exported["input_hashes"] == manifest["input_hashes"] == result.input_hashes
    canonical_json = json.dumps(exported, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert manifest["result_sha256"] == hashlib.sha256(canonical_json.encode()).hexdigest()
    oracle = oracle_replay(*load_and_validate(prices, targets), load_run_config_json(config))

    # BOOK §5.7 permits residue from independently ordered Decimal operations.
    with localcontext(prec=DECIMAL_PRECISION):
        for actual, expected in zip(exported["daily_ledger"], oracle["daily"], strict=True):
            assert date.fromisoformat(actual["date"]) == expected["date"]
            for field in ("cash_close", "pretrade_equity", "post_trade_equity", "equity_close"):
                assert abs(Decimal(actual[field]) - expected[field]) <= Decimal("1e-30"), (
                    preset,
                    actual["date"],
                    field,
                    actual[field],
                    expected[field],
                )
        for actual, expected in zip(exported["positions"], oracle["positions"], strict=True):
            assert (date.fromisoformat(actual["date"]), actual["symbol"]) == (
                expected["date"],
                expected["symbol"],
            )
            assert abs(Decimal(actual["shares_close"]) - expected["shares_close"]) <= Decimal(
                "1e-30"
            ), (
                preset,
                actual["date"],
                actual["symbol"],
                actual["shares_close"],
                expected["shares_close"],
            )


def test_user_import_exports_engine_ledger_and_report(imported_files, tmp_path):
    out = tmp_path / "cli"
    assert _cli_replay(imported_files, out) == 0
    result = _replay(imported_files)
    assert len(result.daily_ledger) == 8
    assert {position.symbol for position in result.positions} == {"AAA", "BBB", "CCC"}
    assert [(trade.date, trade.side) for trade in result.trades] == [
        (DAYS[1], "BUY"),
    ] * 3 + [(DAYS[5], "SELL")] * 3

    for cells, row in zip(_ledger_csv(out / "daily_ledger.csv"), result.daily_ledger, strict=True):
        expected = asdict(row)
        assert cells.keys() == expected.keys()
        for field, value in expected.items():
            cell = cells[field]
            if isinstance(value, Decimal):
                assert Decimal(cell) == value, (row.date, field)
            elif isinstance(value, date):
                assert date.fromisoformat(cell) == value
            elif isinstance(value, bool):
                assert cell == str(value).lower(), (row.date, field)
            else:
                assert value is None and cell == "", (row.date, field)
    assert result.run_id in (out / "report.html").read_text(encoding="utf-8")


def test_api_and_cli_bundles_are_byte_identical(imported_files, tmp_path, capsys):
    api_out, cli_out = tmp_path / "api", tmp_path / "cli"
    result = _replay(imported_files)
    api_manifest = export_result_bundle(result, api_out)
    assert _cli_replay(imported_files, cli_out) == 0
    cli_manifest = _read_json(cli_out / "run_manifest.json")
    assert cli_manifest["run_id"] == result.run_id
    assert cli_manifest["result_sha256"] == api_manifest["result_sha256"] == result_sha256(result)
    stdout = capsys.readouterr().out.splitlines()
    assert f"run_id: {result.run_id}" in stdout
    assert f"result_sha256: {api_manifest['result_sha256']}" in stdout
    files = BUNDLE_FILES | {"run_manifest.json"}
    assert {path.name for path in api_out.iterdir()} == files
    assert {path.name for path in cli_out.iterdir()} == files
    for name in files:
        assert (api_out / name).read_bytes() == (cli_out / name).read_bytes(), name


def test_future_prices_do_not_change_past_execution(tmp_path):
    prices, _, config = _preset_files(ROTATION)
    targets = tmp_path / "targets.json"
    rows = list(csv.reader(prices.read_text(encoding="utf-8").splitlines()[1:]))
    days = sorted({date.fromisoformat(row[0]) for row in rows})
    # Rotate on the final open so its trades must be independent of its close.
    _write_targets(targets, [(days[0], {"AAA": "0.8"}), (days[-2], {"BBB": "0.8"})])
    baseline = _replay((prices, targets, config))
    last_day = baseline.daily_ledger[-1].date
    assert baseline.trades[-1].date == last_day

    changed_close = tmp_path / "changed_close.csv"
    _write_prices(
        changed_close,
        [
            (day, symbol, opening, "250" if day == last_day.isoformat() else closing)
            for day, symbol, opening, closing in rows
        ],
    )
    close_replay = _replay((changed_close, targets, config))
    assert close_replay.daily_ledger[:-1] == baseline.daily_ledger[:-1]
    assert close_replay.trades == baseline.trades
    assert close_replay.daily_ledger[-1].equity_close != baseline.daily_ledger[-1].equity_close

    changed_open = tmp_path / "changed_open.csv"
    _write_prices(
        changed_open,
        [
            (
                day,
                symbol,
                "150" if (day, symbol) == (last_day.isoformat(), "BBB") else opening,
                closing,
            )
            for day, symbol, opening, closing in rows
        ],
    )
    open_replay = _replay((changed_open, targets, config))
    past_trades = tuple(trade for trade in baseline.trades if trade.date < last_day)
    assert past_trades
    assert tuple(trade for trade in open_replay.trades if trade.date < last_day) == past_trades
    assert open_replay.trades[-1].reference_price == Decimal(150)
    assert open_replay.trades[-1].executed_qty != baseline.trades[-1].executed_qty


@pytest.mark.parametrize("bbb_weight", ["0.4", "0.399999", "0.400001"])
def test_weight_sum_boundaries(imported_files, bbb_weight):
    prices, targets, _config = imported_files
    weights = {"AAA": "0.6", "BBB": bbb_weight}
    _write_targets(targets, [(DAYS[0], weights)])
    if bbb_weight == "0.400001":
        with pytest.raises(InputValidationError, match="weights must sum to at most 1"):
            load_and_validate(prices, targets)
    else:
        result = _replay(imported_files)
        assert result.daily_ledger[1].target_executed
        target_cash = Decimal("0.4") - Decimal(bbb_weight)
        assert result.daily_ledger[1].target_cash_weight == target_cash


def test_empty_target_liquidates_while_missing_target_holds(imported_files):
    _prices, targets, _config = imported_files
    liquidated = _replay(imported_files)
    _write_targets(targets, [(DAYS[0], ENTRY_WEIGHTS)])
    held = _replay(imported_files)

    exit_day = DAYS[5]
    assert liquidated.trades[:3] == held.trades
    assert len(liquidated.trades) == 6
    assert len(held.trades) == 3
    assert [(trade.date, trade.symbol, trade.side) for trade in liquidated.trades[3:]] == [
        (exit_day, symbol, "SELL") for symbol in ENTRY_WEIGHTS
    ]
    assert all(
        position.shares_close == 0 for position in liquidated.positions if position.date >= exit_day
    )
    assert liquidated.daily_ledger[5].target_executed
    assert not held.daily_ledger[5].target_executed


def test_calendar_rejects_missing_bar_and_invalid_decisions(imported_files):
    prices, targets, _config = imported_files
    _write_targets(targets, [(DAYS[-1], ENTRY_WEIGHTS)])
    with pytest.raises(InputValidationError, match="date has no next trading day"):
        load_and_validate(prices, targets)

    _write_targets(targets, [(DAYS[0], ENTRY_WEIGHTS)])
    rows = [line.split(",") for line in prices.read_text(encoding="utf-8").splitlines()[1:]]
    missing_day = DAYS[1].isoformat()
    _write_prices(prices, [row for row in rows if row[:2] != [missing_day, "BBB"]])
    with pytest.raises(InputValidationError, match="asset set must match on every date"):
        load_and_validate(prices, targets)

    _write_prices(prices, [row for row in rows if row[0] != missing_day])
    result = _replay(imported_files)
    assert tuple(row.date for row in result.daily_ledger) == (DAYS[0], *DAYS[2:])
    assert {trade.date for trade in result.trades} == {DAYS[2]}

    _write_targets(targets, [(DAYS[1], ENTRY_WEIGHTS)])
    with pytest.raises(InputValidationError, match="date is outside the trading calendar"):
        load_and_validate(prices, targets)


def test_zero_and_extreme_execution_costs():
    prices, targets, config_path = _preset_files(FIXTURES / "WR-D-cash-constraint")
    zero_cost = replace(
        load_run_config_json(config_path), commission_bps=Decimal(0), slippage_bps=Decimal(0)
    )
    free = replay_files(prices, targets, zero_cost)
    execution_days = {row.date for row in free.daily_ledger if row.target_executed}
    assert len(execution_days) == 2
    with localcontext(prec=DECIMAL_PRECISION):
        for position in free.positions:
            if position.date in execution_days:
                assert abs(position.executed_weight - position.target_weight) < Decimal("1e-40")
    assert free.first_divergence is None
    assert all(row.commission_total == row.slippage_total == 0 for row in free.daily_ledger)

    extreme = replay_files(prices, targets, replace(zero_cost, commission_bps=Decimal(9999)))
    _entry, rebalance = [row for row in extreme.daily_ledger if row.target_executed]
    # This rebalance keeps part of AAA, so only the net sale proceeds can buy BBB.
    assert rebalance.cash_constraint
    assert 0 < rebalance.lambda_applied < Decimal("0.0001")
    assert all(row.cash_close >= 0 for row in extreme.daily_ledger)
    assert extreme.first_divergence is not None
    assert extreme.first_divergence.reason == "CASH_CONSTRAINT"
    assert extreme.first_divergence.date == rebalance.date


def test_streamlit_rotation_run_matches_replay_api():
    app = AppTest.from_file(str(ROOT / "app.py")).run()
    assert not app.exception
    app.selectbox(key="preset").select(ROTATION.name).run()
    app.button(key="replay").click().run()
    assert not app.exception
    assert app.session_state["result"].run_id == _replay(_preset_files(ROTATION)).run_id


def test_exported_equity_rebuilds_summary_exactly(tmp_path):
    result = _replay(_preset_files(FIXTURES / "WR-E-drawdown"))
    export_result_bundle(result, tmp_path)
    exported = load_result_json(tmp_path / "result.json")
    summary = _read_json(tmp_path / "summary.json")
    assert summary["run_id"] == exported["run_id"] == result.run_id
    assert summary["summary"] == exported["summary"]
    equities = [Decimal(row["equity_close"]) for row in _ledger_csv(tmp_path / "daily_ledger.csv")]
    assert equities == [Decimal(row["equity_close"]) for row in exported["daily_ledger"]]

    with localcontext(prec=DECIMAL_PRECISION, rounding=ROUND_HALF_EVEN):
        peak = equities[0]
        drawdown = Decimal(0)
        for equity in equities:
            peak = max(peak, equity)
            drawdown = min(drawdown, equity / peak - 1)
        reconstructed = {
            "final_equity": equities[-1],
            "total_return": equities[-1] / equities[0] - 1,
            "max_drawdown": drawdown,
        }
    assert drawdown < 0
    assert reconstructed == {field: Decimal(summary["summary"][field]) for field in reconstructed}


@pytest.mark.parametrize("bad_input", ["prices", "targets"])
def test_cli_validation_errors_leave_no_partial_bundle(imported_files, tmp_path, capsys, bad_input):
    prices, targets, _config = imported_files
    if bad_input == "prices":
        lines = prices.read_text(encoding="utf-8").splitlines()
        index = len(lines) // 2
        lines[index] = lines[index].rsplit(",", 1)[0] + ",not-a-price"
        prices.write_text("\n".join(lines) + "\n", encoding="utf-8")
        expected_error = f"prices.csv line {index + 1} field 'close'"
    else:
        _write_targets(targets, [(DAYS[0], {"AAA": "0.6", "BBB": "0.400001"})])
        expected_error = "targets.json line 1 field 'schedule[0].weights': weights must sum to at most 1"

    out = tmp_path / "invalid"
    assert _cli_replay(imported_files, out) == 2
    captured = capsys.readouterr()
    assert expected_error in captured.err
    assert not captured.out
    assert not out.exists() or not list(out.iterdir())
