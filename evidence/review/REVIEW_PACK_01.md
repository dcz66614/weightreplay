# P054 WeightReplay — Review Pack 01 of 06

- Source tree at commit `7dfa4480058711424483fa0c5a88d01d7325aa45`. Each file is reproduced verbatim between START/END FILE markers with its SHA-256.
- Files in this pack: 14 (.streamlit/config.toml … src/weightreplay/engine/__init__.py).

<!-- START FILE: .streamlit/config.toml sha256=4b91bcd8f9b68d5e91b8da11954981901203d9f6259b9ae384505470cfd208b3 bytes=112 -->
## .streamlit/config.toml

`````text
[server]
address = "127.0.0.1"
headless = true

[browser]
gatherUsageStats = false

[theme]
font = "sans-serif"
`````
<!-- END FILE: .streamlit/config.toml -->

<!-- START FILE: MANIFEST.in sha256=781919da4977d277fadff2e753096641ed99f837268829ec3e8fc2de8dfe9833 bytes=413 -->
## MANIFEST.in

`````text
include LICENSE README.md CHANGELOG.md THIRD_PARTY_NOTICES.md pyproject.toml requirements.in requirements.lock app.py
recursive-include docs *
recursive-include fixtures *
recursive-include evidence *.md *.txt *.log *.json *.py
recursive-exclude evidence *.html
recursive-include scripts *.py
recursive-include tests *.py
recursive-include .streamlit *
prune .venv
global-exclude *.pyc
global-exclude __pycache__
`````
<!-- END FILE: MANIFEST.in -->

<!-- START FILE: app.py sha256=116cd703721b741334b4a0b050c9f09d099d7203cb1666e0087a90f41a459077 bytes=4014 -->
## app.py

`````text
"""Local Streamlit entry point for WeightReplay."""

from pathlib import Path

import streamlit as st

from weightreplay.contracts import InputValidationError, RunConfigModel, WeightReplayError
from weightreplay.io._input import read_input_bytes
from weightreplay.io.loading import load_and_validate_bytes, replay_loaded
from weightreplay.io.targets_json import load_run_config_json
from weightreplay.ui.views import render_result

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PRESETS = (
    "WR-A-flat",
    "WR-B-drift",
    "WR-C-rotation",
    "WR-D-cash-constraint",
    "WR-E-drawdown",
    "WR-F-cash-only",
)
UPLOAD = "Upload files"
TITLE = "WeightReplay — 权重回放"
CONFIG_FIELDS = (
    ("initial_capital", "Initial capital"),
    ("commission_bps", "Commission (bps)"),
    ("slippage_bps", "Slippage (bps)"),
)


def main() -> None:
    st.set_page_config(page_title=TITLE, layout="wide")
    st.title(TITLE)
    selection = st.sidebar.selectbox("Preset", (*PRESETS, UPLOAD), key="preset")

    if selection == UPLOAD:
        prices = st.sidebar.file_uploader("prices.csv", type="csv")
        targets = st.sidebar.file_uploader("targets.json", type="json")
        defaults = RunConfigModel(initial_capital="10000.00", commission_bps="10", slippage_bps="5")
    else:
        preset = FIXTURES / selection
        defaults = load_run_config_json(preset / "config.json")

    values = {
        field: st.sidebar.text_input(
            label, str(getattr(defaults, field)), key=f"{selection}:{field}"
        )
        for field, label in CONFIG_FIELDS
    }
    config = None
    try:
        config = RunConfigModel(**values).to_run_config()
    except InputValidationError as exc:
        st.sidebar.error(str(exc))

    inputs = None
    try:
        if selection != UPLOAD:
            prices_name, targets_name = "prices.csv", "targets.json"
            prices_bytes = read_input_bytes(preset / prices_name)
            targets_bytes = read_input_bytes(preset / targets_name)
        elif prices is not None and targets is not None:
            prices_name, targets_name = prices.name, targets.name
            prices_bytes, targets_bytes = prices.getvalue(), targets.getvalue()
        else:
            missing = [
                name
                for name, upload in (("prices.csv", prices), ("targets.json", targets))
                if upload is None
            ]
            st.info(f"Upload {' and '.join(missing)} to validate the inputs.")
            prices_bytes = targets_bytes = None

        if prices_bytes is not None and targets_bytes is not None:
            inputs = load_and_validate_bytes(
                prices_bytes, targets_bytes, prices_name=prices_name, targets_name=targets_name
            )
    except InputValidationError as exc:
        st.error(str(exc))

    if inputs is not None:
        calendar, schedule = inputs
        st.write(
            f"{len(calendar.symbols)} assets · {len(calendar.dates)} trading days · "
            f"{calendar.dates[0]} to {calendar.dates[-1]} · "
            f"Target coverage {len(schedule.records)}/{len(calendar.dates) - 1} decision days"
        )
        if config is not None:
            st.success("Inputs validated.")

    ready = inputs is not None and config is not None
    if st.sidebar.button("Replay", key="replay", type="primary", disabled=not ready) and ready:
        try:
            result = replay_loaded(*inputs, config, prices_bytes, targets_bytes)
        except (WeightReplayError, ArithmeticError) as exc:
            st.error(f"Replay failed ({exc}).")
        else:
            st.session_state.result = result
            st.session_state.result_source = (
                selection if selection != UPLOAD else f"{prices_name} · {targets_name}"
            )

    if "result" in st.session_state:
        st.header("Replay results")
        st.text(st.session_state.result_source)
        render_result(st.session_state.result)


if __name__ == "__main__":
    main()
`````
<!-- END FILE: app.py -->

