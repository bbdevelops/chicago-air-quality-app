"""Dash layer: state hub, bindings, figure builders, legend, panel, routes and callbacks (called directly).

Runs against the synthetic data (dash_app.data.set_data_for_tests), so it needs no pipeline outputs.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from dash import no_update

from aqcore.palettes import get_tokens
from aqcore.registry import COLUMN_LABELS, DETAIL_COLUMNS
from aqcore.state import ViewState
from aqi import AQI_CVD_COLORS, AQI_LABELS
from dash_app import data as app_data
from tests.synthetic import build_synthetic_pipeline_data

DARK = get_tokens("dark", "standard")
LIGHT_CVD = get_tokens("light", "cvd")
GEO_URL = "/geo/neighborhoods-test.geojson"


@pytest.fixture(autouse=True)
def synthetic_app_data():
    app_data.set_data_for_tests(build_synthetic_pipeline_data())
    yield
    app_data.set_data_for_tests(None)


@pytest.fixture(scope="module")
def dash_app():
    from dash_app.app import app

    return app


def _texts(component) -> list[str]:
    """All strings inside a Dash component tree."""
    out: list[str] = []

    def walk(node):
        if node is None:
            return
        if isinstance(node, str):
            out.append(node)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)
        else:
            walk(getattr(node, "children", None))

    walk(component)
    return out


# ── Data access ─────────────────────────────────────────────────────────────
def test_info_and_default_day_come_from_the_data() -> None:
    meta = app_data.info()
    assert (meta.start, meta.end, meta.default_day) == (date(2026, 1, 1), date(2026, 2, 14), date(2026, 2, 14))
    assert meta.neighborhoods == ("A", "B", "C")


def test_selections_are_cached_per_parameters() -> None:
    a = app_data.selection_for(ViewState())
    assert app_data.selection_for(ViewState(metric="no2")) is a  # metric does not affect the data
    assert app_data.selection_for(ViewState(idw_k=1)) is not a


# ── Bindings + state hub ────────────────────────────────────────────────────
def test_hub_initializes_from_the_url_and_fills_mounted_controls(dash_app) -> None:
    from dash_app.state import hub_step

    controls = [("metric", None), ("preset", None), ("window", None), ("neighborhoods", None)]
    state, values = hub_step(None, "?m=no2&n=B&n=Atlantis", controls, set(), None)
    assert state.metric == "no2" and state.neighborhoods == ("B",)
    assert values == ["no2", "latest", ["2026-02-14", "2026-02-14"], ["B"]]


def test_hub_merges_user_edits_and_ignores_mount_nones(dash_app) -> None:
    from dash_app.state import INIT_KEY, hub_step

    current = {**ViewState().to_dict(), INIT_KEY: True}
    controls = [("metric", "pm25"), ("mode", None), ("preset", "7d")]
    state, values = hub_step(current, "", controls, {"metric", "mode", "preset"}, None)
    assert state.metric == "pm25" and state.mode == "choropleth"
    assert (state.start, state.end) == (date(2026, 2, 8), date(2026, 2, 14))
    assert values == ["pm25", "choropleth", "7d"]


def test_hub_leaves_a_half_picked_date_range_alone(dash_app) -> None:
    from dash_app.state import INIT_KEY, hub_step

    current = {**ViewState().to_dict(), INIT_KEY: True}
    state, values = hub_step(current, "", [("window", ["2026-01-05", None])], {"window"}, None)
    assert state.start is None and values == [no_update]


def test_hub_applies_patches(dash_app) -> None:
    from dash_app.state import INIT_KEY, hub_step

    current = {**ViewState(neighborhoods=("A",)).to_dict(), INIT_KEY: True}
    state, _ = hub_step(current, "", [], set(), {"neighborhoods": (), "start": None, "end": None})
    assert state.neighborhoods == ()


def test_latest_day_preset_stays_implicit_in_the_url() -> None:
    from dash_app.bindings import control_changes

    bounds = (date(2026, 1, 1), date(2026, 2, 14))
    assert control_changes("preset", "latest", bounds=bounds, default_day=date(2026, 2, 14)) == {
        "start": None, "end": None,
    }
    assert control_changes("preset", "custom", bounds=bounds, default_day=date(2026, 2, 14)) is None


def test_prefs_are_normalized() -> None:
    from dash_app.bindings import PREF_DEFAULTS, apply_pref_changes, normalize_prefs

    assert normalize_prefs(None) == PREF_DEFAULTS
    bad = {"appearance": "neon", "legend_bar_px": 999, "map_height_px": "800", "show_tour": "yes"}
    prefs = normalize_prefs(bad)
    assert prefs["appearance"] == "dark" and prefs["legend_bar_px"] == 14 and prefs["map_height_px"] == 800
    assert prefs["show_tour"] is True
    assert apply_pref_changes(prefs, {"vision": "cvd"})["vision"] == "cvd"


# ── Map figure + legend ─────────────────────────────────────────────────────
def _names(fig) -> list[str]:
    return [trace.name for trace in fig.data]


def test_choropleth_map_uses_one_boundary_trace_and_no_layout_layers() -> None:
    from dash_app.figures.map import build_map_figure

    selection = app_data.selection_for(ViewState())
    fig = build_map_figure(selection, ViewState(), DARK, GEO_URL, boundary_neighborhoods=("A", "B", "C"))
    names = _names(fig)
    assert names.count("Boundaries") == 1
    assert "Neighborhoods" in names and "Sensors" in names and "Sensor halo" in names
    assert not fig.layout.map.layers
    assert fig.layout.coloraxis.showscale is False and fig.layout.showlegend is False
    assert all(t.geojson == GEO_URL for t in fig.data if t.type == "choroplethmap")
    assert (fig.layout.coloraxis.cmin, fig.layout.coloraxis.cmax) == (0, 500)  # AQI is absolute
    sensors = next(t for t in fig.data if t.name == "Sensors")
    assert set(sensors.customdata) <= {"A", "B"}  # tapping a sensor selects its neighborhood


def test_heatmap_mode_and_layers() -> None:
    from dash_app.figures.map import build_map_figure

    state = ViewState(mode="heatmap", metric="pm25", layers=("complaints",), start=date(2026, 1, 1), end=date(2026, 1, 31))
    fig = build_map_figure(app_data.selection_for(state), state, DARK, GEO_URL)
    names = _names(fig)
    assert names[0] == "Heatmap" and "Complaints" in names and "Sensors" not in names
    assert names.count("Boundaries") == 1


def test_unavailable_neighborhoods_stay_visible_and_clickable() -> None:
    from dash_app.figures.map import build_map_figure

    state = ViewState(idw_max_km=2)  # C is ~7 km from both sensors -> unavailable
    fig = build_map_figure(app_data.selection_for(state), state, DARK, GEO_URL)
    no_data = next(t for t in fig.data if t.name == "No data")
    assert list(no_data.locations) == ["C"]


def test_without_webgl_the_same_layers_are_drawn_as_plain_svg() -> None:
    """Browsers that cannot start WebGL get a simplified map (MapLibre would leave it blank)."""
    from dash_app.figures.map import build_map_figure

    state = ViewState(
        layers=("sensors", "complaints"), idw_max_km=2, start=date(2026, 1, 1), end=date(2026, 1, 31)
    )
    selection = app_data.selection_for(state)
    full = build_map_figure(selection, state, DARK, GEO_URL, selected_neighborhood="A")
    simple = build_map_figure(selection, state, DARK, GEO_URL, selected_neighborhood="A", webgl=False)
    assert _names(simple) == _names(full)  # same layers, same order
    assert "No data" in _names(simple) and "Selected" in _names(simple) and "Complaints" in _names(simple)
    assert {t.type for t in simple.data} == {"choropleth", "scattergeo"}
    layout = simple.to_plotly_json()["layout"]
    assert "map" not in layout  # no MapLibre subplot and no basemap tiles
    assert layout["geo"]["fitbounds"] == "locations" and layout["geo"]["visible"] is False
    for trace in (t for t in simple.data if t.type == "choropleth"):
        assert (trace.geojson, trace.featureidkey, trace.locationmode) == (
            GEO_URL, "properties.neighborhood", "geojson-id",
        )
    assert simple.layout.coloraxis == full.layout.coloraxis  # same colors, so the HTML legend still applies
    sensors = [next(t for t in fig.data if t.name == "Sensors") for fig in (full, simple)]
    assert list(sensors[1].customdata) == list(sensors[0].customdata)  # tapping a sensor still selects


def test_without_webgl_heatmap_mode_shows_colored_sensor_dots() -> None:
    from dash_app.figures.map import build_map_figure

    state = ViewState(mode="heatmap", metric="pm25", start=date(2026, 1, 1), end=date(2026, 1, 31))
    fig = build_map_figure(app_data.selection_for(state), state, DARK, GEO_URL, webgl=False)
    heat = fig.data[0]
    assert (heat.type, heat.name, heat.marker.coloraxis) == ("scattergeo", "Heatmap", "coloraxis")
    assert len(heat.lat) > 0 and not any(t.type == "densitymap" for t in fig.data)


def test_legend_shows_named_aqi_categories_in_the_active_palette() -> None:
    from dash_app.legend import legend_children

    state = ViewState()
    children = legend_children(app_data.selection_for(state), state, LIGHT_CVD)
    text = " ".join(_texts(children))
    for label in AQI_LABELS:
        assert label in text
    swatches = [c for c in children[1].children[0].children if hasattr(c, "children")]
    colors = [row.children[0].style["background"] for row in swatches]
    assert tuple(colors) == AQI_CVD_COLORS


def test_legend_gradient_matches_the_map_range() -> None:
    from dash_app.figures.map import color_range, format_value
    from dash_app.legend import legend_children

    state = ViewState(metric="pm25")
    selection = app_data.selection_for(state)
    lo, hi = color_range(__import__("aqcore.registry").registry.METRICS["pm25"], "choropleth", selection)
    text = " ".join(_texts(legend_children(selection, state, DARK)))
    assert format_value(__import__("aqcore.registry").registry.METRICS["pm25"], lo) in text
    assert format_value(__import__("aqcore.registry").registry.METRICS["pm25"], hi) in text


# ── Panel ───────────────────────────────────────────────────────────────────
def test_panel_has_aqi_card_kpis_and_detail() -> None:
    from dash_app.panel import panel_children

    selection = app_data.selection_for(ViewState())
    children = panel_children(selection, DARK, "C", date(2026, 2, 14))
    text = " ".join(_texts(children))
    assert "Air Quality Index" in text and selection.kpis.aqi_label in text
    assert "vs prior day" in text
    for col in DETAIL_COLUMNS:
        assert COLUMN_LABELS[col] in text
    assert "Estimated from nearby sensors" in text


# ── Analysis charts ─────────────────────────────────────────────────────────
def test_trend_highlights_the_selection_and_calendar_labels_every_day() -> None:
    from dash_app.figures.charts import calendar_figure, split_title, trend_figure

    ctx_series = app_data.context_for(ViewState())
    trend = trend_figure(ctx_series.city_daily, pollutant="pm25", chart_style="area", tokens=DARK,
                         highlight=(date(2026, 2, 14), date(2026, 2, 14)))
    assert len(trend.layout.shapes) == 1
    fig, title = split_title(trend)
    assert title and fig.layout.title.text is None
    cal = calendar_figure(ctx_series.city_daily, month="2026-01", metric="pm25", tokens=DARK)
    assert len(cal.layout.annotations) == 31


def test_lag_chart_fades_unreliable_lags() -> None:
    from dash_app.figures.charts import lag_figure

    lag_df = pd.DataFrame({"lag_days": [-1, 0, 1], "correlation": [0.1, 0.2, -0.3], "n_pairs": [44, 45, 10]})
    fig = lag_figure(lag_df, tokens=DARK)
    assert list(fig.data[0].marker.opacity) == [1.0, 1.0, 0.3]
    assert fig.layout.yaxis.fixedrange is True  # the symmetric r axis is deliberate; zoom works along x only


def test_touch_screens_get_scroll_friendly_charts() -> None:
    """Issue #5: plotly.js only cancels touch scrolling while a drag mode is on, so touch charts start with none."""
    from dash_app.figures.charts import empty_figure, finish_chart, rankings_figure

    def fig():
        return rankings_figure(app_data.selection_for(ViewState()).map_metrics, pollutant="pm25", tokens=DARK)

    assert finish_chart(fig(), {"touch": True, "compact": True}).layout.dragmode is False
    assert finish_chart(fig(), {"touch": False, "compact": False}).layout.dragmode == "zoom"
    assert finish_chart(fig(), None).layout.dragmode == "zoom"  # before the browser reports the device
    locked = finish_chart(fig(), {"touch": False}, zoomable=False)
    assert locked.layout.dragmode is False and locked.layout.xaxis.fixedrange and locked.layout.yaxis.fixedrange
    assert empty_figure(DARK, "nothing").layout.dragmode is False


