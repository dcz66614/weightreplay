# P054 WeightReplay — T001 Environment Probe (IMPLEMENTATION_PLAN §2.1)

- **Task:** P054-T001 environment inventory and project skeleton
- **Probed:** 2026-12-20 (coordinator-run on the build VM; Linux results are
  Linux results — no Windows claim is made)
- **Spec:** PROJECT_BOOK.md 1.0.0 §8, IMPLEMENTATION_PLAN.md §2

## Raw probe output

```text
$ python3.12 --version
Python 3.12.3
$ .venv/bin/python -m pip --version
pip 26.3.1 from /home/hatch/workspace/p054-establishment/P054-weightreplay/.venv/lib/python3.12/site-packages/pip (python 3.12)
$ git --version
git version 2.43.0
$ platform
Linux-7.0.0-58-generic-x86_64-with-glibc2.39 x86_64
$ cpu_count
4
$ free -m
               total        used        free      shared  buff/cache   available
Mem:            7997        5489         313         230        2723        2507
$ df
/dev/mapper/rv  150G   94G   53G 64% /home/hatch
$ pip freeze (pinned families)
annotated-types==0.8.0
build==1.6.1
narwhals==2.31.0
numpy==2.5.5
pandas==2.3.3
plotly==6.9.0
pydantic==2.14.4
pytest==9.2.0
ruff==0.17.8
streamlit==1.68.0
```

## Dependency freeze decision (PLAN §2.2)

Exact versions verified installable in the project venv on 2026-12-20 and
pinned in `requirements.lock`:

| Family | Pinned | Role |
|---|---|---|
| pydantic | 2.14.4 | runtime schema validation (PLAN §2.2) |
| streamlit | 1.68.0 | local UI (`[ui]` extra) |
| plotly | 6.9.0 | charts (`[ui]` extra) |
| pandas | 2.3.3 | UI table shaping only (`[ui]` extra); never core accounting |
| pytest | 9.2.0 | test runner (dev) |
| ruff | 0.17.8 | lint (dev) |
| build | 1.6.1 | wheel/sdist builds (dev) |

Core accounting uses only the Python standard library (`decimal`, `csv`,
`json`, `hashlib`) plus Pydantic at the input boundary. NumPy arrives only
as a transitive dependency of pandas/streamlit and is not imported by the
core engine (PROJECT_BOOK §8.1).

## Environment facts

- OS: Linux-7.0.0-58-generic x86_64 (glibc 2.39), 4 CPUs, ~8 GB RAM total
  (~2.5 GB available at probe time), 53 GB disk free.
- Python 3.12.3 (system `python3.12`); project venv at `.venv/`.
- No GPU, no paid API, no external market data — matches PLAN §0.9.
- Browser: no live-browser screenshot capability on this VM; UI evidence
  uses Streamlit AppTest plus exported offline HTML artifacts, disclosed
  as NOT_TESTED for live screenshots (P053 precedent).
