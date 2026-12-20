from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, localcontext
from itertools import zip_longest
from random import Random

import pytest
from oracle_reference import oracle_replay

from weightreplay.contracts import (
    InvariantError,
    PriceBar,
    RunConfig,
    TargetRecord,
    TargetSchedule,
    canonical_decimal_str,
)
from weightreplay.engine.replay import replay
from weightreplay.validation import build_price_calendar, validate_target_schedule

D = Decimal
ZERO = D(0)
ONE = D(1)
TOLERANCE = D("1e-30")
FIRST_DAY = date(2026, 1, 2)  # Friday, so the first execution can cross a weekend.
BOOK_COSTS = RunConfig(D(10000), D(10), D(5))
NO_COSTS = RunConfig(D(10000), ZERO, ZERO)
SEEDS = (20261220, 20261221)
BATCH_SIZE = 120


def _trading_days(count):
    days = []
    day = FIRST_DAY
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def _inputs(prices, decisions, config):
    days = _trading_days(len(prices))
    calendar = build_price_calendar(
        [
            PriceBar(day, symbol, D(open_price), D(close_price))
            for day, bars in zip(days, prices, strict=True)
            for symbol, (open_price, close_price) in bars.items()
        ]
    )
    schedule = TargetSchedule(
        "USD",
        tuple(
            TargetRecord(days[index], {symbol: D(weight) for symbol, weight in weights.items()})
            for index, weights in decisions.items()
        ),
    )
    validate_target_schedule(schedule, calendar)
    return calendar, schedule, config


def _turnovers(day):
    # BOOK §5.6 uses the open reference notionals and pretrade equity.
    equity = day["pretrade_equity"]
    buy = day["buy_notional"]
    sell = day["sell_notional"]
    return {
        "buy_turnover": buy / equity if equity else ZERO,
        "sell_turnover": sell / equity if equity else ZERO,
        "gross_turnover": (buy + sell) / equity if equity else ZERO,
    }


def test_book_example():
    ledger = oracle_replay(
        *_inputs([{"AAA": (95, 96)}, {"AAA": (100, 110)}], {0: {"AAA": "0.50"}}, BOOK_COSTS)
    )
    first, day = ledger["daily"]
    (trade,) = ledger["trades"]
    position = ledger["positions"][1]

    # BOOK §7. 50 shares at 100.05 cost 5002.50 before the 0.1% commission.
    assert first["cash_close"] == D(10000)
    assert first["equity_close"] == D(10000)
    assert first["daily_return"] is None
    assert first["lambda_applied"] is None
    assert ledger["positions"][0]["shares_close"] == ZERO
    assert trade["date"] == date(2026, 1, 5)
    assert trade["side"] == "BUY"
    assert trade["requested_qty"] == D(50)
    assert trade["executed_qty"] == D(50)
    assert trade["execution_price"] == D("100.05")
    assert trade["commission"] == D("5.0025")
    assert trade["slippage_cost"] == D("2.50")
    assert day["pretrade_equity"] == D(10000)
    assert day["post_trade_equity"] == D("9992.4975")
    assert day["cash_close"] == D("4992.4975")
    assert day["equity_close"] == D("10492.4975")
    assert day["daily_return"] == D("0.04924975")
    assert day["buy_notional"] == D(5000)
    assert day["sell_notional"] == ZERO
    assert day["commission_total"] == D("5.0025")
    assert day["slippage_total"] == D("2.50")
    assert day["lambda_applied"] == ONE
    assert day["cash_constraint"] is False
    assert position["target_weight"] == D("0.50")
    assert position["shares_close"] == D(50)
    with localcontext(prec=50):
        assert position["executed_weight"] == D(5000) / D("9992.4975")
        assert position["drifted_weight"] == D(5500) / D("10492.4975")
        turnover = _turnovers(day)
    assert turnover["buy_turnover"] == D("0.50")
    assert turnover["sell_turnover"] == ZERO
    assert turnover["gross_turnover"] == D("0.50")


