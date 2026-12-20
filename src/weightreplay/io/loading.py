"""Validate local input files and replay the exact bytes used for provenance."""

from pathlib import Path

from weightreplay.contracts import PriceCalendar, ReplayResult, RunConfig, TargetSchedule
from weightreplay.engine.replay import canonical_config, replay
from weightreplay.io._input import decode_utf8, read_input_bytes
from weightreplay.io.hashing import sha256_hex
from weightreplay.io.prices_csv import load_prices_csv, parse_prices_csv_text
from weightreplay.io.targets_json import load_targets_json, parse_targets_json_text
from weightreplay.validation import validate_target_schedule


def load_and_validate(
    prices_path: str | Path, targets_path: str | Path
) -> tuple[PriceCalendar, TargetSchedule]:
    calendar = load_prices_csv(prices_path)
    schedule = load_targets_json(targets_path)
    validate_target_schedule(schedule, calendar, source=Path(targets_path).name)
    return calendar, schedule


def replay_files(
    prices_path: str | Path, targets_path: str | Path, config: RunConfig
) -> ReplayResult:
    """Use raw file digests and the engine's canonical config digest as inputs."""
    prices_path, targets_path = Path(prices_path), Path(targets_path)
    prices_bytes = read_input_bytes(prices_path)
    calendar = parse_prices_csv_text(
        decode_utf8(prices_bytes, source=prices_path.name), source=prices_path.name
    )
    targets_bytes = read_input_bytes(targets_path)
    schedule = parse_targets_json_text(
        decode_utf8(targets_bytes, source=targets_path.name), source=targets_path.name
    )
    validate_target_schedule(schedule, calendar, source=targets_path.name)
    return replay_loaded(calendar, schedule, config, prices_bytes, targets_bytes)


def load_and_validate_bytes(
    prices_bytes: bytes,
    targets_bytes: bytes,
    *,
    prices_name: str = "prices.csv",
    targets_name: str = "targets.json",
) -> tuple[PriceCalendar, TargetSchedule]:
    """Validate in-memory inputs using the same parsers as local files."""
    calendar = parse_prices_csv_text(
        decode_utf8(prices_bytes, source=prices_name), source=prices_name
    )
    schedule = parse_targets_json_text(
        decode_utf8(targets_bytes, source=targets_name), source=targets_name
    )
    validate_target_schedule(schedule, calendar, source=targets_name)
    return calendar, schedule


def replay_loaded(
    calendar: PriceCalendar,
    schedule: TargetSchedule,
    config: RunConfig,
    prices_bytes: bytes,
    targets_bytes: bytes,
) -> ReplayResult:
    """Replay parsed inputs with digests of their original bytes."""
    return replay(
        calendar,
        schedule,
        config,
        input_hashes={
            "prices_sha256": sha256_hex(prices_bytes),
            "targets_sha256": sha256_hex(targets_bytes),
            "config_sha256": sha256_hex(canonical_config(config).encode("utf-8")),
        },
    )
