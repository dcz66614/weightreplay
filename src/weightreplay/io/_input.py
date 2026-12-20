"""Shared handling of local UTF-8 input files."""

from pathlib import Path

from weightreplay.contracts import InputValidationError


class InputFileError(InputValidationError):
    """An input file could not be read."""


def read_input_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise InputFileError("could not read input file", source=path.name, field="file") from None


def decode_utf8(data: bytes, *, source: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        prefix = data[: exc.start]
        line = 1 + prefix.count(b"\n") + prefix.count(b"\r") - prefix.count(b"\r\n")
        raise InputValidationError(
            "expected UTF-8 text", source=source, line=line, field="file"
        ) from None


def read_utf8(path: Path) -> str:
    return decode_utf8(read_input_bytes(path), source=path.name)