def test_two_asset_rotation():
    ledger = oracle_replay(
        *_inputs(
            [
                {"AAA": (90, 95), "BBB": (48, 48)},
                {"AAA": (100, 110), "BBB": (49, 49)},
                {"AAA": (125, 130), "BBB": (50, 55)},
            ],
            {0: {"AAA": "0.60"}, 1: {"BBB": "0.80"}},
            NO_COSTS,
        )
    )
    first, entry, rotation = ledger["daily"]
    entry_buy, sell, rotation_buy = ledger["trades"]
    aaa, bbb = ledger["positions"][-2:]

    # Day 0: 10000 cash. Day 1: buy 10000 * 0.60 / 100 = 60 AAA.
    # Cash = 10000 - 6000 = 4000. Close = 4000 + 60 * 110 = 10600.
    assert first["cash_close"] == D(10000)
    assert entry_buy["executed_qty"] == D(60)
    assert entry["cash_close"] == D(4000)
    assert entry["equity_close"] == D(10600)
    assert entry["daily_return"] == D("0.06")

    # Day 2: sell 60 AAA at 125, giving 4000 + 7500 = 11500 cash.
    # Buy 11500 * 0.80 / 50 = 184 BBB. Cash = 11500 - 9200 = 2300.
    # Close = 2300 + 184 * 55 = 12420.
    assert (sell["side"], sell["symbol"]) == ("SELL", "AAA")
    assert sell["requested_qty"] == D(-60)
    assert sell["executed_qty"] == D(-60)
    assert (rotation_buy["side"], rotation_buy["symbol"]) == ("BUY", "BBB")
    assert rotation_buy["executed_qty"] == D(184)
    assert rotation["pretrade_equity"] == D(11500)
    assert rotation["post_trade_equity"] == D(11500)
    assert rotation["sell_notional"] == D(7500)
    assert rotation["buy_notional"] == D(9200)
    assert rotation["cash_close"] == D(2300)
    assert rotation["equity_close"] == D(12420)
    assert rotation["lambda_applied"] == ONE
    assert aaa["shares_close"] == ZERO
    assert aaa["target_weight"] == ZERO
    assert bbb["shares_close"] == D(184)
    assert bbb["executed_weight"] == D("0.80")
    with localcontext(prec=50):
        assert rotation["daily_return"] == D(12420) / D(10600) - ONE
        assert bbb["drifted_weight"] == D(10120) / D(12420)


def test_cash_constraint():
    ledger = oracle_replay(
        *_inputs(
            [{"AAA": (100, 100)}] * 2,
            {0: {"AAA": "1.00"}},
            RunConfig(D(10000), D(2500), D(2500)),
        )
    )
    day = ledger["daily"][1]
    (trade,) = ledger["trades"]

    # 100 requested shares * 125 execution price * 1.25 = 15625 required.
    # Lambda = 10000 / 15625 = 0.64. 64 shares cost 8000 + 2000 commission.
    assert trade["requested_qty"] == D(100)
    assert trade["execution_price"] == D(125)
    assert day["lambda_applied"] == D("0.64")
    assert day["cash_constraint"] is True
    assert trade["executed_qty"] == D(64)
    assert trade["commission"] == D(2000)
    assert trade["slippage_cost"] == D(1600)
    assert day["cash_close"] == ZERO
    assert day["post_trade_equity"] == D(6400)
    assert day["daily_return"] == D("-0.36")


def test_full_exit_to_cash():
    ledger = oracle_replay(
        *_inputs(
            [{"AAA": (100, 100)}, {"AAA": (100, 110)}, {"AAA": (120, 125)}, {"AAA": (130, 140)}],
            {0: {"AAA": "0.50"}, 1: {}},
            BOOK_COSTS,
        )
    )
    exit_day, later = ledger["daily"][-2:]
    _, sell = ledger["trades"]

    # Sell all 50 shares at 120 * 0.9995 = 119.94. Fees = 5997 * 0.001.
    # Cash = 4992.4975 + 5997 - 5.997 = 10983.5005.
    assert sell["side"] == "SELL"
    assert sell["executed_qty"] == D(-50)
    assert sell["execution_price"] == D("119.94")
    assert sell["commission"] == D("5.997")
    assert sell["slippage_cost"] == D(3)
    assert exit_day["cash_close"] == D("10983.5005")
    assert exit_day["equity_close"] == D("10983.5005")
    assert exit_day["lambda_applied"] == ONE
    assert ledger["positions"][2]["shares_close"] == ZERO
    assert ledger["positions"][2]["target_weight"] == ZERO
    assert later["daily_return"] == ZERO
    assert later["lambda_applied"] is None


