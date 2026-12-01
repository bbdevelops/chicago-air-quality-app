"""Geometry helpers shared by the data layer and the web app.

Purpose: GeoJSON rounding and simplification for the browser, neighborhood centroids, and a vectorized
         great-circle distance matrix for IDW.
Inputs:  GeoJSON FeatureCollections (plain dicts) and coordinate arrays.
Outputs: new GeoJSON dicts (inputs are never mutated), centroid frames, distance matrices in km.
Used by: aqcore.loading, aqcore.estimation, scripts/build_assets.py and dash_app.data.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import numpy as np
import pandas as pd
import shapely
from shapely.geometry import mapping, shape

EARTH_RADIUS_KM = 6371.0088

# 6 decimal degrees is ~0.11 m: invisible on the map, but ~40% smaller figures sent to the browser.
MAP_COORD_DECIMALS = 6
# The simplified display geometry is only accurate to ~10 m, so 5 decimals (~1.1 m) loses nothing.
DISPLAY_COORD_DECIMALS = 5
# ~10 m in degrees at Chicago's latitude; 55.5k -> ~6.9k vertices on the neighborhood boundaries.
DISPLAY_SIMPLIFY_TOLERANCE = 1e-4


def _round_coords(coords: Any, decimals: int) -> Any:
    if coords and isinstance(coords[0], (int, float)):
        return [round(v, decimals) for v in coords]
    return [_round_coords(c, decimals) for c in coords]


def round_geojson_coordinates(geojson: dict[str, Any], decimals: int = MAP_COORD_DECIMALS) -> dict[str, Any]:
    """Return a copy of ``geojson`` with coordinates rounded; properties are untouched."""
    features = []
    for feature in geojson.get("features", []):
        geometry = feature.get("geometry")
        if geometry and "coordinates" in geometry:
            geometry = {**geometry, "coordinates": _round_coords(geometry["coordinates"], decimals)}
            feature = {**feature, "geometry": geometry}
        features.append(feature)
    return {**geojson, "features": features}


def simplify_geojson_coverage(
    geojson: dict[str, Any], tolerance: float = DISPLAY_SIMPLIFY_TOLERANCE
) -> dict[str, Any]:
    """Simplify all polygons together so shared borders stay shared (no slivers between neighbors).

    Uses ``shapely.coverage_simplify``; per-polygon ``simplify`` would move each side of a shared
    border independently. Features without a usable geometry are passed through unchanged.
    """
    features = list(geojson.get("features", []))
    positions: list[int] = []
    geometries = []
    for idx, feature in enumerate(features):
        geometry = feature.get("geometry") if isinstance(feature, dict) else None
        if not geometry:
            continue
        try:
            geometries.append(shape(geometry))
        except Exception:  # noqa: BLE001 - malformed geometry: keep the feature as-is
            continue
        positions.append(idx)

    if not geometries:
        return {**geojson, "features": features}

    try:
        simplified = shapely.coverage_simplify(np.asarray(geometries, dtype=object), tolerance)
    except shapely.errors.GEOSException:
        simplified = shapely.simplify(np.asarray(geometries, dtype=object), tolerance, preserve_topology=True)

    out = list(features)
    for idx, geom in zip(positions, simplified, strict=True):
        out[idx] = {**features[idx], "geometry": json.loads(json.dumps(mapping(geom)))}
    return {**geojson, "features": out}


def build_display_geojson(geojson: dict[str, Any]) -> dict[str, Any]:
    """Browser copy of the boundaries: coverage-simplified, then rounded to 5 decimals."""
    return round_geojson_coordinates(simplify_geojson_coverage(geojson), DISPLAY_COORD_DECIMALS)


def geojson_fingerprint(geojson: dict[str, Any], length: int = 10) -> str:
    """Short, stable content hash; used to version the static GeoJSON file name."""
    canonical = json.dumps(geojson, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()[:length]


def neighborhood_centroids(neighborhoods_geojson: dict[str, Any]) -> pd.DataFrame:
    """One centroid per neighborhood (columns: neighborhood, centroid_lat, centroid_lon)."""
    rows: list[dict[str, float | str]] = []
    features = neighborhoods_geojson.get("features", []) if isinstance(neighborhoods_geojson, dict) else []

    if not isinstance(features, list):
        return pd.DataFrame(columns=["neighborhood", "centroid_lat", "centroid_lon"])

    for feature in features:
        if not isinstance(feature, dict):
            continue

        properties = feature.get("properties", {})
        geometry = feature.get("geometry")
        if not isinstance(properties, dict) or not isinstance(geometry, dict):
            continue

        neighborhood = properties.get("neighborhood")
        if not isinstance(neighborhood, str) or not neighborhood:
            continue

        try:
            centroid = shape(geometry).centroid
        except Exception:  # noqa: BLE001 - skip unparseable geometry, as before
            continue

        rows.append(
            {
                "neighborhood": neighborhood,
                "centroid_lat": float(centroid.y),
                "centroid_lon": float(centroid.x),
            }
        )

    if not rows:
        return pd.DataFrame(columns=["neighborhood", "centroid_lat", "centroid_lon"])

    return pd.DataFrame(rows).drop_duplicates(subset=["neighborhood"])


def haversine_matrix_km(
    lat_a: np.ndarray, lon_a: np.ndarray, lat_b: np.ndarray, lon_b: np.ndarray
) -> np.ndarray:
    """Great-circle distances (km) between every point in A (rows) and every point in B (columns).

    Same formula and Earth radius as ``aqi.haversine_km``, broadcast to a (len(A), len(B)) matrix.
    """
    lat1 = np.radians(np.asarray(lat_a, dtype=float))[:, None]
    lon1 = np.radians(np.asarray(lon_a, dtype=float))[:, None]
    lat2 = np.radians(np.asarray(lat_b, dtype=float))[None, :]
    lon2 = np.radians(np.asarray(lon_b, dtype=float))[None, :]

    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = np.sin(dlat / 2.0) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2.0) ** 2
    c = 2.0 * np.arcsin(np.sqrt(a))
    return EARTH_RADIUS_KM * c
