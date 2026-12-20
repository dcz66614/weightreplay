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