<!-- START FILE: pyproject.toml sha256=b63afd36e7d5b02754812d3e0e621fd919575e90b97a222a8ef6a9d7053b35a9 bytes=759 -->
## pyproject.toml

`````text
[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"

[project]
name = "weightreplay"
version = "1.0.0"
description = "Replay externally supplied target weights to reconstruct portfolio holdings."
requires-python = ">=3.12,<3.13"
license = "MIT"
license-files = ["LICENSE"]
dependencies = ["pydantic==2.14.4"]

[project.optional-dependencies]
ui = ["streamlit==1.68.0", "plotly==6.9.0", "pandas==2.3.3"]
dev = ["pytest==9.2.0", "ruff==0.17.8", "build==1.6.1"]

[project.scripts]
weightreplay = "weightreplay.cli:main"

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
testpaths = ["tests"]
markers = ["performance: wall-clock performance gate"]

[tool.ruff]
line-length = 100
target-version = "py312"
`````
<!-- END FILE: pyproject.toml -->

<!-- START FILE: requirements.in sha256=53235cfe7a43da334c455140ddbaca529c93379b9ad484e4563dd9af4f5a3d6e bytes=140 -->
## requirements.in

`````text
# Runtime
pydantic==2.14.4

# Local UI
streamlit==1.68.0
plotly==6.9.0
pandas==2.3.3

# Development
pytest==9.2.0
ruff==0.17.8
build==1.6.1
`````
<!-- END FILE: requirements.in -->

<!-- START FILE: scripts/benchmark_replay.py sha256=7839db5dffc723a517e234396199683801ff1eaa6a2978b76b3ad00e7928446c bytes=3786 -->
## scripts/benchmark_replay.py

`````text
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
`````
<!-- END FILE: scripts/benchmark_replay.py -->

<!-- START FILE: scripts/make_review_packs.py sha256=ec49584969e1e40e890ab8bd68c0cef9d103c072ddbe810f4683ccc432e14cfd bytes=8178 -->
## scripts/make_review_packs.py

`````text
#!/usr/bin/env python3
"""Generate REVIEW_INDEX.md + REVIEW_PACK_*.md from the committed tree.

The index lists every tracked first-party file outside release/ (git
ls-files) with bytes, SHA-256, purpose, and Read YES/INDEX -- exactly
the contents of release/source-release.zip, so a prior release
candidate's freeze artifacts are never listed as current source
(final review R2, non-blocking 2). Packs reproduce the review-critical
set verbatim between START/END FILE markers with per-file SHA-256 headers,
batched at ~60 KB: pyproject.toml, MANIFEST.in, requirements.in,
src/weightreplay/**/*.py, app.py, tests/*.py (including the oracle),
scripts/*.py, and .streamlit/config.toml. Deterministic: sorted paths,
no timestamps. Run from anywhere; paths resolve from this file.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVIEW_DIR = ROOT / "evidence" / "review"
PACK_TARGET_BYTES = 60_000
FENCE = "`````"

