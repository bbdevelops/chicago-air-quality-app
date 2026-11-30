"""Compute everything the dashboard shows for one selection (window + neighborhoods + IDW settings).

Purpose: the data half of the former Streamlit ``main()`` (filters, aggregates, IDW, AQI, KPIs) as one pure,
         framework-free function, plus the longer "context" series used by Trends and Lead-Lag.
Inputs:  ``PipelineData`` and a hashable ``SelectionParams``.
Outputs: ``Selection`` (frozen; small frames only - never the filtered raw rows, so caching stays cheap).
Used by: dash_app.data (wrapped in an LRU cache) and the tests.

Treat every frame in a ``Selection`` as read-only: results are cached and shared between requests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from aqcore.estimation import enrich_neighborhood_metrics_with_estimates
from aqcore.kpis import KpiSummary, compute_kpis
from aqcore.loading import PipelineData
from aqcore.metrics import (
    build_city_daily_metrics,
    build_neighborhood_metrics,
    build_sensor_snapshot,
    fill_daily_calendar,
    filter_by_date_range,
)
from aqcore.registry import IDW_DEFAULTS
from aqcore.windows import context_window, prior_window
from aqi import add_aqi_columns, pm25_to_aqi


@dataclass(frozen=True)
class SelectionParams:
    """Hashable cache key: the data-affecting part of the view state."""

    start: date
    end: date
    neighborhoods: tuple[str, ...] = ()
    idw_k: int = IDW_DEFAULTS["k"]
    idw_power: float = IDW_DEFAULTS["power"]
    idw_max_km: float = IDW_DEFAULTS["max_km"]

    def __post_init__(self) -> None:
        # Order-insensitive neighborhoods and normalized numeric types -> equal params hash equally.
        object.__setattr__(self, "neighborhoods", tuple(sorted(set(self.neighborhoods))))
        object.__setattr__(self, "idw_k", int(self.idw_k))
        object.__setattr__(self, "idw_power", float(self.idw_power))
        object.__setattr__(self, "idw_max_km", float(self.idw_max_km))


@dataclass(frozen=True)
class Selection:
    params: SelectionParams
    map_metrics: pd.DataFrame  # one row per neighborhood: direct / IDW values, coverage, AQI
    sensors: pd.DataFrame  # one row per sensor in the window, with pm25_aqi / aqi_category
    complaint_points: pd.DataFrame  # geocoded complaints in the window
    city_daily: pd.DataFrame  # one row per calendar day in the window (gaps kept as NaN)
    kpis: KpiSummary
    row_count: int  # sensor-day rows in the window (0 -> "no data" states)
    prior_window: tuple[date, date] = field(default=(date.min, date.min))


def _ts(value: date) -> pd.Timestamp:
    return pd.Timestamp(value)


def compute_selection(data: PipelineData, params: SelectionParams) -> Selection:
    """Filter, aggregate, IDW-fill and summarize one selection."""
    start, end = _ts(params.start), _ts(params.end)
    hoods = list(params.neighborhoods) or None

    filtered = filter_by_date_range(df=data.merged, start_date=start, end_date=end, neighborhoods=hoods)
    complaint_points = filter_by_date_range(
        df=data.complaints, start_date=start, end_date=end, neighborhoods=hoods
    ).dropna(subset=["latitude", "longitude"])

    base_map_metrics = build_neighborhood_metrics(data.summary, filtered)
    if hoods:
        base_map_metrics = base_map_metrics[base_map_metrics["neighborhood"].isin(hoods)].copy()

    city_daily = fill_daily_calendar(build_city_daily_metrics(filtered), params.start, params.end)

    sensors = add_aqi_columns(build_sensor_snapshot(filtered), pm25_col="pm25_mean")
    map_metrics = enrich_neighborhood_metrics_with_estimates(
        neighborhood_metrics=base_map_metrics,
        sensors=sensors,
        neighborhoods_geojson=data.neighborhoods_geojson,
        k=params.idw_k,
        idw_power=params.idw_power,
        max_distance_km=params.idw_max_km,
        centroids=data.neighborhood_centroids,
    )
    # Neighborhood-level AQI derived from the (direct or estimated) PM2.5 value.
    map_metrics["pm25_aqi_map_value"] = map_metrics["pm25_map_value"].map(pm25_to_aqi)

    prev_start, prev_end = prior_window(params.start, params.end)
    previous_filtered = filter_by_date_range(
        df=data.merged, start_date=_ts(prev_start), end_date=_ts(prev_end), neighborhoods=hoods
    )

    return Selection(
        params=params,
        map_metrics=map_metrics,
        sensors=sensors,
        complaint_points=complaint_points,
        city_daily=city_daily,
        kpis=compute_kpis(filtered, previous_filtered),
        row_count=len(filtered),
        prior_window=(prev_start, prev_end),
    )


@dataclass(frozen=True)
class ContextSeries:
    """City-daily series over the analysis context window (Trends, Lead-Lag)."""

    start: date
    end: date
    city_daily: pd.DataFrame
    extended: bool  # True when the context is longer than the user's selection


def compute_context_daily(
    data: PipelineData,
    start: date,
    end: date,
    neighborhoods: tuple[str, ...] = (),
) -> ContextSeries:
    """City-daily series over ``context_window(start, end)`` (at least 90 days, or the whole selection)."""
    if data.merged.empty:
        return ContextSeries(start, end, build_city_daily_metrics(data.merged), False)
    data_start = data.merged["date"].min().date()
    ctx_start, ctx_end = context_window(start, end, data_start)
    filtered = filter_by_date_range(
        df=data.merged,
        start_date=_ts(ctx_start),
        end_date=_ts(ctx_end),
        neighborhoods=list(neighborhoods) or None,
    )
    daily = fill_daily_calendar(build_city_daily_metrics(filtered), ctx_start, ctx_end)
    return ContextSeries(ctx_start, ctx_end, daily, extended=ctx_start < start)
