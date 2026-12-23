# Changelog — Chicago Air Quality Project

## 2026-12-22 — Correct day labels and complaint counts

### Fixed
- **Every sensor reading was labeled one day early.** The city publishes 24-hour means over UTC days, and
  `startofperiod` is midnight UTC. The cleaner converted that to Chicago time (6 pm the day before) before taking
  the date. Readings are now labeled with their UTC date.
  - The newest day now shows up: on 2026-12-22 the site showed data through Dec 19 although the pull had Dec 20.
  - Complaints are matched to the right sensor day. A complaint on day *D* used to be paired with the sensor day that
    overlaps only 6 of its 24 hours; it is now paired with the one that covers 18.
  - **Lead-Lag results move by one day.** Earlier data paired complaints with the next day's PM2.5. The correlations
    stay near zero at every lag, so the finding is unchanged: complaints don't track citywide PM2.5.
- **Duplicate complaints.** The source repeats some complaints as exact duplicate rows (48 of 1,940). The map,
  Trends and Rankings counted them, while the neighborhood summary did not. Each complaint is now kept once, so
  counts match everywhere.
- **Impossible resolved dates** (before the complaint date, or in the future, such as 2206) are cleared. The app
  doesn't show this column; it affects the cleaned file and the SQLite database.

### Testing
- New `tests/test_clean_openair.py`: UTC day labels (winter and summer), the newest day kept, duplicate sensor-days,
  outlier flags. New tests for duplicate complaints and resolved dates.

## 2026-12-02 — Simplified map when WebGL is unavailable

### Fixed
- **Blank map in browsers that can't start WebGL.** The map's MapLibre layer needs WebGL. When a browser can't
  create a WebGL context, for example the owner's desktop Firefox after a graphics problem, the map stayed blank
  with only console errors. The other views were unaffected.

### Added
- **Simplified map.** When WebGL is unavailable, the map draws the same neighborhoods, colors, hover,
  tap-to-select, sensors and complaints as plain SVG, without the street basemap. Heatmap mode shows colored
  sensor dots instead.
- **Notice.** A dismissible note explains why the map is simplified and how to get the full map back: turn on
  hardware acceleration, or use another browser.
- **Safety net.** If MapLibre still fails after the WebGL check passed, the page reloads once into the
  simplified map, and the view is kept.
- **Browser tests.** New tests simulate a browser without WebGL. The map test now checks that MapLibre really
  started, not just that a canvas exists.

## 2026-12-01 — Socrata API key authentication

### Fixed
- **The daily job's API key was never used.** Every run first tried the app token and its OAuth
  "secret token" as an HTTP Basic username and password, got `403 Invalid username or password`, then
  continued with the app token alone. The API key under Developer Settings → API Keys was never configured,
  so the portal showed it unused since February.

### Changed
- The pipeline now authenticates the way Socrata recommends: an **API key** (`SOCRATA_API_KEY_ID` /
  `SOCRATA_API_KEY_SECRET`) as HTTP Basic auth, **plus** the app token (`SOCRATA_APP_TOKEN`) in the
  `X-App-Token` header. `SOCRATA_APP_SECRET` is no longer used.
- A credential is dropped only when Socrata rejects it. The run then continues with what still works and
  shows a warning on the GitHub run. Without an API key the job uses the app token alone, with no failing
  request.
- New `scripts/check_socrata_auth.py` (also the first step of the daily job): tests each credential with a
  1-row request and prints fingerprints, never secrets, so CI and `.env` can be compared.

## 2026-12-01 — Mobile fixes (issue #5)

### Changed
- **Tapping the map on a phone previews instead of covering.** The tap's popup stays visible and the
  neighborhood is outlined; the bottom bar switches to that neighborhood ("… · Details"). Tapping the bar opens
  the sheet with the neighborhood's card first. Tapping the map while the sheet is open lowers it.
- **Charts scroll first on touch screens.** A swipe over a Trends, Rankings or Lead-Lag chart scrolls the page
  and a tap shows values; a **Zoom** button on each chart turns drag-to-zoom on. **Reset zoom** appears on every
  device whenever a chart is zoomed (double-click / double-tap still works too).