def test_zero_cost_weights_and_carry_forward():
    ledger = oracle_replay(
        *_inputs(
            [
                {"AAA": (100, 100), "BBB": (50, 50)},
                {"AAA": (100, 100), "BBB": (50, 50)},
                {"AAA": (200, 200), "BBB": (50, 50)},
            ],
            {0: {"AAA": "0.20", "BBB": "0.40"}},
            NO_COSTS,
        )
    )
    entry_a, entry_b, later_a, later_b = ledger["positions"][2:]
    entry, later = ledger["daily"][1:]

    # At entry 20 * 100 = 2000, 80 * 50 = 4000, and 4000 stays in cash.
    # Next open AAA doubles. Each holding is worth 4000 of the new 12000 equity.
    assert entry_a["shares_close"] == D(20)
    assert entry_b["shares_close"] == D(80)
    assert entry_a["executed_weight"] == entry_a["target_weight"] == D("0.20")
    assert entry_b["executed_weight"] == entry_b["target_weight"] == D("0.40")
    assert entry["commission_total"] == ZERO
    assert entry["slippage_total"] == ZERO
    assert entry["cash_close"] == D(4000)
    assert later_a["target_weight"] == D("0.20")
    assert later_b["target_weight"] == D("0.40")
    assert later["equity_close"] == D(12000)
    assert later["buy_notional"] == ZERO
    assert later["sell_notional"] == ZERO
    with localcontext(prec=50):
        assert later_a["executed_weight"] == ONE / D(3)
        assert later_b["drifted_weight"] == ONE / D(3)


def test_close_equity_drawdown_and_recovery():
    ledger = oracle_replay(
        *_inputs(
            [{"AAA": (100, close)} for close in (100, 120, 90, 120)],
            {0: {"AAA": "1.00"}},
            NO_COSTS,
        )
    )
    _, peak, trough, recovery = ledger["daily"]

    # A 100-share holding falls from 12000 to 9000 and then recovers to 12000.
    assert peak["equity_close"] == D(12000)
    assert trough["equity_close"] == D(9000)
    assert trough["daily_return"] == D("-0.25")
    assert recovery["equity_close"] == D(12000)
    with localcontext(prec=50):
        assert recovery["daily_return"] == D(12000) / D(9000) - ONE


def test_cash_constraint_rounding_residue():
    inputs = _inputs(
        [{"AAA": (175, 175)}] * 2,
        {0: {"AAA": "1.00"}},
        RunConfig(D(89050), D(146), D(122)),
    )
    _, engine_day = replay(*inputs).daily_ledger
    _, oracle_day = oracle_replay(*inputs)["daily"]

    assert engine_day.date == oracle_day["date"] == date(2026, 1, 5)
    assert engine_day.cash_close == ZERO
    assert abs(oracle_day["cash_close"] - engine_day.cash_close) <= TOLERANCE
    assert engine_day.cash_constraint is oracle_day["cash_constraint"] is True
    assert engine_day.lambda_applied < ONE
    assert oracle_day["lambda_applied"] < ONE


def _fixed_point(units, places):
    scale = 10**places
    return f"{units // scale}.{units % scale:0{places}d}"


