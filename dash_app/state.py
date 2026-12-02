"""Shell callbacks: the state hub, the preferences hub, theme resolution, URL/share sync, navigation, tour.

Purpose: keep exactly one source of truth per kind of state:
           * ``app-state``  - what is being viewed (ViewState; mirrored in the URL for shareable links)
           * ``prefs``      - how the viewer likes it to look (localStorage, never in the URL)
         Controls edit these stores through the hubs; everything else reads them.
Inputs:  control values, patches from buttons, the URL on first load, prefers-color-scheme.
Outputs: the stores, control values, the URL bar, theme attributes on <html>.
Used by: imported by dash_app.app (importing registers the callbacks).
"""

from __future__ import annotations

import time
from typing import Any

from dash import ALL, Input, Output, State, callback, clientside_callback, ctx, html, no_update

from aqcore.state import ViewState
from dash_app import ids
from dash_app.bindings import (
    PREF_DEFAULTS,
    apply_control_changes,
    apply_pref_changes,
    control_value,
    is_partial_window,
    normalize_prefs,
    pref_control_value,
)
from dash_app.content import TOUR_STEPS
from dash_app.data import info, resolved_window

INIT_KEY = "__init__"


def patch(**changes: Any) -> dict:
    """A store patch; the nonce makes identical consecutive patches still fire."""
    return {"changes": changes, "nonce": time.time_ns()}


def _triggered_fields(kind: str) -> set[str]:
    out = set()
    for component_id in (ctx.triggered_prop_ids or {}).values():
        if isinstance(component_id, dict) and component_id.get("type") == kind:
            out.add(component_id["field"])
    return out


# ── State hub ───────────────────────────────────────────────────────────────
def hub_step(
    current: dict | None,
    search: str | None,
    controls: list[tuple[str, Any]],
    triggered: set[str],
    patch_changes: dict | None,
) -> tuple[ViewState, list[Any]]:
    """Pure core of the state hub (tested directly): returns the new state and the control values."""
    meta = info()
    bounds = (meta.start, meta.end)
    if current and current.get(INIT_KEY):
        state = ViewState.from_dict(current)
    else:
        state = ViewState.from_query(search, valid_neighborhoods=meta.neighborhoods, data_bounds=bounds)

    edits = [(field, value) for field, value in controls if field in triggered and value is not None]
    state = apply_control_changes(state, edits, bounds=bounds, default_day=meta.default_day)
    if patch_changes:
        state = state.with_changes(**patch_changes)

    values = []
    for field, value in controls:
        if field == "window" and field in triggered and is_partial_window(value):
            values.append(no_update)  # let the user finish picking the range
        else:
            values.append(control_value(state, field, bounds=bounds, default_day=meta.default_day))
    return state, values


@callback(
    Output(ids.APP_STATE, "data"),
    Output(ids.ctl(ALL), "value"),
    Input(ids.URL, "search"),
    Input(ids.ctl(ALL), "value"),
    Input(ids.STATE_PATCH, "data"),
    State(ids.APP_STATE, "data"),
)
def state_hub(search, values, state_patch, current):
    fields = [item["id"]["field"] for item in ctx.inputs_list[1]]
    triggered = _triggered_fields("ctl")
    patch_changes = (state_patch or {}).get("changes") if ctx.triggered_id == ids.STATE_PATCH else None
    state, control_values = hub_step(current, search, list(zip(fields, values, strict=True)), triggered, patch_changes)
    stored = {**state.to_dict(), INIT_KEY: True}
    return (no_update if stored == current else stored), control_values


# ── Preferences hub ─────────────────────────────────────────────────────────
@callback(
    Output(ids.PREFS, "data"),
    Output(ids.pref(ALL), "value"),
    Output(ids.pref_check(ALL), "checked"),
    Output(ids.STATE_PATCH, "data", allow_duplicate=True),
    Input(ids.pref(ALL), "value"),
    Input(ids.pref_check(ALL), "checked"),
    Input(ids.PREFS_PATCH, "data"),
    State(ids.PREFS, "data"),
    prevent_initial_call="initial_duplicate",
)
def prefs_hub(values, checks, prefs_patch, stored):
    value_fields = [item["id"]["field"] for item in ctx.inputs_list[0]]
    check_fields = [item["id"]["field"] for item in ctx.inputs_list[1]]
    triggered = _triggered_fields("pref") | _triggered_fields("pref-check")
    changes = {
        field: value
        for field, value in [*zip(value_fields, values, strict=True), *zip(check_fields, checks, strict=True)]
        if field in triggered and value is not None
    }
    if ctx.triggered_id == ids.PREFS_PATCH and prefs_patch:
        changes.update(prefs_patch.get("changes") or {})
        if prefs_patch.get("reset"):
            changes = {**PREF_DEFAULTS, "tour_seen": True}
    prefs = apply_pref_changes(stored, changes)
    # Choosing a theme yourself replaces any theme that came in with a shared link.
    theme_edit = bool({"appearance", "vision"} & set(changes))
    return (
        no_update if prefs == stored else prefs,
        [pref_control_value(prefs, field) for field in value_fields],
        [bool(prefs.get(field)) for field in check_fields],
        patch(appearance=None, vision=None) if theme_edit else no_update,
    )


