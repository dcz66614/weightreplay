"""Deterministic local exports of completed replays."""

import csv
import json
from collections.abc import Iterable, Iterator
from dataclasses import fields
from datetime import date
from decimal import MAX_EMAX, MIN_EMIN, ROUND_HALF_EVEN, Context, Decimal, localcontext
from html import escape
from io import StringIO
from pathlib import Path

from weightreplay.contracts import (
    DECIMAL_PRECISION,
    RESULT_SCHEMA,
    DailyLedgerRow,
    FirstDivergence,
    PositionRow,
    ReplayResult,
    RunConfig,
    SummaryMetrics,
    TradeRecord,
    canonical_decimal_str,
)
from weightreplay.io.hashing import sha256_hex

RUN_MANIFEST_SCHEMA = "weightreplay.run_manifest/v1"
LEDGER_COLUMNS = tuple(field.name for field in fields(DailyLedgerRow))
POSITION_COLUMNS = tuple(field.name for field in fields(PositionRow))
TRADE_COLUMNS = tuple(field.name for field in fields(TradeRecord))

type Row = DailyLedgerRow | PositionRow | TradeRecord
type Record = Row | FirstDivergence | RunConfig | SummaryMetrics
type Scalar = str | int | bool | None


def _canonical_value(value: Decimal | date | Scalar) -> Scalar:
    if isinstance(value, Decimal):
        return canonical_decimal_str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def _record_dict(record: Record) -> dict[str, Scalar]:
    return {field.name: _canonical_value(getattr(record, field.name)) for field in fields(record)}


def _summary_dict(result: ReplayResult) -> dict:
    witness = result.first_divergence
    return {
        "schema": RESULT_SCHEMA,
        "run_id": result.run_id,
        "summary": _record_dict(result.summary),
        "first_divergence": _record_dict(witness) if witness is not None else None,
        "assumptions": dict(result.assumptions),
    }


def result_to_canonical_dict(result: ReplayResult) -> dict:
    """Convert every result field to its JSON representation."""
    return {
        **_summary_dict(result),
        "input_hashes": dict(result.input_hashes),
        "base_currency": result.base_currency,
        "config": _record_dict(result.config),
        "daily_ledger": [_record_dict(row) for row in result.daily_ledger],
        "positions": [_record_dict(row) for row in result.positions],
        "trades": [_record_dict(row) for row in result.trades],
    }


def canonical_json_bytes(obj: object) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def result_sha256(result: ReplayResult) -> str:
    return sha256_hex(canonical_json_bytes(result_to_canonical_dict(result)))


def _json_file_bytes(obj: object) -> bytes:
    return canonical_json_bytes(obj) + b"\n"


def result_json_bytes(result: ReplayResult) -> bytes:
    return _json_file_bytes(result_to_canonical_dict(result))


