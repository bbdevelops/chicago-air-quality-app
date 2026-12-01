# Life of an interaction

This page follows two actions through the code in the order they run: **a cold page load** and **picking the 7D date preset**. Open [dash_app/state.py](../dash_app/state.py) and [dash_app/pages/map.py](../dash_app/pages/map.py) next to it.

Unlike the old Streamlit app, nothing reruns "the whole script". Each callback runs when one of its inputs changes, and only callbacks whose components are on screen run at all.

## 1. Cold start (the process starts)

1. gunicorn imports `dash_app.wsgi`, which imports [app.py](../dash_app/app.py). That creates the Dash app, imports `state.py` and the page modules (registering every callback and page), and calls `warm()`.
2. `warm()` ([data.py](../dash_app/data.py)) loads `data/clean/*` once. `aqcore.loading` reads only the needed columns and uses categoricals. It then loads the prebuilt display GeoJSON from `dash_app/_build/` (written by `scripts/build_assets.py` during the Docker build) and computes the default selection and context series into the LRU caches.
3. `/healthz` answers immediately and never touches the data. Render's health check and the keep-warm pinger use it.

## 2. First page load (a browser arrives)

1. The HTML includes a tiny **pre-render script** ([app.py](../dash_app/app.py)). It reads the saved theme from localStorage, or `?theme=`/`?vision=` from a shared link, and sets `data-mantine-color-scheme` / `data-vision` on `<html>` before anything paints, so a dark-mode user never sees a white flash. The generated CSS variables are inline in the same `<head>`.
2. Dash requests the layout. `serve_layout()` returns the shell ([shell.py](../dash_app/shell.py)). Every state-bound control is created **without a value**.
3. Initial callbacks run:
   - **State hub** (`state_hub` in `state.py`): `app-state` is empty, so it parses the URL query (`ViewState.from_query`, which drops invalid values), then fills every mounted control from the state.
   - **Preferences hub** (`prefs_hub`): reads `prefs` from localStorage, normalizes it (stale or tampered values are dropped), and fills the Settings controls.
   - **Theme** (clientside `resolveTheme` in [clientside.js](../dash_app/assets/clientside.js)): shared-link override, then saved preference, then default (dark, standard). Writes `theme` and sets Mantine's `forceColorScheme`.
   - **Map, legend, panel** (`pages/map.py`): ask `dash_app.data.selection_for(state)`, which is a cache hit thanks to the warm-up, then build the figure (geometry by URL), the legend and the panel.
   - **URL sync**: `url_query` encodes the state (`ViewState.to_query`, non-defaults only). The clientside `syncUrl` writes it with `history.replaceState`, so there is no navigation and no history entry.
4. The browser fetches `/geo/neighborhoods-<hash>.geojson` **once** (36 KB gzipped) and caches it permanently. The hash changes only if the boundaries change.

## 3. The user picks "7D"

1. The preset `SegmentedControl` (`{"type": "ctl", "field": "preset"}`) changes value.
2. **State hub** runs. `bindings.control_changes("preset", "7d")` turns it into `{"start": end − 6 days, "end": latest complete day}`. `ViewState.with_changes` validates it. The hub returns the new `app-state` and pushes matching values into the other mounted controls: the date picker now shows the 7-day range, and the preset still shows 7D.
3. Everything that reads `app-state` reacts:
   - `url_query` → `syncUrl`: the address bar gains `?s=…&e=…`.
   - `render_map`: a new `SelectionParams` → `compute_selection` (≈20–30 ms) → a new figure. The geometry is a URL, so the payload is small, and `uirevision` keeps the viewer's zoom.
   - `render_legend`, `render_panel`: new numbers. The KPI deltas now say "vs prior 7 days".
   - `filter_summary`: the header chip reads "Aug 12 – Aug 18, 2026".
   - Trends, Rankings, Lead-Lag and Coverage callbacks are **not mounted** on the map view, so they don't run. They compute when you open them, often from cache.
4. If only a Trends control had changed (say, the pollutant), `render_map` would compare its key and return `no_update`. Nothing is sent.

## Where things are cached

| Cache | Key | Size | Notes |
|---|---|---|---|
| `_cached_selection` | `SelectionParams` (window, neighborhoods, IDW) | 32 entries | Aggregated frames only; treat as read-only. |
| `_cached_context` | window + neighborhoods | 16 entries | ≥90-day city-daily series. |
| `info()` | — | 1 | Data bounds, default day, names. |
| `/geo/...` | content hash | browser cache | `Cache-Control: immutable`. |

## Debugging tips

- `DASH_DEBUG=1 python -m dash_app` starts the dev server with the Dash dev tools: a callback graph and per-callback timings.
- Every callback is a plain function. Call it from a test with the inputs it receives, as `tests/test_dash_app.py` does.
- Data looks wrong? Reproduce it in a notebook with `aqcore` alone: `load_pipeline_data()`, then `compute_selection(data, SelectionParams(...))`.
