"""compute_selection must reproduce the golden snapshots recorded from the original Streamlit logic."""

from __future__ import annotations

import json
import math
from datetime import date

import pandas as pd
import pytest

from aqcore.selection import SelectionParams, compute_context_daily, compute_selection
from tests.golden.cases import CASES, FRAMES, golden_path, serialize


def _frame(split: dict) -> pd.DataFrame:
    return pd.DataFrame(split["data"], columns=split["columns"])


def _assert_matches_golden(actual: dict, expected: dict) -> None:
    for key in ("row_count", "prior_window"):
        assert actual[key] == expected[key], key
    for key, exp in expected["kpis"].items():
        act = actual["kpis"][key]
        if isinstance(exp, float) and math.isnan(exp):
            assert isinstance(act, float) and math.isnan(act), key
        else:
            assert act == pytest.approx(exp, rel=1e-9), key
    for name in FRAMES:
        exp_df, act_df = _frame(expected[name]), _frame(actual[name])
        assert list(act_df.columns) == list(exp_df.columns), name
        pd.testing.assert_frame_equal(
            act_df.reset_index(drop=True), exp_df.reset_index(drop=True), check_dtype=False, rtol=1e-9, obj=name
        )


@pytest.mark.parametrize("case", sorted(CASES))
def test_compute_selection_matches_golden(synthetic_data, case) -> None:
    expected = json.loads(golden_path(case).read_text())
    actual = json.loads(json.dumps(serialize(compute_selection(synthetic_data, CASES[case]))))
    _assert_matches_golden(actual, expected)


@pytest.mark.parametrize("case", sorted(CASES))
def test_compute_selection_matches_golden_with_categorical_dtypes(synthetic_data_categorical, case) -> None:
    expected = json.loads(golden_path(case).read_text())
    actual = json.loads(json.dumps(serialize(compute_selection(synthetic_data_categorical, CASES[case]))))
    _assert_matches_golden(actual, expected)


def test_selection_params_are_order_insensitive_and_hashable() -> None:
    a = SelectionParams(date(2026, 1, 1), date(2026, 1, 2), neighborhoods=("B", "A", "A"), idw_max_km=15)
    b = SelectionParams(date(2026, 1, 1), date(2026, 1, 2), neighborhoods=("A", "B"), idw_max_km=15.0)
    assert a == b and hash(a) == hash(b)
    assert a.neighborhoods == ("A", "B")


def test_compute_selection_does_not_mutate_inputs(synthetic_data) -> None:
    before = synthetic_data.merged.copy()
    compute_selection(synthetic_data, CASES["full_window"])
    pd.testing.assert_frame_equal(synthetic_data.merged, before)


def test_context_daily_extends_short_windows_to_90_days_clipped_to_data(synthetic_data) -> None:
    ctx = compute_context_daily(synthetic_data, date(2026, 2, 14), date(2026, 2, 14))
    # The data only starts 2026-01-01, so the 90-day context is clipped there.
    assert (ctx.start, ctx.end) == (date(2026, 1, 1), date(2026, 2, 14))
    assert ctx.extended is True
    assert len(ctx.city_daily) == 45


def test_context_daily_uses_long_selections_as_is(synthetic_data) -> None:
    ctx = compute_context_daily(synthetic_data, date(2026, 1, 1), date(2026, 2, 14))
    assert (ctx.start, ctx.end, ctx.extended) == (date(2026, 1, 1), date(2026, 2, 14), False)
