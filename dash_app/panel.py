"""Summary panel: AQI card, KPI cards (vs the prior window), notices and the clicked-neighborhood detail.

Purpose: one panel that CSS places as a right-hand column on desktop and as a bottom sheet (with a
         peek bar) on phones - the content is rendered once.
Inputs:  Selection, ThemeTokens, the selected neighborhood, data info (for freshness notices).
Outputs: Dash components.
Used by: dash_app.pages.map callbacks.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

import dash_mantine_components as dmc
import pandas as pd
from dash import html

from aqcore.colorcheck import readable_text_color
from aqcore.kpis import KpiSummary, format_count_delta, format_delta
from aqcore.palettes import ThemeTokens
from aqcore.registry import COLUMN_LABELS, COVERAGE_SOURCE_LABELS, DETAIL_COLUMNS, METRICS
from aqcore.selection import Selection
from aqi import aqi_category, aqi_category_index
from dash_app import ids
from dash_app.components import icon
from dash_app.figures.map import format_value

RECENT_COMPLAINT_LAG_DAYS = 3


def _window_text(start: date, end: date) -> str:
    if start == end:
        return f"{end:%a, %b %d, %Y}"
    days = (end - start).days + 1
    return f"{start:%b %d, %Y} – {end:%b %d, %Y} ({days} days)"


def aqi_card(kpis: KpiSummary, tokens: ThemeTokens, start: date, end: date) -> html.Div:
    color = kpis.aqi_color(tokens.aqi_colors)
    text = readable_text_color(color)
    basis = "24-hour average PM2.5" if start == end else "average PM2.5 over the window"
    return html.Div(
        [
            html.Div(kpis.aqi_text, className="aqi-value"),
            html.Div(
                [
                    html.Div("Air Quality Index", className="aqi-eyebrow"),
                    html.Div(kpis.aqi_label, className="aqi-label"),
                    html.Div(kpis.aqi_message, className="aqi-message"),
                    html.Div(f"{_window_text(start, end)} · {basis} (EPA 2024)", className="aqi-basis"),
                ],
                className="aqi-text",
            ),
        ],
        className="aqi-card",
        style={"background": color, "color": text},
        **{"aria-label": f"Air Quality Index {kpis.aqi_text}, {kpis.aqi_label}"},
    )


def _kpi(label: str, value: str, delta: str | None) -> html.Div:
    """KPI card; the arrow shows the direction of change (the sign is also in the text)."""
    delta_class = "kpi-delta"
    if delta and delta[0] in "+-" and not delta[1:].split(" ")[0].strip("0.,") == "":
        delta_class += " kpi-up" if delta.startswith("+") else " kpi-down"
    return html.Div(
        [
            html.Div(label, className="kpi-label"),
            html.Div(value, className="kpi-value"),
            html.Div(delta or "no prior data", className=delta_class),
        ],
        className="kpi-card",
    )


def _period(start: date, end: date) -> str:
    days = (end - start).days + 1
    return "vs prior day" if days == 1 else f"vs prior {days} days"


def _relabel(delta: str | None, period: str) -> str | None:
    return delta.replace("vs prior period", period) if delta else None


def kpi_grid(kpis: KpiSummary, start: date, end: date) -> html.Div:
    pm = f"{kpis.pm25:.2f}" if not math.isnan(kpis.pm25) else "n/a"
    no2 = f"{kpis.no2:.2f}" if not math.isnan(kpis.no2) else "n/a"
    period = _period(start, end)
    return html.Div(
        [
            _kpi("Avg PM2.5 (µg/m³)", pm, _relabel(format_delta(kpis.pm25, kpis.pm25_prev), period)),
            _kpi("Avg NO2 (ppb)", no2, _relabel(format_delta(kpis.no2, kpis.no2_prev), period)),
            _kpi(
                "311 air complaints", f"{kpis.complaints:,}",
                _relabel(format_count_delta(kpis.complaints, kpis.complaints_prev), period),
            ),
            _kpi(
                "Active sensors", f"{kpis.sensors:,}",
                _relabel(format_count_delta(kpis.sensors, kpis.sensors_prev), period),
            ),
        ],
        className="kpi-grid",
    )


def notices(selection: Selection, data_end: date) -> list[Any]:
    out: list[Any] = []
    end = selection.params.end
    if selection.row_count == 0:
        out.append(
            dmc.Alert(
                "No sensor readings in this window. Try a different date range or clear the neighborhood filter.",
                color="yellow", variant="light", title="No data",
            )
        )
    if end >= data_end - timedelta(days=RECENT_COMPLAINT_LAG_DAYS):
        out.append(
            html.Div(
                [icon("info"), " 311 complaints for the most recent days may still be arriving."],
                className="panel-note",
            )
        )
    estimated = int((selection.map_metrics.get("coverage_source") == "estimated_idw").sum())
    if estimated:
        out.append(
            html.Div(
                [
                    icon("info"),
                    f" {estimated} neighborhood(s) without a sensor are estimated from nearby sensors. ",
                    html.Button("Tune the estimate", id={"type": "open-estimation", "where": "panel"}, className="link-button", type="button"),
                ],
                className="panel-note",
            )
        )
    return out


def _fmt(col: str, value: Any) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)) or value is pd.NA:
        return "—"
    if col == "coverage_source":
        return COVERAGE_SOURCE_LABELS.get(str(value), str(value))
    if col == "pm25_aqi_map_value":
        return f"{value:.0f} · {aqi_category(value)[0]}"
    if isinstance(value, float):
        return f"{value:,.0f}" if col.startswith("complaints") or col.endswith("count") else f"{value:,.2f}"
    return f"{value}"


def detail_card(selection: Selection, neighborhood: str | None, tokens: ThemeTokens) -> html.Div:
    if not neighborhood:
        return html.Div(
            [icon("pin"), " Tap or click a neighborhood on the map for its details."],
            className="detail-hint",
        )
    rows = selection.map_metrics[selection.map_metrics["neighborhood"] == neighborhood]
    if rows.empty:
        return html.Div(f"{neighborhood} is outside the current neighborhood filter.", className="detail-hint")
    row = rows.iloc[0]
    aqi_value = row.get("pm25_aqi_map_value")
    swatch = aqi_category(aqi_value, tokens.aqi_colors)[1]
    table = [
        html.Tr([html.Th(COLUMN_LABELS.get(col, col)), html.Td(_fmt(col, row.get(col)))])
        for col in DETAIL_COLUMNS
        if col in row.index
    ]
    return html.Div(
        [
            html.Div(
                [
                    html.Span(className="detail-swatch", style={"background": swatch}),
                    html.H3(neighborhood, className="detail-title"),
                    dmc.ActionIcon(
                        icon("close"), id="detail-close", variant="subtle", color="gray", size="sm",
                        **{"aria-label": "Close neighborhood details"},
                    ),
                ],
                className="detail-head",
            ),
            html.Table(html.Tbody(table), className="detail-table"),
            dmc.Group(
                [
                    dmc.Button("Filter to this neighborhood", id="detail-filter", size="xs", variant="light"),
                ],
                mt="xs",
            ),
        ],
        className="detail-card",
    )


def peek_summary(
    selection: Selection, tokens: ThemeTokens, metric_id: str, selected: str | None
) -> tuple[list[Any], str]:
    """Phone peek bar: the tapped neighborhood when one is selected, otherwise the citywide summary.

    Returns (children, aria-label for the peek button).
    """
    rows = selection.map_metrics[selection.map_metrics["neighborhood"] == selected] if selected else None
    if rows is not None and not rows.empty:
        row = rows.iloc[0]
        aqi_value = row.get("pm25_aqi_map_value")
        label, color = aqi_category(aqi_value, tokens.aqi_colors)
        chip = "–" if aqi_category_index(aqi_value) is None else f"{float(aqi_value):.0f}"
        metric = METRICS[metric_id]
        value = row.get(metric.choropleth_col)
        sub = label if metric.scale_kind == "aqi" else f"{metric.short_label} {format_value(metric, value)}"
        return [
            html.Span(chip, className="peek-aqi", style={"background": color, "color": readable_text_color(color)}),
            html.Span([html.Strong(selected), html.Span(f" · {sub}", className="peek-sub")], className="peek-text"),
            html.Span("Details", className="peek-cta"),
        ], f"Show details for {selected}"
    kpis = selection.kpis
    color = kpis.aqi_color(tokens.aqi_colors)
    pm = f"PM2.5 {kpis.pm25:.1f}" if not math.isnan(kpis.pm25) else "PM2.5 n/a"
    return [
        html.Span(kpis.aqi_text, className="peek-aqi", style={"background": color, "color": readable_text_color(color)}),
        html.Span([html.Strong(kpis.aqi_label), html.Span(f" · {pm}", className="peek-sub")], className="peek-text"),
    ], "Show air quality summary"


def panel_children(selection: Selection, tokens: ThemeTokens, selected: str | None, data_end: date) -> list[Any]:
    start, end = selection.params.start, selection.params.end
    return [
        aqi_card(selection.kpis, tokens, start, end),
        kpi_grid(selection.kpis, start, end),
        html.Div(notices(selection, data_end), className="panel-notices"),
        html.Div(detail_card(selection, selected, tokens), id=ids.DETAIL),
    ]

