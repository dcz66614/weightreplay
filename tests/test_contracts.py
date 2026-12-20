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
