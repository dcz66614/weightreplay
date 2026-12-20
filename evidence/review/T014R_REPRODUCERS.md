# T014R closure reproducers — recorded output

- Date: 2026-12-20
- HEAD reviewed: `567e6c8` (FIX-P054-05)
- Script: `evidence/review/t014r_reproducers.py` (run from repo root with `.venv/bin/python`)
- Result: exit 0, `ALL_CLOSED True`

```text
R-P0-1 CLOSED :: shares_day3=0.0000000000000000000000000000000000000000000000000000000001 final_equity=200
R-P1-1 CLOSED :: cagr>1e300=True volatility=None sharpe=None
R-P1-2 CLOSED :: equity_day3=0 return_day4=None return_count=2
R-P1-3 CLOSED :: commission_15000_accepted=True slippage_10000_rejected=True cash_day2=75 cash_day3=70 sell_exceeds_cash_fail_closed=True
R-P1-4 CLOSED :: line=8 field=schedule[0].weights.A duplicate_line=9 duplicate_field=A
R-P1-5 CLOSED :: max_drawdown=-0.3 min_engine_drawdown=-0.3 gaps_stored=True total_traded=10000 chart_uses_engine_drawdown=True
R-P1-6 CLOSED :: normalized_first=1.0 normalized_series=['1', '1.1', '1.3', '0.91', '1.05'] ledger_header_has_series=True positions_header_has_gaps=True ui_toggle=True
R-P2-1 CLOSED :: field=rows line=50002
BOOK-7 CLOSED :: qty=50 exec=100.05 commission=5.0025 slippage=2.5 cash=4992.4975 equity=10492.4975 return=0.04924975 buy_turnover=0.5
EXIT-CODES CLOSED :: validation=2 invariant=3 io=4
ALL_CLOSED True failed=[]
```

## Gates at the same HEAD

```text
$ .venv/bin/python -m pytest -q
272 passed in 10.08s

$ .venv/bin/python -m ruff check src tests app.py scripts
All checks passed!

$ .venv/bin/python -m pytest tests/test_oracle.py::test_seeded_field_comparison -q -s
240 scenarios, 85433 field comparisons, 6117 exact mismatches, maximum exact-mismatch magnitude 1E-44, 0 tolerance mismatches
1 passed
```

The reproducer script reproduces the original T014 reviewer cases (R-P0-1 closes `[1, 1, 1e60]` with weights `["1", "1e-60"]`; R-P1-1 closes `[1, 20]`; R-P1-2 10000 bps liquidation; R-P1-4 indent=2 weight `"1.01"` at line 8; R-P2-1 50001 valid rows plus a malformed line) rather than the fix authors' test cases, and additionally checks the BOOK §7 hand example and CLI exit codes 2/3/4.
