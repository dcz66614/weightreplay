import csv
import hashlib
import json
from dataclasses import fields, replace
from datetime import date
from decimal import Decimal, localcontext
from html import escape

import pytest

from weightreplay.contracts import RESULT_SCHEMA, RunConfig, canonical_decimal_str
from weightreplay.engine.replay import replay
from weightreplay.io.exports import (
    build_run_manifest,
    canonical_json_bytes,
    export_result_bundle,
    load_result_json,
    render_report_html,
    result_sha256,
    result_to_canonical_dict,
    run_manifest_json_bytes,
    write_daily_ledger_csv,
    write_positions_csv,
    write_report_html,
    write_result_json,
    write_summary_json,
    write_trades_csv,
)
from weightreplay.io.loading import replay_files
from weightreplay.io.prices_csv import parse_prices_csv_text
from weightreplay.io.targets_json import parse_targets_json_text

D = Decimal
BOOK_CONFIG = RunConfig(D("10000.00"), D("10.0"), D("5"))
PRICES = "date,symbol,open,close\n2001-01-02,AAA,100,100\n2001-01-03,AAA,100,110\n"
TARGET_HEADER = '{"schema":"weightreplay.targets/v1","base_currency":"USD","schedule":'
TARGETS = TARGET_HEADER + '[{"decision_date":"2001-01-02","weights":{"AAA":"0.50"}}]}'
OUTPUTS = {
    "result.json": write_result_json,
    "summary.json": write_summary_json,
    "daily_ledger.csv": write_daily_ledger_csv,
    "positions.csv": write_positions_csv,
    "trades.csv": write_trades_csv,
    "report.html": write_report_html,
}
CSV_HEADERS = {
    "daily_ledger.csv": (
        "date,pretrade_equity,post_trade_equity,cash_close,holdings_value_close,equity_close,"
        "daily_return,buy_notional,sell_notional,buy_turnover,sell_turnover,gross_turnover,"
        "commission_total,slippage_total,lambda_applied,cash_constraint,target_executed,"
        "target_cash_weight,executed_cash_weight,drifted_cash_weight,drawdown,equity_normalized"
    ),
    "positions.csv": (
        "date,symbol,open,close,shares_close,market_value_close,target_weight,"
        "executed_weight,drifted_weight,execution_gap,drift_gap"
    ),
    "trades.csv": (
        "date,symbol,side,requested_qty,executed_qty,reference_price,execution_price,"
        "notional_reference,commission,slippage_cost,lambda_applied"
    ),
}


@pytest.fixture
def book_inputs():
    return parse_prices_csv_text(PRICES), parse_targets_json_text(TARGETS), BOOK_CONFIG


@pytest.fixture
def book_result(book_inputs):
    return replay(*book_inputs)


def test_result_and_bundle_are_byte_identical(book_inputs, tmp_path):
    first = replay(*book_inputs)
    with localcontext(prec=3):
        second = replay(*book_inputs)
        second_json = canonical_json_bytes(result_to_canonical_dict(second))
        second_digest = result_sha256(second)
        second_html = render_report_html(second).encode("utf-8")
        second_manifest = export_result_bundle(second, tmp_path / "second")

    assert result_sha256(first) == second_digest
    assert canonical_json_bytes(result_to_canonical_dict(first)) == second_json
    assert render_report_html(first).encode("utf-8") == second_html
    first_manifest = export_result_bundle(first, tmp_path / "first")
    assert first_manifest == second_manifest
    for name in (*OUTPUTS, "run_manifest.json"):
        assert (tmp_path / "first" / name).read_bytes() == (tmp_path / "second" / name).read_bytes()


