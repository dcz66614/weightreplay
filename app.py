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
