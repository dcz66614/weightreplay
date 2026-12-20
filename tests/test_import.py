import hashlib
import json
from datetime import date
from decimal import Decimal

import pytest

from weightreplay.contracts import InputValidationError, RunConfig
from weightreplay.io import load_and_validate
from weightreplay.io.hashing import sha256_hex
from weightreplay.io.prices_csv import (
    load_prices_csv,
    parse_prices_csv_text,
    prices_sha256_of_bytes,
)
from weightreplay.io.targets_json import (
    load_run_config_json,
    load_targets_json,
    parse_targets_json_text,
    targets_sha256_of_bytes,
)

HEADER = "date,symbol,open,close\n"
PRICE_ROWS = (
    "2026-01-06,BBB,52.00,51.00\n"
    "2026-01-05,AAA,100.00,100.00\n"
    "2026-01-06,AAA,100.00,110.00\n"
    "2026-01-05,BBB,50.00,50.00\n"
)
TARGETS = {
    "schema": "weightreplay.targets/v1",
    "base_currency": "USD",
    "schedule": [
        {"decision_date": "2026-01-05", "weights": {"AAA": "0.50", "BBB": "0.30"}},
        {"decision_date": "2026-01-06", "weights": {"AAA": "0.20", "BBB": "0.50"}},
    ],
}
CONFIG = {
    "initial_capital": "10000.00",
    "commission_bps": "10",
    "slippage_bps": "5",
    "annualization_days": 252,
}
D0 = date(2026, 1, 5)
D1 = date(2026, 1, 6)


def assert_location(error, source, line, field):
    assert (error.source, error.line, error.field) == (source, line, field)


def test_load_prices_csv_sorts_book_example_and_preserves_decimal_scale(tmp_path):
    path = tmp_path / "example.csv"
    text = "\ufeff" + (HEADER + PRICE_ROWS + "\n").replace("\n", "\r\n")
    path.write_bytes(text.encode("utf-8"))
    calendar = load_prices_csv(path)
    assert calendar.dates == (D0, D1)
    assert calendar.symbols == ("AAA", "BBB")
    assert calendar.open_price(D1, "BBB").as_tuple() == Decimal("52.00").as_tuple()
    assert calendar.close_price(D1, "AAA").as_tuple() == Decimal("110.00").as_tuple()


@pytest.mark.parametrize(
    ("text", "line", "field"),
    [
        ("date,ticker,open,close\n", 1, "header"),
        ('"date",symbol,open,close\n', 1, "header"),
        ("", 1, "header"),
        (HEADER, 1, "rows"),
        (HEADER + "2026-01-05,AAA,100\n", 2, "row"),
        (HEADER + "2026-01-05,AAA,100,100,1\n", 2, "row"),
        (HEADER + "2026/01/05,AAA,100,100\n", 2, "date"),
        (HEADER + "2026-1-5,AAA,100,100\n", 2, "date"),
        (HEADER + "20260105,AAA,100,100\n", 2, "date"),
        (HEADER + "2026-01-05,AAA,NaN,100\n", 2, "open"),
        (HEADER + "2026-01-05,AAA,100,inf\n", 2, "close"),
        (HEADER + "2026-01-05,AAA,0,100\n", 2, "open"),
        (HEADER + "2026-01-05,AAA,100,-3\n", 2, "close"),
        (HEADER + "2026-01-05,AAA, 100,100\n", 2, "open"),
        (HEADER + "2026-01-05,AAA,100,\n", 2, "close"),
        (HEADER + "2026-01-05,,100,100\n", 2, "symbol"),
        (HEADER + "2026-01-05, AAA,100,100\n", 2, "symbol"),
        (HEADER + "2026-01-05,A AA,100,100\n", 2, "symbol"),
        (HEADER + '2026-01-05,"A,AA",100,100\n', 2, "symbol"),
        (HEADER + '2026-01-05,"AAA,100,100\n', 2, "row"),
        (HEADER + '2026-01-05,"AA\nA",100,100\n', 2, "symbol"),
        (HEADER + "2026-01-05,AAA,100,100\n\n2026-01-06,AAA,100,100\n", 3, "row"),
    ],
)
def test_prices_csv_rejects_bad_input(text, line, field):
    with pytest.raises(InputValidationError) as caught:
        parse_prices_csv_text(text, source="custom.csv")
    assert_location(caught.value, "custom.csv", line, field)


