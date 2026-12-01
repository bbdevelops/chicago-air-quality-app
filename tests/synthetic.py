"""Deterministic synthetic pipeline data shared by the smoke tests, golden snapshots and Dash tests.

Three square neighborhoods: A and B each contain a sensor; C has none, so it exercises the IDW path.
45 days of sensor readings (2026-01-01 .. 2026-02-14) with a fixed random seed.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from aqcore.loading import PipelineData

HOODS = {
    "A": (41.10, -87.60),
    "B": (41.20, -87.70),
    "C": (41.15, -87.65),  # no sensor: exercises the IDW-estimated path
}
FIRST_DAY = pd.Timestamp("2026-01-01")
N_DAYS = 45


def square(lat: float, lon: float, half: float = 0.02) -> dict:
    ring = [
        [lon - half, lat - half], [lon + half, lat - half], [lon + half, lat + half],
        [lon - half, lat + half], [lon - half, lat - half],
    ]
    return {"type": "Polygon", "coordinates": [ring]}


def build_synthetic_pipeline_data(*, categorical: bool = False) -> PipelineData:
    """The fixture data; ``categorical=True`` mimics the slim dtypes the real loader produces."""
    rng = np.random.default_rng(0)
    dates = pd.date_range(FIRST_DAY, periods=N_DAYS)
    rows = []
    for sensor, hood in (("S1", "A"), ("S2", "B")):
        lat, lon = HOODS[hood]
        for d in dates:
            pm25 = float(rng.uniform(4, 60))
            rows.append(
                {
                    "sensor_name": sensor, "date": d, "pm25_mean": pm25, "no2_mean": float(rng.uniform(2, 30)),
                    "lat": lat, "lon": lon, "complaint_count": int(rng.integers(0, 4)),
                    "pm25_spike": int(pm25 > 35), "neighborhood": hood,
                }
            )
    merged = pd.DataFrame(rows)
    if categorical:
        merged["sensor_name"] = merged["sensor_name"].astype("category")
        merged["neighborhood"] = merged["neighborhood"].astype("category")

    complaints = pd.DataFrame(
        {
            "complaint_id": [1, 2, 3],
            "date": pd.to_datetime(["2026-01-03", "2026-01-10", "2026-01-20"]),
            "latitude": [41.10, 41.20, 41.15],
            "longitude": [-87.60, -87.70, -87.65],
            "neighborhood": ["A", "B", "C"],
            "nearest_sensor": ["S1", "S2", "S1"],
        }
    )
    summary = pd.DataFrame(
        {
            "neighborhood": list(HOODS),
            "neighborhood_secondary": ["A2", "B2", "C2"],
            "sensor_count": [1, 1, 0],
            "reading_days": [45, 45, 0],
            "has_sensor_coverage": [1, 1, 0],
            "total_complaints": [1, 1, 1],
        }
    )
    geojson = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"neighborhood": n}, "geometry": square(*ll)}
            for n, ll in HOODS.items()
        ],
    }
    return PipelineData(complaints=complaints, merged=merged, summary=summary, neighborhoods_geojson=geojson)
