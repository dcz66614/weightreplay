# P054 WeightReplay — Review Pack 04 of 06

- Source tree at commit `7dfa4480058711424483fa0c5a88d01d7325aa45`. Each file is reproduced verbatim between START/END FILE markers with its SHA-256.
- Files in this pack: 6 (tests/test_cli.py … tests/test_import_lines.py).

<!-- START FILE: tests/test_cli.py sha256=7ead00ee28ae25c9e32f732e3342fe9bc54799abd6be986a3c582af0dfc5ae57 bytes=8781 -->
## tests/test_cli.py

`````text
import hashlib
import json
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from weightreplay import cli
from weightreplay.cli import main
from weightreplay.contracts import InvariantError, RunConfig
from weightreplay.io import replay_files
from weightreplay.io.exports import result_json_bytes, result_sha256
from weightreplay.io.targets_json import load_run_config_json

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
DRIFT = FIXTURES / "WR-B-drift"
CASH_CONSTRAINT = FIXTURES / "WR-D-cash-constraint"
CASH_ONLY = FIXTURES / "WR-F-cash-only"
BUNDLE_FILES = {
    "result.json",
    "summary.json",
    "daily_ledger.csv",
    "positions.csv",
    "trades.csv",
    "report.html",
}


def _inputs(preset: Path) -> list[str]:
    return ["--prices", str(preset / "prices.csv"), "--targets", str(preset / "targets.json")]


def _manifest(out: Path) -> dict:
    return json.loads((out / "run_manifest.json").read_bytes())


def test_help(capsys):
    assert main(["--help"]) == 0
    output = capsys.readouterr().out
    for text in ("replay", "validate", "presets", "replay-preset", "10000.00", "10", "5"):
        assert text in output
    assert "4 usage or I/O error" in output


def test_replay_matches_api(tmp_path, capsys):
    out = tmp_path / "bundle"
    assert main(["replay", *_inputs(DRIFT), "--out", str(out)]) == 0

    expected = replay_files(
        DRIFT / "prices.csv",
        DRIFT / "targets.json",
        RunConfig(Decimal("10000.00"), Decimal(10), Decimal(5)),
    )
    manifest = _manifest(out)
    assert manifest["run_id"] == expected.run_id
    assert manifest["result_sha256"] == result_sha256(expected)
    assert (out / "result.json").read_bytes() == result_json_bytes(expected)
    assert set(manifest["files"]) == BUNDLE_FILES
    assert {path.name for path in out.iterdir()} == BUNDLE_FILES | {"run_manifest.json"}
    for filename, digest in manifest["files"].items():
        assert hashlib.sha256((out / filename).read_bytes()).hexdigest() == digest

    stdout = capsys.readouterr().out
    assert f"run_id: {expected.run_id}" in stdout
    assert f"result_sha256: {result_sha256(expected)}" in stdout
    assert f"final_equity: {expected.summary.final_equity}" in stdout
    assert f"total_return: {expected.summary.total_return}" in stdout
    assert f"trade_count: {expected.summary.trade_count}" in stdout
    assert "first_divergence: none" in stdout
    for filename in BUNDLE_FILES | {"run_manifest.json"}:
        assert filename in stdout


def test_explicit_config_changes_run_id(tmp_path):
    default = tmp_path / "default"
    configured = tmp_path / "configured"
    args = ["replay", *_inputs(DRIFT)]
    assert main([*args, "--out", str(default)]) == 0
    assert main([*args, "--config", str(DRIFT / "config.json"), "--out", str(configured)]) == 0
    default_manifest = _manifest(default)
    explicit_manifest = _manifest(configured)
    assert default_manifest["run_id"] != explicit_manifest["run_id"]
    assert (
        default_manifest["input_hashes"]["config_sha256"]
        != explicit_manifest["input_hashes"]["config_sha256"]
    )


def test_replay_prints_divergence(tmp_path, capsys):
    assert main(["replay-preset", "WR-D", "--out", str(tmp_path)]) == 0
    assert "first_divergence: 2026-01-07 AAA CASH_CONSTRAINT" in capsys.readouterr().out


def test_validate_prints_counts(monkeypatch, capsys):
    def forbid_replay(*args, **kwargs):
        pytest.fail("validate called replay_files")

    monkeypatch.setattr(cli, "replay_files", forbid_replay)
    assert main(["validate", *_inputs(CASH_CONSTRAINT)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "asset count: 2",
        "trading days: 4",
        "date range: 2026-01-05 to 2026-01-08",
        "target record count: 2",
    ]


def test_duplicate_price_is_validation_error(tmp_path, capsys):
    prices = tmp_path / "duplicate.csv"
    prices.write_text(
        "date,symbol,open,close\n2026-01-05,AAA,10,10\n2026-01-05,AAA,10,10\n", encoding="utf-8"
    )
    out = tmp_path / "bundle"
    assert (
        main(
            [
                "replay",
                "--prices",
                str(prices),
                "--targets",
                str(DRIFT / "targets.json"),
                "--out",
                str(out),
            ]
        )
        == 2
    )
    captured = capsys.readouterr()
    assert captured.err.startswith("error: duplicate.csv line 3 field 'symbol': duplicate price")
    assert not captured.out
    assert not out.exists()


@pytest.mark.parametrize("option", ["--prices", "--targets", "--config"])
def test_missing_file_is_io_error(option, tmp_path, capsys):
    missing = tmp_path / "missing"
    assert main(["validate", *_inputs(DRIFT), option, str(missing)]) == 4
    assert "could not read input file" in capsys.readouterr().err


def test_nonempty_out_requires_force(tmp_path, capsys):
    unrelated = tmp_path / "existing.txt"
    unrelated.write_text("keep", encoding="utf-8")
    args = ["replay", *_inputs(DRIFT), "--out", str(tmp_path)]
    assert main(args) == 4
    assert "--force" in capsys.readouterr().err
    assert set(tmp_path.iterdir()) == {unrelated}
    assert main([*args, "--force"]) == 0
    assert _manifest(tmp_path)["run_id"]
    assert unrelated.read_text(encoding="utf-8") == "keep"


def test_output_path_must_be_a_directory(tmp_path, capsys):
    output_file = tmp_path / "existing.txt"
    output_file.touch()
    assert main(["replay", *_inputs(DRIFT), "--out", str(output_file)]) == 4
    assert str(output_file) in capsys.readouterr().err


def test_argparse_usage_error(capsys):
    assert main(["replay"]) == 4
    assert "usage:" in capsys.readouterr().err


def test_invariant_error(monkeypatch, tmp_path, capsys):
    def fail_replay(*args, **kwargs):
        raise InvariantError("closing equity does not reconcile")

    monkeypatch.setattr(cli, "replay_files", fail_replay)
    assert main(["replay", *_inputs(DRIFT), "--out", str(tmp_path)]) == 3
    assert capsys.readouterr().err == "error: closing equity does not reconcile\n"


def test_presets_lists_all_fixture_names(capsys):
    assert main(["presets"]) == 0
    rows = [line.split(": ", 1) for line in capsys.readouterr().out.splitlines()]
    assert len(rows) == 6
    assert {name for name, _ in rows} == {path.name for path in FIXTURES.glob("WR-*")}
    assert all(description for _, description in rows)


def test_replay_preset_from_unrelated_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("WEIGHTREPLAY_FIXTURES", raising=False)
    out = tmp_path / "bundle"
    assert main(["replay-preset", "WR-F", "--out", str(out)]) == 0
    expected = replay_files(
        CASH_ONLY / "prices.csv",
        CASH_ONLY / "targets.json",
        load_run_config_json(CASH_ONLY / "config.json"),
    )
    assert _manifest(out)["run_id"] == expected.run_id


def test_preset_fixture_env_override(tmp_path, monkeypatch):
    override = tmp_path / "custom-fixtures"
    preset = override / CASH_ONLY.name
    shutil.copytree(CASH_ONLY, preset)
    shutil.copyfile(DRIFT / "config.json", preset / "config.json")
    monkeypatch.setenv("WEIGHTREPLAY_FIXTURES", str(override))
    out = tmp_path / "bundle"
    assert main(["replay-preset", CASH_ONLY.name, "--out", str(out)]) == 0
    assert _manifest(out)["config"]["commission_bps"] == "0"


def test_preset_searches_cwd_ancestors(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "__file__", str(tmp_path / "installed" / "weightreplay" / "cli.py"))
    monkeypatch.setenv("WEIGHTREPLAY_FIXTURES", str(tmp_path / "missing"))
    checkout = tmp_path / "checkout"
    shutil.copytree(CASH_ONLY, checkout / "fixtures" / CASH_ONLY.name)
    nested = checkout / "subdir" / "nested"
    nested.mkdir(parents=True)
    monkeypatch.chdir(nested)
    assert main(["replay-preset", "WR-F", "--out", "bundle"]) == 0
    assert _manifest(nested / "bundle")["run_id"]


def test_unknown_preset(tmp_path, capsys):
    assert main(["replay-preset", "NOPE", "--out", str(tmp_path)]) == 4
    assert "unknown preset 'NOPE'" in capsys.readouterr().err


def test_module_help():
    result = subprocess.run(
        [sys.executable, "-m", "weightreplay", "--help"], capture_output=True, text=True, check=True
    )
    assert "replay-preset" in result.stdout


def test_console_script_help():
    script = shutil.which("weightreplay", path=str(Path(sys.executable).parent))
    if script is None:
        pytest.skip("weightreplay console script is not installed alongside the test interpreter")
    result = subprocess.run([script, "--help"], capture_output=True, text=True, check=True)
    assert "replay-preset" in result.stdout
`````
<!-- END FILE: tests/test_cli.py -->