def _check_json_types(value):
    assert type(value) in (str, int, bool, type(None), list, dict)
    if isinstance(value, list):
        for item in value:
            _check_json_types(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            assert type(key) is str
            _check_json_types(item)


def _check_record(serialized, record):
    assert set(serialized) == {field.name for field in fields(record)}
    for key, value in serialized.items():
        original = getattr(record, key)
        if isinstance(original, Decimal):
            assert type(value) is str
            assert value == canonical_decimal_str(original)
            assert Decimal(value) == original
        elif isinstance(original, date):
            assert value == original.isoformat()
        else:
            assert value == original


def test_result_json_round_trip_and_canonical_fields(book_result, tmp_path):
    path = tmp_path / "result.json"
    write_result_json(book_result, path)
    data = result_to_canonical_dict(book_result)
    expected = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert load_result_json(path) == data
    assert path.read_bytes() == expected.encode("utf-8") + b"\n"
    assert result_sha256(book_result) == hashlib.sha256(expected.encode("utf-8")).hexdigest()
    assert str(tmp_path) not in expected
    assert date.today().isoformat() not in expected
    assert set(data) == {
        "schema",
        "run_id",
        "input_hashes",
        "base_currency",
        "config",
        "summary",
        "daily_ledger",
        "positions",
        "trades",
        "first_divergence",
        "assumptions",
    }
    assert data["schema"] == RESULT_SCHEMA
    assert data["daily_ledger"][1]["cash_close"] == "4992.4975"
    assert data["daily_ledger"][0]["daily_return"] is None
    _check_json_types(data)
    for name in ("config", "summary", "first_divergence"):
        _check_record(data[name], getattr(book_result, name))
    for name in ("daily_ledger", "positions", "trades"):
        for row, original in zip(data[name], getattr(book_result, name), strict=True):
            _check_record(row, original)


def test_bundle_csv_headers_and_values(book_result, tmp_path):
    export_result_bundle(book_result, tmp_path)
    tables = {}
    for name, header in CSV_HEADERS.items():
        path = tmp_path / name
        assert b"\r" not in path.read_bytes()
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            assert reader.fieldnames == header.split(",")
            tables[name] = list(reader)

    ledger = tables["daily_ledger.csv"]
    assert len(ledger) == book_result.summary.trading_days
    for row, original in zip(ledger, book_result.daily_ledger, strict=True):
        assert D(row["cash_close"]) == original.cash_close
        assert row["cash_constraint"] == "false"
    assert ledger[0]["lambda_applied"] == ledger[0]["daily_return"] == ""
    assert [row["target_executed"] for row in ledger] == ["false", "true"]
    assert len(tables["trades.csv"]) == book_result.summary.trade_count
    assert tables["trades.csv"][0]["execution_price"] == "100.05"
    assert len(tables["positions.csv"]) == len(book_result.positions)
    assert tables["positions.csv"][-1]["market_value_close"] == "5500"


def test_manifest_digests_and_standalone_writers(book_result, tmp_path):
    bundle_dir = tmp_path / "bundle"
    manifest = export_result_bundle(book_result, bundle_dir)
    assert manifest == build_run_manifest(
        book_result, prices_name="/local/prices.csv", targets_name="/other/targets.json"
    )
    assert manifest == json.loads((bundle_dir / "run_manifest.json").read_bytes())
    assert run_manifest_json_bytes(book_result) == (bundle_dir / "run_manifest.json").read_bytes()
    assert manifest["schema"] == "weightreplay.run_manifest/v1"
    assert manifest["run_id"] == book_result.run_id
    assert manifest["input_hashes"] == book_result.input_hashes
    assert manifest["result_sha256"] == result_sha256(book_result)
    canonical = result_to_canonical_dict(book_result)
    assert manifest["config"] == canonical["config"]
    assert set(manifest["files"]) == OUTPUTS.keys()
    for name, write in OUTPUTS.items():
        data = (bundle_dir / name).read_bytes()
        assert manifest["files"][name] == hashlib.sha256(data).hexdigest()
        path = tmp_path / name
        write(book_result, path)
        assert path.read_bytes() == data

    summary = {
        name: canonical[name]
        for name in (
            "schema",
            "run_id",
            "summary",
            "first_divergence",
            "assumptions",
        )
    }
    assert (bundle_dir / "summary.json").read_bytes() == canonical_json_bytes(summary) + b"\n"


def test_html_shows_equity_and_missing_metrics():
    prices = parse_prices_csv_text(PRICES.replace(",110", ",100"))
    flat = replay(prices, parse_targets_json_text(TARGETS), RunConfig(D(10000), D(0), D(0)))
    assert flat.summary.sharpe is None
    assert result_to_canonical_dict(flat)["first_divergence"] is None

    html = render_report_html(flat)
    assert flat.run_id in html
    assert all(digest in html for digest in flat.input_hashes.values())
    assert "<td>N/A</td>" in html
    assert 'points="16.00,100.00 624.00,100.00"' in html
    assert "<polyline" in html
    assert "<h2>First divergence</h2><p>none</p>" in html
    assert "http://" not in html and "https://" not in html
    assert "<script" not in html


def test_html_shows_cash_constraint_witness_and_escapes_text():
    prices = parse_prices_csv_text(
        "date,symbol,open,close\n"
        + "".join(f"2001-01-0{day},AAA,100,100\n2001-01-0{day},BBB,50,50\n" for day in (2, 3, 4))
    )
    targets = parse_targets_json_text(
        TARGET_HEADER + '[{"decision_date":"2001-01-02","weights":{"BBB":"1"}},'
        '{"decision_date":"2001-01-03","weights":{"AAA":"0.5","BBB":"0.5"}}]}'
    )
    result = replay(prices, targets, RunConfig(D(10000), D(500), D(500)))
    assert result.first_divergence.reason == "CASH_CONSTRAINT"

    marker = '<script>alert("é & test")</script>'
    result = replace(result, assumptions={marker: marker})
    html = render_report_html(result)
    assert '<section id="first-divergence">' in html
    assert "<td>CASH_CONSTRAINT</td>" in html
    assert marker not in html
    assert escape(marker) in html
    assert "é".encode() in canonical_json_bytes(result_to_canonical_dict(result))


def test_replay_files_hashes_original_bytes_and_keeps_run_id_derivation(tmp_path):
    prices_path = tmp_path / "prices.csv"
    targets_path = tmp_path / "targets.json"
    prices = ("\ufeff" + PRICES.replace("\n", "\r\n")).encode()
    targets = (TARGETS + "\n").encode()
    prices_path.write_bytes(prices)
    targets_path.write_bytes(targets)

    result = replay_files(prices_path, targets_path, BOOK_CONFIG)
    config_json = (
        b'{"annualization_days": 252, "commission_bps": "10", '
        b'"initial_capital": "10000", "slippage_bps": "5"}'
    )
    hashes = {
        "prices_sha256": hashlib.sha256(prices).hexdigest(),
        "targets_sha256": hashlib.sha256(targets).hexdigest(),
        "config_sha256": hashlib.sha256(config_json).hexdigest(),
    }
    assert result.input_hashes == hashes
    assert result.run_id == hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    assert replay_files(str(prices_path), str(targets_path), BOOK_CONFIG).run_id == result.run_id
    assert result.daily_ledger[-1].cash_close == D("4992.4975")

    moved = tmp_path / "renamed.csv"
    moved.write_bytes(prices)
    assert replay_files(moved, targets_path, BOOK_CONFIG) == result
    serialized = canonical_json_bytes(result_to_canonical_dict(result))
    assert str(tmp_path).encode() not in serialized
    assert date.today().isoformat().encode() not in serialized
    changed = prices.replace(b",110", b",111")
    moved.write_bytes(changed)
    changed_result = replay_files(moved, targets_path, BOOK_CONFIG)
    assert changed_result.input_hashes == {
        **hashes,
        "prices_sha256": hashlib.sha256(changed).hexdigest(),
    }
    assert changed_result.run_id != result.run_id
