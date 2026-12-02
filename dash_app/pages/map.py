"""Map view ("/"): the map itself lives in the shell; this page registers the route and the map callbacks.

Purpose: render the map figure, legend and summary panel for the current state; handle neighborhood clicks,
         viewport reset, the mobile bottom sheet and the map-height preference.
Inputs:  app-state, theme, prefs, selected neighborhood, map clicks.
Outputs: map figure, legend, panel content, selection/patch stores.
Used by: imported by dash_app.app (registers the page and callbacks).
"""

from __future__ import annotations

import dash
from dash import Input, Output, State, callback, clientside_callback, ctx, html, no_update

from aqcore.palettes import get_tokens
from aqcore.state import ViewState
from dash_app import ids
from dash_app.bindings import normalize_prefs
from dash_app.data import display_geojson_name, info, selection_for
from dash_app.figures.map import build_map_figure
from dash_app.legend import legend_children, legend_class, legend_style
from dash_app.panel import panel_children, peek_summary
from dash_app.state import patch


def layout(**_query):
    return html.Div(className="map-page-placeholder")


dash.register_page(
    __name__,
    layout=layout,
    path="/",
    name="Map",
    nav_label="Map",
    icon="map",
    order=0,
    title="Chicago Air Quality Explorer",
    description="Neighborhood air quality map",
)


def _tokens(theme: dict | None):
    theme = theme or {}
    return get_tokens(theme.get("scheme"), theme.get("vision"))


def geojson_url() -> str:
    return dash.get_relative_path(f"/geo/{display_geojson_name()}")


@callback(
    Output(ids.MAP_GRAPH, "figure"),
    Output(ids.MAP_KEY, "data"),
    Input(ids.APP_STATE, "data"),
    Input(ids.THEME, "data"),
    Input(ids.SELECTED_HOOD, "data"),
    Input(ids.MAP_UIREV, "data"),
    Input(ids.WEBGL, "data"),
    State(ids.MAP_KEY, "data"),
)
def render_map(state_dict, theme, selected, uirev, webgl, last_key):
    if not state_dict or not theme:
        return no_update, no_update
    state = ViewState.from_dict(state_dict)
    tokens = _tokens(theme)
    selection = selection_for(state)
    webgl = webgl is not False  # not known yet -> the full map, as before the check existed
    key = [
        str(selection.params), state.metric, state.mode, list(state.layers), tokens.id, selected, uirev,
        state.map_zoom, state.map_lat, state.map_lon, webgl,
    ]
    if key == last_key:
        return no_update, no_update  # e.g. a Trends-only control changed
    fig = build_map_figure(
        selection, state, tokens, geojson_url(), uirevision=f"{'map' if webgl else 'geo'}-{uirev or 0}",
        selected_neighborhood=selected, boundary_neighborhoods=info().neighborhoods, webgl=webgl,
    )
    # A saved viewport (share link) is a MapLibre zoom/center; the simplified map always fits the city instead.
    if webgl and state.map_zoom is not None and state.map_lat is not None and state.map_lon is not None:
        fig.update_layout(map={"zoom": state.map_zoom, "center": {"lat": state.map_lat, "lon": state.map_lon}})
    return fig, key


@callback(
    Output(ids.LEGEND, "children"),
    Output(ids.LEGEND, "style"),
    Output(ids.LEGEND, "className"),
    Input(ids.APP_STATE, "data"),
    Input(ids.THEME, "data"),
    Input(ids.PREFS, "data"),
    Input("legend-expanded", "data"),
)
def render_legend(state_dict, theme, prefs, expanded):
    if not state_dict or not theme:
        return no_update, no_update, no_update
    state = ViewState.from_dict(state_dict)
    prefs = normalize_prefs(prefs)
    return (
        legend_children(selection_for(state), state, _tokens(theme)),
        legend_style(prefs),
        legend_class(prefs, bool(expanded)),
    )


@callback(
    Output(ids.PANEL_BODY, "children"),
    Output(ids.PEEK, "children"),
    Output(ids.PEEK_BUTTON, "aria-label"),
    Input(ids.APP_STATE, "data"),
    Input(ids.THEME, "data"),
    Input(ids.SELECTED_HOOD, "data"),
)
def render_panel(state_dict, theme, selected):
    if not state_dict or not theme:
        return no_update, no_update, no_update
    state = ViewState.from_dict(state_dict)
    tokens = _tokens(theme)
    selection = selection_for(state)
    peek, peek_label = peek_summary(selection, tokens, state.metric, selected)
    return panel_children(selection, tokens, selected, info().end), peek, peek_label


