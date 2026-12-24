# Architecture

How the code behind the dashboard fits together. For a trace of one user action through the code, read [LIFE_OF_AN_INTERACTION.md](LIFE_OF_AN_INTERACTION.md); for extension recipes, read [HOW_TO.md](HOW_TO.md); for a runnable tour of the data layer with real data, open [notebooks/architecture_tour.ipynb](../notebooks/architecture_tour.ipynb).

## The big picture

Two programs share one folder of files. The **pipeline** turns public data into clean CSVs. The **dashboard** only reads those CSVs. They never call each other, and the only code they share is [aqi.py](../aqi.py).

The dashboard is split in two:

- **`aqcore/`**: everything the dashboard *computes*. It is plain pandas and numpy with no web framework, so it can be unit-tested and used from notebooks.
- **`dash_app/`**: everything the dashboard *shows*. It is built on Dash + dash-mantine-components and served by gunicorn.

```mermaid
flowchart LR
    subgraph Pipeline["Pipeline: python run_pipeline.py"]
        direction TB
        X[extract_*.py<br/>Socrata API] --> RAW[(data/raw/*.csv)]
        RAW --> CL[clean_*.py] --> AN[assign_neighborhoods.py<br/>merge_datasets.py<br/>build_neighborhood_summary.py]
    end
    AN --> CLEAN[(data/clean/<br/>complaints_cleaned.csv<br/>merged_complaints_air.csv<br/>neighborhood_summary.csv<br/>chicago_neighborhoods.geojson)]
    CLEAN --> LOAD

    subgraph Core["aqcore/ (no web framework)"]
        direction TB
        LOAD[loading.py] --> SEL[selection.py]
        SEL --> MET[metrics.py] --> EST[estimation.py]
        SEL --> KPI[kpis.py]
        WIN[windows.py] --> SEL
        ANA[analytics.py]
        REG[registry.py · state.py · palettes.py]
    end

    subgraph Web["dash_app/ (Dash + Mantine, gunicorn)"]
        direction TB
        DATA[data.py<br/>load once + LRU cache] --> CB[pages/* + state.py<br/>callbacks]
        CB --> FIG[figures/* · legend.py · panel.py]
        SHELL[shell.py layout] --> CB
    end

    SEL --> DATA
    ANA --> CB
    REG --> CB
    AQI[aqi.py] -.-> CL
    AQI -.-> Core
```

Things the diagram implies that are easy to miss:

- The dashboard reads only the four `data/clean` files above. It does not read the SQLite database or the optional EPA files.
- The data is loaded **once per process** (`dash_app/data.py`). The daily data commit reaches users because each commit triggers a redeploy, which restarts the process.
- `aqcore` never imports Dash, and `dash_app/figures/*` never import Dash either; they are pure figure builders.

## Module map

Every file starts with a docstring: **Purpose / Inputs / Outputs / Used by**. Read those first.

### `aqcore/` (compute)

| Module | Job |
|---|---|
| [loading.py](../aqcore/loading.py) | Read and validate the `data/clean` files. Loads only the columns the app uses and stores name columns as categoricals (34.8 MB → 6.3 MB in memory). Computes neighborhood centroids once. |
| [selection.py](../aqcore/selection.py) | `compute_selection(data, SelectionParams)` does everything for one window, neighborhood filter and IDW setting: map metrics, sensors, complaints, city-daily, KPIs. `compute_context_daily` builds the ≥90-day series for Trends and Lead-Lag. |
| [metrics.py](../aqcore/metrics.py) | Filter and aggregate (city-daily, sensor snapshot, neighborhood metrics, calendar fill). |
| [estimation.py](../aqcore/estimation.py) | Vectorized inverse-distance weighting for neighborhoods without a sensor. |
| [analytics.py](../aqcore/analytics.py) | Lead-lag correlations (with day-pair counts) and spike concordance. |
| [windows.py](../aqcore/windows.py) | Date rules: the latest complete day, presets, prior window, context window. |
| [kpis.py](../aqcore/kpis.py) | Headline AQI and KPI numbers versus the prior window. |
| [markers.py](../aqcore/markers.py) | Sensor marker sizes and size-legend bins. |
| [geo.py](../aqcore/geo.py) | Coverage-preserving GeoJSON simplification, rounding, centroids, distance matrix. |
| [palettes.py](../aqcore/palettes.py) | Theme tokens: 2 schemes (dark, light) × 2 visions (standard, colorblind-safe). |
| [colorcheck.py](../aqcore/colorcheck.py) | CVD simulation, CIEDE2000 and WCAG contrast, used by tests to keep palettes honest. |
| [registry.py](../aqcore/registry.py) | **The place to add metrics and layers.** Also holds labels, pollutants and map defaults. |
| [state.py](../aqcore/state.py) | `ViewState`, every selection the viewer makes, plus its URL query-string codec (shareable links). |

