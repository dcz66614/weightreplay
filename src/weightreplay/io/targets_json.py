"""Load target schedules and run configurations from local JSON."""

import json
from pathlib import Path
from typing import Never

from pydantic import BaseModel, ValidationError

from weightreplay.contracts import (
    InputValidationError,
    RunConfig,
    RunConfigModel,
    TargetSchedule,
    TargetsFileModel,
)
from weightreplay.io._input import read_utf8
from weightreplay.io.hashing import sha256_hex
from weightreplay.validation import parse_targets_model


def load_targets_json(path: str | Path) -> TargetSchedule:
    path = Path(path)
    return parse_targets_json_text(read_utf8(path), source=path.name)


def parse_targets_json_text(text: str, *, source: str = "targets.json") -> TargetSchedule:
    line_map = _scan_json_lines(text)
    model = _parse_json_model(text, TargetsFileModel, source, line_map=line_map)
    return parse_targets_model(model, source=source, record_lines=line_map["records"])


def load_run_config_json(path_or_text: str | Path) -> RunConfig:
    """Load a path or inline JSON starting with an object or array delimiter.

    Use Path for an ambiguous filename and parse_run_config_json_text for explicit text.
    """
    if isinstance(path_or_text, str) and path_or_text.lstrip().startswith(("{", "[")):
        return parse_run_config_json_text(path_or_text)
    path = Path(path_or_text)
    return parse_run_config_json_text(read_utf8(path), source=path.name)


def parse_run_config_json_text(text: str, *, source: str = "config.json") -> RunConfig:
    line_map = _scan_json_lines(text)
    model = _parse_json_model(text, RunConfigModel, source, line_map=line_map)
    try:
        return model.to_run_config()
    except InputValidationError as exc:
        line = line_map["top"].get(exc.field or "")
        raise InputValidationError(exc.message, source=source, line=line, field=exc.field) from exc


def _parse_json_model[Model: BaseModel](
    text: str, model: type[Model], source: str, *, line_map: dict | None = None
) -> Model:
    def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result = {}
        for key, value in pairs:
            if key in result:
                line = None
                if line_map:
                    line = next(
                        (ln for dup_key, ln in line_map.get("duplicates", []) if dup_key == key),
                        None,
                    )
                raise InputValidationError(
                    "duplicate JSON key", source=source, line=line, field=_field_part(key)
                )
            result[key] = value
        return result

    def reject_constant(_value: str) -> Never:
        raise InputValidationError("invalid JSON constant", source=source, field="json")

    try:
        data = json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except json.JSONDecodeError as exc:
        raise InputValidationError(
            f"malformed JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}",
            source=source,
            line=exc.lineno,
            field="json",
        ) from None
    except (RecursionError, ValueError):
        raise InputValidationError(
            "JSON exceeds decoder limits", source=source, field="json"
        ) from None

    try:
        return model.model_validate(data)
    except ValidationError as exc:
        error = exc.errors(include_url=False, include_context=False, include_input=False)[0]
        field = _format_loc(error["loc"])
        line = _line_for_loc(error["loc"], line_map)
        raise InputValidationError(error["msg"], source=source, line=line, field=field) from None


def _format_loc(loc: tuple) -> str:
    """Format a pydantic location as schedule[0].weights.AAA style."""
    if not loc:
        return "json"
    parts: list[str] = []
    for part in loc:
        if isinstance(part, int):
            if parts:
                parts[-1] = f"{parts[-1]}[{part}]"
            else:
                parts.append(f"[{part}]")
        else:
            parts.append(_field_part(part))
    return ".".join(parts)