def test_prices_csv_duplicate_names_both_lines():
    text = HEADER + PRICE_ROWS + "2026-01-05,AAA,100,100\n"
    with pytest.raises(InputValidationError, match="duplicate price on lines 3 and 6") as caught:
        parse_prices_csv_text(text, source="duplicate.csv")
    assert_location(caught.value, "duplicate.csv", 6, "symbol")


def test_prices_csv_rejects_missing_asset_on_one_date(tmp_path):
    path = tmp_path / "missing.csv"
    path.write_text(HEADER + PRICE_ROWS.split("\n", 1)[1], encoding="utf-8")
    with pytest.raises(InputValidationError, match="asset set") as caught:
        load_prices_csv(str(path))
    assert_location(caught.value, "missing.csv", 3, "symbol")


def test_prices_csv_error_does_not_echo_row():
    row = f"2026-01-05,{'PRIVATE' * 500},bad,123456.789"
    with pytest.raises(InputValidationError) as caught:
        parse_prices_csv_text(HEADER + row)
    assert_location(caught.value, "prices.csv", 2, "open")
    assert row not in str(caught.value)
    assert "PRIVATE" not in str(caught.value)
    assert "123456.789" not in str(caught.value)


def test_prices_csv_reports_invalid_utf8_line(tmp_path):
    path = tmp_path / "encoding.csv"
    path.write_bytes(HEADER.replace("\n", "\r\n").encode() + b"\xff")
    with pytest.raises(InputValidationError, match="UTF-8") as caught:
        load_prices_csv(path)
    assert_location(caught.value, "encoding.csv", 2, "file")


def test_load_targets_json_book_example(tmp_path):
    path = tmp_path / "book.json"
    path.write_text(json.dumps(TARGETS), encoding="utf-8")
    schedule = load_targets_json(path)
    assert schedule.base_currency == "USD"
    assert tuple(record.decision_date for record in schedule.records) == (D0, D1)
    assert schedule.records[0].weights["AAA"].as_tuple() == Decimal("0.50").as_tuple()
    assert schedule.records[1].weights == {"AAA": Decimal("0.20"), "BBB": Decimal("0.50")}


def test_load_and_validate_allows_empty_weights(tmp_path):
    prices_path = tmp_path / "prices.csv"
    prices_path.write_text(HEADER + PRICE_ROWS, encoding="utf-8")
    targets_path = tmp_path / "targets.json"
    data = {**TARGETS, "schedule": [{"decision_date": str(D0), "weights": {}}]}
    targets_path.write_text(json.dumps(data), encoding="utf-8")

    calendar, schedule = load_and_validate(prices_path, targets_path)
    assert calendar.dates == (D0, D1)
    assert schedule.records[0].weights == {}


def test_targets_json_decoder_coordinates():
    with pytest.raises(InputValidationError, match="line 2, column 15") as caught:
        parse_targets_json_text('{\n  "schedule": ]\n}', source="syntax.json")
    assert_location(caught.value, "syntax.json", 2, "json")


@pytest.mark.parametrize(
    ("data", "field", "line"),
    [
        ([], "json", None),
        ({**TARGETS, "schema": "weightreplay.targets/v2"}, "schema", 1),
        ({**TARGETS, "schedule": {}}, "schedule", 1),
        (
            {**TARGETS, "schedule": [{"decision_date": str(D0), "weights": {"AAA": 0.5}}]},
            "schedule[0].weights.AAA",
            1,
        ),
        ({**TARGETS, "extra": {"private": "PRIVATE CONTENT"}}, "extra", 1),
    ],
)
def test_targets_json_reports_first_model_field_without_input(data, field, line):
    with pytest.raises(InputValidationError) as caught:
        parse_targets_json_text(json.dumps(data), source="model.json")
    assert_location(caught.value, "model.json", line, field)
    assert "PRIVATE CONTENT" not in str(caught.value)


