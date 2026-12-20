"""First-divergence interface for the replay result."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date

from weightreplay.contracts import (
    DIVERGENCE_TOLERANCE,
    DailyLedgerRow,
    FirstDivergence,
    PositionRow,
)

__all__ = ["find_first_divergence"]


def find_first_divergence(
    positions: Sequence[PositionRow], ledger: Sequence[DailyLedgerRow]
) -> FirstDivergence | None:
    positions_by_date: defaultdict[date, list[PositionRow]] = defaultdict(list)
    for position in positions:
        positions_by_date[position.date].append(position)

    for index, day in enumerate(ledger):
        if not day.target_executed:
            continue
        for position in positions_by_date.get(day.date, ()):
            if abs(position.execution_gap) > DIVERGENCE_TOLERANCE:
                return FirstDivergence(
                    date=position.date,
                    symbol=position.symbol,
                    target_weight=position.target_weight,
                    executed_weight=position.executed_weight,
                    drifted_weight=position.drifted_weight,
                    execution_gap=position.execution_gap,
                    drift_gap=position.drift_gap,
                    reason="CASH_CONSTRAINT" if day.cash_constraint else "COST_DRAG",
                    lambda_applied=day.lambda_applied,
                    ledger_index=index,
                )
    return None