def _scenario(rng):
    symbols = [f"ASSET{index}" for index in range(rng.randint(1, 5))]
    last_close = {symbol: rng.randint(5000, 20000) for symbol in symbols}
    prices = []
    for _ in range(rng.randint(3, 12)):
        bars = {}
        for symbol in symbols:
            base = last_close[symbol]
            max_move = base * 8 // 100
            open_cents = base + rng.randint(-max_move, max_move)
            max_move = open_cents * 8 // 100
            close_cents = open_cents + rng.randint(-max_move, max_move)
            bars[symbol] = (_fixed_point(open_cents, 2), _fixed_point(close_cents, 2))
            last_close[symbol] = close_cents
        prices.append(bars)

    decisions = {}
    count = rng.randint(0, min(4, len(prices) - 1))
    for index in rng.sample(range(len(prices) - 1), count):
        places = rng.randint(2, 4)
        scale = 10**places
        budget = rng.choice((0, scale, rng.randrange(scale)))
        cuts = sorted(rng.randint(0, budget) for _ in symbols[1:])
        cuts = [0, *cuts, budget]
        decisions[index] = {
            symbol: _fixed_point(end - start, places)
            for symbol, start, end in zip(symbols, cuts[:-1], cuts[1:], strict=True)
            if end > start
        }

    config = RunConfig(D(rng.randint(1000, 100000)), D(rng.randint(0, 300)), D(rng.randint(0, 300)))
    return _inputs(prices, decisions, config)


@pytest.fixture(scope="module")
def scenario_results():
    results = []
    for seed in SEEDS:
        rng = Random(seed)
        for _ in range(BATCH_SIZE):
            inputs = _scenario(rng)
            oracle = oracle_replay(*inputs)
            result = replay(*inputs)
            engine = {
                "daily": result.daily_ledger,
                "positions": result.positions,
                "trades": result.trades,
            }
            results.append((inputs[0], oracle, engine))
    return results


def _difference(index, day, symbol, field, expected, actual):
    return (
        f"scenario {index}, date {day}, symbol {symbol}, field {field}: "
        f"oracle={expected!s}, engine={actual!s}"
    )


def _field_mismatches(index, oracle, engine):
    """Compare one oracle/engine pair field by field (BOOK section 9.2).

    Returns (compared, exact_mismatches, tolerance_mismatches,
    max_magnitude, first_mismatch).
    """
    compared = exact_mismatches = tolerance_mismatches = 0
    max_magnitude = ZERO
    first_mismatch = None
    for section, oracle_rows in oracle.items():
        for expected, actual in zip_longest(oracle_rows, engine[section]):
            if expected is None or actual is None:
                day = actual.date if expected is None else expected["date"]
                symbol = (
                    getattr(actual, "symbol", "(portfolio)")
                    if expected is None
                    else expected.get("symbol", "(portfolio)")
                )
                fields = [(f"{section} row", expected, actual)]
            else:
                day = expected["date"]
                symbol = expected.get("symbol", "(portfolio)")
                if section == "daily":
                    expected = {**expected, **_turnovers(expected)}
                fields = [
                    (field, value, getattr(actual, field)) for field, value in expected.items()
                ]
            for field, oracle_value, engine_value in fields:
                compared += 1
                if isinstance(oracle_value, Decimal) and isinstance(engine_value, Decimal):
                    if canonical_decimal_str(oracle_value) == canonical_decimal_str(engine_value):
                        continue
                    exact_mismatches += 1
                    magnitude = abs(oracle_value - engine_value)
                    max_magnitude = max(max_magnitude, magnitude)
                    if magnitude <= TOLERANCE:
                        continue
                else:
                    if type(oracle_value) is type(engine_value) and oracle_value == engine_value:
                        continue
                    exact_mismatches += 1

                tolerance_mismatches += 1
                if first_mismatch is None:
                    first_mismatch = _difference(
                        index, day, symbol, field, oracle_value, engine_value
                    )
    return compared, exact_mismatches, tolerance_mismatches, max_magnitude, first_mismatch


