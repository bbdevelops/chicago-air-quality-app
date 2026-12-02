"""Main map figure: neighborhood choropleth or sensor heatmap, plus optional sensor/complaint layers.

Purpose: pure figure builder (no Dash imports) - easy to unit-test, reused by the map callback.
Inputs:  a Selection, the ViewState (metric, mode, layers), ThemeTokens, the display-GeoJSON URL, and whether the
         browser can start WebGL.
Outputs: a go.Figure. Geometry is referenced by URL (fetched once and cached by the browser), so callback
         payloads stay small; the legend is HTML (dash_app.legend), so colorbars/legends are hidden here.
         With WebGL: MapLibre traces on a street basemap. Without it (MapLibre cannot start, so the map would stay
         blank): the same layers as plain SVG geo traces, with no basemap.
Used by: dash_app.pages.map callbacks.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from aqcore.markers import sensor_marker_sizes
from aqcore.palettes import ThemeTokens
from aqcore.registry import CHICAGO_CENTER, CHICAGO_ZOOM, COVERAGE_SOURCE_LABELS, METRICS, Metric
from aqcore.selection import Selection
from aqcore.state import ViewState
from aqi import aqi_category
from dash_app.theming import plotly_template

NEIGHBORHOOD_OPACITY = 0.58
SIMPLIFIED_OPACITY = 0.85  # no basemap under the simplified map, so the fills can be stronger
UNAVAILABLE_COLOR = "#7a7a7a"
HALO_COLOR = "#000000"


def color_range(metric: Metric, mode: str, selection: Selection) -> tuple[float, float]:
    """(cmin, cmax) shared by the figure and the HTML legend so they always agree."""
    if metric.scale_kind == "aqi":
        return 0.0, 500.0
    if mode == "heatmap":
        values = pd.to_numeric(selection.sensors.get(metric.heatmap_col), errors="coerce")
    else:
        values = pd.to_numeric(selection.map_metrics.get(metric.choropleth_col), errors="coerce")
    values = values.dropna() if values is not None else pd.Series(dtype=float)
    if values.empty:
        return 0.0, 1.0
    lo, hi = float(values.min()), float(values.max())
    if metric.scale_kind == "count":
        lo = min(lo, 0.0)
    if math.isclose(lo, hi):
        hi = lo + 1.0
    return lo, hi


def format_value(metric: Metric, value: float) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "no data"
    text = f"{value:{metric.value_format}}"
    return f"{text} {metric.unit}".strip()


def _neighborhood_hover(metric: Metric, frame: pd.DataFrame, values: pd.Series) -> list[str]:
    lines = []
    for name, value, source in zip(frame["neighborhood"], values, frame["coverage_source"], strict=True):
        label = f"{metric.short_label} {format_value(metric, value)}"
        if metric.scale_kind == "aqi" and not pd.isna(value):
            label += f" · {aqi_category(value)[0]}"
        coverage = COVERAGE_SOURCE_LABELS.get(str(source), str(source))
        lines.append(f"<b>{name}</b><br>{label}<br><span style='opacity:.75'>{coverage}</span>")
    return lines


def _sensor_hover(sensors: pd.DataFrame) -> list[str]:
    out = []
    for row in sensors.itertuples(index=False):
        pm = "n/a" if pd.isna(row.pm25_mean) else f"{row.pm25_mean:.1f} µg/m³"
        no2 = "n/a" if pd.isna(row.no2_mean) else f"{row.no2_mean:.1f} ppb"
        out.append(
            f"<b>{row.sensor_name}</b><br>{row.neighborhood if isinstance(row.neighborhood, str) else 'Unassigned'}"
            f"<br>PM2.5 {pm} · NO2 {no2}<br>Complaints {int(row.total_complaints)} · {int(row.active_days)} day(s)"
        )
    return out


def _complaint_hover(points: pd.DataFrame) -> list[str]:
    dates = points["date"].dt.strftime("%b %d, %Y")
    hoods = points["neighborhood"].fillna("Unassigned")
    nearest = points.get("nearest_sensor", pd.Series("Unknown", index=points.index)).fillna("Unknown")
    kinds = points.get("complaint_type", pd.Series("", index=points.index)).fillna("")
    return [
        f"<b>311 complaint {cid}</b><br>{d} · {h}<br>{('Type: ' + k + '<br>') if k else ''}Nearest sensor: {n}"
        for cid, d, h, n, k in zip(points["complaint_id"], dates, hoods, nearest, kinds, strict=True)
    ]


def _trace_types(webgl: bool) -> tuple[type, type]:
    """(area, points) trace classes: MapLibre (WebGL) or plain SVG geo traces taking the same arguments."""
    return (go.Choroplethmap, go.Scattermap) if webgl else (go.Choropleth, go.Scattergeo)


def _empty_geo_trace(points: type) -> go.BaseTraceType:
    return points(lat=[], lon=[], mode="markers", showlegend=False, hoverinfo="none")


def build_map_figure(
    selection: Selection,
    state: ViewState,
    tokens: ThemeTokens,
    geojson_url: str,
    *,
    uirevision: str = "map",
    selected_neighborhood: str | None = None,
    boundary_neighborhoods: tuple[str, ...] | list[str] | None = None,
    webgl: bool = True,
) -> go.Figure:
    """The map figure. ``webgl=False`` draws the simplified version for browsers that cannot start WebGL."""
    metric = METRICS[state.metric]
    cmin, cmax = color_range(metric, state.mode, selection)
    scale = tokens.scale_for(metric.scale_kind)
    area_trace, point_trace = _trace_types(webgl)
    # Shapes are matched by their "neighborhood" property; geo traces need that match mode spelled out.
    shapes: dict = {"geojson": geojson_url, "featureidkey": "properties.neighborhood"}
    if not webgl:
        shapes["locationmode"] = "geojson-id"
    traces: list[go.BaseTraceType] = []

    if state.mode == "heatmap":
        heat = selection.sensors.dropna(subset=["lat", "lon", metric.heatmap_col])
        hover = {"text": _sensor_hover(heat), "hovertemplate": "%{text}<extra></extra>", "name": "Heatmap"}
        if heat.empty:
            traces.append(_empty_geo_trace(point_trace))
        elif webgl:
            traces.append(
                go.Densitymap(
                    lat=heat["lat"], lon=heat["lon"], z=heat[metric.heatmap_col], radius=28, coloraxis="coloraxis",
                    **hover,
                )
            )
        else:
            # No density layer without WebGL: one large, soft dot per sensor, colored by its value.
            traces.append(
                go.Scattergeo(
                    lat=heat["lat"], lon=heat["lon"], mode="markers",
                    marker={"size": 22, "color": heat[metric.heatmap_col], "coloraxis": "coloraxis", "opacity": 0.7},
                    **hover,
                )
            )
    else:
        mm = selection.map_metrics
        values = pd.to_numeric(mm[metric.choropleth_col], errors="coerce")
        has_value = values.notna()
        shown, missing = mm[has_value], mm[~has_value]
        traces.append(
            area_trace(
                **shapes,
                locations=shown["neighborhood"], z=values[has_value], coloraxis="coloraxis",
                marker={"opacity": NEIGHBORHOOD_OPACITY if webgl else SIMPLIFIED_OPACITY, "line": {"width": 0}},
                text=_neighborhood_hover(metric, shown, values[has_value]), hovertemplate="%{text}<extra></extra>",
                name="Neighborhoods",
            )
        )
        if not missing.empty:
            # Neighborhoods with no value stay visible (grey) and clickable for their details.
            traces.append(
                area_trace(
                    **shapes,
                    locations=missing["neighborhood"], z=np.zeros(len(missing)),
                    colorscale=[[0, UNAVAILABLE_COLOR], [1, UNAVAILABLE_COLOR]], showscale=False,
                    marker={"opacity": 0.22, "line": {"width": 0}},
                    text=_neighborhood_hover(metric, missing, values[~has_value]),
                    hovertemplate="%{text}<extra></extra>", name="No data",
                )
            )

    # Boundaries: ONE transparent choropleth trace outlining every neighborhood (not ~98 line traces, and not a
    # MapLibre layout layer, which breaks when the basemap style changes on a theme switch).
    outlines = list(boundary_neighborhoods) if boundary_neighborhoods else list(selection.map_metrics["neighborhood"])
    if outlines:
        traces.append(
            area_trace(
                **shapes,
                locations=outlines, z=np.zeros(len(outlines)),
                colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]], showscale=False,
                marker={"line": {"color": tokens.boundary_line, "width": 1}}, hoverinfo="skip", name="Boundaries",
            )
        )

    if selected_neighborhood:
        traces.append(
            area_trace(
                **shapes,
                locations=[selected_neighborhood], z=[0],
                colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]], showscale=False,
                marker={"line": {"color": tokens.accent, "width": 3}}, hoverinfo="skip", name="Selected",
            )
        )

    if "sensors" in state.layers and not selection.sensors.empty:
        sensors = selection.sensors.dropna(subset=["lat", "lon"])
        sizes = sensor_marker_sizes(sensors["total_complaints"])
        # Dark halo underneath so markers stay visible on any fill color (scattermap has no marker outline).
        traces.append(
            point_trace(
                lat=sensors["lat"], lon=sensors["lon"], mode="markers",
                marker={"size": sizes + 3, "color": HALO_COLOR, "opacity": 0.55},
                hoverinfo="skip", showlegend=False, name="Sensor halo",
            )
        )
        traces.append(
            point_trace(
                lat=sensors["lat"], lon=sensors["lon"], mode="markers",
                marker={
                    "size": sizes,
                    "color": sensors["pm25_mean"], "coloraxis": "coloraxis2", "opacity": 0.85,
                },
                text=_sensor_hover(sensors), hovertemplate="%{text}<extra></extra>", name="Sensors",
                # Tapping a sensor selects its neighborhood (same detail card as tapping the polygon).
                customdata=sensors["neighborhood"].fillna(""),
            )
        )

    if "complaints" in state.layers and not selection.complaint_points.empty:
        points = selection.complaint_points
        traces.append(
            point_trace(
                lat=points["latitude"], lon=points["longitude"], mode="markers",
                marker={"size": 7, "color": tokens.marker_solid, "opacity": 0.95},
                text=_complaint_hover(points), hovertemplate="%{text}<extra></extra>", name="Complaints",
            )
        )

    fig = go.Figure(data=traces)
    if webgl:
        fig.update_layout(map={"style": tokens.map_style, "center": CHICAGO_CENTER, "zoom": CHICAGO_ZOOM})
    else:
        # Plain SVG: no basemap or world outline, zoomed to the city's shapes.
        fig.update_layout(
            geo={
                "fitbounds": "locations", "visible": False, "projection": {"type": "mercator"},
                "bgcolor": "rgba(0,0,0,0)",
            }
        )
    fig.update_layout(
        template=plotly_template(tokens.id),
        coloraxis={"colorscale": scale, "cmin": cmin, "cmax": cmax, "showscale": False},
        coloraxis2={"colorscale": tokens.marker_scale, "showscale": False},
        showlegend=False,
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        uirevision=uirevision,
        hovermode="closest",
        dragmode="pan",
    )
    return fig
