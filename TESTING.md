# Testing Guide

This project uses `pytest` to validate core transformations and geospatial logic.
The goal is to catch regressions in pipeline math, neighborhood assignment,
and dashboard aggregation behavior before deployment.

## Scope

The suite currently covers:

- `scripts/clean_complaints.py`
  - `build_sensor_locations`
  - `find_nearest_sensor`
- `scripts/assign_neighborhoods.py`
  - `load_neighborhoods`
  - `assign_neighborhood` (exact and snap-fallback behavior)
- `scripts/aggregate_hourly_to_daily.py`
  - `weighted_reaggregate_daily`
- `scripts/clean_epa.py`
  - `clean_epa_frame` (collapses raw AQS daily rows to one PM2.5/NO2 row per site/day)
- `aqcore/` (dashboard data layer)
  - filtering, city/day aggregation, neighborhood-preserving joins,
    lag correlations (with day-pair counts) and spike-window summaries
  - IDW estimates against an independent formula, and the vectorized IDW against the
    original loop on randomized data (`tests/test_estimation_vectorized.py`)
  - `compute_selection` against golden snapshots recorded from the original app logic
    (`tests/test_selection.py`, `tests/golden/`)
  - date rules (latest complete day, presets, prior and context windows) and the
    URL codec for shareable links (`tests/test_state_and_windows.py`)
  - display geometry simplification (`tests/test_geo.py`)
  - theme tokens: the default look is unchanged, text contrast meets WCAG AA, and the
    colorblind-safe AQI palette stays distinguishable under simulated color-vision
    deficiencies (`tests/test_palettes.py`)
  - EPA AQI helpers: `pm25_to_aqi`, `no2_to_aqi`, `aqi_category`,
    `aqi_health_message`, `add_aqi_columns`
- `dash_app/` (`tests/test_dash_app.py`)
  - state and preference hubs, control bindings, map/chart builders, legend, panel,
    routes, and callbacks called directly with their inputs
- Browser (`tests/e2e/test_browser.py`, `pytest -m e2e`)
  - real Chromium at desktop, tablet and phone (touch) sizes: map above the fold,
    no horizontal scroll, every view renders, theme persistence, share links, the map
    staying mounted across views, first-visit tour
  - phone behavior from issue #5: a map tap previews above the closed sheet, the sheet
    scrolls by touch, legend taps never reach the map, swipes over charts scroll the page
    (phone and tablet), Zoom / Reset zoom, the Trends legend stays inside its chart, and
    the calendar uses the full width in portrait and switches back in landscape
  - touch gestures go through `touch_drag()`, which sends real touch events with Chromium's
    CDP `Input.dispatchTouchEvent`, so native scrolling and `preventDefault` behave as on a
    phone (Playwright's `touchscreen` only taps)
  - browsers without WebGL: `device_page(..., webgl="off")` adds an init script that makes
    `canvas.getContext("webgl"/"webgl2")` return `null`, as a browser with WebGL off or broken
    does. The map must fall back to the simplified SVG map, with its notice, tap-to-select,
    Reset view and theme switch. `webgl="maplibre"` fails only MapLibre's own canvas, which
    exercises the reload safety net.
  - the map test checks that MapLibre actually got a WebGL context. A canvas alone proves
    nothing, because MapLibre adds it before asking for WebGL.

## Run Tests

Install dependencies once:

```bash
pip install -r requirements.txt
```

Run all tests:

```bash
pytest
```

Browser tests (starts the app on a free port against `data/clean/`):

```bash
python -m playwright install chromium   # once
pytest -m e2e
```

Run one file:

```bash
pytest tests/test_dashboard_data.py
```

Run one test:

```bash
pytest tests/test_assign_neighborhoods.py::test_assign_neighborhood_snaps_to_nearest_boundary
```

Lint (matches CI). Install the dev tooling once, then run ruff:

```bash
pip install -r requirements-dev.txt
ruff check .
```

## Test Design Notes

- Tests use small synthetic data frames and temporary files for deterministic behavior.
- Geospatial tests use tiny square polygons in WKT to isolate exact/fallback matching.
- Dashboard tests validate the critical anti-NULL-bucket behavior by ensuring all
  neighborhoods remain present after merges, even with no sensor rows.
- Weighted aggregation tests verify reading-count weighting, not simple averages.

## Manual Checks for False Positives and Broken Tests

Use the checks below periodically to ensure tests fail when logic is wrong
(and are therefore not just "green by accident").

1. Mutation check: weighted means
- In `scripts/aggregate_hourly_to_daily.py`, temporarily replace weighted means
  with simple `.mean()` inside `weighted_reaggregate_daily`.
- Expected: `tests/test_aggregate_hourly_to_daily.py` fails.
- Revert after confirming failure.

2. Mutation check: neighborhood snap fallback
- In `scripts/assign_neighborhoods.py`, temporarily set `SNAP_TOLERANCE_DEG = 0`.
- Expected: `test_assign_neighborhood_snaps_to_nearest_boundary` fails.
- Revert after confirming failure.

3. Mutation check: drop neighborhood-preserving merge
- In `aqcore/metrics.py`, temporarily change
  `build_neighborhood_metrics` to return only grouped rows from merged data
  (skip merge with authority list).
- Expected: `test_build_neighborhood_metrics_preserves_neighborhoods_without_data` fails.
- Revert after confirming failure.

4. Pipeline smoke check (integration)
- Run `python run_pipeline.py --skip-api`.
- Verify outputs exist and are non-empty:
  - `data/clean/merged_complaints_air.csv`
  - `data/clean/neighborhood_summary.csv`
  - `data/clean/chicago_neighborhoods.geojson`
- Start app: `python -m dash_app`
- In the Coverage view, confirm neighborhoods without sensors appear as separate named rows.

## Interpreting Failures

- `test_clean_complaints.py` failures usually indicate schema changes in raw Open Air files, or a change in how
  duplicate complaints and impossible resolved dates are handled.
- `test_clean_openair.py` failures mean the day labels or the Open Air column mapping changed. A sensor day must
  be the UTC date of `startofperiod`; converting it to Chicago time first labels every reading a day early.
- `test_assign_neighborhoods.py` failures indicate geospatial behavior changes, often due to
  tolerance or geometry parsing edits.
- `test_aggregate_hourly_to_daily.py` failures indicate chunk re-aggregation logic regressions.
- `test_dashboard_data.py` failures indicate mismatch between app metrics and pipeline semantics.
- `test_clean_epa.py` failures indicate EPA AQS parsing/collapse regressions (e.g. site-id
  formatting or per-site/day aggregation).

## Continuous Integration

CI is configured in `.github/workflows/ci.yml` and runs on pushes and pull requests:

```bash
ruff check .
pytest
pytest -m e2e                     # separate job (Chromium via Playwright)
docker build . && GET /healthz    # separate job: the production image starts and answers
```

Optional stricter local gate (also exercises the pipeline end-to-end):

```bash
python run_pipeline.py --skip-api
ruff check .
pytest
```
