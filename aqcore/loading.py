"""Load and validate the pipeline outputs the dashboard reads.

Purpose: one place that knows which data/clean files the app needs and checks their schemas.
Inputs:  data/clean/{complaints_cleaned,merged_complaints_air,neighborhood_summary}.csv and chicago_neighborhoods.geojson.
Outputs: ``PipelineData`` (raw frames + geojson + centroids; no filtering or aggregation happens here).
Used by: dash_app.data (loaded once per process), notebooks and tests.

Memory: only the columns the dashboard reads are loaded, and the repeated string columns are stored as
pandas categoricals (the merged table drops from ~33 MB to a few MB). Group-bys over those columns must
pass ``observed=True``; see aqcore.metrics.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from aqcore.geo import MAP_COORD_DECIMALS, neighborhood_centroids, round_geojson_coordinates

__all__ = [
    "COMPLAINT_COLUMNS",
    "MAP_COORD_DECIMALS",
    "MERGED_COLUMNS",
    "PipelineData",
    "load_pipeline_data",
    "round_geojson_coordinates",
]

# Columns the dashboard reads; anything else in the CSVs is pipeline/notebook-only.
MERGED_COLUMNS = (
    "sensor_name", "date", "pm25_mean", "no2_mean", "lat", "lon",
    "complaint_count", "pm25_spike", "neighborhood",
)
COMPLAINT_COLUMNS = (
    "complaint_id", "date", "latitude", "longitude", "neighborhood", "neighborhood_secondary",
    "nearest_sensor", "complaint_type", "address",
)
_CATEGORICAL_MERGED = ("sensor_name", "neighborhood")


@dataclass(frozen=True)
class PipelineData:
    complaints: pd.DataFrame
    merged: pd.DataFrame
    summary: pd.DataFrame
    neighborhoods_geojson: dict[str, Any]
    # Rounded copy for the browser. Centroids and IDW keep using the full-precision geojson above.
    display_geojson: dict[str, Any] | None = None
    # One row per neighborhood (neighborhood, centroid_lat, centroid_lon); computed once at load.
    centroids: pd.DataFrame | None = None

    @property
    def map_geojson(self) -> dict[str, Any]:
        """Geometry to hand to Plotly."""
        return self.display_geojson if self.display_geojson is not None else self.neighborhoods_geojson

    @property
    def neighborhood_centroids(self) -> pd.DataFrame:
        """Centroids, computed on demand when the loader did not precompute them (e.g. test fixtures)."""
        if self.centroids is not None:
            return self.centroids
        return neighborhood_centroids(self.neighborhoods_geojson)


def _clean_paths(project_root: Path) -> dict[str, Path]:
    clean_dir = project_root / "data" / "clean"
    return {
        "complaints": clean_dir / "complaints_cleaned.csv",
        "merged": clean_dir / "merged_complaints_air.csv",
        "summary": clean_dir / "neighborhood_summary.csv",
        "geojson": clean_dir / "chicago_neighborhoods.geojson",
    }


def load_pipeline_data(project_root: Path | None = None) -> PipelineData:
    """Load all dashboard inputs produced by the pipeline."""
    root = project_root or Path(__file__).resolve().parents[1]
    paths = _clean_paths(root)

    missing = [name for name, path in paths.items() if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Missing pipeline outputs for dashboard: "
            + ", ".join(f"{name} ({paths[name]})" for name in missing)
            + ". Run: python run_pipeline.py --skip-api"
        )

    complaints = pd.read_csv(
        paths["complaints"], parse_dates=["date"], usecols=lambda c: c in COMPLAINT_COLUMNS
    )
    merged = pd.read_csv(
        paths["merged"],
        parse_dates=["date"],
        usecols=lambda c: c in MERGED_COLUMNS,
        dtype={c: "category" for c in _CATEGORICAL_MERGED},
    )
    summary = pd.read_csv(paths["summary"])
    with paths["geojson"].open("r", encoding="utf-8") as f:
        geojson = json.load(f)

    expected_complaints = {"complaint_id", "date", "latitude", "longitude", "neighborhood"}
    missing_complaints = expected_complaints - set(complaints.columns)
    if missing_complaints:
        raise ValueError(f"complaints_cleaned.csv missing columns: {sorted(missing_complaints)}")

    expected_merged = set(MERGED_COLUMNS)
    missing_merged = expected_merged - set(merged.columns)
    if missing_merged:
        raise ValueError(f"merged_complaints_air.csv missing columns: {sorted(missing_merged)}")

    expected_summary = {"neighborhood", "sensor_count", "has_sensor_coverage"}
    missing_summary = expected_summary - set(summary.columns)
    if missing_summary:
        raise ValueError(f"neighborhood_summary.csv missing columns: {sorted(missing_summary)}")

    return PipelineData(
        complaints=complaints,
        merged=merged,
        summary=summary,
        neighborhoods_geojson=geojson,
        display_geojson=round_geojson_coordinates(geojson),
        centroids=neighborhood_centroids(geojson),
    )