<!-- START FILE: tests/test_contracts.py sha256=0ca86a90b7932f24d35645db9d722add992ec9f99abf430dc154c899c7767685 bytes=14125 -->
## tests/test_contracts.py

`````text
import json
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal, localcontext

import pytest
from pydantic import ValidationError

from weightreplay.contracts import (
    MAX_ASSETS,
    MAX_PRICE_ROWS,
    MAX_TRADING_DAYS,
    TARGETS_SCHEMA,
    InputValidationError,
    PriceBar,
    RunConfig,
    RunConfigModel,
    TargetRecord,
    TargetSchedule,
    TargetsFileModel,
    WeightReplayError,
    canonical_decimal_str,
    default_assumptions,
    parse_decimal_string,
)
from weightreplay.validation import (
    build_price_calendar,
    parse_targets_model,
    validate_target_schedule,
)

D0 = date(2026, 1, 5)
D1 = date(2026, 1, 6)
D2 = date(2026, 1, 8)


def test_validation_error_location():
    error = InputValidationError("invalid price", "prices.csv", 7, "open")
    assert isinstance(error, WeightReplayError)
    assert (error.message, error.source, error.line, error.field) == (
        "invalid price",
        "prices.csv",
        7,
        "open",
    )
    assert str(error) == "prices.csv line 7 field 'open': invalid price"
    assert str(InputValidationError("invalid price")) == "invalid price"


@pytest.mark.parametrize("value", ["0.50", "100", "1e-3"])
def test_parse_decimal_string_accepts_decimal_text(value):
    assert parse_decimal_string(value).as_tuple() == Decimal(value).as_tuple()


@pytest.mark.parametrize(
    "value",
    [0.5, 1, True, None, Decimal(1), "NaN", "Infinity", "-inf", "", " 1.0", "1.0\n", "1_0", "abc"],
)
def test_parse_decimal_string_rejects_invalid_input(value):
    with pytest.raises(InputValidationError) as caught:
        parse_decimal_string(value, field="open", source="prices.csv")
    assert caught.value.field == "open"
    assert caught.value.source == "prices.csv"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("100.00", "100"),
        ("0.50", "0.5"),
        ("1E+2", "100"),
        ("0.000001", "0.000001"),
        ("-0.00", "0"),
        (
            "123456789012345678901234567890.1234567890123456789012345678901",
            "123456789012345678901234567890.1234567890123456789012345678901",
        ),
    ],
)
def test_canonical_decimal_str(value, expected):
    with localcontext() as context:
        context.prec = 5
        assert canonical_decimal_str(Decimal(value)) == expected


def test_run_config_rates():
    config = RunConfig(Decimal(10000), Decimal(10), Decimal(10))
    assert config.annualization_days == 252
    assert config.commission_rate == config.slippage_rate == Decimal("0.001")


def test_run_config_accepts_commission_limit_and_zero_slippage():
    config = RunConfig(Decimal(1), Decimal(10000), Decimal(0))
    assert config.commission_rate == Decimal(1)
    assert config.slippage_rate == Decimal(0)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("initial_capital", Decimal(0)),
        ("initial_capital", Decimal(-5)),
        ("initial_capital", Decimal("NaN")),
        ("initial_capital", Decimal("Infinity")),
        ("commission_bps", Decimal(-1)),
        ("commission_bps", Decimal("sNaN")),
        ("slippage_bps", Decimal(10000)),
        ("slippage_bps", Decimal(-1)),
        ("slippage_bps", Decimal("Infinity")),
        ("annualization_days", 365),
        ("annualization_days", 252.0),
    ],
)
def test_run_config_rejects_invalid_fields(field, value):
    with pytest.raises(InputValidationError) as caught:
        replace(RunConfig(Decimal(10000), Decimal(10), Decimal(5)), **{field: value})
    assert caught.value.field == field


def test_run_config_accepts_commission_above_10000_bps():
    # BOOK section 6.3 sets no commission ceiling (review finding R-P1-3);
    # rates above 100% are accepted at config level and handled fail-closed
    # at execution only if sell commissions would drive cash negative.
    config = RunConfig(Decimal(100), Decimal(10001), Decimal(0))
    assert config.commission_rate == Decimal("1.0001")


@pytest.fixture
def shuffled_bars():
    return [
        PriceBar(D2, "BBB", Decimal(52), Decimal(51)),
        PriceBar(D1, "AAA", Decimal(100), Decimal(110)),
        PriceBar(D0, "BBB", Decimal(50), Decimal(50)),
        PriceBar(D2, "AAA", Decimal(110), Decimal(110)),
        PriceBar(D1, "BBB", Decimal(52), Decimal(51)),
        PriceBar(D0, "AAA", Decimal(100), Decimal(100)),
    ]


@pytest.fixture
def calendar(shuffled_bars):
    return build_price_calendar(shuffled_bars)


def test_build_price_calendar_sorts_and_looks_up_bars(calendar):
    assert calendar.dates == (D0, D1, D2)
    assert calendar.symbols == ("AAA", "BBB")
    assert calendar.open_price(D1, "BBB") == Decimal(52)
    assert calendar.close_price(D1, "BBB") == Decimal(51)
    assert calendar.has_date(D0)
    assert not calendar.has_date(date(2026, 1, 7))
    assert calendar.date_index(D1) == 1
    assert calendar.next_date(D0) == D1
    assert calendar.next_date(D1) == D2
    assert calendar.next_date(D2) is None


def test_build_price_calendar_rejects_duplicate(shuffled_bars):
    with pytest.raises(InputValidationError, match="duplicate") as caught:
        build_price_calendar([*shuffled_bars, shuffled_bars[0]])
    assert caught.value.field == "symbol"


def test_build_price_calendar_rejects_missing_asset(shuffled_bars):
    with pytest.raises(InputValidationError, match="asset set") as caught:
        build_price_calendar(shuffled_bars[1:])
    assert caught.value.field == "symbol"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("open", Decimal(0)),
        ("close", Decimal(-1)),
        ("open", Decimal("NaN")),
        ("close", Decimal("Infinity")),
        ("symbol", ""),
        ("symbol", 1),
    ],
)
def test_build_price_calendar_rejects_invalid_bar(shuffled_bars, field, value):
    bad_bar = replace(shuffled_bars[0], **{field: value})
    with pytest.raises(InputValidationError) as caught:
        build_price_calendar([bad_bar, *shuffled_bars[1:]], source="custom.csv")
    assert caught.value.field == field
    assert caught.value.source == "custom.csv"


@pytest.mark.parametrize("count", [0, MAX_PRICE_ROWS + 1])
def test_build_price_calendar_rejects_invalid_row_count(shuffled_bars, count):
    with pytest.raises(InputValidationError) as caught:
        build_price_calendar([shuffled_bars[0]] * count)
    assert caught.value.field == "rows"


def test_build_price_calendar_rejects_asset_limit(shuffled_bars):
    bars = [replace(shuffled_bars[0], symbol=str(i)) for i in range(MAX_ASSETS + 1)]
    with pytest.raises(InputValidationError) as caught:
        build_price_calendar(bars)
    assert caught.value.field == "symbol"


def test_build_price_calendar_rejects_day_limit(shuffled_bars):
    bars = [
        replace(shuffled_bars[0], date=D0 + timedelta(days=i)) for i in range(MAX_TRADING_DAYS + 1)
    ]
    with pytest.raises(InputValidationError) as caught:
        build_price_calendar(bars)
    assert caught.value.field == "date"


@pytest.mark.parametrize(
    "weights",
    [
        {"AAA": Decimal("0.6"), "BBB": Decimal("0.4")},
        {"AAA": Decimal("0.999999999999999999999999999999"), "BBB": Decimal("1e-30")},
        {"AAA": Decimal("0.2"), "BBB": Decimal("1e-1000000000")},
        {},
    ],
)
def test_validate_target_schedule_accepts_weights(calendar, weights):
    validate_target_schedule(TargetSchedule("USD", (TargetRecord(D0, weights),)), calendar)


@pytest.mark.parametrize(
    "weights",
    [
        {"AAA": Decimal("0.6"), "BBB": Decimal("0.400001")},
        {"AAA": Decimal(1), "BBB": Decimal("1e-1000000000")},
        {"AAA": Decimal("0.999999999999999999999999999999"), "BBB": Decimal("1.1e-30")},
        {"AAA": Decimal("1.5")},
        {"AAA": Decimal("-0.1")},
        {"AAA": Decimal("NaN")},
        {"AAA": Decimal("Infinity")},
        {"CCC": Decimal(0)},
    ],
)
def test_validate_target_schedule_rejects_invalid_weights(calendar, weights):
    with pytest.raises(InputValidationError) as caught:
        validate_target_schedule(TargetSchedule("USD", (TargetRecord(D0, weights),)), calendar)
    assert caught.value.field.startswith("schedule[0].weights")


@pytest.mark.parametrize("days", [(D2,), (date(2026, 1, 7),), (D0, D0)])
def test_validate_target_schedule_rejects_invalid_decision_dates(calendar, days):
    records = tuple(TargetRecord(day, {}) for day in days)
    with pytest.raises(InputValidationError) as caught:
        validate_target_schedule(TargetSchedule("USD", records), calendar)
    assert caught.value.field.endswith(".decision_date")


def test_validate_target_schedule_requires_base_currency(calendar):
    with pytest.raises(InputValidationError) as caught:
        validate_target_schedule(TargetSchedule("", ()), calendar, source="custom.json")
    assert caught.value.field == "base_currency"
    assert caught.value.source == "custom.json"


def test_execution_targets_expand_weights_on_next_trading_day(calendar):
    weights = {"AAA": Decimal("0.5")}
    schedule = TargetSchedule("USD", (TargetRecord(D1, {}), TargetRecord(D0, weights)))
    weights["BBB"] = Decimal("0.5")
    validate_target_schedule(schedule, calendar)
    targets = schedule.execution_targets(calendar)
    assert tuple(targets) == (D1, D2)
    assert targets == {
        D1: {"AAA": Decimal("0.5"), "BBB": Decimal(0)},
        D2: {"AAA": Decimal(0), "BBB": Decimal(0)},
    }


@pytest.fixture
def book_targets():
    return {
        "schema": TARGETS_SCHEMA,
        "base_currency": "USD",
        "schedule": [
            {"decision_date": "2026-01-05", "weights": {"AAA": "0.50", "BBB": "0.30"}},
            {"decision_date": "2026-01-06", "weights": {"AAA": "0.20", "BBB": "0.50"}},
        ],
    }


def test_targets_file_model_accepts_book_example(book_targets, calendar):
    model = TargetsFileModel.model_validate_json(json.dumps(book_targets))
    assert model.model_dump() == book_targets
    model.schedule.reverse()
    schedule = parse_targets_model(model)
    assert schedule == TargetSchedule(
        "USD",
        (
            TargetRecord(D0, {"AAA": Decimal("0.50"), "BBB": Decimal("0.30")}),
            TargetRecord(D1, {"AAA": Decimal("0.20"), "BBB": Decimal("0.50")}),
        ),
    )
    assert tuple(record.decision_date for record in schedule.records) == (D0, D1)
    validate_target_schedule(schedule, calendar)


def test_targets_file_model_rejects_json_number(book_targets):
    book_targets["schedule"][0]["weights"]["AAA"] = 0.50
    with pytest.raises(ValidationError):
        TargetsFileModel.model_validate_json(json.dumps(book_targets))


@pytest.mark.parametrize(
    "changes", [{"schema": "weightreplay.targets/v2"}, {"extra": True}, {"base_currency": ""}]
)
def test_targets_file_model_rejects_invalid_top_level_fields(book_targets, changes):
    with pytest.raises(ValidationError):
        TargetsFileModel.model_validate(book_targets | changes)


def test_targets_file_model_rejects_extra_record_field(book_targets):
    book_targets["schedule"][0]["extra"] = True
    with pytest.raises(ValidationError):
        TargetsFileModel.model_validate(book_targets)


@pytest.mark.parametrize(
    ("field", "value"), [("decision_date", "2026-02-30"), ("weights", {"AAA": "NaN"})]
)
def test_parse_targets_model_rejects_invalid_record_contents(book_targets, field, value):
    book_targets["schedule"][0][field] = value
    model = TargetsFileModel.model_validate(book_targets)
    with pytest.raises(InputValidationError) as caught:
        parse_targets_model(model, source="custom.json")
    expected = "schedule[0].decision_date" if field == "decision_date" else "schedule[0].weights.AAA"
    assert caught.value.field == expected
    assert caught.value.source == "custom.json"


def test_run_config_model_converts_valid_input():
    model = RunConfigModel(initial_capital="10000.00", commission_bps="10", slippage_bps="5")
    assert model.to_run_config() == RunConfig(Decimal("10000.00"), Decimal(10), Decimal(5))


def test_run_config_model_rejects_zero_capital():
    model = RunConfigModel(initial_capital="0", commission_bps="10", slippage_bps="5")
    with pytest.raises(InputValidationError) as caught:
        model.to_run_config()
    assert caught.value.field == "initial_capital"


@pytest.mark.parametrize("field", ["initial_capital", "commission_bps", "slippage_bps"])
def test_run_config_model_rejects_json_numbers(field):
    values = {"initial_capital": "10000", "commission_bps": "10", "slippage_bps": "5"}
    with pytest.raises(ValidationError):
        RunConfigModel.model_validate_json(json.dumps(values | {field: 10}))


def test_default_assumptions_match_the_frozen_contract():
    assert default_assumptions() == {
        "execution_timing": "decision_date close -> next trading day open",
        "price_basis": "open/close daily bars, common calendar",
        "cost_model": (
            "uniform commission bps on executed notional at execution price; "
            "uniform slippage bps vs open reference"
        ),
        "cash_return": "0",
        "corporate_actions": "PRICE_RETURN_ONLY (dividends/splits not processed)",
        "fractional_shares": "allowed",
        "short_selling": "not allowed (long-only)",
        "leverage": "not allowed",
        "divergence_tolerance": "0.000000001",
        "decimal_precision": "50",
        "zero_equity_return": (
            "undefined (null) when previous equity is zero; "
            "excluded from return observations"
        ),
        "commission_above_100pct": (
            "accepted per BOOK 6.3 (no ceiling); a rebalance whose sell "
            "commissions would drive cash negative fails closed"
        ),
        "dust_rebalance": (
            "deltas at or below 1e-40 relative to the position are Decimal "
            "rounding residue and treated as no trade, except that a "
            "suppressed sell is restored at its full delta when kept buys "
            "cannot be funded without it (funding-aware guard; restoration "
            "applies only when the commission rate is below 100%, since at "
            "or above 100% a sell cannot add funding)"
        ),
    }
`````
<!-- END FILE: tests/test_contracts.py -->

