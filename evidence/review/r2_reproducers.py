#!/usr/bin/env python3
"""Final-review R2 blocker reproducer (Gemini, 2026-12-20).

Prints CLOSED lines with the observed numbers for the R2 P1 blocker
(funding-guard residue-sell restoration at commission_rate >= 1) at
20000 and 10000 bps, plus the R2 P2-1 oracle trade-ordering check;
exit 0 only when all are closed. Run from the repo root:
    .venv/bin/python evidence/review/r2_reproducers.py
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


def _days():
    return [date(2026, 1, 1) + timedelta(days=i) for i in range(3)]


def _calendar(prices):
    days = _days()
    bars = [
        PriceBar(day, symbol, D(o), D(c))
        for symbol, series in prices.items()
        for day, (o, c) in zip(days, series, strict=True)
    ]
    return days, build_price_calendar(bars)


def _schedule(pairs):
    return TargetSchedule(
        "USD", tuple(TargetRecord(d, {s: D(w) for s, w in weights.items()}) for d, weights in pairs)
    )


def _r2_calendar():
    return _calendar(
        {
            "AAA": [(3, 3), (3, 3), (2, 2)],
            "BBB": [(1, 1), (1, 1), (1, 1)],
            "CCC": [(1, 1), (1, 1), (1, 1)],
        }
    )


def blocker1_20000() -> bool:
    days, calendar = _r2_calendar()
    schedule = _schedule(
        [
            (days[0], {"AAA": "0.2", "BBB": "0.1"}),
            (days[1], {"AAA": "0.4", "BBB": "0", "CCC": "0.6"}),
        ]
    )
    config = RunConfig(D(100), D(20000), D(0))
    result = replay(calendar, schedule, config)
    oracle = oracle_replay(calendar, schedule, config)
    day3 = result.daily_ledger[2]
    ok = (
        [(t.side, t.symbol) for t in result.trades]
        == [("BUY", "AAA"), ("BUY", "BBB"), ("SELL", "BBB")]
        and [(t["side"], t["symbol"]) for t in oracle["trades"]]
        == [(t.side, t.symbol) for t in result.trades]
        and day3.lambda_applied == D(0)
        and day3.cash_constraint is True
        and day3.cash_close == D(0)
    )
    print(
        f"R2-B1-20000 {'CLOSED' if ok else 'OPEN'} :: engine_trades={len(result.trades)} "
        f"oracle_trades={len(oracle['trades'])} lambda_day3={day3.lambda_applied} "
        f"cash_close={day3.cash_close}"
    )
    return ok


def blocker1_10000() -> bool:
    days, calendar = _r2_calendar()
    schedule = _schedule(
        [
            (days[0], {"AAA": "0.2", "BBB": "0.2"}),
            (days[1], {"AAA": "0.25", "BBB": "0", "CCC": "0.75"}),
        ]
    )
    config = RunConfig(D(100), D(10000), D(0))
    result = replay(calendar, schedule, config)
    oracle = oracle_replay(calendar, schedule, config)
    day3 = result.daily_ledger[2]
    phantom = [t for t in result.trades if t.side == "SELL" and t.symbol == "AAA"]
    ok = (
        not phantom
        and [(t["side"], t["symbol"]) for t in oracle["trades"]]
        == [(t.side, t.symbol) for t in result.trades]
        and day3.lambda_applied == D("0.25")
        and day3.cash_constraint is True
    )
    print(
        f"R2-B1-10000 {'CLOSED' if ok else 'OPEN'} :: phantom_aaa_sells={len(phantom)} "
        f"lambda_day3={day3.lambda_applied} engine_trades={len(result.trades)} "
        f"oracle_trades={len(oracle['trades'])}"
    )
    return ok


def ordering_p2_1() -> bool:
    days, calendar = _calendar({"AAA": [(1, 1)] * 3, "BBB": [(1, 1)] * 3, "CCC": [(1, 1)] * 3})
    schedule = _schedule(
        [
            (days[0], {"AAA": "0.5", "BBB": "0.5"}),
            (days[1], {"AAA": "0.4" + "9" * 44, "BBB": "0.4", "CCC": "0.1" + "0" * 43 + "1"}),
        ]
    )
    config = RunConfig(D(100), D(0), D(0))
    result = replay(calendar, schedule, config)
    oracle = oracle_replay(calendar, schedule, config)
    engine_keys = [(t.date, t.side, t.symbol) for t in result.trades]
    oracle_keys = [(t["date"], t["side"], t["symbol"]) for t in oracle["trades"]]
    ok = engine_keys == oracle_keys and result.daily_ledger[2].lambda_applied == D(1)
    print(
        f"R2-P2-1 {'CLOSED' if ok else 'OPEN'} :: positional_parity={engine_keys == oracle_keys} "
        f"engine_sells={[s for _, side, s in engine_keys if side == 'SELL']} "
        f"oracle_sells={[s for _, side, s in oracle_keys if side == 'SELL']}"
    )
    return ok


def main() -> int:
    results = [blocker1_20000(), blocker1_10000(), ordering_p2_1()]
    print(f"ALL_CLOSED {all(results)}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
