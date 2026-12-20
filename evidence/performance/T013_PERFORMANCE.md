# P054-T013 performance verification

The 10-asset × 1,000-day core replay **passed** the 5-second gate in
PROJECT_BOOK §12. Best of three was **0.155118 s**, with a **0.165651 s**
median. The 20-asset × 2,500-day replay took **0.830773 s** in one
informational run. Writing the 10 × 1,000 export bundle took **0.788740 s**.

## Environment

The [T001 probe](../environment/T001_ENV.md) recorded Linux
7.0.0-58-generic x86_64 with glibc 2.39, Python 3.12.3, 4 CPUs, and
7,997 MiB total RAM. The live benchmark reported the same OS, Python
version, and CPU count. Live `lscpu` identified an AMD EPYC 9D25
126-Core Processor with 4 CPUs visible to the VM. Live `free -m`
reported 7,997 MiB total RAM and 4,281 MiB available.

## Benchmark output

`.venv/bin/python scripts/benchmark_replay.py` exited with status 0.

```text
environment=platform=Linux-7.0.0-58-generic-x86_64-with-glibc2.39 python=3.12.3 cpu_count=4
seed=54013
case=standard
assets=10
days=1000
price_rows=10000
target_records=100
run=1
elapsed_s=0.155118
trades=299
run=2
elapsed_s=0.180860
trades=299
run=3
elapsed_s=0.165651
trades=299
best_elapsed_s=0.155118
median_elapsed_s=0.165651
target_5s=PASS
export_bundle_elapsed_s=0.788740
case=max_size
assets=20
days=2500
price_rows=50000
target_records=250
run=1
elapsed_s=0.830773
trades=749
```

## Method and boundary checks

- The script builds each seeded scenario, price calendar, and target schedule
  before starting the core timer. The timer covers the entire `replay()`
  call, including its internal validation and input hashing. Bundle timing
  covers serialization and writing to a temporary directory.
- The gate passed with the existing engine on base commit `db28cf7`.
- The calendar accepted 20 assets × 2,500 days (50,000 rows). A 19-asset
  calendar with 2,501 days hit the date cap, and a 20-asset calendar with
  2,501 days (50,020 rows) hit the row cap. A duplicate appended to the
  50,000-row calendar triggered the existing row guard before duplicate
  validation at exactly 50,001 rows.

## Verification

| Command | Result |
| --- | --- |
| `.venv/bin/python -m pytest tests/test_limits.py -q` | 17 passed |
| `.venv/bin/python -m pytest tests/test_limits.py -q -s` | 17 passed, including a 0.176773 s core replay |
| `.venv/bin/python -m pytest -q` | 253 passed, including the performance gate |
| `.venv/bin/python -m pytest tests/test_oracle.py -q -s` | 9 passed, with zero tolerance mismatches across 70,247 field comparisons in 240 scenarios |
| `.venv/bin/python -m ruff check .` | All checks passed |
