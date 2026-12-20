"""Report core replay and export timings for deterministic synthetic inputs."""

import os
import platform
from datetime import date, timedelta
from decimal import Decimal
from random import Random
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from weightreplay.contracts import (
    PriceBar,
    PriceCalendar,
    ReplayResult,
    RunConfig,
    TargetRecord,
    TargetSchedule,
)
from weightreplay.engine.replay import replay
from weightreplay.io.exports import export_result_bundle
from weightreplay.validation import build_price_calendar

GATE_SECONDS = 5
SEED = 54013


def _decimal_price(cents: int) -> Decimal:
    return Decimal(f"{cents // 100}.{cents % 100:02d}")


def build_scenario(assets: int, days: int) -> tuple[PriceCalendar, TargetSchedule, RunConfig]:
    rng = Random(SEED)
    symbols = [f"ASSET{i:02d}" for i in range(assets)]
    last_close = {symbol: rng.randint(5000, 20000) for symbol in symbols}
    dates: list[date] = []
    day = date(2015, 1, 5)
    while len(dates) < days:
        if day.weekday() < 5:
            dates.append(day)
        day += timedelta(days=1)

    bars = []
    for day in dates:
        for symbol in symbols:
            open_cents = max(1, last_close[symbol] + rng.randint(-50, 50))
            close_cents = max(1, open_cents + rng.randint(-100, 100))
            bars.append(
                PriceBar(day, symbol, _decimal_price(open_cents), _decimal_price(close_cents))
            )
            last_close[symbol] = close_cents

    # Rotate half and quarter allocations, leaving the remaining quarter in cash.
    records = tuple(
        TargetRecord(
            day,
            {
                symbols[index % assets]: Decimal("0.50"),
                symbols[(index + 1) % assets]: Decimal("0.25"),
            },
        )
        for index, day in enumerate(dates[:-1:10])
    )
    return (
        build_price_calendar(bars),
        TargetSchedule("USD", records),
        RunConfig(Decimal(100000), Decimal(10), Decimal(5)),
    )


def _benchmark(assets: int, days: int, runs: int) -> tuple[ReplayResult, list[float]]:
    inputs = build_scenario(assets, days)
    calendar, schedule, _ = inputs
    print(f"assets={len(calendar.symbols)}")
    print(f"days={len(calendar.dates)}")
    print(f"price_rows={len(calendar.bars)}")
    print(f"target_records={len(schedule.records)}")
    elapsed_times = []
    for run in range(1, runs + 1):
        start = perf_counter()
        result = replay(*inputs)
        elapsed = perf_counter() - start
        elapsed_times.append(elapsed)
        print(f"run={run}")
        print(f"elapsed_s={elapsed:.6f}")
        print(f"trades={len(result.trades)}")
        if run < runs:
            del result
    return result, elapsed_times


def main() -> None:
    print(
        f"environment=platform={platform.platform()} "
        f"python={platform.python_version()} cpu_count={os.cpu_count()}"
    )
    print(f"seed={SEED}")
    print("case=standard")
    result, elapsed_times = _benchmark(10, 1000, 3)
    best = min(elapsed_times)
    print(f"best_elapsed_s={best:.6f}")
    print(f"median_elapsed_s={median(elapsed_times):.6f}")
    print(f"target_5s={'PASS' if best <= GATE_SECONDS else 'FAIL'}")

    with TemporaryDirectory(prefix="weightreplay-benchmark-") as output_dir:
        start = perf_counter()
        export_result_bundle(result, output_dir)
        elapsed = perf_counter() - start
        print(f"export_bundle_elapsed_s={elapsed:.6f}")

    print("case=max_size")
    _benchmark(20, 2500, 1)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - Keep the CLI report-only even if a case errors.
        print(f"benchmark_error={exc!r}")
