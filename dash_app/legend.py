"""The map legend: one HTML overlay for every screen size (replaces Plotly colorbars + phantom traces).

Purpose: explain the map's colors and marker sizes. AQI always shows named category swatches (never a bare
         gradient), so the colorblind-safe palette is readable by label as well as by color.
Inputs:  Selection, ViewState (metric/mode/layers), ThemeTokens and the viewer's legend preferences.
Outputs: Dash components (children) and the overlay's inline style (position/size from preferences).
Used by: dash_app.pages.map callbacks.
"""

from __future__ import annotations

from typing import Any

from dash import html

from aqcore.markers import size_legend_bins
from aqcore.palettes import ThemeTokens, scale_to_css_gradient
from aqcore.registry import METRICS
from aqcore.selection import Selection
from aqcore.state import ViewState
from aqi import AQI_CATEGORIES
from dash_app.figures.map import UNAVAILABLE_COLOR, color_range, format_value

_SIZE_SCALE = {"sm": 0.85, "md": 1.0, "lg": 1.2}


def legend_children(selection: Selection, state: ViewState, tokens: ThemeTokens) -> list[Any]:
    metric = METRICS[state.metric]
    strip = (
        [html.Span(className="legend-strip-swatch", style={"background": c}) for c in tokens.aqi_colors]
        if metric.scale_kind == "aqi"
        else [html.Span(className="legend-strip-bar", style={"background": scale_to_css_gradient(
            tokens.density if state.mode == "heatmap" else tokens.sequential)})]
    )
    head = html.Button(
        [
            html.Span(metric.label, className="legend-title"),
            html.Span(strip, className="legend-strip"),
            html.Span(className="aq-icon aq-icon-chevron-up legend-chevron", **{"aria-hidden": "true"}),
        ],
        id="legend-toggle",
        className="legend-head",
        type="button",
        **{"aria-label": "Show or hide the legend details"},
    )
    children: list[Any] = []

    if metric.scale_kind == "aqi":
        rows = []
        for (lo, hi, label, _color, _msg), color in zip(AQI_CATEGORIES, tokens.aqi_colors, strict=True):
            rows.append(
                html.Div(
                    [
                        html.Span(className="legend-swatch", style={"background": color}),
                        html.Span(label, className="legend-label"),
                        html.Span(f"{lo}–{hi}", className="legend-range"),
                    ],
                    className="legend-row",
                )
            )
        children.append(html.Div(rows, className="legend-aqi"))
    else:
        lo, hi = color_range(metric, state.mode, selection)
        scale = tokens.density if state.mode == "heatmap" else tokens.sequential
        children.append(
            html.Div(
                [
                    html.Span(format_value(metric, lo), className="legend-end"),
                    html.Div(className="legend-bar", style={"background": scale_to_css_gradient(scale)}),
                    html.Span(format_value(metric, hi), className="legend-end"),
                ],
                className="legend-gradient",
            )
        )

    if state.mode == "choropleth":
        values = selection.map_metrics.get(metric.choropleth_col)
        if values is not None and values.isna().any():
            children.append(
                html.Div(
                    [
                        html.Span(className="legend-swatch legend-swatch-muted", style={"background": UNAVAILABLE_COLOR}),
                        html.Span("No nearby sensor", className="legend-label"),
                    ],
                    className="legend-row legend-row-note",
                )
            )
        estimated = int((selection.map_metrics.get("coverage_source") == "estimated_idw").sum())
        if estimated:
            children.append(
                html.Div(f"{estimated} neighborhood(s) estimated from nearby sensors", className="legend-note")
            )

    if "sensors" in state.layers and not selection.sensors.empty:
        dots = []
        for count, px in size_legend_bins(selection.sensors["total_complaints"]):
            dots.append(
                html.Span(
                    [
                        html.Span(className="legend-dot", style={"width": f"{px}px", "height": f"{px}px"}),
                        html.Span(f"{count:,}", className="legend-dot-label"),
                    ],
                    className="legend-dot-item",
                )
            )
        children.append(
            html.Div([html.Span("Sensor size = complaints", className="legend-sub"), html.Div(dots, className="legend-dots")])
        )
    if "complaints" in state.layers and not selection.complaint_points.empty:
        children.append(
            html.Div(
                [
                    html.Span(className="legend-dot legend-dot-solid", style={"background": tokens.marker_solid}),
                    html.Span(f"311 complaint ({len(selection.complaint_points):,})", className="legend-label"),
                ],
                className="legend-row",
            )
        )
    return [head, html.Div(children, className="legend-body")]


def legend_style(prefs: dict) -> dict[str, str]:
    """Inline CSS variables for the overlay from the viewer's legend preferences."""
    position = prefs.get("legend_position", "bottom-left")
    scale = _SIZE_SCALE.get(prefs.get("legend_size", "md"), 1.0)
    style = {
        "--legend-scale": f"{scale}",
        "--legend-bar-h": f"{int(prefs.get('legend_bar_px', 14))}px",
        "--legend-w": f"{int(prefs.get('legend_length_pct', 58))}%",
        "--legend-x": f"{float(prefs.get('legend_offset', 0.02)):.3f}",
    }
    if position == "hidden":
        style["display"] = "none"
    return style


def legend_class(prefs: dict, expanded: bool = False) -> str:
    return f"map-legend legend-{prefs.get('legend_position', 'bottom-left')}" + (" is-toggled" if expanded else "")


__all__ = ["legend_children", "legend_class", "legend_style", "format_value"]