@callback(
    Output(ids.SELECTED_HOOD, "data"),
    Output(ids.SHEET_OPEN, "data", allow_duplicate=True),
    Input(ids.MAP_GRAPH, "clickData"),
    prevent_initial_call=True,
)
def select_neighborhood(click):
    """Select the tapped neighborhood (or a tapped sensor's neighborhood) and keep the phone sheet down.

    On phones the tap's own popup stays visible and the sheet's peek bar switches to the neighborhood; tapping the
    bar opens its full card. Raising the sheet here used to cover the popup (issue #5).
    """
    points = (click or {}).get("points") or []
    for point in points:
        location = point.get("location")
        if not location and isinstance(point.get("customdata"), str):
            location = point["customdata"]  # a sensor: select the neighborhood it sits in
        if location:
            return location, False
    return no_update, no_update


@callback(
    Output(ids.SELECTED_HOOD, "data", allow_duplicate=True),
    Output(ids.STATE_PATCH, "data", allow_duplicate=True),
    Input("detail-close", "n_clicks"),
    Input("detail-filter", "n_clicks"),
    State(ids.SELECTED_HOOD, "data"),
    prevent_initial_call=True,
)
def detail_actions(close_clicks, filter_clicks, selected):
    if ctx.triggered_id == "detail-filter" and filter_clicks and selected:
        return no_update, patch(neighborhoods=(selected,))
    if ctx.triggered_id == "detail-close" and close_clicks:
        return None, no_update
    return no_update, no_update


@callback(
    Output(ids.MAP_UIREV, "data"),
    Output(ids.STATE_PATCH, "data", allow_duplicate=True),
    Input(ids.RESET_VIEW, "n_clicks"),
    State(ids.MAP_UIREV, "data"),
    prevent_initial_call=True,
)
def reset_view(_clicks, uirev):
    return (uirev or 0) + 1, patch(map_zoom=None, map_lat=None, map_lon=None)


clientside_callback(
    "function(n, open){ return window.aq.toggleSheet(n, open); }",
    Output(ids.SHEET_OPEN, "data"),
    Input(ids.PEEK_BUTTON, "n_clicks"),
    State(ids.SHEET_OPEN, "data"),
    prevent_initial_call=True,
)

clientside_callback(
    "function(open, selected){ return 'panel' + (open ? ' is-open' : '') + (selected ? ' has-selection' : ''); }",
    Output(ids.PANEL, "className"),
    Input(ids.SHEET_OPEN, "data"),
    Input(ids.SELECTED_HOOD, "data"),
)

clientside_callback(
    "function(relayout, current){ return window.aq.mapView(relayout, current); }",
    Output(ids.MAP_VIEW, "data"),
    Input(ids.MAP_GRAPH, "relayoutData"),
    State(ids.MAP_VIEW, "data"),
    prevent_initial_call=True,
)

clientside_callback(
    "function(prefs){ return window.aq.mapHeight(prefs); }",
    Output(ids.MAP_WRAP, "style"),
    Input(ids.PREFS, "data"),
)

# "Simplified map" notice (shown by CSS when WebGL is unavailable): closing it hides it for the rest of the visit.
clientside_callback(
    "function(n){ return n ? true : window.dash_clientside.no_update; }",
    Output(ids.MAP_NOTICE_DISMISSED, "data"),
    Input(ids.MAP_NOTICE_CLOSE, "n_clicks"),
    prevent_initial_call=True,
)

clientside_callback(
    "function(dismissed){ return 'map-notice' + (dismissed ? ' is-dismissed' : ''); }",
    Output(ids.MAP_NOTICE, "className"),
    Input(ids.MAP_NOTICE_DISMISSED, "data"),
)

# The head button is re-created by every legend render; its mount must not count as a tap (it used to flip
# the store, so the first real tap only flipped it back - issue #5 "hard to tap").
clientside_callback(
    "function(n, open){ return n ? !open : window.dash_clientside.no_update; }",
    Output("legend-expanded", "data"),
    Input("legend-toggle", "n_clicks"),
    State("legend-expanded", "data"),
    prevent_initial_call=True,
)