CRITICAL_FILES = {
    "pyproject.toml",
    "MANIFEST.in",
    "requirements.in",
    "app.py",
    ".streamlit/config.toml",
}


def _git(*args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True
    )
    return proc.stdout


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_critical(path: str) -> bool:
    if path in CRITICAL_FILES:
        return True
    if path.startswith("src/weightreplay/") and path.endswith(".py"):
        return True
    if path.startswith("tests/") and path.endswith(".py"):
        return True
    return path.startswith("scripts/") and path.endswith(".py")


def _purpose(path: str) -> str:
    rules = [
        (".gitignore", "Git ignore rules"),
        ("CHANGELOG.md", "Version history"),
        ("LICENSE", "MIT license"),
        ("MANIFEST.in", "sdist file inclusion rules"),
        ("README.md", "User documentation, quickstart, known limitations"),
        ("THIRD_PARTY_NOTICES.md", "Third-party dependency notices"),
        ("app.py", "Streamlit UI entry point"),
        ("pyproject.toml", "Packaging metadata"),
        ("requirements.in", "Direct dependency pins"),
        ("requirements.lock", "Pinned verified environment"),
        (".streamlit/", "Loopback UI server configuration"),
        ("docs/", "Operator documentation"),
        ("src/weightreplay/engine/", "Replay engine (execution, metrics, witness)"),
        ("src/weightreplay/io/", "Input parsing and deterministic exports"),
        ("src/weightreplay/ui/", "Streamlit UI views and charts"),
        ("src/weightreplay/", "Core contracts, validation, CLI"),
        ("tests/oracle_reference.py", "Independent oracle reference implementation"),
        ("tests/", "Test suite"),
        ("scripts/", "Release, benchmark, and evidence tooling"),
        ("fixtures/", "Synthetic preset fixtures"),
        ("evidence/review/REVIEW_PACK", "Final-review source pack (this evidence set)"),
        ("evidence/review/", "Independent review evidence"),
        ("evidence/screenshots/", "Offline UI evidence substitute (live browser NOT_TESTED)"),
        ("evidence/performance/", "Performance gate evidence"),
        ("evidence/environment/", "Environment probe record"),
        ("evidence/tests/", "Test evidence logs"),
        ("evidence/ui/", "UI startup evidence"),
        ("evidence/package/", "Packaging build/install evidence"),
        ("evidence/", "Project evidence"),
    ]
    for prefix, purpose in rules:
        if path == prefix or path.startswith(prefix):
            return purpose
    return "First-party project file"


def _file_block(path: str, data: bytes) -> str:
    text = data.decode("utf-8")
    if not text.endswith("\n"):
        text += "\n"
    return (
        f"<!-- START FILE: {path} sha256={_sha256(data)} bytes={len(data)} -->\n"
        f"## {path}\n\n{FENCE}text\n{text}{FENCE}\n"
        f"<!-- END FILE: {path} -->\n\n"
    )


