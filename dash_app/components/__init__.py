"""Small reusable UI building blocks (icons, control factories, cards)."""

from __future__ import annotations

from typing import Any

import dash_mantine_components as dmc
from dash import Input, Output, State, clientside_callback, dcc, html

from dash_app import ids

# Analysis charts: no Plotly toolbar, no wheel zoom (the page scrolls). Drag-to-zoom is set per figure by
# dash_app.figures.charts.finish_chart (off on touch screens until the chart's Zoom button is pressed).
CHART_CONFIG = {"scrollZoom": False, "displayModeBar": False, "displaylogo": False, "responsive": True}
FRAME_CLASS = "chart-frame"  # a chart frame in its original state: not zoomed, zoom not unlocked


def icon(name: str, size: str | None = None, **kwargs: Any) -> html.Span:
    """Monochrome icon from assets/icons/<name>.svg, colored with the current text color (CSS mask)."""
    style = {"width": size, "height": size} if size else None
    return html.Span(className=f"aq-icon aq-icon-{name}", style=style, **{"aria-hidden": "true"}, **kwargs)


def icon_button(name: str, label: str, button_id: Any, **kwargs: Any) -> dmc.Tooltip:
    """Square icon button with an accessible label and a tooltip."""
    return dmc.Tooltip(
        label=label,
        children=dmc.ActionIcon(
            icon(name),
            id=button_id,
            variant="subtle",
            size="lg",
            radius="md",
            color="gray",
            **{"aria-label": label},
            **kwargs,
        ),
    )


def segmented(field: str, data: list[dict] | list[str], *, pref: bool = False, **kwargs: Any) -> dmc.SegmentedControl:
    """SegmentedControl bound to a state field (or a viewer preference).

    Bound controls are created WITHOUT a value: a freshly mounted control reports None, which the hub
    callback (dash_app.state) answers by filling in the current state; user edits are never None.
    """
    return dmc.SegmentedControl(
        id=ids.pref(field) if pref else ids.ctl(field),
        data=data,
        size=kwargs.pop("size", "xs"),
        **kwargs,
    )


def options(mapping: dict[str, str]) -> list[dict]:
    return [{"value": key, "label": label} for key, label in mapping.items()]


def chart_frame(name: str, *, zoomable: bool = True) -> html.Div:
    """A chart with an HTML title row and, when zoomable, "Zoom" (touch screens) and "Reset zoom" buttons.

    Ids: ``{name}-frame`` (state classes), ``{name}-title``, ``{name}-graph``, ``{name}-zoom``, ``{name}-reset``.
    The page's render callback takes ``{name}-reset`` as an input (re-rendering restores the original view) and
    also outputs ``frame_reset(name)`` = FRAME_CLASS, so every new figure starts un-zoomed and locked.
    Zoomable frames also need ``register_chart_frame(name)`` once at import time.
    """
    actions: list[Any] = []
    if zoomable:
        actions = [
            html.Button(
                [icon("zoom"), html.Span("Zoom", className="when-locked"), html.Span("Done", className="when-unlocked")],
                id=f"{name}-zoom",
                className="chart-btn chart-zoom",
                type="button",
                title="Turn drag-to-zoom on or off for this chart",
            ),
            html.Button(
                [icon("reset"), html.Span("Reset zoom")],
                id=f"{name}-reset",
                className="chart-btn chart-reset",
                type="button",
                title="Reset zoom (or double-click / double-tap the chart)",
            ),
        ]
    return html.Div(
        [
            html.Div(
                [html.H3(id=f"{name}-title", className="chart-title"), html.Div(actions, className="chart-actions")],
                className="chart-head",
            ),
            html.Div("Drag across the chart to zoom in.", className="chart-hint") if zoomable else None,
            dcc.Loading(
                dcc.Graph(id=f"{name}-graph", config=CHART_CONFIG, className="chart"), type="dot", delay_show=400
            ),
        ],
        id=f"{name}-frame",
        className=FRAME_CLASS,
    )


def frame_reset(name: str) -> Output:
    """Output for a page render callback: a new figure is the original view, so the frame goes back to plain.

    (dcc.Graph rewrites its own ``figure`` prop on every zoom, so the browser cannot tell a new figure from a
    zoom by watching ``figure``; the server says so instead.) Use with ``prevent_initial_call="initial_duplicate"``.
    """
    return Output(f"{name}-frame", "className", allow_duplicate=True)


def register_chart_frame(name: str) -> None:
    """Browser-side state of a zoomable chart frame (window.aq.chartFrame in assets/clientside.js)."""
    clientside_callback(
        f"function(relayout, zoom, cls){{ return window.aq.chartFrame('{name}', relayout, zoom, cls); }}",
        Output(f"{name}-frame", "className", allow_duplicate=True),
        Input(f"{name}-graph", "relayoutData"),
        Input(f"{name}-zoom", "n_clicks"),
        State(f"{name}-frame", "className"),
        prevent_initial_call=True,
    )
