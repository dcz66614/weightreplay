"""Local command-line entry points for WeightReplay."""

import argparse
import os
import sys
from decimal import Decimal, DecimalException
from pathlib import Path

from weightreplay.contracts import InputValidationError, InvariantError, RunConfig
from weightreplay.io import load_and_validate, replay_files
from weightreplay.io._input import InputFileError
from weightreplay.io.exports import export_result_bundle
from weightreplay.io.targets_json import load_run_config_json

DEFAULT_CONFIG = RunConfig(Decimal("10000.00"), Decimal(10), Decimal(5))
CONFIG_HELP = (
    f"Run config JSON. Defaults: initial_capital {DEFAULT_CONFIG.initial_capital}, "
    f"commission_bps {DEFAULT_CONFIG.commission_bps}, slippage_bps {DEFAULT_CONFIG.slippage_bps}."
)
PRESETS = {
    "WR-A-flat": "Flat prices isolate the cost of opening trades.",
    "WR-B-drift": "One rising asset drifts above its executed weight.",
    "WR-C-rotation": "Selling one asset funds the purchase of another.",
    "WR-D-cash-constraint": "High trading costs force the engine to scale buys.",
    "WR-E-drawdown": "A price drop produces a drawdown followed by a partial recovery.",
    "WR-F-cash-only": "An empty target liquidates the portfolio to cash.",
}


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        self.exit(4, f"{self.prog}: error: {message}\n")


def _parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="weightreplay",
        description="Replay portfolio target weights using local files.",
        epilog=(
            f"{CONFIG_HELP} Exit codes: 0 success, 2 input validation error, "
            "3 invariant/internal error, 4 usage or I/O error."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("replay", help="Replay and export a run bundle.")
    validate = commands.add_parser("validate", help="Validate input files.")
    presets = commands.add_parser("presets", help="List the six fixture presets.")
    replay_preset = commands.add_parser("replay-preset", help="Replay a fixture preset.")
    replay_preset.add_argument("name", metavar="NAME", help="Preset name or short ID (e.g. WR-F).")

    for command in (replay, validate):
        command.add_argument("--prices", type=Path, required=True, metavar="PATH")
        command.add_argument("--targets", type=Path, required=True, metavar="PATH")
        command.add_argument("--config", type=Path, metavar="PATH", help=CONFIG_HELP)
    for command in (replay, replay_preset):
        command.add_argument("--out", type=Path, required=True, metavar="DIR")
        command.add_argument(
            "--force", action="store_true", help="Allow a non-empty output folder."
        )

    replay.set_defaults(handler=_replay)
    validate.set_defaults(handler=_validate)
    presets.set_defaults(handler=_presets)
    replay_preset.set_defaults(handler=_replay_preset)
    return parser


def _replay_bundle(
    prices: Path, targets: Path, config: RunConfig, out: Path, *, force: bool
) -> None:
    result = replay_files(prices, targets, config)
    out.mkdir(parents=True, exist_ok=True)
    if not force and next(out.iterdir(), None) is not None:
        raise OSError(f"output directory is not empty: {out}. Use --force to write there.")
    manifest = export_result_bundle(result, out)

    print(f"run_id: {result.run_id}")
    print(f"result_sha256: {manifest['result_sha256']}")
    print(f"final_equity: {result.summary.final_equity}")
    print(f"total_return: {result.summary.total_return}")
    print(f"trade_count: {result.summary.trade_count}")
    witness = result.first_divergence
    divergence = f"{witness.date} {witness.symbol} {witness.reason}" if witness else "none"
    print(f"first_divergence: {divergence}")
    print(f"written files: {', '.join([*manifest['files'], 'run_manifest.json'])}")


def _config(path: Path | None) -> RunConfig:
    return load_run_config_json(path) if path is not None else DEFAULT_CONFIG


def _replay(args: argparse.Namespace) -> None:
    _replay_bundle(args.prices, args.targets, _config(args.config), args.out, force=args.force)


def _validate(args: argparse.Namespace) -> None:
    _config(args.config)
    calendar, schedule = load_and_validate(args.prices, args.targets)
    print(f"asset count: {len(calendar.symbols)}")
    print(f"trading days: {len(calendar.dates)}")
    print(f"date range: {calendar.dates[0]} to {calendar.dates[-1]}")
    print(f"target record count: {len(schedule.records)}")


def _presets(_args: argparse.Namespace) -> None:
    for name, description in PRESETS.items():
        print(f"{name}: {description}")


def _preset_directory(name: str) -> Path:
    preset = next((slug for slug in PRESETS if name in (slug, slug[:4])), None)
    if preset is None:
        raise OSError(f"unknown preset {name!r}. Use 'weightreplay presets' to list names.")

    root = os.environ.get("WEIGHTREPLAY_FIXTURES")
    directories = [Path(root).expanduser()] if root else []
    directories.append(Path(__file__).resolve().parents[2] / "fixtures")
    cwd = Path.cwd()
    directories.extend(parent / "fixtures" for parent in (cwd, *cwd.parents))
    for directory in directories:
        if (directory / preset).is_dir():
            return directory / preset
    raise OSError(
        f"fixtures for {preset} not found. Set WEIGHTREPLAY_FIXTURES to the fixtures path."
    )


def _replay_preset(args: argparse.Namespace) -> None:
    preset = _preset_directory(args.name)
    _replay_bundle(
        preset / "prices.csv",
        preset / "targets.json",
        load_run_config_json(preset / "config.json"),
        args.out,
        force=args.force,
    )


def main(argv: list[str] | None = None) -> int:
    """Run a command and return its documented exit code."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code
    try:
        args.handler(args)
    except (InputFileError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except InputValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except InvariantError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except (ArithmeticError, DecimalException) as exc:
        # Residual arithmetic failures are internal errors (exit 3), never
        # an uncaught traceback (review finding R-P1-1).
        print(f"error: internal arithmetic failure: {exc}", file=sys.stderr)
        return 3
    return 0