def main() -> int:
    tracked = sorted(
        line
        for line in _git("ls-files").splitlines()
        if line and not line.startswith("release/")
    )
    head = _git("rev-parse", "HEAD").strip()
    critical = [path for path in tracked if _is_critical(path)]
    contents = {path: (ROOT / path).read_bytes() for path in critical}

    packs: list[list[str]] = []
    current: list[str] = []
    current_bytes = 0
    for path in critical:
        block_bytes = len(_file_block(path, contents[path]).encode("utf-8"))
        if current and current_bytes + block_bytes > PACK_TARGET_BYTES:
            packs.append(current)
            current, current_bytes = [], 0
        current.append(path)
        current_bytes += block_bytes
    if current:
        packs.append(current)

    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    pack_files: dict[str, bytes] = {}
    for index, pack_paths in enumerate(packs, start=1):
        name = f"REVIEW_PACK_{index:02d}.md"
        header = (
            f"# P054 WeightReplay — Review Pack {index:02d} of {len(packs):02d}\n\n"
            f"- Source tree at commit `{head}`. Each file is reproduced verbatim "
            "between START/END FILE markers with its SHA-256.\n"
            f"- Files in this pack: {len(pack_paths)} "
            f"({pack_paths[0]} … {pack_paths[-1]}).\n\n"
        )
        body = header + "".join(_file_block(path, contents[path]) for path in pack_paths)
        data = body.encode("utf-8")
        (REVIEW_DIR / name).write_bytes(data)
        pack_files[f"evidence/review/{name}"] = data

    for stale in REVIEW_DIR.glob("REVIEW_PACK_*.md"):
        if f"evidence/review/{stale.name}" not in pack_files:
            stale.unlink()

    rows: list[str] = []
    listed = [path for path in tracked if path != "evidence/review/REVIEW_INDEX.md"]
    for pack_path in pack_files:
        if pack_path not in listed:
            listed.append(pack_path)
    for path in sorted(listed):
        if path in pack_files:
            data = pack_files[path]
            read = "INDEX"
        else:
            data = (ROOT / path).read_bytes()
            read = "YES (pack)" if path in contents else "INDEX"
        rows.append(
            f"| `{path}` | {len(data)} | `{_sha256(data)}` | {_purpose(path)} | {read} |"
        )
    rows.append(
        "| `evidence/review/REVIEW_INDEX.md` | — | `self (hash in release manifest)` "
        "| Final-review index (this file) | INDEX |"
    )
    rows.sort(key=lambda row: row.split("`")[1])

    index_text = (
        "# P054 WeightReplay — Review Index\n\n"
        f"- Source tree at commit `{head}`. `release/` is excluded: this "
        "index lists exactly the files inside `release/source-release.zip`. "
        "`release/RELEASE_MANIFEST.json` carries the authoritative per-file "
        "hashes for the frozen tree (this index's own hash is recorded there).\n"
        f"- First-party files listed: {len(rows)}. Review packs: {len(packs)} "
        f"(`evidence/review/REVIEW_PACK_01.md` .. `REVIEW_PACK_{len(packs):02d}.md`), "
        "covering pyproject/MANIFEST.in/requirements.in, all of "
        "`src/weightreplay/`, `app.py`, `tests/` (including the independent "
        "oracle), `scripts/`, and `.streamlit/config.toml`, batched at ~60 KB.\n"
        "- Test evidence: `evidence/review/RE_REVIEW_R1.md`, "
        "`evidence/review/T014R_REPRODUCERS.md`, `evidence/tests/`, "
        "`evidence/performance/T013_PERFORMANCE.md`, `evidence/package/`.\n"
        '- "Read" column: YES = reproduced in a review pack for the final '
        "reviewer; INDEX = listed here with hash (fixtures/docs/logs are "
        "verified by the gate log and manifest rather than reproduced).\n\n"
        "| Path | Bytes | SHA-256 | Purpose | Read |\n"
        "|---|---:|---|---|---|\n" + "\n".join(rows) + "\n"
    )
    (REVIEW_DIR / "REVIEW_INDEX.md").write_text(index_text, encoding="utf-8")
    print(
        f"make_review_packs: {len(packs)} packs, {len(critical)} critical files, "
        f"{len(rows)} index rows, HEAD {head[:12]}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
`````
<!-- END FILE: scripts/make_review_packs.py -->

<!-- START FILE: scripts/render_ui_evidence.py sha256=108c982e53f9a4651f3e2bcd28ecf81787eb14ee237797a9a0c91ab03a0e9cc2 bytes=3361 -->
## scripts/render_ui_evidence.py

`````text
"""Generate self-contained UI evidence from the frozen replay fixtures."""

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from weightreplay.io import replay_files
from weightreplay.io.exports import write_report_html
from weightreplay.io.targets_json import load_run_config_json
from weightreplay.ui.charts import equity_curve, three_track_weights, turnover_cost_chart

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "evidence" / "screenshots"
PRESETS = ("WR-B-drift", "WR-D-cash-constraint")


class ResourceCheck(HTMLParser):
    """Check HTML attributes without treating inline JavaScript as markup."""

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if value and (name == "src" or (tag == "link" and name == "href")):
                url = urlsplit(value)
                if url.scheme in {"http", "https"} or url.netloc:
                    raise ValueError(f"External resource in <{tag}>: {name}={value!r}")


def main() -> None:
    index = [
        "# T010 UI evidence",
        "",
        "These offline substitutes contain the same Plotly figures and HTML report as the result",
        "screen. Each figure embeds Plotly.js and can be opened without a network connection.",
        "Live-browser screenshots on this VM are **NOT_TESTED**.",
    ]
    for name in PRESETS:
        preset = ROOT / "fixtures" / name
        config = load_run_config_json(preset / "config.json")
        result = replay_files(preset / "prices.csv", preset / "targets.json", config)
        folder = OUTPUT / name
        folder.mkdir(parents=True, exist_ok=True)
        figures = {
            "Equity and drawdown": ("equity.html", equity_curve(result)),
            "Normalized equity and drawdown": (
                "equity-normalized.html",
                equity_curve(result, normalized=True),
            ),
            "Target weights": ("target.html", three_track_weights(result, "target")),
            "Executed weights": ("executed.html", three_track_weights(result, "executed")),
            "Drifted weights": ("drifted.html", three_track_weights(result, "drifted")),
            "Turnover and costs": ("turnover-cost.html", turnover_cost_chart(result)),
        }
        index.extend(("", f"## {name}", ""))
        for label, (filename, figure) in figures.items():
            figure.write_html(
                folder / filename,
                include_plotlyjs="inline",
                include_mathjax=False,
                auto_open=False,
                div_id=f"{name}-{Path(filename).stem}",
            )
            index.append(f"- [{label}]({name}/{filename})")

        write_report_html(result, folder / "report.html")
        index.append(f"- [Report with divergence details and audit tables]({name}/report.html)")
        for path in sorted(folder.glob("*.html")):
            try:
                parser = ResourceCheck()
                parser.feed(path.read_text(encoding="utf-8"))
                parser.close()
            except ValueError as exc:
                raise ValueError(f"{path.relative_to(ROOT)}: {exc}") from exc

    (OUTPUT / "README.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    print(f"Generated offline UI evidence in {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
`````
<!-- END FILE: scripts/render_ui_evidence.py -->

<!-- START FILE: scripts/verify_release.py sha256=6b298b554eaacf24e256d2f37dfa5ae17d84e2323c6326df9b0eee3dc81139d7 bytes=11590 -->
## scripts/verify_release.py

`````text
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
`````
<!-- END FILE: scripts/verify_release.py -->

<!-- START FILE: src/weightreplay/__init__.py sha256=2467851d24b38f659bc2693ffe26e232b5b49cd9e58bdfe8f592898afd3d8c6a bytes=129 -->
## src/weightreplay/__init__.py

`````text
"""Replay externally supplied target weights to reconstruct portfolio holdings."""

__version__ = "1.0.0"
SPEC_VERSION = "1.0.0"
`````
<!-- END FILE: src/weightreplay/__init__.py -->

<!-- START FILE: src/weightreplay/__main__.py sha256=d3a83c7b07a1d86a1a8815659720b5ebbaff3364374f4f62578c6f8fb7bae790 bytes=60 -->
## src/weightreplay/__main__.py

`````text
from weightreplay.cli import main

raise SystemExit(main())
`````
<!-- END FILE: src/weightreplay/__main__.py -->

<!-- START FILE: src/weightreplay/cli.py sha256=009f8a3e801660f1a3e671cfdefe1addb91478e442ca06d193fed188a390d2f3 bytes=6629 -->
## src/weightreplay/cli.py

`````text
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
`````
<!-- END FILE: src/weightreplay/cli.py -->

<!-- START FILE: src/weightreplay/contracts.py sha256=c223a79e35d87cdb041d38fca886216615842764f0394a266d9ffd58e8d31d1b bytes=12200 -->
## src/weightreplay/contracts.py

`````text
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
`````
<!-- END FILE: src/weightreplay/contracts.py -->

<!-- START FILE: src/weightreplay/engine/__init__.py sha256=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 bytes=0 -->
## src/weightreplay/engine/__init__.py

`````text

`````
<!-- END FILE: src/weightreplay/engine/__init__.py -->

