"""Rankings view: neighborhoods ranked by period-average PM2.5 or NO2 (direct sensor values only).

Purpose: "where is it worst?" for the selected window and neighborhoods.
Inputs:  app-state (window, neighborhoods, pollutant), theme.
Outputs: a horizontal bar chart whose height grows with the number of rows (readable on phones).
Used by: imported by dash_app.app (registers the page and callbacks).
"""

from __future__ import annotations

import dash
from dash import Input, Output, callback, dcc, html, no_update

from aqcore.palettes import get_tokens
from aqcore.registry import POLLUTANTS
from aqcore.state import ViewState
from dash_app import ids
from dash_app.components import segmented
from dash_app.data import selection_for
from dash_app.figures.charts import rankings_figure, split_title
from dash_app.shell import GRAPH_CONFIG


def layout(**_query):
    pollutant_data = [{"value": p.id, "label": p.label} for p in POLLUTANTS.values()]
    return html.Div(
        [
            html.Div(
                [
                    html.H2("Rankings", className="page-title"),
                    html.Div(
                        [html.Label("Pollutant", className="toolbar-label"), segmented("pollutant", pollutant_data)],
                        className="page-toolbar",
                    ),
                ],
                className="page-head",
            ),
            html.Div(
                "Ranked by direct sensor readings in the selected window; neighborhoods filled by estimation are "
                "not ranked.",
                className="page-caption",
            ),
            html.H3(id="rankings-title", className="chart-title"),
            dcc.Loading(
                dcc.Graph(id="rankings-graph", config={**GRAPH_CONFIG, "scrollZoom": False}, className="chart"),
                type="dot", delay_show=400,
            ),
        ],
        className="page",
    )


dash.register_page(
    __name__,
    layout=layout,
    path="/rankings",
    name="Rankings",
    nav_label="Rankings",
    icon="rankings",
    order=2,
    title="Rankings · Chicago Air Quality Explorer",
    description="Neighborhoods ranked by pollution",
)


@callback(
    Output("rankings-graph", "figure"),
    Output("rankings-title", "children"),
    Input(ids.APP_STATE, "data"),
    Input(ids.THEME, "data"),
)
def render_rankings(state_dict, theme):
    if not state_dict or not theme:
        return no_update, no_update
    state = ViewState.from_dict(state_dict)
    tokens = get_tokens(theme.get("scheme"), theme.get("vision"))
    return split_title(rankings_figure(selection_for(state).map_metrics, pollutant=state.pollutant, tokens=tokens))