### `dash_app/` (show)

| Module | Job |
|---|---|
| [app.py](../dash_app/app.py) | Creates the app. Pre-render theme script (no flash of the wrong theme), `/geo/<name>` (simplified boundaries, cached forever) and `/healthz` routes, warm-up. |
| [shell.py](../dash_app/shell.py) | The persistent frame: header, the map (always mounted), summary panel, mobile bottom nav, filters, settings drawer, share, tour, stores. |
| [state.py](../dash_app/state.py) | How state flows: the state hub, preferences hub, theme resolution, URL sync, share link, navigation, tour. |
| [bindings.py](../dash_app/bindings.py) | Pure conversions between control values and `ViewState` or preferences (unit-tested). |
| [data.py](../dash_app/data.py) | Load once, LRU-cached selections, display GeoJSON, startup warm-up. |
| [pages/](../dash_app/pages) | One module per view: `map` (callbacks for the map in the shell), `trends`, `rankings`, `lag`, `coverage`. |
| [figures/](../dash_app/figures) | Pure Plotly builders: `map.py` and `charts.py`. |
| [legend.py](../dash_app/legend.py), [panel.py](../dash_app/panel.py) | The HTML map legend; the AQI/KPI/detail panel (a side column on desktop, a bottom sheet on phones). |
| [theming.py](../dash_app/theming.py) | Tokens → Plotly templates, Mantine theme, CSS variables. |
| [assets/](../dash_app/assets) | `app.css` (layout and responsive rules), `clientside.js` (browser-side callbacks), icons, the Source Code Pro font. |

### Layering rule

```
aqi.py  <-  aqcore/*                         (pandas/numpy; no Dash)
                 ^
        dash_app/figures, legend, panel      (Plotly/HTML builders; no callbacks)
                 ^
        dash_app/pages/*, state.py           (callbacks)
                 ^
        dash_app/shell.py, app.py            (layout + wiring)
```

## State: three kinds, three homes

| Kind | Store | Persisted where | Examples |
|---|---|---|---|
| What is being viewed | `app-state` (`ViewState`) | the **URL** (via `history.replaceState`) | dates, neighborhoods, metric, mode, layers, pollutant, spike %, IDW |
| How the viewer likes it | `prefs` | **localStorage** | dark/light/auto, colorblind mode, legend layout, map height, tour seen |
| Transient UI | small stores | memory | selected neighborhood, sheet open, map viewport, tour step |
| The device | `device` | memory (from media queries) | `touch` (charts scroll instead of zooming), `compact` (phone-width chart layouts); updates on rotation |

Every control that edits `app-state` has the id `{"type": "ctl", "field": ...}`, and every preference control has `{"type": "pref", "field": ...}`. One **hub callback** per store merges edits and pushes values back into whichever controls are mounted. Buttons such as "Filter to this neighborhood" or "Reset filters" write a small patch to `state-patch`, which the hub merges. That keeps exactly one writer per store.

A shared link (`?theme=light&vision=cvd`) overrides the viewer's saved theme only for that visit. Choosing a theme yourself clears the override.

## Core data shapes

| Name | One row is | Key columns |
|---|---|---|
| `merged` | one sensor on one day | `sensor_name`, `date`, `pm25_mean`, `no2_mean`, `lat`, `lon`, `complaint_count`, `pm25_spike`, `neighborhood` |
| `complaints` | one 311 complaint | `complaint_id`, `date`, `latitude`, `longitude`, `neighborhood`, `nearest_sensor` |
| `summary` | one neighborhood (all-time) | `neighborhood`, `sensor_count`, `has_sensor_coverage`, `total_complaints` |
| `city_daily` | one calendar day, citywide | `date`, `pm25_mean`, `no2_mean`, `complaint_count`, `spike_sensor_days` |
| `sensors` | one sensor, selected window | `lat`, `lon`, `pm25_mean`, `total_complaints`, `active_days`, `pm25_aqi` |
| `map_metrics` | one neighborhood, selected window | `*_period` (direct), `*_estimated` (IDW), `*_map_value` (shown), `coverage_source` |

`map_metrics` is the one to understand. `*_map_value` is the direct sensor average when one exists, otherwise the IDW estimate. `coverage_source` records which: `direct`, `estimated_idw` or `unavailable`.

## Glossary