def _line_for_loc(loc: tuple, line_map: dict | None) -> int | None:
    if not line_map or not loc:
        return None
    top = line_map.get("top", {})
    records = line_map.get("records", [])
    if loc[0] == "schedule" and len(loc) >= 2 and isinstance(loc[1], int):
        index = loc[1]
        if index >= len(records):
            return top.get("schedule")
        record = records[index]
        if len(loc) >= 4 and loc[2] == "weights":
            return record.get("weights_symbols", {}).get(str(loc[3]), record.get("weights"))
        if len(loc) >= 3 and loc[2] in ("decision_date", "weights"):
            return record.get(str(loc[2]))
        return record.get("decision_date") or record.get("weights")
    return top.get(str(loc[0]))


def _scan_json_lines(text: str) -> dict:
    """Locate 1-based lines of JSON keys for precise error reporting.

    Returns {"top": {key: line}, "records": [{"decision_date": line,
    "weights": line, "weights_symbols": {symbol: line}}, ...],
    "duplicates": [(key, line), ...]} aligned with schedule order;
    duplicates records each repeated key's second-occurrence line.
    Best-effort on malformed JSON; semantic errors only occur after a
    successful parse, where the scan is exact.
    """
    tokens = _json_tokens(text)
    line_map: dict = {"top": {}, "records": [], "duplicates": []}
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else (None, None, None)

    def parse_value(role: str, record_index: int | None) -> None:
        nonlocal pos
        kind, _value, _line = peek()
        if kind == "{":
            parse_object(role, record_index)
        elif kind == "[":
            parse_array(role, record_index)
        else:
            pos += 1

    def parse_object(role: str, record_index: int | None) -> None:
        nonlocal pos
        pos += 1  # consume {
        seen: set[str] = set()
        while True:
            kind, value, line = peek()
            if kind == "}":
                pos += 1
                return
            if kind is None:
                return
            if kind == ",":
                pos += 1
                continue
            if kind != "string":
                pos += 1
                continue
            key = value
            if key in seen:
                line_map["duplicates"].append((key, line))
            seen.add(key)
            pos += 1
            if peek()[0] == ":":
                pos += 1
            child_role, child_index = role, record_index
            if role == "top":
                line_map["top"][key] = line
                if key == "schedule":
                    child_role = "schedule"
            elif role == "record" and record_index is not None:
                if key in ("decision_date", "weights"):
                    line_map["records"][record_index][key] = line
                if key == "weights":
                    child_role = "weights"
            elif role == "weights" and record_index is not None:
                line_map["records"][record_index]["weights_symbols"][key] = line
            parse_value(child_role, child_index)

    def parse_array(role: str, record_index: int | None) -> None:
        nonlocal pos
        pos += 1  # consume [
        while True:
            kind = peek()[0]
            if kind == "]":
                pos += 1
                return
            if kind is None:
                return
            if kind == ",":
                pos += 1
                continue
            if role == "schedule" and kind == "{":
                line_map["records"].append({"weights_symbols": {}})
                parse_object("record", len(line_map["records"]) - 1)
            else:
                parse_value(role, record_index)

    if tokens:
        parse_value("top", None)
    return line_map


def _json_tokens(text: str) -> list[tuple[str, str | None, int]]:
    tokens: list[tuple[str, str | None, int]] = []
    i, line, n = 0, 1, len(text)
    while i < n:
        char = text[i]
        if char == "\n":
            line += 1
            i += 1
        elif char in " \t\r":
            i += 1
        elif char in "{}[]:,":
            tokens.append((char, None, line))
            i += 1
        elif char == '"':
            start, start_line = i, line
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                if text[i] == "\n":
                    line += 1
                i += 1
            raw = text[start:i]
            try:
                value = json.loads(raw)
            except ValueError:
                value = raw[1:-1]
            tokens.append(("string", value, start_line))
        else:
            start_line = line
            while i < n and text[i] not in ' \t\r\n{}[]:,"':
                i += 1
            tokens.append(("literal", None, start_line))
    return tokens


def _field_part(part: str | int) -> str:
    text = str(part)
    return text if len(text) <= 64 else f"{text[:61]}..."


def targets_sha256_of_bytes(data: bytes) -> str:
    return sha256_hex(data)