@pytest.mark.parametrize(
    ("schedule_text", "field"),
    [
        ('[{"decision_date":"2026-01-05","weights":{},"weights":{"AAA":"0.5"}}]', "weights"),
        ('[{"decision_date":"2026-01-05","weights":{"AAA":"0.5","AAA":"0.7"}}]', "AAA"),
    ],
)
def test_targets_json_rejects_duplicate_keys(schedule_text, field):
    text = (
        '{"schema":"weightreplay.targets/v1","base_currency":"USD","schedule":'
        + schedule_text
        + "}"
    )
    with pytest.raises(InputValidationError, match="duplicate JSON key") as caught:
        parse_targets_json_text(text)
    assert_location(caught.value, "targets.json", 1, field)


def test_targets_json_rejects_nonstandard_constants():
    with pytest.raises(InputValidationError, match="invalid JSON constant") as caught:
        parse_targets_json_text('{"schedule": NaN}')
    assert_location(caught.value, "targets.json", None, "json")


@pytest.mark.parametrize(
    ("records", "field", "message"),
    [
        ([(D0, {"AAA": "1.5"})], "schedule[0].weights.AAA", "finite decimals"),
        ([(D0, {"AAA": "0.6", "BBB": "0.400001"})], "schedule[0].weights", "sum to at most 1"),
        ([(D0, {}), (D0, {})], "schedule[1].decision_date", "duplicate decision date"),
        ([(D1, {})], "schedule[0].decision_date", "no next trading day"),
    ],
)
def test_load_and_validate_rejects_targets_against_calendar(tmp_path, records, field, message):
    prices = tmp_path / "prices.csv"
    prices.write_text(HEADER + PRICE_ROWS, encoding="utf-8")
    targets = tmp_path / "custom-targets.json"
    schedule = [{"decision_date": str(day), "weights": weights} for day, weights in records]
    targets.write_text(json.dumps({**TARGETS, "schedule": schedule}), encoding="utf-8")

    assert len(load_targets_json(targets).records) == len(records)
    with pytest.raises(InputValidationError, match=message) as caught:
        load_and_validate(prices, targets)
    assert_location(caught.value, "custom-targets.json", 1, field)


def test_load_run_config_json_from_path_and_text(tmp_path):
    path = tmp_path / "custom-config.json"
    text = json.dumps(CONFIG)
    path.write_text(text, encoding="utf-8")
    expected = RunConfig(Decimal("10000.00"), Decimal(10), Decimal(5), 252)
    assert load_run_config_json(path) == load_run_config_json(str(path)) == expected
    assert load_run_config_json("\n  " + text) == expected


@pytest.mark.parametrize(
    ("field", "value"),
    [("annualization_days", 365), ("extra", "PRIVATE CONTENT")],
)
def test_load_run_config_json_rejects_invalid_fields(tmp_path, field, value):
    path = tmp_path / "custom-config.json"
    path.write_text(json.dumps({**CONFIG, field: value}), encoding="utf-8")
    with pytest.raises(InputValidationError) as caught:
        load_run_config_json(path)
    assert_location(caught.value, "custom-config.json", 1, field)
    assert "PRIVATE CONTENT" not in str(caught.value)


def test_load_run_config_json_rejects_duplicate_keys():
    with pytest.raises(InputValidationError, match="duplicate JSON key") as caught:
        load_run_config_json('{"initial_capital":"10000","initial_capital":"20000"}')
    assert_location(caught.value, "config.json", 1, "initial_capital")


def test_input_hashes_use_original_bytes():
    data = b"\xef\xbb\xbfdate,symbol,open,close\r\n"
    expected = hashlib.sha256(data).hexdigest()
    assert (
        sha256_hex(data)
        == prices_sha256_of_bytes(data)
        == targets_sha256_of_bytes(data)
        == expected
    )
