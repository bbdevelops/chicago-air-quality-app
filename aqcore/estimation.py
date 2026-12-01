"""Fill neighborhoods that lack direct sensor readings using inverse-distance weighting (IDW).

Purpose: give every neighborhood polygon a map value, flagged as direct / estimated_idw / unavailable.
Inputs:  neighborhood metrics (metrics.build_neighborhood_metrics), the sensor snapshot
         (metrics.build_sensor_snapshot) and neighborhood centroids (precomputed, or derived from the GeoJSON).
Outputs: neighborhood metrics plus ``*_estimated``, ``*_map_value`` and ``coverage_source`` columns.
Used by: aqcore.selection (choropleth map, neighborhood detail and Coverage views).

Vectorized: one (neighborhoods x sensors) great-circle distance matrix, a stable per-row sort and masked
weighted averages, instead of a Python loop with a pandas sort per neighborhood. Semantics are unchanged
(tests/test_estimation_vectorized.py compares against the original loop in tests/reference_idw.py):
  * candidates = the k nearest sensors with coordinates, then only those within max_distance_km (if > 0);
  * per value column, sensors with a missing value are skipped (not replaced by the next-nearest);
  * a sensor at distance 0 wins outright; otherwise weights are 1 / distance**power (power <= 0 -> 1).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from aqcore.geo import haversine_matrix_km, neighborhood_centroids

# (sensor snapshot column, estimate column, map-value column)
_VALUE_COLUMNS = (
    ("pm25_mean", "pm25_mean_estimated", "pm25_map_value"),
    ("no2_mean", "no2_mean_estimated", "no2_map_value"),
    ("total_complaints", "complaints_estimated", "complaints_map_value"),
)


def _numeric_or_nan(frame: pd.DataFrame, col: str) -> pd.Series:
    if col in frame.columns:
        return pd.to_numeric(frame[col], errors="coerce")
    return pd.Series(np.nan, index=frame.index, dtype=float)


def _idw_rows(distances: np.ndarray, values: np.ndarray, usable: np.ndarray, power: float) -> np.ndarray:
    """Row-wise IDW over the candidate columns; NaN where a row has no usable value."""
    valid = usable & ~np.isnan(values)
    safe_power = power if power > 0 else 1.0
    zero = valid & (distances == 0)
    has_zero = zero.any(axis=1)
    rows = np.arange(distances.shape[0])
    first_zero_value = values[rows, zero.argmax(axis=1)] if distances.shape[1] else np.full(len(rows), np.nan)

    with np.errstate(divide="ignore", invalid="ignore"):
        weights = np.where(valid & ~zero, 1.0 / np.power(distances, safe_power), 0.0)
        weighted = np.where(valid & ~zero, weights * values, 0.0).sum(axis=1)
        total = weights.sum(axis=1)
        estimate = np.where(total > 0, weighted / total, np.nan)
    return np.where(has_zero, first_zero_value, estimate)


def enrich_neighborhood_metrics_with_estimates(
    neighborhood_metrics: pd.DataFrame,
    sensors: pd.DataFrame,
    neighborhoods_geojson: dict[str, Any] | None = None,
    *,
    k: int = 3,
    idw_power: float = 2.0,
    max_distance_km: float = 15.0,
    centroids: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """
    Enrich neighborhood metrics with IDW placeholders for uncovered neighborhoods.

    Direct period values are preserved. Placeholder values are only used when a
    direct period value is missing.
    """
    out = neighborhood_metrics.copy()

    pm25_direct = _numeric_or_nan(out, "pm25_mean_period")
    no2_direct = _numeric_or_nan(out, "no2_mean_period")
    complaints_direct = _numeric_or_nan(out, "complaints_period")

    out["pm25_mean_estimated"] = np.nan
    out["no2_mean_estimated"] = np.nan
    out["complaints_estimated"] = np.nan
    out["estimated_sensor_count"] = 0
    out["estimated_nearest_km"] = np.nan

    out["pm25_map_value"] = pm25_direct
    out["no2_map_value"] = no2_direct
    out["complaints_map_value"] = complaints_direct

    if centroids is None:
        centroids = neighborhood_centroids(neighborhoods_geojson or {})
    out = out.merge(centroids, on="neighborhood", how="left").reset_index(drop=True)

    needs_estimate = (
        out["pm25_map_value"].isna() | out["no2_map_value"].isna() | out["complaints_map_value"].isna()
    ) & out["centroid_lat"].notna() & out["centroid_lon"].notna()
    targets = np.flatnonzero(needs_estimate.to_numpy())

    has_coords = not sensors.empty and {"lat", "lon"}.issubset(sensors.columns)
    candidates = sensors.dropna(subset=["lat", "lon"]) if has_coords else sensors.iloc[0:0]

    if len(targets) and not candidates.empty:
        target_lat = pd.to_numeric(out.loc[targets, "centroid_lat"], errors="coerce").to_numpy(dtype=float)
        target_lon = pd.to_numeric(out.loc[targets, "centroid_lon"], errors="coerce").to_numpy(dtype=float)
        distances = haversine_matrix_km(
            target_lat, target_lon,
            candidates["lat"].to_numpy(dtype=float), candidates["lon"].to_numpy(dtype=float),
        )
        k_eff = min(max(k, 1), distances.shape[1])
        order = np.argsort(distances, axis=1, kind="stable")[:, :k_eff]
        nearest = np.take_along_axis(distances, order, axis=1)
        in_range = nearest <= max_distance_km if max_distance_km > 0 else np.ones_like(nearest, dtype=bool)

        found = in_range.sum(axis=1)
        has_nearby = found > 0
        rows = targets[has_nearby]

        out.loc[rows, "estimated_sensor_count"] = found[has_nearby].astype(int)
        out.loc[rows, "estimated_nearest_km"] = nearest[has_nearby, 0]

        for sensor_col, estimate_col, map_col in _VALUE_COLUMNS:
            if sensor_col in candidates.columns:
                column = pd.to_numeric(candidates[sensor_col], errors="coerce").to_numpy(dtype=float)
                values = column[order]
                estimates = _idw_rows(nearest, values, in_range, idw_power)
            else:
                estimates = np.full(len(targets), np.nan)
            out.loc[rows, estimate_col] = estimates[has_nearby]
            current = out.loc[rows, map_col]
            out.loc[rows, map_col] = current.where(current.notna(), estimates[has_nearby])

    has_direct = pm25_direct.notna() | no2_direct.notna() | complaints_direct.notna()
    has_estimate = (
        pd.to_numeric(out["pm25_mean_estimated"], errors="coerce").notna()
        | pd.to_numeric(out["no2_mean_estimated"], errors="coerce").notna()
        | pd.to_numeric(out["complaints_estimated"], errors="coerce").notna()
    )

    out["coverage_source"] = np.where(
        has_direct,
        "direct",
        np.where(has_estimate, "estimated_idw", "unavailable"),
    )

    return out
