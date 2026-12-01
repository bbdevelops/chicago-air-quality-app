"""Headline numbers: the AQI card and the four KPI cards (current window vs the prior window).

Purpose: compute the summary once, framework-free, so every UI shows identical numbers.
Inputs:  date-filtered merged sensor-day frames for the current and the prior window.
Outputs: ``KpiSummary`` (frozen) plus small formatting helpers.
Used by: aqcore.selection and dash_app.panel.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from aqi import aqi_category, aqi_health_message, pm25_to_aqi


def _safe_metric(df_sub: pd.DataFrame, col: str, agg: str, fill_val: float | int) -> float | int:
    if df_sub.empty:
        return fill_val
    val = getattr(df_sub[col], agg)()
    return float(val) if isinstance(fill_val, float) else int(val)


def format_delta(current: float | int, previous: float | int, decimals: int = 2) -> str | None:
    """Signed change vs the prior window, e.g. '+1.25 vs prior period'; None if no prior value."""
    if previous is None or pd.isna(previous) or current is None or pd.isna(current):
        return None
    change = float(current) - float(previous)
    return f"{change:+.{decimals}f} vs prior period"


def format_count_delta(current: int, previous: int) -> str:
    return f"{current - previous:+,} vs prior period"


@dataclass(frozen=True)
class KpiSummary:
    pm25: float
    pm25_prev: float
    no2: float
    no2_prev: float
    complaints: int
    complaints_prev: int
    sensors: int
    sensors_prev: int

    @property
    def aqi(self) -> float:
        """Selection-average PM2.5 expressed as EPA AQI (NaN when there is no reading)."""
        return pm25_to_aqi(self.pm25) if not math.isnan(self.pm25) else float("nan")

    @property
    def aqi_label(self) -> str:
        return aqi_category(self.aqi)[0]

    @property
    def aqi_message(self) -> str:
        return aqi_health_message(self.aqi)

    @property
    def aqi_text(self) -> str:
        return f"{self.aqi:.0f}" if not math.isnan(self.aqi) else "n/a"

    def aqi_color(self, colors: tuple[str, ...] | list[str] | None = None) -> str:
        """Category color in the given palette (EPA by default)."""
        return aqi_category(self.aqi, colors)[1]


def compute_kpis(filtered: pd.DataFrame, previous_filtered: pd.DataFrame) -> KpiSummary:
    return KpiSummary(
        pm25=_safe_metric(filtered, "pm25_mean", "mean", float("nan")),
        pm25_prev=_safe_metric(previous_filtered, "pm25_mean", "mean", float("nan")),
        no2=_safe_metric(filtered, "no2_mean", "mean", float("nan")),
        no2_prev=_safe_metric(previous_filtered, "no2_mean", "mean", float("nan")),
        complaints=_safe_metric(filtered, "complaint_count", "sum", 0),
        complaints_prev=_safe_metric(previous_filtered, "complaint_count", "sum", 0),
        sensors=_safe_metric(filtered, "sensor_name", "nunique", 0),
        sensors_prev=_safe_metric(previous_filtered, "sensor_name", "nunique", 0),
    )