def write_result_json(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(result_json_bytes(result))


def load_result_json(path: str | Path) -> dict:
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def summary_json_bytes(result: ReplayResult) -> bytes:
    return _json_file_bytes(_summary_dict(result))


def write_summary_json(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(summary_json_bytes(result))


def _text_cell(value: Scalar, *, missing: str) -> str:
    if value is None:
        return missing
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _csv_bytes(columns: tuple[str, ...], rows: Iterable[Row]) -> bytes:
    with StringIO(newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(
            [_text_cell(_canonical_value(getattr(row, column)), missing="") for column in columns]
            for row in rows
        )
        return stream.getvalue().encode("utf-8")


def daily_ledger_csv_bytes(result: ReplayResult) -> bytes:
    return _csv_bytes(LEDGER_COLUMNS, result.daily_ledger)


def write_daily_ledger_csv(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(daily_ledger_csv_bytes(result))


def positions_csv_bytes(result: ReplayResult) -> bytes:
    return _csv_bytes(POSITION_COLUMNS, result.positions)


def write_positions_csv(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(positions_csv_bytes(result))


def trades_csv_bytes(result: ReplayResult) -> bytes:
    return _csv_bytes(TRADE_COLUMNS, result.trades)


def write_trades_csv(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(trades_csv_bytes(result))


def _html_value(value: Scalar) -> str:
    return escape(_text_cell(value, missing="N/A"))


def _key_value_table(values: dict[str, Scalar]) -> str:
    rows = "".join(
        f'<tr><th scope="row">{escape(key)}</th><td>{_html_value(value)}</td></tr>'
        for key, value in values.items()
    )
    return f"<table><tbody>{rows}</tbody></table>"


def _html_table(columns: tuple[str, ...], rows: Iterable[Row]) -> str:
    headings = "".join(f'<th scope="col">{escape(column)}</th>' for column in columns)
    body = []
    for row in rows:
        cells = "".join(
            f"<td>{_html_value(_canonical_value(getattr(row, column)))}</td>" for column in columns
        )
        body.append(f"<tr>{cells}</tr>")
    return (
        f'<div class="table-scroll"><table><thead><tr>{headings}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def _equity_curve(ledger: tuple[DailyLedgerRow, ...]) -> str:
    equities = [row.equity_close for row in ledger]
    high, low = max(equities), min(equities)
    intervals = max(1, len(equities) - 1)
    with localcontext(
        Context(prec=DECIMAL_PRECISION, rounding=ROUND_HALF_EVEN, Emin=MIN_EMIN, Emax=MAX_EMAX)
    ):
        span = high - low
        points = [
            f"{16 + 608 * index / intervals:.2f},"
            f"{16 + 168 * (float((high - equity) / span) if span else 0.5):.2f}"
            for index, equity in enumerate(equities)
        ]
    marker = '<circle cx="16" cy="100" r="3" />' if len(points) == 1 else ""
    return (
        '<svg viewBox="0 0 640 200" role="img" aria-label="Closing equity by trading day">'
        f'<polyline points="{escape(" ".join(points))}" />{marker}</svg>'
    )


def render_report_html(result: ReplayResult) -> str:
    """Render an offline HTML report from the result's existing accounting fields."""
    input_hashes = _key_value_table(dict(sorted(result.input_hashes.items())))
    summary = _key_value_table(_record_dict(result.summary))
    assumptions = "".join(
        f"<li><strong>{escape(key)}</strong> {escape(value)}</li>"
        for key, value in sorted(result.assumptions.items())
    )
    witness = result.first_divergence
    divergence = _key_value_table(_record_dict(witness)) if witness is not None else "<p>none</p>"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WeightReplay Report</title>
<style>
body {{ font: 1rem/1.5 system-ui, sans-serif; color: #182535; margin: 2rem auto;
        padding: 0 1rem; max-width: 90rem; }}
section {{ margin-block: 2rem; }}
table {{ border-collapse: collapse; font-variant-numeric: tabular-nums; }}
th, td {{ padding: .35rem .65rem; text-align: left; border-bottom: 1px solid #d8e0e8; }}
th {{ background: #f2f5f8; }}
code {{ overflow-wrap: anywhere; }}
.table-scroll {{ overflow-x: auto; }}
.table-scroll td {{ white-space: nowrap; }}
#first-divergence {{ border: 1px solid #d8e0e8; border-radius: .5rem; padding: 0 1rem 1rem; }}
svg {{ display: block; width: 100%; max-width: 40rem; background: #f2f5f8; }}
polyline {{ fill: none; stroke: #225da9; stroke-width: 2; }}
circle {{ fill: #225da9; }}
</style>
</head>
<body>
<main>
<h1>WeightReplay Report</h1>
<p>Run ID <code>{escape(result.run_id)}</code></p>
<p>Base currency {escape(result.base_currency)}</p>
<section><h2>Input hashes</h2><div class="table-scroll">{input_hashes}</div></section>
<section><h2>Summary metrics</h2>{summary}</section>
<section><h2>Assumptions</h2><ul>{assumptions}</ul></section>
<section id="first-divergence"><h2>First divergence</h2>{divergence}</section>
<section><h2>Equity curve</h2>{_equity_curve(result.daily_ledger)}</section>
<section><h2>Daily ledger</h2>{_html_table(LEDGER_COLUMNS, result.daily_ledger)}</section>
<section><h2>Trades</h2>{_html_table(TRADE_COLUMNS, result.trades)}</section>
</main>
</body>
</html>
"""


def report_html_bytes(result: ReplayResult) -> bytes:
    return render_report_html(result).encode("utf-8")


def write_report_html(result: ReplayResult, path: str | Path) -> None:
    Path(path).write_bytes(report_html_bytes(result))


def _bundle_contents(result: ReplayResult) -> Iterator[tuple[str, bytes]]:
    yield "result.json", result_json_bytes(result)
    yield "summary.json", _json_file_bytes(_summary_dict(result))
    yield "daily_ledger.csv", daily_ledger_csv_bytes(result)
    yield "positions.csv", positions_csv_bytes(result)
    yield "trades.csv", trades_csv_bytes(result)
    yield "report.html", report_html_bytes(result)


def _run_manifest(result: ReplayResult, files: dict[str, str]) -> dict:
    return {
        "schema": RUN_MANIFEST_SCHEMA,
        "run_id": result.run_id,
        "result_sha256": result_sha256(result),
        "input_hashes": dict(result.input_hashes),
        "config": _record_dict(result.config),
        "files": files,
    }


def build_run_manifest(result: ReplayResult, *, prices_name: str, targets_name: str) -> dict:
    """Build the expected manifest from the bytes each export would write.

    Input provenance uses content digests. The supplied source names are omitted.
    """
    files = {name: sha256_hex(data) for name, data in _bundle_contents(result)}
    return _run_manifest(result, files)


def run_manifest_json_bytes(result: ReplayResult) -> bytes:
    """Serialize the run manifest exactly as export_result_bundle writes it."""
    manifest = build_run_manifest(result, prices_name="prices.csv", targets_name="targets.json")
    return _json_file_bytes(manifest)


def export_result_bundle(result: ReplayResult, out_dir: str | Path) -> dict:
    """Write all artifacts and publish their on-disk digests in the manifest."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "run_manifest.json"
    manifest_path.unlink(missing_ok=True)
    files = {}
    for name, data in _bundle_contents(result):
        path = out_dir / name
        path.write_bytes(data)
        files[name] = sha256_hex(path.read_bytes())
    manifest = _run_manifest(result, files)
    manifest_path.write_bytes(_json_file_bytes(manifest))
    return manifest
