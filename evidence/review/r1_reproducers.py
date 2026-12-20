#!/usr/bin/env python3
"""Final-review R1 blocker reproducers (Gemini, 2026-12-20).

Prints CLOSED lines with the observed numbers for both P1 blockers;
exit 0 only when both are closed. Run from the repo root:
    .venv/bin/python evidence/review/r1_reproducers.py
"""

import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests.oracle_reference import oracle_replay
from weightreplay.contracts import PriceBar, RunConfig, TargetRecord, TargetSchedule
from weightreplay.engine.replay import replay
from weightreplay.validation import build_price_calendar

D = Decimal


def _calendar():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(3)]
    bars = [PriceBar(day, sym, D(1), D(1)) for day in days for sym in ("AAA", "BBB")]
    return days, build_price_calendar(bars)


def _schedule(pairs):
    return TargetSchedule(
        "USD", tuple(TargetRecord(d, {s: D(w) for s, w in weights.items()}) for d, weights in pairs)
    )


def blocker1() -> bool:
    days, calendar = _calendar()
    schedule = _schedule([(days[0], {"AAA": "1"}), (days[1], {"AAA": "0.5", "BBB": "0.5"})])
    config = RunConfig(D(100), D(10000), D(0))
    result = replay(calendar, schedule, config)
    oracle = oracle_replay(calendar, schedule, config)
    ok = (
        result.summary.trade_count == 2
        and len(oracle["trades"]) == 2
        and all(t.executed_qty != 0 for t in result.trades)
        and result.daily_ledger[2].lambda_applied == D(0)
        and result.daily_ledger[2].cash_constraint is True
    )
    print(
        f"R1-B1 {'CLOSED' if ok else 'OPEN'} :: engine_trades={len(result.trades)} "
        f"oracle_trades={len(oracle['trades'])} trade_count={result.summary.trade_count} "
        f"lambda_day3={result.daily_ledger[2].lambda_applied}"
    )
    return ok


def blocker2() -> bool:
    days, calendar = _calendar()
    schedule = _schedule(
        [(days[0], {"AAA": "1"}), (days[1], {"AAA": "0." + "9" * 45, "BBB": "0." + "0" * 44 + "1"})]
    )
    config = RunConfig(D(100), D(0), D(0))
    result = replay(calendar, schedule, config)
    oracle = oracle_replay(calendar, schedule, config)
    day3 = result.daily_ledger[2]
    ok = (
        day3.lambda_applied == D(1)
        and day3.cash_constraint is False
        and result.summary.cash_constraint_days == 0
        and len(result.trades) == len(oracle["trades"]) == 3
    )
    print(
        f"R1-B2 {'CLOSED' if ok else 'OPEN'} :: lambda_day3={day3.lambda_applied} "
        f"cash_constraint={day3.cash_constraint} engine_trades={len(result.trades)} "
        f"oracle_trades={len(oracle['trades'])}"
    )
    return ok


def main() -> int:
    results = [blocker1(), blocker2()]
    print(f"ALL_CLOSED {all(results)}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
