"""Date-window rules: the default day, presets, the prior comparison window and the analysis context window.

Purpose: one tested home for every "which days are we looking at?" decision.
Inputs:  python ``date`` objects and the merged sensor-day frame (for data bounds / completeness).
Outputs: (start, end) date tuples and the latest complete data day.
Used by: aqcore.selection, aqcore.state (URL defaults/validation) and dash_app (date filter, Trends, Lead-Lag).

Rules
-----
* Latest complete day: the newest date whose active-sensor count is at least ``min_fraction`` of the
  median daily count over the trailing ``trailing_days`` data days; otherwise step back a day. A
  single day makes the headline a true 24-hour AQI (AQI is defined on 24-hour means).
* Prior window: the equally long window immediately before the selection (KPI deltas).
* Context window (Trends, Lead-Lag): ``[max(data_start, min(start, end - 89 days)), end]`` - short
  selections get 90 days of history, longer selections are used as-is; never a jump at a threshold.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

CONTEXT_MIN_DAYS = 90
# Lead-Lag: lags with fewer usable day-pairs than this are greyed out as unreliable.
MIN_LAG_PAIRS = 30

# Date presets offered in the header: id -> (label, number of days or None for "everything").
PRESETS: dict[str, tuple[str, int | None]] = {
    "latest": ("Latest day", 1),
    "7d": ("7D", 7),
    "30d": ("30D", 30),
    "90d": ("90D", 90),
    "all": ("All", None),
}
DEFAULT_PRESET = "latest"


def _as_date(value: date | pd.Timestamp) -> date:
    return value.date() if isinstance(value, pd.Timestamp) else value


def data_bounds(merged: pd.DataFrame) -> tuple[date, date] | None:
    """(first, last) date in the merged table, or None when it is empty."""
    if merged.empty:
        return None
    return _as_date(merged["date"].min()), _as_date(merged["date"].max())


def latest_complete_day(
    merged: pd.DataFrame, *, min_fraction: float = 0.5, trailing_days: int = 30
) -> date | None:
    """Newest date with at least ``min_fraction`` of the typical number of reporting sensors."""
    if merged.empty:
        return None
    daily = merged.groupby("date", observed=True)["sensor_name"].nunique().sort_index()
    if daily.empty:
        return None
    typical = float(daily.tail(trailing_days).median())
    threshold = min_fraction * typical
    complete = daily[daily >= threshold]
    chosen = complete.index.max() if not complete.empty else daily.index.max()
    return _as_date(chosen)


def window_length_days(start: date, end: date) -> int:
    """Inclusive number of days in [start, end]."""
    return (end - start).days + 1


def prior_window(start: date, end: date) -> tuple[date, date]:
    """The equally long window ending the day before ``start``."""
    length = window_length_days(start, end)
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=max(length - 1, 0))
    return prev_start, prev_end


def context_window(start: date, end: date, data_start: date, min_days: int = CONTEXT_MIN_DAYS) -> tuple[date, date]:
    """At least ``min_days`` ending at ``end`` (clipped to the data), or the whole selection if longer."""
    floor = end - timedelta(days=min_days - 1)
    return max(data_start, min(start, floor)), end


def clamp_window(start: date, end: date, data_start: date, data_end: date) -> tuple[date, date]:
    """Clip a window to the data bounds and make sure start <= end."""
    if start > end:
        start, end = end, start
    start = min(max(start, data_start), data_end)
    end = min(max(end, data_start), data_end)
    return start, end


def preset_window(preset: str, *, data_start: date, data_end: date, latest_complete: date) -> tuple[date, date]:
    """Resolve a preset id (see PRESETS) to a concrete window; unknown ids fall back to the default."""
    _label, days = PRESETS.get(preset, PRESETS[DEFAULT_PRESET])
    if days is None:
        return data_start, data_end
    end = latest_complete
    start = max(data_start, end - timedelta(days=days - 1))
    return start, end


def matching_preset(
    start: date, end: date, *, data_start: date, data_end: date, latest_complete: date
) -> str | None:
    """The preset id that produces exactly this window, if any (drives the highlighted chip)."""
    for preset_id in PRESETS:
        if preset_window(preset_id, data_start=data_start, data_end=data_end, latest_complete=latest_complete) == (
            start,
            end,
        ):
            return preset_id
    return None
