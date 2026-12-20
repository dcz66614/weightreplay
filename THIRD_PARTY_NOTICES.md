# Third-party notices

WeightReplay itself is MIT-licensed (see `LICENSE`). This file lists the
third-party packages WeightReplay depends on, with versions and licenses
verified from the installed package metadata (`importlib.metadata`) on
2026-12-20. The full pinned environment (47 packages) is recorded in
`requirements.lock`; licenses of transitive UI dependencies beyond those
listed here are governed by their own package metadata.

## Runtime dependency (core engine + CLI)

The core engine's accounting path uses only the Python standard library
(`decimal`, `hashlib`, `json`, `csv`). The single runtime dependency,
pydantic, is used at the input-validation boundary (JSON model parsing).

| Package | Version | License | Role |
|---|---|---|---|
| pydantic | 2.14.4 | MIT | JSON input model validation |
| pydantic-core | 2.50.5 | MIT | pydantic validation core (transitive) |
| annotated-types | 0.8.0 | MIT | pydantic annotation types (transitive) |
| typing-extensions | 4.16.0 | PSF-2.0 | typing backports (transitive) |

## UI extra (`pip install -e ".[ui]"`)

| Package | Version | License | Role |
|---|---|---|---|
| streamlit | 1.68.0 | Apache-2.0 | Local web UI framework |
| plotly | 6.9.0 | MIT | Interactive charts (also embedded in offline evidence HTML) |
| pandas | 2.3.3 | BSD-3-Clause | Ledger table display in the UI |

Streamlit and pandas pull further transitive packages (for example
numpy, pyarrow, altair, starlette, uvicorn); all are pinned in
`requirements.lock` and distributed under their own licenses. None of
them is required for the core engine or CLI.

## Development-only tools (not distributed)

| Package | Version | License | Role |
|---|---|---|---|
| pytest | 9.2.0 | MIT | Test runner |
| ruff | 0.17.8 | MIT | Linter |
| build | 1.6.1 | MIT | Wheel/sdist builder |

These tools are used to verify and package WeightReplay; they are not
runtime dependencies and are not bundled into the wheel.

## Data

No third-party market data is included. All fixtures under `fixtures/`
are synthetic series designed for this project.