<!-- START FILE: tests/test_exports.py sha256=f2f2e4c3e9ef91e177e3fb4828e88042397ba0c11b87bad405c6e384d32dc3e7 bytes=11654 -->
## tests/test_exports.py

`````text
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
`````
<!-- END FILE: tests/test_exports.py -->

<!-- START FILE: tests/test_fixtures_load.py sha256=fd8611c363ce28e0ff24fcd91dca73fd3367b02930b8f48af003069b6b5e92e3 bytes=3447 -->
## tests/test_fixtures_load.py

`````text
"""Qualitative accounting checks for the six static presets."""

from decimal import Decimal
from pathlib import Path

import pytest

from weightreplay.io import replay_files
from weightreplay.io.targets_json import load_run_config_json

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def load_preset():
    def load(name):
        preset = FIXTURES / name
        config = load_run_config_json(preset / "config.json")
        return replay_files(preset / "prices.csv", preset / "targets.json", config)

    return load


def test_flat_loses_only_day_one_costs(load_preset):
    result = load_preset("WR-A-flat")
    before, execution, *later = result.daily_ledger
    assert len(result.daily_ledger) == 6
    assert len(result.trades) == 2
    assert {trade.date for trade in result.trades} == {execution.date}
    assert execution.commission_total > 0 and execution.slippage_total > 0
    assert execution.equity_close == (
        before.equity_close - execution.commission_total - execution.slippage_total
    )
    assert all(row.equity_close == execution.equity_close for row in later)


def test_rising_asset_drifts_above_executed_weight(load_preset):
    result = load_preset("WR-B-drift")
    aaa = [row for row in result.positions if row.symbol == "AAA"]
    assert aaa[1].executed_weight == aaa[1].target_weight == Decimal("0.5")
    assert aaa[-1].drifted_weight > aaa[-1].executed_weight > Decimal("0.5")


def test_rotation_sells_before_buying_at_full_scale(load_preset):
    result = load_preset("WR-C-rotation")
    rotation = result.daily_ledger[3]
    trades = [(trade.symbol, trade.side) for trade in result.trades if trade.date == rotation.date]
    assert trades == [("AAA", "SELL"), ("BBB", "BUY")]
    assert rotation.buy_notional > result.daily_ledger[2].cash_close
    assert rotation.lambda_applied == 1


def test_cash_constraint_scales_buys_and_creates_witness(load_preset):
    result = load_preset("WR-D-cash-constraint")
    witness = result.first_divergence
    assert result.config.commission_bps == result.config.slippage_bps == 800
    assert witness is not None
    assert witness.reason == "CASH_CONSTRAINT"
    day = result.daily_ledger[witness.ledger_index]
    assert day.date == witness.date
    assert day.cash_constraint and 0 < day.lambda_applied < 1
    assert sum(row.target_weight for row in result.positions if row.date == day.date) == 1
    assert all(row.cash_close >= 0 for row in result.daily_ledger)


def test_drawdown_peaks_then_recovers_partially(load_preset):
    result = load_preset("WR-E-drawdown")
    assert result.summary.max_drawdown < Decimal("-0.1")
    _, _, peak, trough, final = result.daily_ledger
    assert peak.equity_close == max(row.equity_close for row in result.daily_ledger)
    assert trough.equity_close == peak.equity_close * Decimal("0.70")
    assert trough.equity_close < final.equity_close < peak.equity_close


def test_empty_target_exits_and_cash_stays_flat(load_preset):
    result = load_preset("WR-F-cash-only")
    buy, sell = result.trades
    assert buy.side == "BUY" and buy.date == result.daily_ledger[1].date
    assert sell.side == "SELL" and sell.date == result.daily_ledger[4].date
    assert all(row.shares_close == 0 for row in result.positions if row.date >= sell.date)
    exit_day, *later = result.daily_ledger[4:]
    assert all(row.cash_close == exit_day.cash_close and row.daily_return == 0 for row in later)
`````
<!-- END FILE: tests/test_fixtures_load.py -->

<!-- START FILE: tests/test_import.py sha256=35bbbd517cad191545509cd920ee31125ec84efbf230ed052bc1e6c6ea2e1ea9 bytes=10365 -->
## tests/test_import.py

`````text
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
`````
<!-- END FILE: tests/test_import.py -->

<!-- START FILE: tests/test_import_lines.py sha256=5ce245c64569a78db285907dacd4e8f0296c326c6f51bbd46fa4923d2afd4fa9 bytes=6263 -->
## tests/test_import_lines.py

`````text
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
`````
<!-- END FILE: tests/test_import_lines.py -->