- **Compact calendar in portrait.** Under 768 px wide, the calendar drops the "Week of …" row labels (every cell
  shows its day) and puts the color scale underneath, so the grid uses the full width. Wider screens unchanged.
- Trends legend moved above the chart; on phones the axis titles move into the legend.

### Fixed
- The phone summary sheet could not be scrolled, so its lower content was cut off.
- The legend's toggle was a 15 px strip whose surroundings passed taps to the map (opening the sheet); the
  whole legend is now a 44 px tap target. The first tap after a legend redraw was also ignored.
- A zoomed Trends chart collapsed to 260 px and the calendar section slid over it (and over its legend).
- The "Your selection" label stretched the Trends x-axis weeks past the last data day.

## 2026-11-30 — Dash + Mantine redesign (map-first, mobile, themes)

The Streamlit dashboard is replaced by a Dash + dash-mantine-components app. Every feature is kept; the data
layer moved to a framework-neutral `aqcore/` package. The last Streamlit version is tagged `streamlit-final`.

### Added
- **Map-first layout**: full-screen map with floating metric/mode/layer controls; the AQI card, KPI cards and a
  neighborhood **detail card** (tap or click a neighborhood) live in a side panel on desktop and a bottom sheet
  with a summary bar on phones. Phones get a bottom navigation bar and a filters sheet.
- **Navigation by scope**: global filters (dates with presets: Latest day, 7D, 30D, 90D, All, Custom;
  neighborhoods) in the header; each view (Trends, Rankings, Lead-Lag, Coverage) has its own toolbar.
- **Themes as two independent choices**: Dark / Light / Auto × Standard / **Colorblind-safe**. Colorblind mode
  swaps every data scale, including a new CVD-safe AQI palette (`AQI_CVD_COLORS`, tested with simulated
  protan/deutan/tritan vision), and the AQI legend always names categories. One-tap theme toggle in the header.
- **Settings drawer** (remembered per browser): appearance, color vision, map height, legend position/size/fine
  tuning, neighborhood-estimation (IDW) settings, tour, reset.
- **Shareable links**: the URL always reflects the view; the Share button copies a link with explicit dates,
  theme and (optionally) map position.
- **First-visit welcome + guided tour** (reopen from the header or Settings).
- Lead-Lag shows the number of day-pairs behind each lag and fades unreliable lags (< 30 pairs); plain-language
  strength wording in the callout. Coverage tables are sortable/filterable with CSV export.
- `/healthz` endpoint (Render health check + keep-warm pinger); browser tests (`pytest -m e2e`) at desktop,
  tablet and phone sizes; CI jobs for browser tests and the Docker image.

### Changed
- **Default window = latest complete data day** (a true 24-hour AQI) instead of the whole year. Trends and
  Lead-Lag show at least 90 days of context with the selection highlighted.
- **Performance**: data loaded once per process with slim dtypes (34.8 MB → 6.3 MB); vectorized IDW; LRU-cached
  selections (15–30 ms per new selection); only visible views compute; map geometry simplified with
  `coverage_simplify` (55.5k → 6.9k vertices) and served once from a cache-forever URL instead of ~1.3 MB per
  update; one boundary trace instead of ~98.
- Docker image installs only pinned app dependencies, ships a `.dockerignore`, pre-builds map geometry and runs
  gunicorn; the broken `curl` health check is replaced.
- KPI deltas say "vs prior day" / "vs prior N days"; arrows follow the direction of change.

### Fixed
- AQI card text on the red "Unhealthy" color now meets WCAG AA contrast.
- Sensor markers stay visible on any fill color (dark halo).

### Removed
- `streamlit_app/`, `.streamlit/` and the Streamlit smoke test (revert with tag `streamlit-final`).

## 2026-08-20 — EPA AQI, Accessible Theme Toggle & Repo Hygiene

