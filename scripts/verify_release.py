#!/usr/bin/env python3
"""Fail-closed release gates for WeightReplay (PROJECT_BOOK §12, PLAN §6-T015).

Gates, each printing PASS/FAIL with evidence; any failure exits nonzero:

(a) full pytest suite (BOOK §12);
(b) six presets replayed and agreed with the independent oracle (BOOK §9.1/§9.2);
(c) determinism: WR-C replayed 20x with identical result_sha256 (BOOK §12);
(d) BOOK §7 worked example exact values through the public API;
(e) performance: 10x1000 core replay <= 5 s via scripts/benchmark_replay.py (BOOK §12);
(f) privacy/no-network: preset replay with socket creation blocked, offline
    report carries no external resource references (BOOK §10);
(g) docs/links: required documents, README relative links, honesty phrases;
(h) packaging metadata: version, entry point, MANIFEST.in coverage.

Usage:
    python scripts/verify_release.py          # all gates
    python scripts/verify_release.py --docs   # gate (g) only
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from decimal import Decimal, localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

TOLERANCE = Decimal("1e-30")
PRESETS = (
    "WR-A-flat",
    "WR-B-drift",
    "WR-C-rotation",
    "WR-D-cash-constraint",
    "WR-E-drawdown",
    "WR-F-cash-only",
)


def gate_pytest() -> tuple[bool, list[str]]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        check=False, cwd=ROOT, capture_output=True, text=True, timeout=900,
    )
    tail = [line for line in proc.stdout.strip().splitlines() if line.strip()][-3:]
    if proc.returncode:
        tail.append(proc.stderr.strip()[-500:])
    return proc.returncode == 0, tail


def _agree(expected: object, actual: object) -> bool:
    if isinstance(expected, Decimal) and isinstance(actual, Decimal):
        return abs(expected - actual) <= TOLERANCE
    return type(expected) is type(actual) and expected == actual


def gate_presets_oracle() -> tuple[bool, list[str]]:
    from tests.oracle_reference import oracle_replay
    from weightreplay.io import load_and_validate, replay_files
    from weightreplay.io.targets_json import load_run_config_json

    lines: list[str] = []
    ok = True
    with localcontext(prec=50):
        for name in PRESETS:
            preset = ROOT / "fixtures" / name
            config = load_run_config_json(preset / "config.json")
            oracle = oracle_replay(
                *load_and_validate(preset / "prices.csv", preset / "targets.json"), config
            )
            result = replay_files(preset / "prices.csv", preset / "targets.json", config)
            engine = {
                "daily": result.daily_ledger,
                "positions": result.positions,
                "trades": result.trades,
            }
            compared = mismatches = 0
            for section, oracle_rows in oracle.items():
                if len(oracle_rows) != len(engine[section]):
                    mismatches += 1
                    continue
                for expected, actual in zip(oracle_rows, engine[section], strict=True):
                    for field, value in expected.items():
                        compared += 1
                        if not _agree(value, getattr(actual, field)):
                            mismatches += 1
            lines.append(f"{name}: {compared} fields compared, {mismatches} mismatches")
            ok = ok and mismatches == 0 and compared > 0
    return ok, lines


def gate_determinism() -> tuple[bool, list[str]]:
    from weightreplay.io import replay_files
    from weightreplay.io.exports import result_sha256
    from weightreplay.io.targets_json import load_run_config_json

    preset = ROOT / "fixtures" / "WR-C-rotation"
    config = load_run_config_json(preset / "config.json")
    digests = {
        result_sha256(replay_files(preset / "prices.csv", preset / "targets.json", config))
        for _ in range(20)
    }
    return len(digests) == 1, [f"WR-C 20 runs -> {len(digests)} distinct result_sha256"]


def gate_book_example() -> tuple[bool, list[str]]:
    from weightreplay.contracts import RunConfig
    from weightreplay.engine.replay import replay
    from weightreplay.io.prices_csv import parse_prices_csv_text
    from weightreplay.io.targets_json import parse_targets_json_text

    calendar = parse_prices_csv_text(
        "date,symbol,open,close\n2001-01-02,AAA,100,100\n2001-01-03,AAA,100,110\n"
    )
    schedule = parse_targets_json_text(
        '{"schema":"weightreplay.targets/v1","base_currency":"USD",'
        '"schedule":[{"decision_date":"2001-01-02","weights":{"AAA":"0.50"}}]}'
    )
    result = replay(calendar, schedule, RunConfig(Decimal("10000.00"), Decimal("10.0"), Decimal(5)))
    trade, row = result.trades[0], result.daily_ledger[1]
    checks = {
        "qty": trade.executed_qty == Decimal(50),
        "exec": trade.execution_price == Decimal("100.05"),
        "commission": trade.commission == Decimal("5.0025"),
        "slippage": trade.slippage_cost == Decimal("2.5"),
        "cash": row.cash_close == Decimal("4992.4975"),
        "equity": row.equity_close == Decimal("10492.4975"),
        "return": row.daily_return == Decimal("0.04924975"),
        "buy_turnover": row.buy_turnover == Decimal("0.5"),
    }
    lines = [f"{name}={'ok' if passed else 'MISMATCH'}" for name, passed in checks.items()]
    return all(checks.values()), lines


def gate_performance() -> tuple[bool, list[str]]:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "benchmark_replay.py")],
        check=False, cwd=ROOT, capture_output=True, text=True, timeout=600,
    )
    best = re.search(r"best_elapsed_s=([0-9.]+)", proc.stdout)
    lines = [
        line
        for line in proc.stdout.splitlines()
        if line.startswith(("best_elapsed_s", "median_elapsed_s", "target_5s"))
    ]
    ok = (
        proc.returncode == 0
        and "target_5s=PASS" in proc.stdout
        and best is not None
        and float(best.group(1)) <= 5
    )
    return ok, lines or [proc.stdout.strip()[-300:], proc.stderr.strip()[-300:]]


_NO_NETWORK_CHILD = """
import re, socket, sys
from pathlib import Path