def test_seeded_field_comparison(scenario_results):
    compared = exact_mismatches = tolerance_mismatches = 0
    max_magnitude = ZERO
    first_mismatch = None
    with localcontext(prec=50):
        for index, (_, oracle, engine) in enumerate(scenario_results):
            c, e, t, m, first = _field_mismatches(index, oracle, engine)
            compared += c
            exact_mismatches += e
            tolerance_mismatches += t
            max_magnitude = max(max_magnitude, m)
            if first_mismatch is None:
                first_mismatch = first

    print(
        f"{len(scenario_results)} scenarios, {compared} field comparisons, "
        f"{exact_mismatches} exact mismatches, maximum exact-mismatch magnitude {max_magnitude}, "
        f"{tolerance_mismatches} tolerance mismatches"
    )
    assert tolerance_mismatches == 0, first_mismatch
    assert max_magnitude <= TOLERANCE


def _high_commission_scenario(rng):
    """Seeded scenarios at commission rates the base batch never samples.

    BOOK section 6.3 sets no commission ceiling; at >= 10000 bps the buy
    scale can reach exactly 0 (final review R1, blocker 1). Decisions are
    full rotations so sells fund buys and the zero-cash path is exercised.
    """
    symbols = [f"ASSET{index}" for index in range(rng.randint(2, 4))]
    last_close = {symbol: rng.randint(5000, 20000) for symbol in symbols}
    prices = []
    for _ in range(rng.randint(3, 8)):
        bars = {}
        for symbol in symbols:
            base = last_close[symbol]
            max_move = base * 8 // 100
            open_cents = base + rng.randint(-max_move, max_move)
            max_move = open_cents * 8 // 100
            close_cents = open_cents + rng.randint(-max_move, max_move)
            bars[symbol] = (_fixed_point(open_cents, 2), _fixed_point(close_cents, 2))
            last_close[symbol] = close_cents
        prices.append(bars)

    decisions = {}
    count = rng.randint(1, min(4, len(prices) - 1))
    for index in rng.sample(range(len(prices) - 1), count):
        places = rng.randint(2, 4)
        scale = 10**places
        budget = rng.choice((scale, scale, rng.randrange(scale)))
        cuts = sorted(rng.randint(0, budget) for _ in symbols[1:])
        cuts = [0, *cuts, budget]
        decisions[index] = {
            symbol: _fixed_point(end - start, places)
            for symbol, start, end in zip(symbols, cuts[:-1], cuts[1:], strict=True)
            if end > start
        }

    commission = rng.choice((0, 300, 5000, 9999, 10000, 10001, 15000, 20000, 30000))
    config = RunConfig(D(rng.randint(1000, 100000)), D(commission), D(rng.randint(0, 300)))
    return _inputs(prices, decisions, config)