def test_trend_legend_cannot_spill_out_and_the_axis_ends_with_the_data() -> None:
    from dash_app.figures.charts import trend_figure

    daily = app_data.context_for(ViewState()).city_daily
    fig = trend_figure(daily, pollutant="pm25", chart_style="line", tokens=DARK,
                       highlight=(date(2026, 2, 14), date(2026, 2, 14)))
    assert fig.layout.legend.yref == "container" and fig.layout.legend.yanchor == "top"
    label = fig.layout.annotations[0]
    assert label.text == "Your selection" and label.xanchor == "right"  # extends left, inside the data
    assert fig.layout.yaxis.title.text and fig.layout.yaxis2.title.text
    compact = trend_figure(daily, pollutant="pm25", chart_style="line", tokens=DARK, compact=True)
    assert compact.layout.yaxis.title.text is None and compact.layout.yaxis2.title.text is None
    assert "µg/m³" in compact.data[1].name  # the unit moves into the legend


def test_every_chart_has_an_explicit_height() -> None:
    """Without layout.height, a zoom collapses the graph's container and the next section covers the chart."""
    from dash_app.figures.charts import (
        calendar_figure,
        empty_figure,
        lag_figure,
        rankings_figure,
        spike_figure,
        trend_figure,
    )

    daily = app_data.context_for(ViewState()).city_daily
    lag_df = pd.DataFrame({"lag_days": [0, 1], "correlation": [0.2, 0.1], "n_pairs": [40, 40]})
    spike_df = pd.DataFrame({"offset_day": [-1, 0, 1], "mean_complaints": [1.0, 2.0, 1.5]})
    figures = [
        trend_figure(daily, pollutant="pm25", chart_style="line", tokens=DARK),
        trend_figure(daily, pollutant="pm25", chart_style="line", tokens=DARK, compact=True),
        calendar_figure(daily, month="2026-01", metric="pm25", tokens=DARK),
        rankings_figure(app_data.selection_for(ViewState()).map_metrics, pollutant="pm25", tokens=DARK),
        lag_figure(lag_df, tokens=DARK),
        spike_figure(spike_df, 1.0, top_pct=10, tokens=DARK),
        empty_figure(DARK, "nothing"),
    ]
    assert all(fig.layout.height for fig in figures)


