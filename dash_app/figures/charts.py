"""Figures for the analysis views (Trends, Rankings, Lead-Lag) - pure builders, no Dash imports.

Purpose: port of the old Streamlit tab charts to plain go.* figures styled by the theme template.
Inputs:  small frames from aqcore (context city-daily, map metrics, lag/spike results) + ThemeTokens.
Outputs: go.Figure objects (an empty-state figure when there is nothing to plot).
Used by: dash_app.pages.{trends,rankings,lag}.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.colors import sample_colorscale
from plotly.subplots import make_subplots

from aqcore.colorcheck import readable_text_color
from aqcore.palettes import ThemeTokens
from aqcore.registry import CALENDAR_METRICS, POLLUTANTS
from aqcore.windows import MIN_LAG_PAIRS
from dash_app.theming import plotly_template

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def split_title(fig: go.Figure) -> tuple[go.Figure, str]:
    """Move the figure title into HTML (wraps on phones instead of being clipped by Plotly)."""
    title = fig.layout.title.text or ""
    fig.update_layout(title=None, margin={"t": 12})
    return fig, title


def finish_chart(fig: go.Figure, device: dict | None, *, zoomable: bool = True) -> go.Figure:
    """Apply the device's interaction mode.

    Touch screens get ``dragmode=False`` so a swipe over the chart scrolls the page (plotly.js only cancels the
    browser's touch scrolling while a drag mode is active); a tap still shows the hover values, and the chart
    frame's Zoom button turns drag-to-zoom on. Mouse users drag to zoom as before.
    Zoomable charts must autorange their axes (Reset/double-click then restore the original view); an axis
    with a deliberately fixed range gets ``fixedrange=True``. Non-zoomable charts never pan or zoom.
    """
    touch = bool((device or {}).get("touch"))
    fig.update_layout(dragmode="zoom" if zoomable and not touch else False)
    if not zoomable:
        fig.update_xaxes(fixedrange=True)
        fig.update_yaxes(fixedrange=True)
    return fig


def empty_figure(tokens: ThemeTokens, message: str) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        template=plotly_template(tokens.id),
        xaxis={"visible": False, "fixedrange": True},
        yaxis={"visible": False, "fixedrange": True},
        annotations=[{"text": message, "showarrow": False, "font": {"size": 14, "color": tokens.muted}}],
        height=260,
        dragmode=False,
    )
    return fig


def trend_figure(
    daily: pd.DataFrame,
    *,
    pollutant: str,
    chart_style: str,
    tokens: ThemeTokens,
    highlight: tuple[date, date] | None = None,
    compact: bool = False,
) -> go.Figure:
    """Citywide pollutant (line/area) vs daily complaints (bars), with the selected window highlighted.

    The legend sits at the top of the figure in container coordinates, so it can never spill out of the chart
    (below the x-axis it had only a few pixels to spare). ``compact`` (phone width) drops the axis titles, which
    were clipped, and puts the units in the legend instead.
    """
    if daily.empty:
        return empty_figure(tokens, "No sensor readings in this window.")
    pol = POLLUTANTS[pollutant]
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(
            x=daily["date"], y=daily["complaint_count"], name="Daily 311 complaints",
            marker_color=tokens.bar_secondary, opacity=0.55,
            hovertemplate="%{x|%b %d, %Y}<br>Complaints %{y:,.0f}<extra></extra>",
        ),
        secondary_y=True,
    )
    fig.add_trace(
        go.Scatter(
            x=daily["date"], y=daily[pol.column],
            name=f"Citywide {pol.label} avg ({pol.unit})" if compact else f"Citywide {pol.label} average",
            mode="lines", line={"width": 2, "color": tokens.accent},
            fill="tozeroy" if chart_style == "area" else None,
            fillcolor=tokens.panel_bg if chart_style == "area" else None,
            hovertemplate=f"%{{x|%b %d, %Y}}<br>{pol.label} %{{y:.1f}} {pol.unit}<extra></extra>",
        ),
        secondary_y=False,
    )
    if highlight is not None:
        x0 = pd.Timestamp(highlight[0]) - pd.Timedelta(hours=12)
        x1 = pd.Timestamp(highlight[1]) + pd.Timedelta(hours=12)
        fig.add_vrect(
            x0=x0, x1=x1, fillcolor=tokens.accent, opacity=0.14, line_width=0, layer="below",
            # Right-anchored: the label extends left, inside the data (a left-anchored label at the end of
            # the window stretched the x-axis weeks past the last data day).
            annotation_text="Your selection", annotation_position="top right",
            annotation_font={"color": tokens.muted, "size": 11},
        )
    fig.update_layout(
        template=plotly_template(tokens.id),
        title=f"{pol.label} vs 311 complaints, citywide",
        legend={"orientation": "h", "x": 0, "xanchor": "left", "y": 1, "yanchor": "top", "yref": "container"},
        hovermode="x unified",
        bargap=0.15,
        # Explicit height: without one, a zoom makes dcc.Graph re-measure its container, which collapses to the
        # CSS min-height while the plot stays 450px tall - the next section then covers the chart (issue #5).
        height=400 if compact else 450,
        margin={"l": 8, "r": 8, "t": 48, "b": 8},
    )
    fig.update_yaxes(
        title_text=None if compact else f"{pol.label} ({pol.unit})", secondary_y=False, rangemode="tozero"
    )
    fig.update_yaxes(
        title_text=None if compact else "Complaints", secondary_y=True, showgrid=False, rangemode="tozero"
    )
    return fig


def calendar_figure(
    daily: pd.DataFrame, *, month: str, metric: str, tokens: ThemeTokens, compact: bool = False
) -> go.Figure:
    """Calendar-style heatmap (weeks x weekdays) of one month.

    ``compact`` (phone portrait): no "Week of ..." row labels (every cell already shows its day number) and a
    horizontal color scale under the grid, so the grid gets the full width. Wider screens are unchanged.
    """
    column, title = CALENDAR_METRICS[metric]
    source = daily[daily["date"].dt.to_period("M").astype(str) == month].copy()
    if source.empty:
        return empty_figure(tokens, "No days in this month for the current window.")
    source["week_start"] = (source["date"] - pd.to_timedelta(source["date"].dt.weekday, unit="D")).dt.normalize()
    source["weekday"] = source["date"].dt.weekday
    weeks = sorted(source["week_start"].unique())
    z = np.full((len(weeks), 7), np.nan)
    text = np.full((len(weeks), 7), "", dtype=object)
    for row in source.itertuples(index=False):
        i, j = weeks.index(row.week_start), int(row.weekday)
        value = getattr(row, column)
        z[i, j] = value
        text[i, j] = str(row.date.day)
    week_labels = [f"Week of {pd.Timestamp(w):%b %d}" for w in weeks]
    finite = z[np.isfinite(z)]
    lo, hi = (float(finite.min()), float(finite.max())) if finite.size else (0.0, 1.0)
    span = (hi - lo) or 1.0
    annotations = []
    for i, label in enumerate(week_labels):
        for j, day in enumerate(WEEKDAYS):
            if not text[i, j]:
                continue
            value = z[i, j]
            cell = (
                sample_colorscale(tokens.sequential, [(value - lo) / span])[0] if np.isfinite(value) else tokens.app_bg
            )
            annotations.append(
                {"x": day, "y": label, "text": text[i, j], "showarrow": False,
                 "font": {"size": 11, "color": readable_text_color(cell)}}
            )
    colorbar = (
        {
            "orientation": "h", "x": 0.5, "xanchor": "center", "y": 0, "yanchor": "bottom", "yref": "container",
            "thickness": 10, "len": 0.9,  # no title: the chart title already names the metric and unit
        }
        if compact
        else {"title": {"text": title}, "thickness": 12}
    )
    fig = go.Figure(
        go.Heatmap(
            z=z, x=WEEKDAYS, y=week_labels, zmin=lo, zmax=hi,
            colorscale=tokens.sequential, xgap=3, ygap=3,
            colorbar=colorbar,
            hovertemplate="%{y} · %{x}<br>" + title + ": %{z:.1f}<extra></extra>",
        )
    )
    month_label = pd.Period(month).strftime("%B %Y")
    fig.update_layout(
        template=plotly_template(tokens.id),
        title=f"{title} by day, {month_label}",
        annotations=annotations,
        yaxis={"autorange": "reversed", "showgrid": False, "showticklabels": not compact, "ticks": "" if compact else None},
        xaxis={"side": "top", "showgrid": False},
        height=max(240, 70 + 46 * len(weeks)) + (40 if compact else 0),
        margin={"l": 8, "r": 8, "t": 70, "b": 8},
    )
    return fig


def rankings_figure(map_metrics: pd.DataFrame, *, pollutant: str, tokens: ThemeTokens, top: int = 15) -> go.Figure:
    """Top neighborhoods by period-average pollutant (direct sensor values only, as before)."""
    pol = POLLUTANTS[pollutant]
    column = f"{pol.column}_period"
    if column not in map_metrics:
        return empty_figure(tokens, "No neighborhood readings for the current filters.")
    ranked = (
        map_metrics.assign(_v=pd.to_numeric(map_metrics[column], errors="coerce"))
        .dropna(subset=["_v"])
        .sort_values("_v", ascending=False)
        .head(top)
    )
    if ranked.empty:
        return empty_figure(tokens, "No neighborhood readings for the current filters.")
    ranked = ranked.iloc[::-1]  # largest at the top of a horizontal bar chart
    fig = go.Figure(
        go.Bar(
            x=ranked["_v"], y=ranked["neighborhood"], orientation="h",
            marker={"color": ranked["_v"], "colorscale": tokens.sequential, "showscale": False},
            text=[f"{v:.1f}" for v in ranked["_v"]], textposition="outside", cliponaxis=False,
            hovertemplate="%{y}<br>" + pol.label + " %{x:.2f} " + pol.unit + "<extra></extra>",
        )
    )
    fig.update_layout(
        template=plotly_template(tokens.id),
        title=f"Top {len(ranked)} neighborhoods by {pol.label}",
        xaxis={"title": f"{pol.label} average ({pol.unit})", "rangemode": "tozero"},
        yaxis={"automargin": True},
        height=90 + 30 * len(ranked),
        margin={"l": 8, "r": 40, "t": 48, "b": 8},
    )
    return fig


def lag_figure(lag_df: pd.DataFrame, *, tokens: ThemeTokens) -> go.Figure:
    """Lead-lag correlations; lags supported by fewer than MIN_LAG_PAIRS day-pairs are faded."""
    if lag_df.empty or lag_df["correlation"].isna().all():
        return empty_figure(tokens, "Not enough days to compute lead-lag correlations.")
    reliable = lag_df["n_pairs"] >= MIN_LAG_PAIRS
    limit = max(0.3, float(lag_df["correlation"].abs().max()) * 1.25)
    limit = min(limit, 1.0)
    fig = go.Figure(
        go.Bar(
            x=lag_df["lag_days"], y=lag_df["correlation"],
            marker={
                "color": lag_df["correlation"], "colorscale": tokens.diverging, "cmin": -1, "cmax": 1,
                "showscale": False, "opacity": np.where(reliable, 1.0, 0.3),
                "line": {"color": tokens.muted, "width": np.where(reliable, 0, 1)},
            },
            customdata=np.stack([lag_df["n_pairs"], np.where(reliable, "", " (few day-pairs)")], axis=-1),
            hovertemplate="Lag %{x} day(s)<br>r = %{y:.3f}<br>%{customdata[0]} day-pairs%{customdata[1]}<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color=tokens.muted, line_width=1)
    fig.update_layout(
        template=plotly_template(tokens.id),
        title="Lead-lag correlation: PM2.5 on day t vs complaints on day t + lag",
        xaxis={"title": "Lag (days)", "dtick": 1},
        # Symmetric on purpose (so +/- correlations compare fairly): zoom works along the lag axis only.
        yaxis={"title": "Correlation (r)", "range": [-limit, limit], "fixedrange": True},
        height=360,
    )
    return fig


def spike_figure(
    spike_df: pd.DataFrame, baseline: float, *, top_pct: int, tokens: ThemeTokens
) -> go.Figure:
    if spike_df.empty or spike_df["mean_complaints"].isna().all():
        return empty_figure(tokens, "No PM2.5 spike days in this window.")
    fig = go.Figure(
        go.Scatter(
            x=spike_df["offset_day"], y=spike_df["mean_complaints"], mode="lines+markers",
            line={"color": tokens.accent, "width": 2}, marker={"size": 8, "color": tokens.accent},
            hovertemplate="Day %{x:+d}<br>Mean complaints %{y:.2f}<extra></extra>", name="Around spikes",
        )
    )
    if not np.isnan(baseline):
        fig.add_hline(
            y=baseline, line_dash="dash", line_color=tokens.muted,
            annotation_text="non-spike baseline", annotation_font_color=tokens.muted,
        )
    fig.update_layout(
        template=plotly_template(tokens.id),
        title=f"Complaints around PM2.5 spike days (top {top_pct}% of days, citywide)",
        xaxis={"title": "Days from spike day", "dtick": 1},
        yaxis={"title": "Mean complaints", "rangemode": "tozero"},
        height=340,
    )
    return fig


def default_calendar_month(window_end: date) -> str:
    return f"{window_end:%Y-%m}"


def month_options(daily: pd.DataFrame) -> list[str]:
    if daily.empty:
        return []
    return sorted(daily["date"].dt.to_period("M").astype(str).unique().tolist())

