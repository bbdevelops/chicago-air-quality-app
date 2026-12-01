"""Registries: the single place that defines map metrics, map layers, pollutants and display labels.

Purpose: adding a metric/layer means adding ONE entry here (plus its column in aqcore.selection);
         chips, legend, hover cards, URL parsing and the Coverage tables all read from these.
Inputs:  none (plain constants).
Outputs: METRICS, LAYERS, MAP_MODES, POLLUTANTS, COLUMN_LABELS, COVERAGE_SOURCE_LABELS, map defaults.
Used by: aqcore.state (URL validation) and every dash_app module that shows a metric or layer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ScaleKind = Literal["aqi", "sequential", "count"]


@dataclass(frozen=True)
class Metric:
    id: str  # URL slug, stable across releases
    label: str  # full name (settings, legend title, tooltips)
    short_label: str  # chip text, fits on a phone
    unit: str
    choropleth_col: str  # column in Selection.map_metrics
    heatmap_col: str  # column in Selection.sensors
    scale_kind: ScaleKind
    value_format: str  # Python format spec for the value, e.g. ".1f"
    description: str


METRICS: dict[str, Metric] = {
    m.id: m
    for m in (
        Metric(
            "aqi", "Air Quality Index (PM2.5)", "AQI", "", "pm25_aqi_map_value", "pm25_aqi", "aqi", ".0f",
            "EPA AQI from average PM2.5 (2024 breakpoints). Colors follow the official AQI categories.",
        ),
        Metric(
            "pm25", "PM2.5 average", "PM2.5", "µg/m³", "pm25_map_value", "pm25_mean", "sequential", ".1f",
            "Mean fine-particle concentration over the selected window.",
        ),
        Metric(
            "no2", "NO2 average", "NO2", "ppb", "no2_map_value", "no2_mean", "sequential", ".1f",
            "Mean nitrogen-dioxide concentration over the selected window.",
        ),
        Metric(
            "complaints", "311 air complaints", "Complaints", "", "complaints_map_value", "total_complaints",
            "count", ".0f",
            "311 air-pollution complaints in the selected window.",
        ),
        Metric(
            "coverage", "Sensor coverage (all-time)", "Coverage", "sensors", "sensor_count", "active_days",
            "count", ".0f",
            "Number of Open Air sensors located in each neighborhood (all time).",
        ),
    )
}
DEFAULT_METRIC = "aqi"


@dataclass(frozen=True)
class Layer:
    id: str
    label: str
    default_on: bool
    description: str


LAYERS: dict[str, Layer] = {
    layer.id: layer
    for layer in (
        Layer("sensors", "Sensors", True, "Open Air sensors; marker size = complaints in the window."),
        Layer("complaints", "Complaint locations", False, "Geocoded 311 complaints in the window."),
    )
}
DEFAULT_LAYERS: tuple[str, ...] = tuple(layer.id for layer in LAYERS.values() if layer.default_on)

MAP_MODES: dict[str, str] = {"choropleth": "Neighborhoods", "heatmap": "Heatmap"}
DEFAULT_MAP_MODE = "choropleth"


@dataclass(frozen=True)
class Pollutant:
    id: str
    column: str
    label: str
    unit: str


POLLUTANTS: dict[str, Pollutant] = {
    "pm25": Pollutant("pm25", "pm25_mean", "PM2.5", "µg/m³"),
    "no2": Pollutant("no2", "no2_mean", "NO2", "ppb"),
}
DEFAULT_POLLUTANT = "pm25"

# Calendar heatmap can also show complaints.
CALENDAR_METRICS: dict[str, tuple[str, str]] = {
    "pm25": ("pm25_mean", "PM2.5 avg. (µg/m³)"),
    "no2": ("no2_mean", "NO2 avg. (ppb)"),
    "complaints": ("complaint_count", "Complaints"),
}
CHART_STYLES: dict[str, str] = {"line": "Line", "area": "Area"}

COVERAGE_SOURCE_LABELS: dict[str, str] = {
    "direct": "Direct sensor reading",
    "estimated_idw": "Estimated from nearby sensors",
    "unavailable": "No nearby sensor",
}

# Human-readable labels for NEIGHBORHOOD-level columns (detail card + Coverage tables).
COLUMN_LABELS: dict[str, str] = {
    "neighborhood": "Neighborhood",
    "neighborhood_secondary": "Neighborhood alias",
    "coverage_source": "Coverage source",
    "sensor_count": "Sensors in neighborhood",
    "pm25_aqi_map_value": "Air Quality Index (PM2.5)",
    "pm25_map_value": "PM2.5 average (µg/m³)",
    "pm25_mean_period": "PM2.5 direct value (µg/m³)",
    "pm25_mean_estimated": "PM2.5 IDW estimate (µg/m³)",
    "no2_map_value": "NO2 average (ppb)",
    "no2_mean_period": "NO2 direct value (ppb)",
    "no2_mean_estimated": "NO2 IDW estimate (ppb)",
    "complaints_map_value": "Complaints (period)",
    "complaints_period": "Complaints direct value",
    "complaints_estimated": "Complaints IDW estimate",
    "estimated_sensor_count": "Sensors used for estimate",
    "estimated_nearest_km": "Nearest sensor distance (km)",
}

# Labels for SENSOR-snapshot columns (heatmap/sensor hover).
SENSOR_LABELS: dict[str, str] = {
    "sensor_name": "Sensor",
    "neighborhood": "Neighborhood",
    "pm25_mean": "PM2.5 average (µg/m³)",
    "no2_mean": "NO2 average (ppb)",
    "total_complaints": "Complaints (period)",
    "active_days": "Active sensor days",
    "pm25_aqi": "Air Quality Index (PM2.5)",
}

# Detail-card / Coverage column order (all 14 fields the old choropleth hover showed, plus AQI).
DETAIL_COLUMNS: tuple[str, ...] = (
    "neighborhood_secondary",
    "coverage_source",
    "sensor_count",
    "pm25_aqi_map_value",
    "pm25_map_value",
    "pm25_mean_period",
    "pm25_mean_estimated",
    "no2_map_value",
    "no2_mean_period",
    "no2_mean_estimated",
    "complaints_map_value",
    "complaints_period",
    "complaints_estimated",
    "estimated_sensor_count",
    "estimated_nearest_km",
)

CHICAGO_CENTER = {"lat": 41.8381, "lon": -87.6798}
CHICAGO_ZOOM = 9.4

# IDW estimator bounds (settings sliders and URL validation share them).
IDW_K_RANGE = (1, 8)
IDW_POWER_RANGE = (1.0, 4.0)
IDW_MAX_KM_RANGE = (2, 40)
IDW_DEFAULTS = {"k": 3, "power": 2.0, "max_km": 15}
SPIKE_PCT_RANGE = (60, 95)
DEFAULT_SPIKE_PCT = 80