def test_compact_calendar_gives_the_grid_the_full_width() -> None:
    from dash_app.figures.charts import calendar_figure

    daily = app_data.context_for(ViewState()).city_daily
    wide = calendar_figure(daily, month="2026-01", metric="pm25", tokens=DARK)
    assert wide.layout.yaxis.showticklabels is True and wide.data[0].y[0].startswith("Week of")
    assert wide.data[0].colorbar.orientation is None  # unchanged: vertical scale on the right
    compact = calendar_figure(daily, month="2026-01", metric="pm25", tokens=DARK, compact=True)
    assert compact.layout.yaxis.showticklabels is False
    assert compact.data[0].colorbar.orientation == "h" and compact.data[0].colorbar.yref == "container"
    assert len(compact.layout.annotations) == 31  # every cell still shows its day number


def test_chart_frames_have_zoom_and_reset_controls(dash_app) -> None:
    from dash_app.pages import lag, rankings, trends

    ids_in = {}
    for module in (trends, rankings, lag):
        layout = module.layout()

        def walk(node):
            if node is None or isinstance(node, (str, int, float)):
                return
            if isinstance(node, (list, tuple)):
                for item in node:
                    walk(item)
                return
            node_id = getattr(node, "id", None)
            if isinstance(node_id, str):
                ids_in[node_id] = node
            walk(getattr(node, "children", None))

        walk(layout)
    for name in ("trends", "rankings", "lag", "spike"):
        assert {f"{name}-frame", f"{name}-graph", f"{name}-zoom", f"{name}-reset"} <= set(ids_in)
    assert "calendar-graph" in ids_in and "calendar-zoom" not in ids_in  # the calendar never zooms


