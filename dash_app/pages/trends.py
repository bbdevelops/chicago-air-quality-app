"""Trends view: citywide pollutant vs complaints over the context window, plus a calendar heatmap.

Purpose: day-to-day patterns. Short selections (e.g. the default single day) are shown inside at least
         90 days of context with the selection highlighted, so the chart is never a single dot.
Inputs:  app-state (window, neighborhoods, pollutant, chart style, calendar metric/month), theme.
Outputs: two figures, a context caption and the calendar month options.
Used by: imported by dash_app.app (registers the page and callbacks).
"""

from __future__ import annotations

import dash
import dash_mantine_components as dmc
from dash import Input, Output, callback, ctx, html, no_update

from aqcore.palettes import get_tokens
from aqcore.registry import CALENDAR_METRICS, CHART_STYLES, POLLUTANTS
from aqcore.state import ViewState
from dash_app import ids
from dash_app.components import FRAME_CLASS, chart_frame, frame_reset, options, register_chart_frame, segmented
from dash_app.data import context_for, resolved_window
from dash_app.figures.charts import (
    calendar_figure,
    empty_figure,
    finish_chart,
    month_options,
    split_title,
    trend_figure,
)


def layout(**_query):
    pollutant_data = [{"value": p.id, "label": p.label} for p in POLLUTANTS.values()]
    calendar_data = [{"value": key, "label": label.split(" (")[0]} for key, (_c, label) in CALENDAR_METRICS.items()]
    return html.Div(
        [
            html.Div(
                [
                    html.H2("Trends", className="page-title"),
                    html.Div(
                        [
                            html.Label("Pollutant", className="toolbar-label"),
                            segmented("pollutant", pollutant_data),
                            html.Label("Style", className="toolbar-label"),
                            segmented("chart_style", options(CHART_STYLES)),
                        ],
                        className="page-toolbar",
                    ),
                ],
                className="page-head",
            ),
            html.Div(id="trends-caption", className="page-caption"),
            chart_frame("trends"),
            html.Div(
                [
                    html.Label("Calendar", className="toolbar-label"),
                    segmented("calendar_metric", calendar_data),
                    dmc.Select(
                        id=ids.ctl("calendar_month"), data=[], size="xs", w=150, allowDeselect=False,
                        **{"aria-label": "Calendar month"},
                    ),
                ],
                className="page-toolbar",
            ),
            chart_frame("calendar", zoomable=False),
        ],
        className="page",
    )


dash.register_page(
    __name__,
    layout=layout,
    path="/trends",
    name="Trends",
    nav_label="Trends",
    icon="trends",
    order=1,
    title="Trends · Chicago Air Quality Explorer",
    description="Citywide pollution vs complaints over time",
)


register_chart_frame("trends")


@callback(
    Output("trends-graph", "figure"),
    Output("trends-title", "children"),
    Output("trends-caption", "children"),
    Output("calendar-graph", "figure"),
    Output("calendar-title", "children"),
    Output(ids.ctl("calendar_month"), "data"),
    frame_reset("trends"),
    Input(ids.APP_STATE, "data"),
    Input(ids.THEME, "data"),
    Input(ids.DEVICE, "data"),
    Input("trends-reset", "n_clicks"),
    prevent_initial_call="initial_duplicate",
)
def render_trends(state_dict, theme, device, _reset):
    if not state_dict or not theme:
        return (no_update,) * 7
    state = ViewState.from_dict(state_dict)
    tokens = get_tokens(theme.get("scheme"), theme.get("vision"))
    compact = bool((device or {}).get("compact"))
    ctx_series = context_for(state)
    daily = ctx_series.city_daily
    start, end = resolved_window(state)
    trend = trend_figure(
        daily, pollutant=state.pollutant, chart_style=state.chart_style, tokens=tokens,
        highlight=(start, end) if ctx_series.extended or start == end else None, compact=compact,
    )
    trend, trend_title = split_title(finish_chart(trend, device))
    if ctx.triggered_id == "trends-reset":  # re-rendering restores the original view; leave the calendar alone
        return trend, no_update, no_update, no_update, no_update, no_update, FRAME_CLASS
    caption = _caption(ctx_series.start, ctx_series.end, start, end, ctx_series.extended, daily, state.pollutant)
    months = month_options(daily)
    month = state.calendar_month if state.calendar_month in months else (months[-1] if months else None)
    calendar = (
        calendar_figure(daily, month=month, metric=state.calendar_metric, tokens=tokens, compact=compact)
        if month
        else empty_figure(tokens, "No days to show for the current window.")
    )
    calendar, calendar_title = split_title(finish_chart(calendar, device, zoomable=False))
    return trend, trend_title, caption, calendar, calendar_title, months, FRAME_CLASS


def _caption(ctx_start, ctx_end, start, end, extended, daily, pollutant) -> list:
    parts = []
    if extended:
        sel = f"{end:%b %d, %Y}" if start == end else f"{start:%b %d} – {end:%b %d, %Y}"
        parts.append(
            f"Showing {ctx_start:%b %d, %Y} – {ctx_end:%b %d, %Y} for context; your selection ({sel}) is highlighted."
        )
    column = POLLUTANTS[pollutant].column
    missing = int(daily[column].isna().sum()) if column in daily else 0
    if missing:
        parts.append(
            f"{missing} day(s) have no {POLLUTANTS[pollutant].label} readings; gaps in the line are collection gaps."
        )
    return [html.Div(p) for p in parts]