@callback(
    Output(ids.PREFS_PATCH, "data", allow_duplicate=True),
    Output(ids.STATE_PATCH, "data", allow_duplicate=True),
    Input(ids.THEME_TOGGLE, "n_clicks"),
    State(ids.THEME, "data"),
    prevent_initial_call=True,
)
def toggle_theme(_clicks, theme):
    scheme = (theme or {}).get("scheme", "dark")
    return {"changes": {"appearance": "light" if scheme == "dark" else "dark"}, "nonce": time.time_ns()}, patch(
        appearance=None
    )


@callback(
    Output(ids.PREFS_PATCH, "data", allow_duplicate=True),
    Input(ids.RESET_PREFS, "n_clicks"),
    prevent_initial_call=True,
)
def reset_prefs(_clicks):
    return {"changes": {}, "reset": True, "nonce": time.time_ns()}


# ── Theme resolution (browser) ──────────────────────────────────────────────
clientside_callback(
    "function(_p){ return window.aq.osScheme(); }",
    Output(ids.OS_SCHEME, "data"),
    Input(ids.URL, "pathname"),
)

clientside_callback(
    "function(_p){ return window.aq.device(); }",
    Output(ids.DEVICE, "data"),
    Input(ids.URL, "pathname"),
)

# Whether the browser can start WebGL (the map falls back to a simplified SVG map when it cannot).
clientside_callback(
    "function(_p){ return window.aq.webgl(); }",
    Output(ids.WEBGL, "data"),
    Input(ids.URL, "pathname"),
)

clientside_callback(
    "function(prefs, state, os){ return window.aq.resolveTheme(prefs, state, os); }",
    Output(ids.THEME, "data"),
    Output(ids.PROVIDER, "forceColorScheme"),
    Input(ids.PREFS, "data"),
    Input(ids.APP_STATE, "data"),
    Input(ids.OS_SCHEME, "data"),
)

clientside_callback(
    "function(theme){ return window.aq.themeToggleIcon(theme); }",
    Output(ids.THEME_TOGGLE, "children"),
    Input(ids.THEME, "data"),
)


# ── URL bar + share link ────────────────────────────────────────────────────
@callback(Output(ids.URL_QUERY, "data"), Input(ids.APP_STATE, "data"))
def url_query(state_dict):
    if not state_dict:
        return no_update
    return ViewState.from_dict(state_dict).to_query()


clientside_callback(
    "function(q, path){ return window.aq.syncUrl(q, path); }",
    Output("url-sync", "data"),
    Input(ids.URL_QUERY, "data"),
    Input(ids.URL, "pathname"),
)


@callback(
    Output(ids.SHARE_QUERY, "data"),
    Input(ids.APP_STATE, "data"),
    Input(ids.THEME, "data"),
    Input(ids.MAP_VIEW, "data"),
    Input(ids.SHARE_INCLUDE_VIEW, "checked"),
)
def share_query(state_dict, theme, map_view, include_view):
    if not state_dict:
        return no_update
    state = ViewState.from_dict(state_dict)
    theme = theme or {}
    changes: dict[str, Any] = {"appearance": theme.get("appearance"), "vision": theme.get("vision")}
    if include_view and map_view:
        changes.update(map_zoom=map_view.get("zoom"), map_lat=map_view.get("lat"), map_lon=map_view.get("lon"))
    state = state.with_changes(**changes)
    return state.to_query(resolved_window=resolved_window(state), explicit_dates=True)


clientside_callback(
    "function(q, path){ const url = window.aq.shareUrl(q, path); return [url, url]; }",
    Output(ids.SHARE_URL, "value"),
    Output(ids.SHARE_COPY, "value"),
    Input(ids.SHARE_QUERY, "data"),
    Input(ids.URL, "pathname"),
)


# ── Navigation + filter summary ─────────────────────────────────────────────
clientside_callback(
    "function(path, ids){ return window.aq.navState(path, ids); }",
    Output(ids.nav(ALL, ALL), "className"),
    Output(ids.MAIN, "className"),
    Input(ids.URL, "pathname"),
    State(ids.nav(ALL, ALL), "id"),
)