### Added
- **EPA Air Quality Index (2024 breakpoints)** as a first-class metric: `pm25_to_aqi`, `no2_to_aqi` (informational), `aqi_category`, `aqi_health_message`, and vectorized `add_aqi_columns` in `dashboard_data.py`, all unit-tested.
- **AQI hero banner** above the KPI cards showing the selection-average AQI, category, and plain-language health guidance in the official health color.
- **"Air Quality Index (PM2.5)" map metric** rendering neighborhoods/heatmap on the fixed EPA 0–500 band scale (choropleth + continuous heatmap), plus an AQI column in Coverage QA.
- **Theme toggle** (`streamlit_app/theme.py`): switch between the dark "Terminal" look and a light, high-contrast **Accessible** palette (sans-serif, EPA health colors) at runtime.
- **IDW estimation controls** (k, distance power, max distance) exposed in the sidebar.
- **EPA AQS live integration** (opt-in via `python run_pipeline.py --with-epa`): `scripts/extract_epa.py` pulls Cook County regulatory PM2.5 (88101) + NO2 (42602) daily data from the AQS API (year-chunked, cached), and `scripts/clean_epa.py` collapses it to one tidy row per site/day (`data/clean/epa_reference_daily.csv`) with EPA's own AQI. Validated live against the API; EPA's reported AQI matches our `pm25_to_aqi` (e.g. 23.6 µg/m³ → AQI 78). Cleaner logic is unit-tested (`tests/test_clean_epa.py`).
- **EPA AQS credentials documented** in `.env.example` (`EPA_API_EMAIL` / `EPA_API_KEY`) and a new `[epa]` section in `config.ini`.

### Changed
- `compute_spike_concordance` is **vectorized** (was an O(offsets × spike-days) nested scan) and now accepts an absolute `threshold` in addition to the percentile.
- All charts route background/font/grid styling through `theme.style_fig`; colorscales follow the active theme.
- Consolidated duplicated map/QA column-label dictionaries into a single module-level `COLUMN_LABELS` constant in `streamlit_app/app.py`.
- `.streamlit/config.toml`: set `enableCORS = false` so `enableXsrfProtection` stays effective (the two conflict).

### Tooling & Notebooks
- **CI**: added `.github/workflows/ci.yml` running `ruff` + `pytest` on pushes/PRs.
- **Tooling config**: added `pyproject.toml` (ruff + pytest config, project metadata), `requirements-dev.txt`, `.python-version` (3.13), and `.pre-commit-config.yaml` (ruff + nbstripout); removed the now-redundant `pytest.ini`.
- **Notebooks**: stripped committed cell outputs from `eda.ipynb` (1.05 MB → 30 KB), fixed duplicated Section 5/6 headers (now 1–9), corrected a `4a`→`6a` comment, and renamed the stale "Citizen Sensor Tracker" title.

### Fixed
- **Accessible theme rendered Material Symbols icons as raw text**: the chrome CSS applied `font-family` to all `<span>` elements, overriding Streamlit's Material Symbols font on icon spans, so the sidebar `>>` collapse control and expander chevrons showed ligature text (`keyboard_double_arrow_right`, `arrow_right`) and overlapped nearby text. The chrome CSS is now scoped to leave icon fonts untouched.
- `page_icon` now uses the `:wind_face:` shortcode (previously rendered as literal text).
- Removed stray colorbar border typo (`colorbar_borderwidth=.11` → `1`) and a copy-pasted `yaxis2` grid style on the single-axis ranking chart.
- Deleted orphan/backup data artifacts (`merged_complaints_air_backup.csv`, old Tableau `neighborhood - avg *.csv` exports) and a stale editor lock file.

### Notes
- Backfilled changelog for prior untracked feature work: **Temporal Trends** tab (calendar heatmap + NO2 timeline), **Neighborhood Trends** tab, mobile-friendly map legend/layout, and the dark "terminal" UI color scheme.

## 2026-03-16 — Map Overlay Controls, Legend Readability, and MapLibre Migration

### Added
- **Map layer toggles** for sensor markers and complaint locations in the Neighborhood Map tab
- **Complaint location overlay** using filtered geocoded complaint points
- **Complaint-size legend helper bins** that choose visually distinct marker-size steps

### Changed
- **Sensor marker sizing** remains complaint-driven and now uses clearer legend labeling for interpretability
- **Legend styling** updated for high contrast and improved readability on map backgrounds
- **Plotly map rendering migrated to MapLibre APIs**:
	- `choropleth_mapbox` -> `choropleth_map`
	- `density_mapbox` -> `density_map`
	- `Scattermapbox` -> `Scattermap`
	- `mapbox_style` -> `map_style`

