"""The vectorized IDW in aqcore.estimation must match the original per-neighborhood loop."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from aqcore.estimation import enrich_neighborhood_metrics_with_estimates
from aqcore.geo import neighborhood_centroids
from tests import reference_idw


def _random_case(seed: int, n_hoods: int = 25, n_sensors: int = 40) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    hoods = [f"H{i}" for i in range(n_hoods)]
    features = []
    for name in hoods:
        lat, lon = rng.uniform(41.65, 42.0), rng.uniform(-87.9, -87.55)
        half = rng.uniform(0.005, 0.02)
        ring = [[lon - half, lat - half], [lon + half, lat - half], [lon + half, lat + half],
                [lon - half, lat + half], [lon - half, lat - half]]
        features.append({"type": "Feature", "properties": {"neighborhood": name},
                         "geometry": {"type": "Polygon", "coordinates": [ring]}})
    geojson = {"type": "FeatureCollection", "features": features}

    sensors = pd.DataFrame(
        {
            "sensor_name": [f"S{i}" for i in range(n_sensors)],
            "lat": rng.uniform(41.65, 42.0, n_sensors),
            "lon": rng.uniform(-87.9, -87.55, n_sensors),
            "pm25_mean": rng.uniform(3, 40, n_sensors),
            "no2_mean": rng.uniform(2, 30, n_sensors),
            "total_complaints": rng.integers(0, 30, n_sensors).astype(float),
        }
    )
    # Missing values per column and a couple of sensors without coordinates.
    sensors.loc[rng.choice(n_sensors, 5, replace=False), "pm25_mean"] = np.nan
    sensors.loc[rng.choice(n_sensors, 4, replace=False), "no2_mean"] = np.nan
    sensors.loc[rng.choice(n_sensors, 2, replace=False), "lat"] = np.nan

    metrics = pd.DataFrame({"neighborhood": hoods})
    direct = rng.random(n_hoods) < 0.5
    metrics["pm25_mean_period"] = np.where(direct, rng.uniform(3, 40, n_hoods), np.nan)
    metrics["no2_mean_period"] = np.where(direct & (rng.random(n_hoods) < 0.7), rng.uniform(2, 30, n_hoods), np.nan)
    metrics["complaints_period"] = np.where(direct, rng.integers(0, 9, n_hoods), np.nan)
    return metrics, sensors, geojson


def _compare(metrics, sensors, geojson, **params) -> None:
    expected = reference_idw.enrich_neighborhood_metrics_with_estimates(metrics, sensors, geojson, **params)
    actual = enrich_neighborhood_metrics_with_estimates(metrics, sensors, geojson, **params)
    assert list(actual.columns) == list(expected.columns)
    pd.testing.assert_frame_equal(actual, expected, check_dtype=False, rtol=1e-9)


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize(
    "params",
    [
        {"k": 3, "idw_power": 2.0, "max_distance_km": 15.0},
        {"k": 1, "idw_power": 1.0, "max_distance_km": 5.0},
        {"k": 8, "idw_power": 4.0, "max_distance_km": 40.0},
        {"k": 5, "idw_power": 0.0, "max_distance_km": 0.0},  # power <= 0 -> 1; max 0 -> no limit
        {"k": 60, "idw_power": 2.5, "max_distance_km": 3.0},  # k larger than the sensor count
    ],
)
def test_vectorized_idw_matches_original_loop(seed, params) -> None:
    _compare(*_random_case(seed), **params)


def test_sensor_exactly_at_a_centroid_wins_outright() -> None:
    metrics, sensors, geojson = _random_case(42)
    target = neighborhood_centroids(geojson).iloc[3]
    metrics.loc[metrics["neighborhood"] == target["neighborhood"], ["pm25_mean_period", "no2_mean_period",
                                                                    "complaints_period"]] = np.nan
    sensors.loc[0, ["lat", "lon", "pm25_mean"]] = [target["centroid_lat"], target["centroid_lon"], 99.0]
    _compare(metrics, sensors, geojson, k=3, idw_power=2.0, max_distance_km=15.0)
    out = enrich_neighborhood_metrics_with_estimates(metrics, sensors, geojson, k=3)
    assert out.loc[out["neighborhood"] == target["neighborhood"], "pm25_mean_estimated"].iloc[0] == 99.0


def test_no_sensors_and_missing_columns_match_original() -> None:
    metrics, sensors, geojson = _random_case(7)
    _compare(metrics, sensors.iloc[0:0], geojson, k=3, idw_power=2.0, max_distance_km=15.0)
    _compare(metrics, sensors.drop(columns=["no2_mean"]), geojson, k=3, idw_power=2.0, max_distance_km=15.0)


def test_precomputed_centroids_give_identical_results() -> None:
    metrics, sensors, geojson = _random_case(3)
    a = enrich_neighborhood_metrics_with_estimates(metrics, sensors, geojson, k=3)
    b = enrich_neighborhood_metrics_with_estimates(metrics, sensors, centroids=neighborhood_centroids(geojson), k=3)
    pd.testing.assert_frame_equal(a, b)