@callback(Output(ids.FILTER_SUMMARY, "children"), Input(ids.APP_STATE, "data"))
def filter_summary(state_dict):
    state = ViewState.from_dict(state_dict)
    start, end = resolved_window(state)
    dates = f"{end:%b %d, %Y}" if start == end else f"{start:%b %d} – {end:%b %d, %Y}"
    if not state.neighborhoods:
        hoods = "All neighborhoods"
    elif len(state.neighborhoods) == 1:
        hoods = state.neighborhoods[0]
    else:
        hoods = f"{len(state.neighborhoods)} neighborhoods"
    # Phones hide the "All neighborhoods" part to keep the header to one line.
    return [
        html.Span(dates),
        html.Span(f" · {hoods}", className="filter-hoods" + ("" if state.neighborhoods else " is-all")),
    ]


@callback(
    Output(ids.STATE_PATCH, "data", allow_duplicate=True),
    Input(ids.CLEAR_FILTERS, "n_clicks"),
    prevent_initial_call=True,
)
def clear_filters(_clicks):
    return patch(start=None, end=None, neighborhoods=())


@callback(
    Output(ids.FILTER_POPOVER, "opened"),
    Input("filters-done", "n_clicks"),
    prevent_initial_call=True,
)
def close_filters(_clicks):
    return False


# ── Settings drawer ─────────────────────────────────────────────────────────
@callback(
    Output(ids.SETTINGS_DRAWER, "opened"),
    Output(ids.SETTINGS_ACCORDION, "value"),
    Input(ids.SETTINGS_BUTTON, "n_clicks"),
    Input({"type": "open-estimation", "where": ALL}, "n_clicks"),
    State(ids.SETTINGS_ACCORDION, "value"),
    prevent_initial_call=True,
)
def open_settings(_settings, estimation_clicks, sections):
    if isinstance(ctx.triggered_id, dict):
        if not any(estimation_clicks or []):
            return no_update, no_update  # a button just mounted
        return True, sorted(set(sections or []) | {"estimation"})
    return True, no_update


# ── Welcome + tour ──────────────────────────────────────────────────────────
@callback(
    Output(ids.WELCOME, "opened"),
    Output("welcome-decided", "data"),
    Input(ids.PREFS, "data"),
    State("welcome-decided", "data"),
)
def show_welcome(prefs, decided):
    """First visit: offer the tour once per page load (later prefs writes must not reopen it)."""
    if decided:
        return no_update, no_update
    prefs = normalize_prefs(prefs)
    return bool(prefs["show_tour"] and not prefs["tour_seen"]), True


@callback(
    Output(ids.WELCOME, "opened", allow_duplicate=True),
    Output(ids.TOUR_STEP, "data", allow_duplicate=True),
    Output(ids.PREFS_PATCH, "data", allow_duplicate=True),
    Input(ids.WELCOME_SKIP, "n_clicks"),
    Input(ids.WELCOME_TOUR, "n_clicks"),
    prevent_initial_call=True,
)
def welcome_choice(_skip, _tour):
    step = 0 if ctx.triggered_id == ids.WELCOME_TOUR else -1
    return False, step, {"changes": {"tour_seen": True}, "nonce": time.time_ns()}


@callback(
    Output(ids.TOUR_STEP, "data", allow_duplicate=True),
    Output(ids.SETTINGS_DRAWER, "opened", allow_duplicate=True),
    Input(ids.HELP_BUTTON, "n_clicks"),
    Input("restart-tour", "n_clicks"),
    prevent_initial_call=True,
)
def start_tour(_help, _restart):
    return 0, False


@callback(
    Output(ids.TOUR_STEP, "data", allow_duplicate=True),
    Input(ids.TOUR_NEXT, "n_clicks"),
    Input(ids.TOUR_BACK, "n_clicks"),
    Input(ids.TOUR_CLOSE, "n_clicks"),
    State(ids.TOUR_STEP, "data"),
    prevent_initial_call=True,
)
def tour_nav(_next, _back, _close, step):
    step = step if isinstance(step, int) else -1
    if ctx.triggered_id == ids.TOUR_CLOSE:
        return -1
    if ctx.triggered_id == ids.TOUR_BACK:
        return max(step - 1, 0)
    return step + 1 if step + 1 < len(TOUR_STEPS) else -1


clientside_callback(
    "function(step, steps){ return window.aq.tour(step, steps); }",
    Output(ids.TOUR_CARD, "style"),
    Output(ids.TOUR_TEXT, "children"),
    Output(ids.TOUR_NEXT, "children"),
    Input(ids.TOUR_STEP, "data"),
    State("tour-steps", "data"),
)

