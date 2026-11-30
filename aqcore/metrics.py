"""Filtering and aggregation of the merged sensor-day table into the views the dashboard shows.

Purpose: turn pipeline frames into city-daily, per-sensor and per-neighborhood metrics.
Inputs:  frames from ``loading.PipelineData`` (merged sensor-days, neighborhood summary).
Outputs: small DataFrames ready to plot; every function returns a new frame.
Used by: aqcore.selection and estimation.py (consumes the sensor snapshot and neighborhood metrics).

The loader stores ``sensor_name``/``neighborhood`` as categoricals, so every group-by passes
``observed=True`` (otherwise pandas builds the full Cartesian product of category levels) and the
outputs turn categorical keys back into plain object columns, so callers can ``fillna("...")`` freely.
"""

from __future__ import annotations

from datetime import date

import pandas as pd


def _plain_keys(frame: pd.DataFrame) -> pd.DataFrame:
    """Convert categorical columns to object dtype (NaN stays NaN)."""
    for col in frame.columns:
        if isinstance(frame[col].dtype, pd.CategoricalDtype):
            frame[col] = frame[col].astype(object)
    return frame


def filter_by_date_range(
    df: pd.DataFrame,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
    neighborhoods: list[str] | tuple[str, ...] | None = None,
    date_col: str = "date",
) -> pd.DataFrame:
    """Filter dataframe by date range and optional neighborhood list."""
    filtered = df[(df[date_col] >= start_date) & (df[date_col] <= end_date)]
    if neighborhoods:
        filtered = filtered[filtered["neighborhood"].isin(list(neighborhoods))]
    return filtered.copy()


def build_city_daily_metrics(merged: pd.DataFrame) -> pd.DataFrame:
    """Aggregate sensor-level rows to city-level daily metrics."""
    if merged.empty:
        return pd.DataFrame(
            columns=["date", "pm25_mean", "no2_mean", "complaint_count", "spike_sensor_days"]
        )

    city = (
        merged.groupby("date", as_index=False, observed=True)
        .agg(
            pm25_mean=("pm25_mean", "mean"),
            no2_mean=("no2_mean", "mean"),
            complaint_count=("complaint_count", "sum"),
            spike_sensor_days=("pm25_spike", "sum"),
        )
        .sort_values("date")
    )
    return city


def fill_daily_calendar(city_daily: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Reindex a city-daily frame to every calendar day in [start, end].

    Days without sensor rows keep NaN pollutant values (visible gaps in charts) but count as zero
    complaints / spike sensor-days. An empty input stays empty.
    """
    if city_daily.empty:
        return city_daily.copy()
    full_dates = pd.date_range(start=pd.Timestamp(start), end=pd.Timestamp(end), freq="D")
    out = city_daily.set_index("date").reindex(full_dates).rename_axis("date").reset_index()
    out["complaint_count"] = out["complaint_count"].fillna(0)
    out["spike_sensor_days"] = out["spike_sensor_days"].fillna(0)
    return out


def build_sensor_snapshot(merged: pd.DataFrame) -> pd.DataFrame:
    """Build one row per sensor for map marker overlays."""
    if merged.empty:
        return pd.DataFrame(
            columns=[
                "sensor_name", "lat", "lon", "neighborhood",
                "pm25_mean", "no2_mean", "total_complaints", "active_days",
            ]
        )

    snapshot = (
        merged.groupby(["sensor_name", "lat", "lon", "neighborhood"], as_index=False, observed=True)
        .agg(
            pm25_mean=("pm25_mean", "mean"),
            no2_mean=("no2_mean", "mean"),
            total_complaints=("complaint_count", "sum"),
            active_days=("date", "nunique"),
        )
    )
    return _plain_keys(snapshot)


def build_neighborhood_metrics(summary: pd.DataFrame, merged: pd.DataFrame) -> pd.DataFrame:
    """
    Build date-filtered neighborhood metrics while preserving all neighborhoods.

    This avoids empty buckets by ensuring every neighborhood
    remains present, even when there is no sensor coverage in the selected range.
    """
    base_cols = [
        "neighborhood", "neighborhood_secondary", "sensor_count",
        "reading_days", "has_sensor_coverage", "total_complaints",
    ]
    available_base = [c for c in base_cols if c in summary.columns]
    base = summary[available_base].drop_duplicates(subset=["neighborhood"])

    if merged.empty:
        out = base.copy()
        for col in ["pm25_mean_period", "no2_mean_period", "complaints_period", "active_sensors_period"]:
            out[col] = pd.NA
        return out

    period = _plain_keys(
        merged.groupby("neighborhood", as_index=False, observed=True)
        .agg(
            pm25_mean_period=("pm25_mean", "mean"),
            no2_mean_period=("no2_mean", "mean"),
            complaints_period=("complaint_count", "sum"),
            active_sensors_period=("sensor_name", "nunique"),
        )
    )

    out = base.merge(period, on="neighborhood", how="left")
    return out