def test_rankings_height_grows_with_rows() -> None:
    from dash_app.figures.charts import rankings_figure

    fig = rankings_figure(app_data.selection_for(ViewState()).map_metrics, pollutant="pm25", tokens=DARK)
    assert fig.layout.height == 90 + 30 * 2  # A and B have direct readings; C (estimated) is not ranked


# ── Callbacks called directly ───────────────────────────────────────────────
def test_map_callback_skips_identical_rerenders(dash_app) -> None:
    from dash_app.pages.map import render_map

    theme = {"scheme": "dark", "vision": "standard", "id": "dark-standard"}
    state = {**ViewState().to_dict(), "__init__": True}
    fig, key = render_map(state, theme, None, 0, None, None)
    assert fig is not no_update
    assert render_map(state, theme, None, 0, None, key) == (no_update, no_update)
    pollutant_only = {**state, "pollutant": "no2"}  # a Trends control: the map must not re-render
    assert render_map(pollutant_only, theme, None, 0, None, key) == (no_update, no_update)


def test_map_callback_switches_to_the_simplified_map_without_webgl(dash_app) -> None:
    from dash_app.pages.map import render_map

    theme = {"scheme": "dark", "vision": "standard", "id": "dark-standard"}
    state = {**ViewState(map_zoom=12.5, map_lat=41.9, map_lon=-87.7).to_dict(), "__init__": True}
    full, full_key = render_map(state, theme, None, 0, None, None)  # not checked yet: the full map
    assert full.layout.map.zoom == 12.5
    assert render_map(state, theme, None, 0, True, full_key) == (no_update, no_update)
    simple, simple_key = render_map(state, theme, None, 0, False, full_key)
    assert simple is not no_update and simple_key != full_key
    assert {t.type for t in simple.data} <= {"choropleth", "scattergeo"}
    assert "map" not in simple.to_plotly_json()["layout"]  # the saved MapLibre view is not applied
    assert simple.layout.uirevision != full.layout.uirevision


