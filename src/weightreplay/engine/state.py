"""Portfolio balances and valuation."""

from dataclasses import dataclass
from decimal import Decimal

from weightreplay.contracts import PriceCalendar, RunConfig

__all__ = ["PortfolioState", "equity", "holdings_value", "initial_state"]


@dataclass
class PortfolioState:
    cash: Decimal
    shares: dict[str, Decimal]


def initial_state(calendar: PriceCalendar, config: RunConfig) -> PortfolioState:
    return PortfolioState(config.initial_capital, dict.fromkeys(calendar.symbols, Decimal(0)))


def holdings_value(state: PortfolioState, prices: dict[str, Decimal]) -> Decimal:
    return sum((quantity * prices[symbol] for symbol, quantity in state.shares.items()), Decimal(0))


def equity(state: PortfolioState, prices: dict[str, Decimal]) -> Decimal:
    holdings = holdings_value(state, prices)
    return state.cash + holdings if holdings else state.cash
