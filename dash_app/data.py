"""Process-wide data access for the Dash app: load once, cache selections, serve display geometry.

Purpose: callbacks never load or filter data themselves; they ask this module, which keeps the pipeline
         data in memory, memoizes ``compute_selection`` / ``compute_context_daily`` (small results only),
         and provides the simplified neighborhood GeoJSON under a content-versioned URL.
Inputs:  data/clean/* under ``AQ_DATA_ROOT`` (env var; defaults to the repo root) and, when present, the
         prebuilt display GeoJSON in dash_app/_build/ (written by scripts/build_assets.py).
Outputs: ``get_data()``, ``info()``, ``selection_for()``, ``context_for()``, ``display_geojson_bytes()``.
Used by: every dash_app callback module, dash_app.app (GeoJSON route, warm-up) and tests.

Thread safety: gunicorn runs one worker with several threads. Loading is guarded by a lock; the LRU caches
are thread-safe (two simultaneous misses just compute twice). Cached frames are shared - treat them as
read-only.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from aqcore.geo import build_display_geojson
from aqcore.loading import PipelineData, load_pipeline_data
from aqcore.selection import ContextSeries, Selection, SelectionParams, compute_context_daily, compute_selection
from aqcore.state import ViewState
from aqcore.windows import data_bounds, latest_complete_day

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = Path(__file__).resolve().parent / "_build"
# Bump when the display-geometry recipe (tolerance, rounding) changes, to bust browser caches.
GEOMETRY_RECIPE_VERSION = "1"

_lock = threading.Lock()
_data: PipelineData | None = None


def data_root() -> Path:
    return Path(os.environ.get("AQ_DATA_ROOT") or PROJECT_ROOT)


def geojson_source_path(root: Path | None = None) -> Path:
    return (root or data_root()) / "data" / "clean" / "chicago_neighborhoods.geojson"


def get_data() -> PipelineData:
    """The pipeline data, loaded on first use (raises FileNotFoundError/ValueError if outputs are missing)."""
    global _data
    if _data is None:
        with _lock:
            if _data is None:
                _data = load_pipeline_data(data_root())
    return _data


def set_data_for_tests(data: PipelineData | None) -> None:
    """Swap the in-memory data (tests) and clear every derived cache."""
    global _data
    with _lock:
        _data = data
    info.cache_clear()
    _cached_selection.cache_clear()
    _cached_context.cache_clear()
    _display_geojson.cache_clear()


@dataclass(frozen=True)
class DataInfo:
    start: date
    end: date
    default_day: date  # latest complete data day
    neighborhoods: tuple[str, ...]
    sensor_count: int


@lru_cache(maxsize=1)
def info() -> DataInfo:
    data = get_data()
    bounds = data_bounds(data.merged)
    if bounds is None:
        today = date.today()
        bounds = (today, today)
    default_day = latest_complete_day(data.merged) or bounds[1]
    hoods = tuple(sorted(str(n) for n in data.summary["neighborhood"].dropna().unique()))
    sensors = int(data.merged["sensor_name"].nunique()) if not data.merged.empty else 0
    return DataInfo(bounds[0], bounds[1], default_day, hoods, sensors)


def resolved_window(state: ViewState) -> tuple[date, date]:
    meta = info()
    return state.resolved_window(meta.default_day, meta.start, meta.end)


def params_for(state: ViewState) -> SelectionParams:
    start, end = resolved_window(state)
    return SelectionParams(
        start=start,
        end=end,
        neighborhoods=state.neighborhoods,
        idw_k=state.idw_k,
        idw_power=state.idw_power,
        idw_max_km=state.idw_max_km,
    )


@lru_cache(maxsize=32)
def _cached_selection(params: SelectionParams) -> Selection:
    return compute_selection(get_data(), params)


@lru_cache(maxsize=16)
def _cached_context(start: date, end: date, neighborhoods: tuple[str, ...]) -> ContextSeries:
    return compute_context_daily(get_data(), start, end, neighborhoods)


def selection_for(state: ViewState) -> Selection:
    return _cached_selection(params_for(state))


def context_for(state: ViewState) -> ContextSeries:
    start, end = resolved_window(state)
    return _cached_context(start, end, tuple(sorted(set(state.neighborhoods))))


# ── Display geometry ────────────────────────────────────────────────────────
def geometry_fingerprint(root: Path | None = None) -> str:
    """Short hash of the source GeoJSON file + recipe version (stable across processes)."""
    path = geojson_source_path(root)
    digest = hashlib.sha256(GEOMETRY_RECIPE_VERSION.encode())
    digest.update(path.read_bytes() if path.exists() else b"")
    return digest.hexdigest()[:12]


def prebuilt_geojson_path(fingerprint: str) -> Path:
    return BUILD_DIR / f"neighborhoods-{fingerprint}.geojson"


def build_display_geojson_file(root: Path | None = None) -> Path:
    """Write the simplified display GeoJSON for the current source (used by scripts/build_assets.py)."""
    fingerprint = geometry_fingerprint(root)
    target = prebuilt_geojson_path(fingerprint)
    if not target.exists():
        source = json.loads(geojson_source_path(root).read_text(encoding="utf-8"))
        BUILD_DIR.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(build_display_geojson(source), separators=(",", ":")), encoding="utf-8")
    for stale in BUILD_DIR.glob("neighborhoods-*.geojson"):
        if stale != target:
            stale.unlink(missing_ok=True)
    return target


@lru_cache(maxsize=1)
def _display_geojson() -> tuple[str, bytes]:
    fingerprint = geometry_fingerprint()
    prebuilt = prebuilt_geojson_path(fingerprint)
    if prebuilt.exists():
        return fingerprint, prebuilt.read_bytes()
    payload = build_display_geojson(get_data().neighborhoods_geojson)
    return fingerprint, json.dumps(payload, separators=(",", ":")).encode("utf-8")


def display_geojson_name() -> str:
    """File name the browser requests; changes whenever the geometry changes (cache busting)."""
    return f"neighborhoods-{_display_geojson()[0]}.geojson"


def display_geojson_bytes() -> bytes:
    return _display_geojson()[1]


def warm() -> None:
    """Load data, build display geometry and compute the default view before the first visitor arrives."""
    get_data()
    _display_geojson()
    selection_for(ViewState())
    context_for(ViewState())