def test_tapping_the_map_selects_without_raising_the_sheet(dash_app) -> None:
    """Issue #5: the sheet stays down so the tap's popup stays visible (and an open sheet collapses)."""
    from dash_app.pages.map import select_neighborhood

    assert select_neighborhood({"points": [{"location": "A"}]}) == ("A", False)
    assert select_neighborhood({"points": [{"customdata": "B", "lat": 41.2}]}) == ("B", False)  # a sensor
    assert select_neighborhood({"points": [{}]}) == (no_update, no_update)


def test_peek_bar_previews_the_tapped_neighborhood() -> None:
    from dash_app.panel import peek_summary

    selection = app_data.selection_for(ViewState())
    children, label = peek_summary(selection, DARK, "pm25", "A")
    text = " ".join(_texts(children))
    assert "A" in text and "PM2.5" in text and "Details" in text
    assert label == "Show details for A"
    children, label = peek_summary(selection, DARK, "aqi", "A")
    assert selection.map_metrics.set_index("neighborhood").loc["A", "pm25_aqi_map_value"] >= 0
    assert any(t.startswith(" · ") and "PM2.5" not in t for t in _texts(children))  # AQI metric: category name
    children, label = peek_summary(selection, DARK, "pm25", None)
    assert selection.kpis.aqi_label in " ".join(_texts(children)) and label == "Show air quality summary"
    _children, label = peek_summary(selection, DARK, "pm25", "Atlantis")  # outside the filter: citywide
    assert label == "Show air quality summary"


def test_share_query_has_explicit_dates_theme_and_map_view(dash_app) -> None:
    from dash_app.state import share_query

    state = {**ViewState(metric="pm25").to_dict(), "__init__": True}
    theme = {"scheme": "light", "vision": "cvd", "appearance": "light"}
    query = share_query(state, theme, {"zoom": 11.5, "lat": 41.88, "lon": -87.63}, True)
    restored = ViewState.from_query(query)
    assert (restored.start, restored.end) == (date(2026, 2, 14), date(2026, 2, 14))
    assert (restored.metric, restored.appearance, restored.vision, restored.map_zoom) == ("pm25", "light", "cvd", 11.5)
    assert "z=" not in share_query(state, theme, {"zoom": 11.5, "lat": 41.88, "lon": -87.63}, False)


def test_filter_summary_and_lag_callout_wording(dash_app) -> None:
    from dash_app.pages.lag import strongest_lag_text
    from dash_app.state import filter_summary

    text = " ".join(_texts(filter_summary({**ViewState(neighborhoods=("A", "B")).to_dict()})))
    assert "Feb 14, 2026" in text and "2 neighborhoods" in text
    assert "follow PM2.5 by 2 days" in strongest_lag_text(2, 0.42, 80) and "moderate" in strongest_lag_text(2, 0.42, 80)
    assert "same day" in strongest_lag_text(0, 0.1, 80)


# ── App, routes, theme CSS ──────────────────────────────────────────────────
def test_routes_layout_and_pages(dash_app) -> None:
    import dash

    client = dash_app.server.test_client()
    assert client.get("/healthz").data == b"ok"
    name = app_data.display_geojson_name()
    response = client.get(f"/geo/{name}")
    assert response.status_code == 200 and "immutable" in response.headers["Cache-Control"]
    assert client.get("/_dash-layout").status_code == 200
    paths = {p["path"] for p in dash.page_registry.values()}
    assert {"/", "/trends", "/rankings", "/lag", "/coverage"} <= paths


def test_theme_css_covers_both_schemes_and_the_default_look() -> None:
    from dash_app.theming import plotly_template, theme_css

    css = theme_css()
    assert 'data-mantine-color-scheme="dark"' in css and 'data-mantine-color-scheme="light"' in css
    assert "--aq-accent: #00ff41" in css and "--aq-app-bg: #0a0a0a" in css
    assert plotly_template("dark-standard").layout.paper_bgcolor == "#0a0a0a"
