"""Pre-build derived web assets (run during the Docker build; optional locally).

Purpose: write the coverage-simplified neighborhood GeoJSON to dash_app/_build/ so the app does not compute
         it at startup (it would on a cold start otherwise - the app falls back to computing it in memory).
Inputs:  data/clean/chicago_neighborhoods.geojson (or $AQ_DATA_ROOT/data/clean/...).
Outputs: dash_app/_build/neighborhoods-<hash>.geojson (stale versions are removed).
Usage:   python scripts/build_assets.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dash_app.data import build_display_geojson_file  # noqa: E402


def main() -> None:
    path = build_display_geojson_file()
    print(f"wrote {path} ({path.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