def _trades_parity(index, oracle_trades, engine_trades):
    """Key-based trade comparison for residue-scale row flips.

    At extreme commission rates the two implementations' cash residues
    can land on opposite sides of zero (one clamps to exactly 0, the
    other keeps +4e-46), so a buy row with executed notional ~1e-47
    exists in one ledger only. That is rounding residue, not a semantic
    difference: matched rows are compared field by field, and a
    one-sided row is accepted only when its executed notional is at or
    below the 1e-30 tolerance. Trade keys must be unique per ledger
    (one row per date/side/symbol); a duplicate key would silently
    drop a row from the comparison. Returns (compared, exact,
    tolerance, max_magnitude, first_mismatch, residue_rows,
    max_residue_notional).
    """
    compared = exact_mismatches = tolerance_mismatches = 0
    max_magnitude = ZERO
    first_mismatch = None
    residue_rows = 0
    max_residue_notional = ZERO

    def key(row, is_oracle):
        if is_oracle:
            return (row["date"], row["side"], row["symbol"])
        return (row.date, row.side, row.symbol)

    oracle_by_key = {key(row, True): row for row in oracle_trades}
    engine_by_key = {key(row, False): row for row in engine_trades}
    assert len(oracle_by_key) == len(oracle_trades), (
        f"scenario {index}: duplicate oracle trade keys"
    )
    assert len(engine_by_key) == len(engine_trades), (
        f"scenario {index}: duplicate engine trade keys"
    )
    for trade_key in sorted(set(oracle_by_key) | set(engine_by_key), key=str):
        expected = oracle_by_key.get(trade_key)
        actual = engine_by_key.get(trade_key)
        if expected is None or actual is None:
            row = expected if actual is None else actual
            qty = row["executed_qty"] if actual is None else row.executed_qty
            price = row["execution_price"] if actual is None else row.execution_price
            compared += 1
            if abs(qty * price) <= TOLERANCE:
                residue_rows += 1
                max_residue_notional = max(max_residue_notional, abs(qty * price))
                continue
            tolerance_mismatches += 1
            if first_mismatch is None:
                first_mismatch = _difference(
                    index, trade_key[0], trade_key[2], "trades row", expected, actual
                )
            continue
        for field, oracle_value in expected.items():
            engine_value = getattr(actual, field)
            compared += 1
            if isinstance(oracle_value, Decimal) and isinstance(engine_value, Decimal):
                if canonical_decimal_str(oracle_value) == canonical_decimal_str(engine_value):
                    continue
                exact_mismatches += 1
                magnitude = abs(oracle_value - engine_value)
                max_magnitude = max(max_magnitude, magnitude)
                if magnitude <= TOLERANCE:
                    continue
            else:
                if type(oracle_value) is type(engine_value) and oracle_value == engine_value:
                    continue
                exact_mismatches += 1
            tolerance_mismatches += 1
            if first_mismatch is None:
                first_mismatch = _difference(
                    index, trade_key[0], trade_key[2], field, oracle_value, engine_value
                )
    return (
        compared,
        exact_mismatches,
        tolerance_mismatches,
        max_magnitude,
        first_mismatch,
        residue_rows,
        max_residue_notional,
    )


def test_high_commission_oracle_parity():
    compared = exact_mismatches = tolerance_mismatches = 0
    max_magnitude = ZERO
    first_mismatch = None
    fail_closed = 0
    zero_scale_days = 0
    residue_rows = 0
    max_residue_notional = ZERO
    scenarios = 0
    with localcontext(prec=50):
        for seed in (20261222, 20261223):
            rng = Random(seed)
            for index in range(60):
                inputs = _high_commission_scenario(rng)
                scenarios += 1
                try:
                    result = replay(*inputs)
                except InvariantError as error:
                    # Fail-closed parity: the oracle must reject the same
                    # input (sell commissions exceeding available cash).
                    assert "sell commissions exceed available cash" in str(error), (
                        f"seed {seed} scenario {index}: unexpected engine failure {error}"
                    )
                    with pytest.raises(ValueError, match="sell commissions exceed available cash"):
                        oracle_replay(*inputs)
                    fail_closed += 1
                    continue
                oracle = oracle_replay(*inputs)
                engine = {
                    "daily": result.daily_ledger,
                    "positions": result.positions,
                    "trades": result.trades,
                }
                assert all(trade.executed_qty != ZERO for trade in result.trades), (
                    f"seed {seed} scenario {index}: zero-quantity trade row emitted"
                )
                zero_scale_days += sum(
                    1 for row in result.daily_ledger if row.lambda_applied == ZERO
                )
                ledger_oracle = {"daily": oracle["daily"], "positions": oracle["positions"]}
                ledger_engine = {"daily": engine["daily"], "positions": engine["positions"]}
                c, e, t, m, first = _field_mismatches(index, ledger_oracle, ledger_engine)
                compared += c
                exact_mismatches += e
                tolerance_mismatches += t
                max_magnitude = max(max_magnitude, m)
                if first_mismatch is None:
                    first_mismatch = first
                c, e, t, m, first, residue, residue_notional = _trades_parity(
                    index, oracle["trades"], result.trades
                )
                compared += c
                exact_mismatches += e
                tolerance_mismatches += t
                max_magnitude = max(max_magnitude, m)
                residue_rows += residue
                max_residue_notional = max(max_residue_notional, residue_notional)
                if first_mismatch is None:
                    first_mismatch = first

    print(
        f"{scenarios} high-commission scenarios ({fail_closed} fail-closed parity, "
        f"{zero_scale_days} lambda==0 days, {residue_rows} residue trade rows, "
        f"max residue notional {max_residue_notional}), "
        f"{compared} field comparisons, {exact_mismatches} exact mismatches, "
        f"maximum exact-mismatch magnitude {max_magnitude}, "
        f"{tolerance_mismatches} tolerance mismatches"
    )
    assert max_residue_notional <= TOLERANCE
    assert tolerance_mismatches == 0, first_mismatch
    assert max_magnitude <= TOLERANCE
    # The batch must actually reach the buy_scale == 0 path it exists for.
    assert zero_scale_days > 0


