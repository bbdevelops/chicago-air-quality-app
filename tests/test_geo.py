"""Display geometry: coverage simplification keeps neighbors aligned and inputs untouched."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest
import shapely
from shapely.geometry import shape

from aqcore.geo import (
    build_display_geojson,
    geojson_fingerprint,
    haversine_matrix_km,
    simplify_geojson_coverage,
)
from aqi import haversine_km

REAL_GEOJSON = Path(__file__).resolve().parents[1] / "data" / "clean" / "chicago_neighborhoods.geojson"


def _two_neighbors() -> dict:
    # Two squares sharing a wiggly border, with many collinear-ish vertices to simplify away.
    border = [[-87.6, 41.8 + i * 0.001] for i in range(0, 101)]
    left = [[-87.7, 41.8], *border, [-87.7, 41.9], [-87.7, 41.8]]
    right = [[-87.5, 41.8], [-87.5, 41.9], *reversed(border), [-87.5, 41.8]]
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"neighborhood": "L"}, "geometry": {"type": "Polygon", "coordinates": [left]}},
            {"type": "Feature", "properties": {"neighborhood": "R"}, "geometry": {"type": "Polygon", "coordinates": [right]}},
            {"type": "Feature", "properties": {"neighborhood": "none"}, "geometry": None},
        ],
    }


def test_coverage_simplification_reduces_vertices_and_keeps_borders_shared() -> None:
    gj = _two_neighbors()
    original = copy.deepcopy(gj)
    out = simplify_geojson_coverage(gj, tolerance=1e-4)

    assert gj == original  # input not mutated
    left, right = (shape(f["geometry"]) for f in out["features"][:2])
    assert shapely.get_num_coordinates(left) < 20
    assert left.intersection(right).area == pytest.approx(0, abs=1e-12)  # no overlap
    assert left.union(right).area == pytest.approx(0.02, rel=1e-6)  # no gap
    assert out["features"][2]["geometry"] is None
    assert [f["properties"] for f in out["features"]] == [f["properties"] for f in original["features"]]


def test_display_geojson_is_json_serializable_and_rounded() -> None:
    out = build_display_geojson(_two_neighbors())
    text = json.dumps(out)
    assert "41.80000000" not in text
    first = out["features"][0]["geometry"]["coordinates"][0][0]
    assert all(round(v, 5) == v for v in first)


def test_fingerprint_is_stable_and_content_sensitive() -> None:
    gj = _two_neighbors()
    assert geojson_fingerprint(gj) == geojson_fingerprint(copy.deepcopy(gj))
    changed = copy.deepcopy(gj)
    changed["features"][0]["properties"]["neighborhood"] = "X"
    assert geojson_fingerprint(changed) != geojson_fingerprint(gj)


def test_distance_matrix_matches_scalar_haversine() -> None:
    import pandas as pd

    lat_b, lon_b = np.array([41.8, 41.9, 42.0]), np.array([-87.6, -87.7, -87.8])
    matrix = haversine_matrix_km(np.array([41.85, 41.7]), np.array([-87.65, -87.55]), lat_b, lon_b)
    expected = haversine_km(41.7, -87.55, pd.Series(lat_b), pd.Series(lon_b)).to_numpy()
    np.testing.assert_allclose(matrix[1], expected, rtol=1e-12)


@pytest.mark.skipif(not REAL_GEOJSON.exists(), reason="pipeline output not present")
def test_real_boundaries_simplify_without_new_overlaps() -> None:
    gj = json.loads(REAL_GEOJSON.read_text(encoding="utf-8"))
    before = [shape(f["geometry"]) for f in gj["features"]]
    after = [shape(f["geometry"]) for f in build_display_geojson(gj)["features"]]

    assert sum(shapely.get_num_coordinates(after)) < 0.2 * sum(shapely.get_num_coordinates(before))
    union_before, union_after = shapely.union_all(before).area, shapely.union_all(after).area
    assert abs(union_after - union_before) / union_before < 1e-4
    overlap = sum(
        after[i].intersection(after[j]).area
        for i in range(len(after))
        for j in range(i + 1, len(after))
        if after[i].intersects(after[j])
    )
    assert overlap / union_after < 1e-6
