"""R-P1-4 / R-P2-1 regressions: semantic JSON errors carry source lines,
and the CSV row ceiling stops at the first excess row."""

import json
from datetime import date, timedelta

import pytest

from weightreplay.contracts import InputValidationError
from weightreplay.io import load_and_validate
from weightreplay.io.prices_csv import parse_prices_csv_text
from weightreplay.io.targets_json import parse_targets_json_text

PRICES = (
    "date,symbol,open,close\n"
    "2026-01-01,A,1,1\n"
    "2026-01-02,A,1,1\n"
    "2026-01-03,A,1,1\n"
)


def _indented(weights: dict[str, str], decision: str = "2026-01-01") -> str:
    return json.dumps(
        {
            "schema": "weightreplay.targets/v1",
            "base_currency": "USD",
            "schedule": [{"decision_date": decision, "weights": weights}],
        },
        indent=2,
    )


def _validate(tmp_path, targets_text: str) -> InputValidationError:
    prices = tmp_path / "prices.csv"
    prices.write_text(PRICES, encoding="utf-8")
    targets = tmp_path / "targets.json"
    targets.write_text(targets_text, encoding="utf-8")
    with pytest.raises(InputValidationError) as caught:
        load_and_validate(prices, targets)
    return caught.value


def test_weight_range_error_names_weight_line(tmp_path):
    # indent=2 layout: line 8 is the "A": "1.01" weight entry.
    error = _validate(tmp_path, _indented({"A": "1.01"}))
    assert error.line == 8
    assert error.field == "schedule[0].weights.A"
    assert "targets.json line 8" in str(error)


def test_weight_sum_error_names_weights_line(tmp_path):
    error = _validate(tmp_path, _indented({"A": "0.6", "B": "0.5"}))
    # "B" is unknown to this calendar, so range/unknown fires first at its
    # own line; use two known symbols via a second asset instead.
    assert error.field == "schedule[0].weights.B"
    assert error.line == 9


def test_weight_sum_error_with_known_symbols(tmp_path):
    prices = tmp_path / "prices.csv"
    prices.write_text(
        "date,symbol,open,close\n"
        "2026-01-01,A,1,1\n2026-01-01,B,1,1\n"
        "2026-01-02,A,1,1\n2026-01-02,B,1,1\n",
        encoding="utf-8",
    )
    targets = tmp_path / "targets.json"
    targets.write_text(_indented({"A": "0.6", "B": "0.400001"}), encoding="utf-8")
    with pytest.raises(InputValidationError) as caught:
        load_and_validate(prices, targets)
    assert caught.value.field == "schedule[0].weights"
    assert caught.value.line == 7  # the "weights": { line


def test_last_day_decision_error_names_decision_line(tmp_path):
    error = _validate(tmp_path, _indented({"A": "0.5"}, decision="2026-01-03"))
    assert error.field == "schedule[0].decision_date"
    assert error.line == 6


@pytest.mark.parametrize("decision", ["20260101", "2026-W01-4", "2026-1-1"])
def test_non_yyyy_mm_dd_decision_date_rejected_with_line(tmp_path, decision):
    # date.fromisoformat accepts basic and week-date forms; BOOK section
    # 6.2 fixes YYYY-MM-DD (final review R1, non-blocking 2).
    error = _validate(tmp_path, _indented({"A": "0.5"}, decision=decision))
    assert error.field == "schedule[0].decision_date"
    assert error.line == 6
    assert "YYYY-MM-DD" in str(error)


def test_second_record_error_names_its_own_lines(tmp_path):
    text = json.dumps(
        {
            "schema": "weightreplay.targets/v1",
            "base_currency": "USD",
            "schedule": [
                {"decision_date": "2026-01-01", "weights": {"A": "0.5"}},
                {"decision_date": "2026-01-02", "weights": {"A": "2"}},
            ],
        },
        indent=2,
    )
    error = _validate(tmp_path, text)
    assert error.field == "schedule[1].weights.A"
    assert error.line == 14


def test_model_level_weight_error_names_line():
    text = _indented({"A": "0.5"}).replace('"0.5"', "0.5")
    with pytest.raises(InputValidationError) as caught:
        parse_targets_json_text(text)
    assert caught.value.field == "schedule[0].weights.A"
    assert caught.value.line == 8


def test_bad_weight_string_names_line():
    with pytest.raises(InputValidationError) as caught:
        parse_targets_json_text(_indented({"A": "NaN"}))
    assert caught.value.field == "schedule[0].weights.A"
    assert caught.value.line == 8


def _big_csv(rows: int, extra: str = "") -> str:
    start = date(2026, 1, 1)
    lines = ["date,symbol,open,close"]
    for i in range(rows):
        day = start + timedelta(days=i // 20)
        lines.append(f"{day.isoformat()},A{i % 20},1,1")
    if extra:
        lines.append(extra)
    return "\n".join(lines) + "\n"


def test_row_ceiling_stops_at_first_excess_row():
    # 50,001 valid rows followed by a malformed line: the row ceiling must
    # fire at line 50002, before the malformed line is ever parsed.
    with pytest.raises(InputValidationError) as caught:
        parse_prices_csv_text(_big_csv(50001, extra="BAD"))
    assert caught.value.field == "rows"
    assert caught.value.line == 50002


def test_exactly_max_rows_loads():
    calendar = parse_prices_csv_text(_big_csv(50000))
    assert len(calendar.symbols) == 20
    assert len(calendar.dates) == 2500


def test_duplicate_weight_key_names_second_occurrence_line():
    text = (
        "{\n"
        '  "schema": "weightreplay.targets/v1",\n'
        '  "base_currency": "USD",\n'
        '  "schedule": [\n'
        "    {\n"
        '      "decision_date": "2026-01-01",\n'
        '      "weights": {\n'
        '        "A": "0.5",\n'
        '        "A": "0.7"\n'
        "      }\n"
        "    }\n"
        "  ]\n"
        "}\n"
    )
    with pytest.raises(InputValidationError, match="duplicate JSON key") as caught:
        parse_targets_json_text(text)
    assert caught.value.field == "A"
    assert caught.value.line == 9


def test_duplicate_top_level_key_names_second_occurrence_line():
    text = (
        "{\n"
        '  "schema": "weightreplay.targets/v1",\n'
        '  "schema": "weightreplay.targets/v1",\n'
        '  "base_currency": "USD",\n'
        '  "schedule": []\n'
        "}\n"
    )
    with pytest.raises(InputValidationError, match="duplicate JSON key") as caught:
        parse_targets_json_text(text)
    assert caught.value.field == "schema"
    assert caught.value.line == 3
