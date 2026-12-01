# How to extend the dashboard

Step-by-step recipes. Each one lists the files you touch, in order. Finish with `ruff check .`, `pytest` and, for UI changes, `pytest -m e2e`.

Background: [ARCHITECTURE.md](ARCHITECTURE.md) (module map, state model) and [LIFE_OF_AN_INTERACTION.md](LIFE_OF_AN_INTERACTION.md) (execution order).

## Add a map metric

1. **Make sure the columns exist.**
   - A neighborhood-level column in `Selection.map_metrics` for the choropleth. It is built in [aqcore/metrics.py](../aqcore/metrics.py) `build_neighborhood_metrics`, in [aqcore/estimation.py](../aqcore/estimation.py) if it needs IDW, or in [aqcore/selection.py](../aqcore/selection.py).
   - A sensor-level column in `Selection.sensors` for the heatmap (`build_sensor_snapshot`).
2. **Register it.** Add one `Metric(...)` entry to `METRICS` in [aqcore/registry.py](../aqcore/registry.py): `id` (URL slug), `label`, `short_label` (chip text), `unit`, both columns, `scale_kind` (`aqi` uses the fixed EPA 0–500 categories; `sequential` and `count` use the theme ramp), and `value_format`.

   That's it. The metric chips, legend, hover text, URL parsing (`?m=<id>`) and tests all read the registry.
3. **Optional.** Add a label to `COLUMN_LABELS` and the column to `DETAIL_COLUMNS` to show it in the neighborhood detail card and the Coverage table.

## Add a map layer

1. Add a `Layer(...)` entry to `LAYERS` in [aqcore/registry.py](../aqcore/registry.py). `default_on` controls whether it is on for new visitors.
2. Draw it in `build_map_figure` in [dash_app/figures/map.py](../dash_app/figures/map.py) inside `if "<id>" in state.layers:`. Use `hovertemplate`, not `hoverinfo="skip"`, if it should be clickable.
3. If it needs a legend entry, add it in [dash_app/legend.py](../dash_app/legend.py).

The Layers chips are generated from the registry.

## Add a view (tab)

1. Create `dash_app/pages/my_view.py`, modeled on [rankings.py](../dash_app/pages/rankings.py):
   - a `layout()` function;
   - `dash.register_page(__name__, layout=layout, path="/my-view", name=..., nav_label=..., icon=..., order=...)`. Always pass an explicit `path=`.
   - callbacks with `Input(ids.APP_STATE, "data")` and `Input(ids.THEME, "data")`.
   - charts go in `chart_frame("my-chart")` from [components](../dash_app/components/__init__.py) (title row plus
     Zoom / Reset zoom buttons). For a zoomable chart, also:
     - call `register_chart_frame("my-chart")` once at import time;
     - give the render callback `Input(ids.DEVICE, "data")`, `Input("my-chart-reset", "n_clicks")`,
       `frame_reset("my-chart")` as an output (return `FRAME_CLASS`) and
       `prevent_initial_call="initial_duplicate"`;
     - pass the figure through `finish_chart(fig, device)`, which sets the touch-friendly drag mode.

     Give the figure an explicit `height` and let its axes autorange: Reset and double-click restore the original
     view, and a chart without a height collapses after a zoom. Fix an axis on purpose with `fixedrange=True`.
     Copy [rankings.py](../dash_app/pages/rankings.py).
2. Import the module in [dash_app/app.py](../dash_app/app.py) next to the other pages.
3. Add an icon SVG to `dash_app/assets/icons/` and an `.aq-icon-<name>` line in `assets/app.css` if you need a new one.

The header tabs and the phone bottom nav are built from `dash.page_registry`.

## Add a control that changes what is viewed

1. Add the field to `ViewState` in [aqcore/state.py](../aqcore/state.py), with a default, a URL key in `_KEYS` and validation in `_validated`.
2. Create the control **without a `value`**, with id `ids.ctl("<field>")`. `components.segmented(...)` does this for you.
3. Only if the control's value differs from the state's representation (like `preset` or `window`), add a conversion to `control_changes` / `control_value` in [dash_app/bindings.py](../dash_app/bindings.py).
4. Read `state.<field>` in the callbacks that need it.

The state hub handles merging, URL sync and share links.

## Add a viewer preference (Settings)

1. Add a default to `PREF_DEFAULTS` and a validation rule to `_PREF_CHOICES` or `_PREF_RANGES` in [dash_app/bindings.py](../dash_app/bindings.py).
2. Add the control to the settings drawer in [dash_app/shell.py](../dash_app/shell.py) with id `ids.pref("<field>")` (value) or `ids.pref_check("<field>")` (switch).
3. Read it with `normalize_prefs(prefs)[...]` in callbacks that take `Input(ids.PREFS, "data")`.

## Change colors or add a theme variant

All colors live in [aqcore/palettes.py](../aqcore/palettes.py) (`ThemeTokens`). The CSS variables, Plotly templates, legend gradients and grid themes are derived from them.

- Keep **dark + standard** identical to the original Terminal look. `tests/test_palettes.py` checks it.
- The colorblind AQI colors are `AQI_CVD_COLORS` in [aqi.py](../aqi.py). Any change must pass the CIEDE2000 distinctness tests in `tests/test_palettes.py`.

## Add a data file

1. Add its path and column check to [aqcore/loading.py](../aqcore/loading.py) and carry it on `PipelineData`.
2. Use it in `aqcore` (never load files from `dash_app`).
3. Add it to the `COPY data/clean/` scope in the Dockerfile if it lives elsewhere.

## Re-record golden snapshots

Only for an **intentional** change to what `compute_selection` returns:

```bash
python -m tests.golden.record
```

Review the JSON diff before committing it.