### Fixed
- **Runtime error fix**: removed unsupported `marker.line` usage on map marker legend traces
- **Deprecation cleanup**: eliminated Plotly Mapbox deprecation warnings in the Streamlit app

### Testing
- Full test suite passing after map overlay and migration updates

## 2026-03-16 — Dual Map Modes & Neighborhood Placeholder Estimates

### Added
- **Dual map modes in Streamlit**: `Neighborhood choropleth` (default) and `Continuous heatmap`
- **IDW placeholder estimation** for neighborhoods without direct sensor-period values
- **Coverage metadata fields** in dashboard metrics:
	- `coverage_source` (`direct`, `estimated_idw`, `unavailable`)
	- `estimated_sensor_count`
	- `estimated_nearest_km`
- **Neighborhood boundary overlay** in continuous heatmap mode for geographic orientation

### Changed
- **Choropleth rendering** now uses map-value columns that preserve direct measurements and only apply estimated values where direct period metrics are missing
- **Coverage QA tab** now surfaces direct vs estimated status and estimation diagnostics

### Testing
- Added dashboard tests for IDW enrichment behavior and unavailable fallback behavior in `tests/test_dashboard_data.py`
- Full test suite passing after feature integration

## 2026-02-28 — Pipeline Cleanup & Documentation

### Added
- **README.md** — Comprehensive project documentation with structure, setup, and analysis guide
- **CHANGELOG.md** — This file, tracking project progress
- **Pipeline file logging** — Each `run_pipeline.py` execution now writes a timestamped log to `logs/`
- **`export_neighborhoods_geojson.py`** added to pipeline steps (was missing)
- **`notebooks/complaint_air_correlation.ipynb`** — Guided correlation analysis notebook for novice analysts

### Fixed
- **Bug**: `BATCH_SIDE` typo in `extract_complaints.py` → corrected to `BATCH_SIZE`
- **`--skip-api` flag** in `run_pipeline.py` now correctly skips ALL extraction steps (previously only skipped 2 of 4, and 2 of those were non-functional stubs)

### Removed (non-functional stubs)
- **`extract_epa.py`** — EPA AirNow extraction was never implemented (placeholder only, always returned empty DataFrame). Open Air Chicago already provides the PM2.5 and NO2 data needed.
- **`clean_epa.py`** — Corresponding cleaner for non-existent EPA data
- **`extract_weather.py`** — Visual Crossing weather extraction was never implemented (placeholder only)
- **`clean_weather.py`** — Corresponding cleaner for non-existent weather data
- **`clean_census.py`** — Census cleaning was never implemented (placeholder only)
- **EPA and Weather config sections** removed from `config.ini`

### Changed
- **`run_pipeline.py`** — Restructured with separate `EXTRACT_STEPS` and `TRANSFORM_STEPS` lists for clarity; added dual console+file logging
- **`config.ini`** — Simplified to only Socrata and cleaning sections

---

## Status as of 2026-02-28

### Working Pipeline Steps
| Step | Status |
|------|--------|
| Extract 311 complaints | ✅ Working (Socrata API) |
| Extract Open Air sensor data | ✅ Working (Socrata API) |
| Clean complaints + assign nearest sensor | ✅ Working |
| Clean Open Air data | ✅ Working |
| Export neighborhoods GeoJSON | ✅ Working |
| Assign neighborhoods (point-in-polygon) | ✅ Working |
| Merge datasets | ✅ Working |
| Build neighborhood summary | ✅ Working |
| Load SQLite | ✅ Working |

### Data Coverage
- **Date range**: September 2025 – February 2026 (configurable in `config.ini`)
- **Sensors**: ~286 Open Air Chicago sensors
- **Pollutants**: PM2.5 daily mean, NO2 daily mean
- **Complaints**: CDPH Air Pollution Work Orders
- **Neighborhoods**: All 98 official Chicago neighborhoods

### Known Limitations
- Complaint-to-sensor assignment uses Haversine distance to the nearest sensor — neighborhoods without sensors have no direct air quality reading
- Sensor coverage varies; some neighborhoods have no sensors at all
- PM2.5 outlier flagging threshold is set at 150 µg/m³ (configurable)