def test_seeded_accounting_invariants(scenario_results):
    with localcontext(prec=50):
        for index, (calendar, oracle, engine) in enumerate(scenario_results):
            for name, daily, positions in (
                ("oracle", oracle["daily"], oracle["positions"]),
                (
                    "engine",
                    [vars(row) for row in engine["daily"]],
                    [vars(row) for row in engine["positions"]],
                ),
            ):
                close_values = defaultdict(list)
                for position in positions:
                    day, symbol = position["date"], position["symbol"]
                    shares = position["shares_close"]
                    assert shares >= ZERO, f"scenario {index}, {name}, {day}, {symbol}: {shares=}"
                    close_values[day].append(shares * calendar.bars[day, symbol].close)

                for row in daily:
                    day = row["date"]
                    location = f"scenario {index}, {name}, {day}"
                    cash = row["cash_close"]
                    assert cash >= ZERO, f"{location}: {cash=}"
                    expected_open = (
                        row["pretrade_equity"] - row["commission_total"] - row["slippage_total"]
                    )
                    post_trade = row["post_trade_equity"]
                    assert abs(post_trade - expected_open) <= TOLERANCE, (
                        f"{location}: {post_trade=}, {expected_open=}"
                    )
                    expected_close = cash + sum(close_values[day], ZERO)
                    # Exact share/cash arithmetic can carry balances past 50
                    # digits; recomputation may differ in last digits.
                    assert abs(row["equity_close"] - expected_close) <= TOLERANCE, (
                        f"{location}: equity_close={row['equity_close']}, {expected_close=}"
                    )


def test_restored_residue_sell_keeps_canonical_trade_order():
    # Final review R2 non-blocking 1: on a day with both a restored
    # residue sell (AAA) and a kept sell (BBB), the oracle appended the
    # restored sell at the end of its orders dict and emitted
    # [SELL BBB, SELL AAA] while the engine emits alphabetical
    # [SELL AAA, SELL BBB], breaking positional trade comparison. Both
    # ledgers must emit trades in canonical symbol order.
    prices = [{"AAA": ("1", "1"), "BBB": ("1", "1"), "CCC": ("1", "1")}] * 3
    decisions = {
        0: {"AAA": "0.5", "BBB": "0.5"},
        1: {"AAA": "0.4" + "9" * 44, "BBB": "0.4", "CCC": "0.1" + "0" * 43 + "1"},
    }
    calendar, schedule, config = _inputs(prices, decisions, RunConfig(D(100), ZERO, ZERO))
    result = replay(calendar, schedule, config)
    oracle = oracle_replay(calendar, schedule, config)

    engine_keys = [(t.date, t.side, t.symbol) for t in result.trades]
    oracle_keys = [(t["date"], t["side"], t["symbol"]) for t in oracle["trades"]]
    assert engine_keys == oracle_keys
    day3_sells = [symbol for _, side, symbol in engine_keys if side == "SELL"]
    assert day3_sells == ["AAA", "BBB"]
    for engine_trade, oracle_trade in zip(result.trades, oracle["trades"], strict=True):
        assert abs(engine_trade.executed_qty - oracle_trade["executed_qty"]) <= TOLERANCE
    assert result.daily_ledger[2].lambda_applied == ONE
    assert result.daily_ledger[2].cash_constraint is False
