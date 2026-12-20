"""Input and result contracts for WeightReplay v1."""

from dataclasses import dataclass, field
from datetime import date
from decimal import (
    MAX_EMAX,
    MIN_EMIN,
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    InvalidOperation,
    localcontext,
)
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TARGETS_SCHEMA = "weightreplay.targets/v1"
RESULT_SCHEMA = "weightreplay.result/v1"
MAX_ASSETS = 20
MAX_TRADING_DAYS = 2500
MAX_PRICE_ROWS = 50000
ANNUALIZATION_DAYS = 252
DECIMAL_PRECISION = 50
DIVERGENCE_TOLERANCE = Decimal("0.000000001")


class WeightReplayError(Exception):
    """Base error for WeightReplay."""


class InputValidationError(WeightReplayError):
    def __init__(
        self,
        message: str,
        source: str = "",
        line: int | None = None,
        field: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.source = source
        self.line = line
        self.field = field

    def __str__(self) -> str:
        location = [self.source] if self.source else []
        if self.line is not None:
            location.append(f"line {self.line}")
        if self.field is not None:
            location.append(f"field {self.field!r}")
        return f"{' '.join(location)}: {self.message}" if location else self.message


class InvariantError(WeightReplayError):
    """An accounting invariant was breached."""


def parse_decimal_string(value: object, *, field: str = "value", source: str = "") -> Decimal:
    if not isinstance(value, str) or not value or value != value.strip() or "_" in value:
        raise InputValidationError("expected a decimal string", source=source, field=field)
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise InputValidationError("invalid decimal string", source=source, field=field) from exc
    if not result.is_finite():
        raise InputValidationError("expected a finite decimal", source=source, field=field)
    return result


def canonical_decimal_str(d: Decimal) -> str:
    if d.is_zero():
        return "0"
    precision = max(60, len(d.as_tuple().digits) + 10)
    with localcontext(Context(prec=precision, Emin=MIN_EMIN, Emax=MAX_EMAX)):
        return format(d.normalize(), "f")


@dataclass(frozen=True)
class PriceBar:
    date: date
    symbol: str
    open: Decimal
    close: Decimal


@dataclass(frozen=True)
class PriceCalendar:
    dates: tuple[date, ...]
    symbols: tuple[str, ...]
    bars: dict[tuple[date, str], PriceBar]

    def __post_init__(self) -> None:
        object.__setattr__(self, "bars", dict(self.bars))

    def open_price(self, d: date, s: str) -> Decimal:
        return self.bars[d, s].open

    def close_price(self, d: date, s: str) -> Decimal:
        return self.bars[d, s].close

    def next_date(self, d: date) -> date | None:
        next_index = self.date_index(d) + 1
        return self.dates[next_index] if next_index < len(self.dates) else None

    def has_date(self, d: date) -> bool:
        return d in self.dates

    def date_index(self, d: date) -> int:
        return self.dates.index(d)


@dataclass(frozen=True)
class TargetRecord:
    decision_date: date
    weights: dict[str, Decimal]
    # Source locations (1-based lines in targets.json) when loaded from a
    # file; used so semantic validation errors name file/line/field
    # (BOOK section 12, review finding R-P1-4). None for API-built records.
    source_line: int | None = None
    weights_line: int | None = None
    weight_lines: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "weights", dict(self.weights))
        object.__setattr__(self, "weight_lines", dict(self.weight_lines))


@dataclass(frozen=True)
class TargetSchedule:
    base_currency: str
    records: tuple[TargetRecord, ...]

    def __post_init__(self) -> None:
        records = sorted(self.records, key=lambda record: record.decision_date)
        object.__setattr__(self, "records", tuple(records))

    def execution_targets(self, calendar: PriceCalendar) -> dict[date, dict[str, Decimal]]:
        """Expand validated records to full weights on their execution dates."""
        targets = {}
        zero = Decimal(0)
        for record in self.records:
            execution_date = calendar.next_date(record.decision_date)
            assert execution_date is not None, "validated targets have a next trading day"
            targets[execution_date] = {
                symbol: record.weights.get(symbol, zero) for symbol in calendar.symbols
            }
        return targets


@dataclass(frozen=True)
class RunConfig:
    initial_capital: Decimal
    commission_bps: Decimal
    slippage_bps: Decimal
    annualization_days: int = ANNUALIZATION_DAYS

    def __post_init__(self) -> None:
        capital = self.initial_capital
        if not isinstance(capital, Decimal) or not capital.is_finite() or capital <= 0:
            raise InputValidationError("must be a finite positive decimal", field="initial_capital")

        commission = self.commission_bps
        # BOOK section 6.3 sets no commission ceiling (only >= 0); a rate
        # above 100% is accepted here and handled fail-closed at execution
        # if sell commissions would drive cash negative (R-P1-3).
        if not isinstance(commission, Decimal) or not commission.is_finite() or commission < 0:
            raise InputValidationError("must be a finite decimal >= 0", field="commission_bps")

        slippage = self.slippage_bps
        if (
            not isinstance(slippage, Decimal)
            or not slippage.is_finite()
            or not (0 <= slippage < 10000)
        ):
            raise InputValidationError("must be a decimal in [0, 10000)", field="slippage_bps")

        days = self.annualization_days
        if type(days) is not int or days != ANNUALIZATION_DAYS:
            raise InputValidationError(
                f"must be the integer {ANNUALIZATION_DAYS}", field="annualization_days"
            )

    @property
    def commission_rate(self) -> Decimal:
        return self.commission_bps / 10000

    @property
    def slippage_rate(self) -> Decimal:
        return self.slippage_bps / 10000


