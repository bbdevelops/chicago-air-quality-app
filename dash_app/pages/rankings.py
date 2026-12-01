"""Rankings view: neighborhoods ranked by period-average PM2.5 or NO2 (direct sensor values only).

Purpose: "where is it worst?" for the selected window and neighborhoods.
Inputs:  app-state (window, neighborhoods, pollutant), theme.
Outputs: a horizontal bar chart whose height grows with the number of rows (readable on phones).
Used by: imported by dash_app.app (registers the page and callbacks).
"""

from __future__ import annotations

import dash
from dash import Input, Output, callback, html, no_update

from aqcore.palettes import get_tokens
from aqcore.registry import POLLUTANTS
from aqcore.state import ViewState
from dash_app import ids
from dash_app.components import FRAME_CLASS, chart_frame, frame_reset, register_chart_frame, segmented
from dash_app.data import selection_for
from dash_app.figures.charts import finish_chart, rankings_figure, split_title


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
            chart_frame("rankings"),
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


register_chart_frame("rankings")


@callback(
    Output("rankings-graph", "figure"),
    Output("rankings-title", "children"),
    frame_reset("rankings"),
    Input(ids.APP_STATE, "data"),
    Input(ids.THEME, "data"),
    Input(ids.DEVICE, "data"),
    Input("rankings-reset", "n_clicks"),
    prevent_initial_call="initial_duplicate",
)
def render_rankings(state_dict, theme, device, _reset):
    if not state_dict or not theme:
        return no_update, no_update, no_update
    state = ViewState.from_dict(state_dict)
    tokens = get_tokens(theme.get("scheme"), theme.get("vision"))
    fig = rankings_figure(selection_for(state).map_metrics, pollutant=state.pollutant, tokens=tokens)
    return (*split_title(finish_chart(fig, device)), FRAME_CLASS)
