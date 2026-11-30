"""ViewState URL round-trips and validation; date-window rules."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from aqcore.state import ViewState
from aqcore.windows import (
    clamp_window,
    context_window,
    latest_complete_day,
    matching_preset,
    preset_window,
    prior_window,
)

BOUNDS = (date(2025, 8, 31), date(2026, 8, 18))
HOODS = ["Loop", "Little Italy, UIC", "Sheffield & DePaul", "Hyde Park"]


# ── ViewState ───────────────────────────────────────────────────────────────
def test_default_state_encodes_to_an_empty_query() -> None:
    assert ViewState().to_query() == ""
    assert ViewState.from_query("") == ViewState()


def test_round_trip_through_the_url_keeps_every_value() -> None:
    state = ViewState(
        start=date(2026, 6, 1), end=date(2026, 6, 30),
        neighborhoods=("Little Italy, UIC", "Sheffield & DePaul"),
        metric="no2", mode="heatmap", layers=("complaints",),
        pollutant="no2", chart_style="area", calendar_metric="complaints", calendar_month="2026-06",
        spike_pct=90, idw_k=5, idw_power=3.5, idw_max_km=25,
        appearance="light", vision="cvd", map_zoom=11.25, map_lat=41.88, map_lon=-87.63,
    )
    query = state.to_query()
    assert "Little+Italy%2C+UIC" in query  # commas inside names survive
    assert ViewState.from_query(query, valid_neighborhoods=HOODS, data_bounds=BOUNDS) == state


def test_all_layers_off_round_trips() -> None:
    state = ViewState(layers=())
    assert ViewState.from_query(state.to_query()).layers == ()


def test_invalid_values_fall_back_to_defaults() -> None:
    state = ViewState.from_query(
        "m=bogus&mode=3d&l=sensors,lasers&p=co2&sp=200&k=99&pw=abc&km=-1&theme=neon&vision=x&s=not-a-date&e=2026-01-01"
        "&n=Atlantis&n=Loop&z=99",
        valid_neighborhoods=HOODS,
        data_bounds=BOUNDS,
    )
    default = ViewState()
    assert (state.metric, state.mode, state.pollutant) == (default.metric, default.mode, default.pollutant)
    assert state.layers == ("sensors",)
    assert (state.spike_pct, state.idw_k, state.idw_power, state.idw_max_km) == (
        default.spike_pct, default.idw_k, default.idw_power, default.idw_max_km,
    )
    assert state.appearance is None and state.vision is None and state.map_zoom is None
    assert state.start is None and state.end is None  # half a window is dropped
    assert state.neighborhoods == ("Loop",)


def test_windows_are_clamped_to_the_data_and_reordered() -> None:
    state = ViewState.from_query("s=2027-01-01&e=2024-01-01", data_bounds=BOUNDS)
    assert (state.start, state.end) == BOUNDS


def test_share_links_carry_explicit_dates() -> None:
    query = ViewState().to_query(resolved_window=(date(2026, 8, 18), date(2026, 8, 18)), explicit_dates=True)
    assert query == "s=2026-08-18&e=2026-08-18"


def test_store_dict_round_trip() -> None:
    state = ViewState(start=date(2026, 1, 1), end=date(2026, 1, 9), neighborhoods=("Loop",), layers=())
    assert ViewState.from_dict(state.to_dict()) == state
    assert ViewState.from_dict(None) == ViewState()


def test_with_changes_validates() -> None:
    assert ViewState().with_changes(metric="pm25", idw_k=0).metric == "pm25"
    assert ViewState().with_changes(idw_k=0).idw_k == ViewState().idw_k


# ── Windows ─────────────────────────────────────────────────────────────────
def test_prior_window_has_equal_length_and_ends_the_day_before() -> None:
    assert prior_window(date(2026, 8, 18), date(2026, 8, 18)) == (date(2026, 8, 17), date(2026, 8, 17))
    assert prior_window(date(2026, 8, 1), date(2026, 8, 10)) == (date(2026, 7, 22), date(2026, 7, 31))


@pytest.mark.parametrize(
    ("start", "end", "expected_start"),
    [
        (date(2026, 8, 18), date(2026, 8, 18), date(2026, 5, 21)),  # 1 day -> 90 days
        (date(2026, 8, 5), date(2026, 8, 18), date(2026, 5, 21)),  # 14 days -> still 90 (no jump)
        (date(2026, 1, 1), date(2026, 8, 18), date(2026, 1, 1)),  # long selection kept
        (date(2025, 9, 1), date(2025, 9, 2), date(2025, 8, 31)),  # clipped to the data start
    ],
)
def test_context_window(start, end, expected_start) -> None:
    assert context_window(start, end, BOUNDS[0]) == (expected_start, end)


def test_context_window_has_no_discontinuity_around_two_weeks() -> None:
    end = date(2026, 8, 18)
    starts = [context_window(date(2026, 8, 18 - n), end, BOUNDS[0])[0] for n in range(10, 17)]
    assert len(set(starts)) == 1


def test_clamp_window() -> None:
    assert clamp_window(date(2026, 9, 1), date(2025, 1, 1), *BOUNDS) == BOUNDS


def test_presets() -> None:
    kwargs = {"data_start": BOUNDS[0], "data_end": BOUNDS[1], "latest_complete": date(2026, 8, 17)}
    assert preset_window("latest", **kwargs) == (date(2026, 8, 17), date(2026, 8, 17))
    assert preset_window("7d", **kwargs) == (date(2026, 8, 11), date(2026, 8, 17))
    assert preset_window("all", **kwargs) == BOUNDS
    assert preset_window("bogus", **kwargs) == preset_window("latest", **kwargs)
    assert matching_preset(date(2026, 8, 11), date(2026, 8, 17), **kwargs) == "7d"
    assert matching_preset(date(2026, 8, 12), date(2026, 8, 17), **kwargs) is None


def _merged_with_counts(counts: list[int]) -> pd.DataFrame:
    rows = []
    for offset, n in enumerate(counts):
        day = pd.Timestamp("2026-01-01") + pd.Timedelta(days=offset)
        rows += [{"date": day, "sensor_name": f"S{i}"} for i in range(n)]
    return pd.DataFrame(rows)


def test_latest_complete_day_skips_a_partial_final_day() -> None:
    merged = _merged_with_counts([10] * 30 + [3])
    assert latest_complete_day(merged) == date(2026, 1, 30)


def test_latest_complete_day_uses_the_last_day_when_complete() -> None:
    merged = _merged_with_counts([10] * 30 + [9])
    assert latest_complete_day(merged) == date(2026, 1, 31)
    assert latest_complete_day(pd.DataFrame(columns=["date", "sensor_name"])) is None