@dataclass(frozen=True)
class TradeRecord:
    date: date
    symbol: str
    side: Literal["BUY", "SELL"]
    requested_qty: Decimal
    executed_qty: Decimal
    reference_price: Decimal
    execution_price: Decimal
    notional_reference: Decimal
    commission: Decimal
    slippage_cost: Decimal
    lambda_applied: Decimal | None


@dataclass(frozen=True)
class DailyLedgerRow:
    date: date
    pretrade_equity: Decimal
    post_trade_equity: Decimal
    cash_close: Decimal
    holdings_value_close: Decimal
    equity_close: Decimal
    daily_return: Decimal | None
    buy_notional: Decimal
    sell_notional: Decimal
    buy_turnover: Decimal
    sell_turnover: Decimal
    gross_turnover: Decimal
    commission_total: Decimal
    slippage_total: Decimal
    lambda_applied: Decimal | None
    cash_constraint: bool
    target_executed: bool
    target_cash_weight: Decimal
    executed_cash_weight: Decimal
    drifted_cash_weight: Decimal
    # Engine-produced display series (R-P1-5/R-P1-6): running drawdown at
    # close (<= 0) and equity in initial-capital units (day 0 == 1), so the
    # UI never derives performance values itself.
    drawdown: Decimal
    equity_normalized: Decimal


@dataclass(frozen=True)
class PositionRow:
    date: date
    symbol: str
    open: Decimal
    close: Decimal
    shares_close: Decimal
    market_value_close: Decimal
    target_weight: Decimal
    executed_weight: Decimal
    drifted_weight: Decimal
    # Engine-produced gaps (BOOK section 5.5): executed - target and
    # drifted - executed, so the UI only applies its marker threshold.
    execution_gap: Decimal
    drift_gap: Decimal


@dataclass(frozen=True)
class SummaryMetrics:
    initial_capital: Decimal
    final_equity: Decimal
    total_return: Decimal
    cagr: Decimal | None
    volatility: Decimal | None
    sharpe: Decimal | None
    max_drawdown: Decimal
    total_commission: Decimal
    total_slippage_cost: Decimal
    total_buy_notional: Decimal
    total_sell_notional: Decimal
    total_traded_notional: Decimal
    trading_days: int
    return_count: int
    trade_count: int
    cash_constraint_days: int


@dataclass(frozen=True)
class FirstDivergence:
    date: date
    symbol: str
    target_weight: Decimal
    executed_weight: Decimal
    drifted_weight: Decimal
    execution_gap: Decimal
    drift_gap: Decimal
    reason: Literal["CASH_CONSTRAINT", "COST_DRAG"]
    lambda_applied: Decimal | None
    ledger_index: int


@dataclass(frozen=True)
class ReplayResult:
    run_id: str
    input_hashes: dict[str, str]
    config: RunConfig
    base_currency: str
    summary: SummaryMetrics
    daily_ledger: tuple[DailyLedgerRow, ...]
    positions: tuple[PositionRow, ...]
    trades: tuple[TradeRecord, ...]
    first_divergence: FirstDivergence | None
    assumptions: dict[str, str]
    gross_turnover_sum: Decimal = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "input_hashes", dict(self.input_hashes))
        object.__setattr__(self, "assumptions", dict(self.assumptions))
        with localcontext(Context(prec=DECIMAL_PRECISION, rounding=ROUND_HALF_EVEN)):
            turnover = sum((row.gross_turnover for row in self.daily_ledger), Decimal(0))
        object.__setattr__(self, "gross_turnover_sum", turnover)


def default_assumptions() -> dict[str, str]:
    return {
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
        "divergence_tolerance": canonical_decimal_str(DIVERGENCE_TOLERANCE),
        "decimal_precision": str(DECIMAL_PRECISION),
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


class TargetRecordModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_date: str
    weights: dict[str, str]


class TargetsFileModel(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_: Literal["weightreplay.targets/v1"] = Field(alias="schema")
    base_currency: str = Field(min_length=1)
    schedule: list[TargetRecordModel]


class RunConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    initial_capital: str
    commission_bps: str
    slippage_bps: str
    annualization_days: int = Field(default=ANNUALIZATION_DAYS, strict=True)

    def to_run_config(self) -> RunConfig:
        return RunConfig(
            initial_capital=parse_decimal_string(self.initial_capital, field="initial_capital"),
            commission_bps=parse_decimal_string(self.commission_bps, field="commission_bps"),
            slippage_bps=parse_decimal_string(self.slippage_bps, field="slippage_bps"),
            annualization_days=self.annualization_days,
        )
