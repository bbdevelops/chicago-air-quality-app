"""Coverage view: which neighborhoods have sensors, and how each map value was obtained.

Purpose: transparency on direct readings vs IDW estimates vs unavailable, with sortable/filterable tables,
         CSV export and a shortcut to the estimation settings.
Inputs:  app-state (window, neighborhoods, IDW settings), theme.
Outputs: two AG Grid tables.
Used by: imported by dash_app.app (registers the page and callbacks).
"""

from __future__ import annotations

import math

import dash
import dash_ag_grid as dag
import dash_mantine_components as dmc
import pandas as pd
from dash import Input, Output, callback, html, no_update

from aqcore.palettes import get_tokens
from aqcore.registry import COLUMN_LABELS, COVERAGE_SOURCE_LABELS, DETAIL_COLUMNS
from aqcore.state import ViewState
from dash_app import ids
from dash_app.components import icon
from dash_app.data import selection_for

UNCOVERED_COLUMNS = (
    "neighborhood", "neighborhood_secondary", "sensor_count", "coverage_source", "pm25_aqi_map_value",
    "pm25_map_value", "no2_map_value", "complaints_period", "complaints_map_value", "estimated_sensor_count",
    "estimated_nearest_km",
)
ALL_COLUMNS = ("neighborhood", *DETAIL_COLUMNS)


def _column_defs(columns) -> list[dict]:
    defs = []
    for col in columns:
        spec: dict = {"field": col, "headerName": COLUMN_LABELS.get(col, col), "minWidth": 120}
        if col == "neighborhood":
            spec.update(pinned="left", minWidth=150, filter="agTextColumnFilter")
        elif col in ("neighborhood_secondary", "coverage_source"):
            spec.update(filter="agTextColumnFilter")
        else:
            spec.update(type="numericColumn", filter="agNumberColumnFilter",
                        valueFormatter={"function": "params.value == null ? '—' : d3.format(',.2~f')(params.value)"})
        defs.append(spec)
    return defs


def _rows(frame: pd.DataFrame, columns) -> list[dict]:
    present = [c for c in columns if c in frame.columns]
    out = frame[present].copy()
    if "coverage_source" in out:
        out["coverage_source"] = out["coverage_source"].map(lambda v: COVERAGE_SOURCE_LABELS.get(v, v))
    records = out.sort_values("neighborhood").to_dict("records")
    return [{k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()} for r in records]


def _grid(grid_id: str, columns) -> dag.AgGrid:
    return dag.AgGrid(
        id=grid_id,
        columnDefs=_column_defs(columns),
        rowData=[],
        defaultColDef={"sortable": True, "resizable": True, "floatingFilter": False},
        dashGridOptions={"domLayout": "autoHeight", "animateRows": False, "suppressColumnVirtualisation": True},
        columnSize="autoSize",
        csvExportParams={"fileName": f"{grid_id}.csv"},
        className="data-grid",
        style={"width": "100%"},
    )


def layout(**_query):
    return html.Div(
        [
            html.Div(
                [
                    html.H2("Coverage", className="page-title"),
                    dmc.Button(
                        [icon("settings"), " Estimation settings"], id={"type": "open-estimation", "where": "coverage"},
                        variant="light", size="xs",
                    ),
                ],
                className="page-head",
            ),
            html.Div(
                "Neighborhoods without a sensor are filled from nearby sensors by inverse-distance weighting; "
                "this page shows exactly which values are direct, estimated or unavailable.",
                className="page-caption",
            ),
            html.Div(
                [
                    html.H3("Neighborhoods without sensor coverage", className="section-title"),
                    dmc.Button([icon("download"), " CSV"], id="export-uncovered", variant="subtle", size="xs"),
                ],
                className="section-head",
            ),
            _grid("grid-uncovered", UNCOVERED_COLUMNS),
            html.Div(
                [
                    html.H3("All neighborhoods in the current selection", className="section-title"),
                    dmc.Button([icon("download"), " CSV"], id="export-all", variant="subtle", size="xs"),
                ],
                className="section-head",
            ),
            _grid("grid-all", ALL_COLUMNS),
        ],
        className="page",
    )


dash.register_page(
    __name__,
    layout=layout,
    path="/coverage",
    name="Coverage",
    nav_label="Coverage",
    icon="coverage",
    order=4,
    title="Coverage · Chicago Air Quality Explorer",
    description="Sensor coverage and how each value was obtained",
)


def grid_theme(tokens) -> dict:
    params = (
        f"backgroundColor: '{tokens.app_bg}', foregroundColor: '{tokens.font_color}', "
        f"headerBackgroundColor: '{tokens.secondary_bg}', accentColor: '{tokens.accent}', "
        f"borderColor: '{tokens.grid}', fontFamily: {tokens.font_family!r}, fontSize: 13, "
        f"oddRowBackgroundColor: '{tokens.secondary_bg}'"
    )
    return {"function": f"themeQuartz.withParams({{{params}}})"}


@callback(
    Output("grid-uncovered", "rowData"),
    Output("grid-all", "rowData"),
    Output("grid-uncovered", "dashGridOptions"),
    Output("grid-all", "dashGridOptions"),
    Input(ids.APP_STATE, "data"),
    Input(ids.THEME, "data"),
)
def render_coverage(state_dict, theme):
    if not state_dict or not theme:
        return no_update, no_update, no_update, no_update
    state = ViewState.from_dict(state_dict)
    tokens = get_tokens(theme.get("scheme"), theme.get("vision"))
    metrics = selection_for(state).map_metrics
    uncovered = metrics[metrics["sensor_count"].fillna(0) == 0]
    options = {"domLayout": "autoHeight", "animateRows": False, "theme": grid_theme(tokens)}
    return _rows(uncovered, UNCOVERED_COLUMNS), _rows(metrics, ALL_COLUMNS), options, options


@callback(Output("grid-uncovered", "exportDataAsCsv"), Input("export-uncovered", "n_clicks"), prevent_initial_call=True)
def export_uncovered(_n):
    return True


@callback(Output("grid-all", "exportDataAsCsv"), Input("export-all", "n_clicks"), prevent_initial_call=True)
def export_all(_n):
    return True