class _BlockedSocket:
    def __init__(self, *args, **kwargs):
        raise OSError("network access blocked by verify_release gate (f)")

socket.socket = _BlockedSocket
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
socket.getaddrinfo = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))

sys.path.insert(0, sys.argv[1])
root = Path(sys.argv[2])
from weightreplay.io import replay_files
from weightreplay.io.exports import render_report_html
from weightreplay.io.targets_json import load_run_config_json

preset = root / "fixtures" / "WR-B-drift"
config = load_run_config_json(preset / "config.json")
result = replay_files(preset / "prices.csv", preset / "targets.json", config)
html = render_report_html(result)
external = re.findall(r"(?:src|href)\\s*=\\s*[\\"']https?://", html, flags=re.IGNORECASE)
assert not external, f"external resource references: {external[:3]}"
print("no-network replay run_id:", result.run_id[:16])
print("NO-NETWORK SMOKE OK")
"""


def gate_no_network() -> tuple[bool, list[str]]:
    proc = subprocess.run(
        [sys.executable, "-c", _NO_NETWORK_CHILD, str(ROOT / "src"), str(ROOT)],
        check=False, cwd=ROOT, capture_output=True, text=True, timeout=300,
    )
    lines = [line for line in (proc.stdout + proc.stderr).strip().splitlines() if line.strip()]
    return proc.returncode == 0, lines[-3:]


_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def gate_docs() -> tuple[bool, list[str]]:
    lines: list[str] = []
    ok = True
    required = {
        "README.md": [
            "Your AI gave you weights. What did the portfolio actually hold?",
            "PRICE_RETURN_ONLY",
            "NOT_TESTED",
            "#969",
            "2026-09-15",
            "Exit codes",
        ],
        "LICENSE": ["MIT License", "Permission is hereby granted"],
        "THIRD_PARTY_NOTICES.md": ["pydantic", "streamlit", "BSD"],
        "docs/RUNBOOK.md": ["verify_release.py", "requirements.lock"],
        "CHANGELOG.md": ["1.0.0"],
    }
    for rel, phrases in required.items():
        path = ROOT / rel
        if not path.is_file() or path.stat().st_size == 0:
            ok = False
            lines.append(f"MISSING/EMPTY: {rel}")
            continue
        text = path.read_text(encoding="utf-8")
        missing = [phrase for phrase in phrases if phrase not in text]
        if missing:
            ok = False
            lines.append(f"{rel}: missing required phrase(s): {missing}")
        else:
            lines.append(f"{rel}: present ({path.stat().st_size} bytes), phrases ok")
    readme = ROOT / "README.md"
    if readme.is_file():
        for target in _LINK_RE.findall(readme.read_text(encoding="utf-8")):
            target = target.strip().split("#")[0]
            if not target or target.startswith(("http://", "https://", "mailto:")):
                continue
            if not (readme.parent / target).resolve().exists():
                ok = False
                lines.append(f"README.md: broken relative link -> {target}")
    return ok, lines


def gate_packaging() -> tuple[bool, list[str]]:
    lines: list[str] = []
    ok = True
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject.get("project", {})
    checks = {
        "version 1.0.0": project.get("version") == "1.0.0",
        "entry point": project.get("scripts", {}).get("weightreplay") == "weightreplay.cli:main",
        "pydantic pin": "pydantic==2.14.4" in project.get("dependencies", []),
    }
    manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
    for token in ("fixtures", "evidence", "docs", "app.py"):
        checks[f"MANIFEST covers {token}"] = token in manifest
    for name, passed in checks.items():
        lines.append(f"{name}: {'ok' if passed else 'MISMATCH'}")
        ok = ok and passed
    return ok, lines


GATES = [
    ("(a) full pytest (BOOK §12)", gate_pytest),
    ("(b) presets vs oracle (BOOK §9)", gate_presets_oracle),
    ("(c) determinism 20x (BOOK §12)", gate_determinism),
    ("(d) BOOK §7 worked example", gate_book_example),
    ("(e) performance <=5s (BOOK §12)", gate_performance),
    ("(f) no-network + offline report (BOOK §10)", gate_no_network),
    ("(g) docs/links/honesty", gate_docs),
    ("(h) packaging metadata", gate_packaging),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", action="store_true", help="run only the docs gate (g)")
    args = parser.parse_args(argv)

    gates = [GATES[6]] if args.docs else GATES
    failures = 0
    for name, gate in gates:
        try:
            ok, lines = gate()
        except Exception as exc:  # noqa: BLE001 - fail closed: a crashing gate is a failed gate
            ok, lines = False, [f"gate raised {type(exc).__name__}: {exc}"]
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        for line in lines:
            print(f"      {line}")
        if not ok:
            failures += 1
    print(
        f"verify_release: {'PASS' if failures == 0 else 'FAIL'} "
        f"({len(gates) - failures}/{len(gates)} gates passed)"
    )
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
