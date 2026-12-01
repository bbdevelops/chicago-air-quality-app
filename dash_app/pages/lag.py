"""Lead-Lag view: do 311 complaints follow PM2.5 spikes?

Purpose: lead-lag correlations (with the number of day-pairs behind each lag) and complaint counts around
         spike days, computed over the context window (at least 90 days) so the default single day still works.
Inputs:  app-state (window, neighborhoods, spike percentile), theme.
Outputs: two figures, a context caption and the strongest-lag callout.
Used by: imported by dash_app.app (registers the page and callbacks).
"""

from __future__ import annotations

import dash
import dash_mantine_components as dmc
from dash import Input, Output, callback, ctx, html, no_update

from aqcore.analytics import compute_lag_correlations, compute_spike_concordance
from aqcore.palettes import get_tokens
from aqcore.registry import SPIKE_PCT_RANGE
from aqcore.state import ViewState
from aqcore.windows import MIN_LAG_PAIRS
from dash_app import ids
from dash_app.components import FRAME_CLASS, chart_frame, frame_reset, icon, register_chart_frame
from dash_app.data import context_for
from dash_app.figures.charts import finish_chart, lag_figure, spike_figure, split_title

ABOUT = [
    html.P(
        [
            html.Strong("Lead-lag correlation"),
            " asks: when PM2.5 is elevated on day t, does complaint activity rise or fall on day t + lag? "
            "Positive lags mean complaints trail pollution (residents react after sensors register a spike); "
            "negative lags mean complaints come first (possibly odors noticed before instruments register them). "
            "Bars near zero mean little relationship at that delay. Faded bars rest on fewer than "
            f"{MIN_LAG_PAIRS} day-pairs and are unreliable.",
        ]
    ),
    html.P(
        [
            html.Strong("Complaints around spike days"),
            " finds every day whose citywide PM2.5 is in the top share set by the slider, then averages complaint "
            "counts from two days before to two days after. The dashed line is the average on non-spike days: a "
            "line rising above it on days 0-2 suggests complaints follow spikes.",
        ]
    ),
]


def layout(**_query):
    lo, hi = SPIKE_PCT_RANGE
    return html.Div(
        [
            html.Div(
                [
                    html.H2("Lead-Lag", className="page-title"),
                    html.Div(
                        [
                            html.Label("Spike days = PM2.5 above percentile", className="toolbar-label"),
                            html.Div(
                                dmc.Slider(
                                    id=ids.ctl("spike_pct"), min=lo, max=hi, step=5, updatemode="mouseup",
                                    marks=[{"value": v, "label": str(v)} for v in range(lo, hi + 1, 10)],
                                    **{"aria-label": "Spike threshold percentile"},
                                ),
                                className="slider-wrap",
                            ),
                            dmc.Popover(
                                [
                                    dmc.PopoverTarget(
                                        dmc.Button([icon("info"), " About these charts"], variant="subtle", size="xs")
                                    ),
                                    dmc.PopoverDropdown(html.Div(ABOUT, className="about-text")),
                                ],
                                width=380,
                                position="bottom-end",
                                zIndex=300,
                            ),
                        ],
                        className="page-toolbar",
                    ),
                ],
                className="page-head",
            ),
            html.Div(id="lag-caption", className="page-caption"),
            chart_frame("lag"),
            html.Div(id="lag-callout"),
            chart_frame("spike"),
        ],
        className="page",
    )


dash.register_page(
    __name__,
    layout=layout,
    path="/lag",
    name="Lead-Lag",
    nav_label="Lead-Lag",
    icon="lag",
    order=3,
    title="Lead-Lag · Chicago Air Quality Explorer",
    description="Do complaints follow pollution spikes?",
)


register_chart_frame("lag")
register_chart_frame("spike")


@callback(
    Output("lag-graph", "figure"),
    Output("lag-title", "children"),
    Output("spike-graph", "figure"),
    Output("spike-title", "children"),
    Output("lag-caption", "children"),
    Output("lag-callout", "children"),
    frame_reset("lag"),
    frame_reset("spike"),
    Input(ids.APP_STATE, "data"),
    Input(ids.THEME, "data"),
    Input(ids.DEVICE, "data"),
    Input("lag-reset", "n_clicks"),
    Input("spike-reset", "n_clicks"),
    prevent_initial_call="initial_duplicate",
)
def render_lag(state_dict, theme, device, _lag_reset, _spike_reset):
    if not state_dict or not theme:
        return (no_update,) * 8
    state = ViewState.from_dict(state_dict)
    tokens = get_tokens(theme.get("scheme"), theme.get("vision"))
    ctx_series = context_for(state)
    daily = ctx_series.city_daily

    lag_df = compute_lag_correlations(daily, max_lag=7)
    spike_df, baseline = compute_spike_concordance(daily, spike_percentile=state.spike_pct / 100.0, window_days=2)

    caption = f"Based on {ctx_series.start:%b %d, %Y} – {ctx_series.end:%b %d, %Y} ({len(daily)} days)"
    if ctx_series.extended:
        caption += ", extended from your selection to give enough days to compare."
    callout = None
    reliable = lag_df[(lag_df["n_pairs"] >= MIN_LAG_PAIRS)].dropna(subset=["correlation"]) if not lag_df.empty else lag_df
    if not reliable.empty:
        best = reliable.loc[reliable["correlation"].abs().idxmax()]
        callout = dmc.Alert(strongest_lag_text(int(best["lag_days"]), float(best["correlation"]), int(best["n_pairs"])),
                            color="gray", variant="light", className="callout")
    lag_fig, lag_title = split_title(finish_chart(lag_figure(lag_df, tokens=tokens), device))
    spike_fig, spike_title = split_title(
        finish_chart(spike_figure(spike_df, baseline, top_pct=100 - state.spike_pct, tokens=tokens), device)
    )
    # A Reset re-renders only its own chart (that restores the original view); the other keeps its zoom.
    if ctx.triggered_id == "lag-reset":
        return lag_fig, no_update, no_update, no_update, no_update, no_update, FRAME_CLASS, no_update
    if ctx.triggered_id == "spike-reset":
        return no_update, no_update, spike_fig, no_update, no_update, no_update, no_update, FRAME_CLASS
    return lag_fig, lag_title, spike_fig, spike_title, caption, callout, FRAME_CLASS, FRAME_CLASS


def strongest_lag_text(lag: int, r: float, pairs: int) -> str:
    strength = "weak" if abs(r) < 0.3 else ("moderate" if abs(r) < 0.5 else "strong")
    if lag == 0:
        timing = "complaints and PM2.5 rise and fall on the same day"
    elif lag > 0:
        timing = f"complaints follow PM2.5 by {lag} day{'s' if lag != 1 else ''}"
    else:
        timing = f"complaints come {abs(lag)} day{'s' if lag != -1 else ''} before PM2.5 rises"
    return f"Strongest relationship: {timing} (r = {r:.2f}, a {strength} correlation; {pairs} day-pairs)."