- **Sensor day**: the city publishes 24-hour means over **UTC days**, so a sensor day runs 6 pm to 6 pm Chicago standard time (7 pm to 7 pm in summer). `scripts/clean_openair.py` labels each reading with the UTC date of its `startofperiod`. Complaints keep their Chicago date, so a complaint on day *D* is paired with the sensor day that covers 18 of its 24 hours.
- **Latest complete day**: the default window. It is the newest date on which at least half the usual number of sensors reported, so the headline AQI is a true 24-hour AQI.
- **Context window**: Trends and Lead-Lag need history. They use `[max(data_start, min(start, end − 89 days)), end]` and highlight your selection inside it.
- **Spike**: in the pipeline, `pm25_spike` flags a sensor-day above 35 µg/m³. In Lead-Lag, a *city-level* day counts as a spike when it is in the top N% of the context window.
- **Lead-lag**: correlation of PM2.5 on day *t* with complaints on day *t + lag*. Lags backed by fewer than 30 day-pairs are faded.
- **IDW**: inverse-distance weighting. A missing value is the weighted average of the *k* nearest sensors within the maximum distance, with weights `1 / distance^power`.
- **AQI**: EPA Air Quality Index (2024 PM2.5 breakpoints), from `aqi.py`. The colorblind-safe mode swaps the six category colors for `AQI_CVD_COLORS` and always shows category names.

## Design decisions worth knowing

- **The map never remounts.** It lives in the shell and is hidden (not removed) on other views, so zoom survives navigation and WebGL is not re-initialized.
- **No WebGL, simplified map.** The map's MapLibre traces need WebGL, and without it the map stays blank. The other views are SVG and are unaffected.
  - `window.aq.webgl()` asks for a WebGL context once per page, using MapLibre's own context attributes, and puts the result in the `webgl` store and `html[data-webgl]`.
  - When it fails, `build_map_figure(..., webgl=False)` draws the same layers as plain SVG geo traces (`Choropleth`, `Scattergeo`), with no street basemap. Heatmap mode becomes colored sensor dots.
  - A dismissible notice explains why.
  - If MapLibre still fails after the check passed, a listener catches its `Failed to initialize WebGL` rejection and reloads the page once with the simplified map. The result is remembered for the tab in `sessionStorage`. A reload is needed because `dcc.Graph` chains every redraw on the previous one, so the failed draw would block all later ones.
- **Geometry travels once.** The boundaries are simplified with `shapely.coverage_simplify`, which keeps shared borders shared, from 55.5k vertices to 6.9k. They are served from `/geo/neighborhoods-<hash>.geojson` with an immutable cache header, and figures reference that URL instead of embedding 1.3 MB on every update. Borders are a single transparent choropleth trace, not ~98 line traces.
- **Only what's visible is computed.** Each view's callbacks run only while it is mounted. The map callback skips re-rendering when its inputs did not change, for example when a Trends-only control moves.
- **Cached selections are small.** `compute_selection` returns aggregated frames only, never the filtered raw rows, so 32 cached selections cost little memory on a 512 MB instance.
- **Bound controls are created without a value.** A just-mounted control reports `None`, and the hub answers with the current state. Real edits are never `None`.
- **Popover and drawer contents stay mounted** (`keepMounted=True`). DMC discards prop updates sent to unmounted dropdown content, so without it a control would show stale values when opened.
- **Charts scroll first on touch screens.** plotly.js cancels the browser's touch scrolling whenever a drag mode is active, so `finish_chart` sets `dragmode=False` for touch devices (taps still show values). Each chart sits in a `chart_frame` whose Zoom button turns drag-to-zoom on in the browser, and whose Reset button re-renders the chart: a fresh figure is the original view. The server also resets the frame's class on every render, because `dcc.Graph` rewrites its own `figure` prop on every zoom and the browser cannot tell the two apart.
- **Phone taps on the map preview, they don't cover.** A tap selects the neighborhood and keeps the sheet down so Plotly's popup stays visible; the sheet's peek bar shows the neighborhood, and opening it puts that card first (CSS `order`).
- **No icon package or web fonts from third parties.** Icons are local SVGs drawn with CSS masks, so they follow the text color. The Terminal font (Source Code Pro, OFL) ships in `assets/fonts/`.

## Testing

| Layer | Where | What it proves |
|---|---|---|
| Golden snapshots | `tests/test_selection.py`, `tests/golden/` | `compute_selection` reproduces the original Streamlit logic exactly (with plain and categorical dtypes). |
| Vectorized IDW | `tests/test_estimation_vectorized.py` | Matches the original per-neighborhood loop (`tests/reference_idw.py`) on randomized cases. |
| Core units | `tests/test_dashboard_data.py`, `test_state_and_windows.py`, `test_geo.py`, `test_palettes.py`, `test_loading.py` | Aggregations, AQI, URL round trips, date rules, geometry, palette accessibility (contrast, colorblind distinctness). |
| Dash layer | `tests/test_dash_app.py` | Hubs, bindings, figure builders, legend, panel, routes, callbacks called directly. |
| Browser | `tests/e2e/test_browser.py` (`pytest -m e2e`) | Real Chromium at desktop, tablet and phone sizes: map above the fold (and MapLibre actually started), no horizontal scroll, every view renders, theme persistence, share links, the map staying mounted, the simplified map without WebGL. |
| Pipeline | `tests/test_*.py` for scripts | Cleaning and spatial-assignment logic. |
