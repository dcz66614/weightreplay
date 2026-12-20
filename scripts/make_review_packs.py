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
