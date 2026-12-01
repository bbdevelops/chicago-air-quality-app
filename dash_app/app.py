"""Chicago Air Quality Explorer - Dash + Mantine entry point.

Purpose: create the Dash app, register pages and callbacks, add the GeoJSON and health-check routes, and
         warm the default view so the first visitor after a (cold) start does not wait for computation.
Inputs:  data/clean/* (via dash_app.data), environment: AQ_DATA_ROOT, PORT, HOST, DASH_DEBUG.
Outputs: ``app`` (Dash) and ``server`` (Flask/WSGI, served by gunicorn - see dash_app/wsgi.py).
Used by: ``python -m dash_app`` (development) and ``gunicorn dash_app.wsgi:server`` (production).
"""

from __future__ import annotations

import logging
from pathlib import Path

import dash
import dash_mantine_components as dmc
from dash import Dash, html
from flask import Response

from dash_app import data, ids
from dash_app.theming import mantine_theme, theme_css

log = logging.getLogger(__name__)

# Applied before the first paint: saved theme (or ?theme=/&vision= from a shared link), defaulting to dark.
_PRE_RENDER = """
<script>
(function () {
  var appearance = 'dark', vision = 'standard';
  try {
    var saved = JSON.parse(localStorage.getItem('aq-theme') || '{}');
    if (saved.appearance) appearance = saved.appearance;
    if (saved.vision) vision = saved.vision;
  } catch (e) {}
  var q = new URLSearchParams(window.location.search);
  if (['dark', 'light', 'auto'].indexOf(q.get('theme')) >= 0) appearance = q.get('theme');
  if (['standard', 'cvd'].indexOf(q.get('vision')) >= 0) vision = q.get('vision');
  var scheme = appearance === 'auto'
    ? (window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark')
    : appearance;
  var root = document.documentElement;
  root.setAttribute('data-mantine-color-scheme', scheme);
  root.setAttribute('data-vision', vision);
  root.setAttribute('data-touch', window.matchMedia('(hover: none) and (pointer: coarse)').matches ? 'true' : 'false');
  try { localStorage.setItem('mantine-color-scheme-value', scheme); } catch (e) {}
})();
</script>
"""

_INDEX = (
    """<!DOCTYPE html>
<html lang="en">
  <head>
    {%metas%}
    <title>{%title%}</title>
    {%favicon%}
    """
    + _PRE_RENDER
    + "<style>"
    + theme_css()
    + """</style>
    {%css%}
  </head>
  <body>
    {%app_entry%}
    <footer>
      {%config%}
      {%scripts%}
      {%renderer%}
    </footer>
  </body>
</html>"""
)

app = Dash(
    __name__,
    use_pages=True,
    pages_folder="",
    assets_folder=str(Path(__file__).resolve().parent / "assets"),
    suppress_callback_exceptions=True,
    title="Chicago Air Quality Explorer",
    update_title=None,
    meta_tags=[
        {"name": "viewport", "content": "width=device-width, initial-scale=1, viewport-fit=cover"},
        {"name": "description", "content": "Neighborhood air quality and 311 complaints across Chicago."},
        {"name": "theme-color", "content": "#0a0a0a"},
    ],
)
app.index_string = _INDEX
server = app.server

# Pages and callbacks register themselves on import (after the app exists).
from dash_app import state  # noqa: E402,F401
from dash_app.pages import coverage, lag, map, rankings, trends  # noqa: E402,F401

dash.register_page(
    "not_found_404",
    path="/404",
    nav=False,
    layout=html.Div(
        [html.H2("Page not found", className="page-title"), dash.dcc.Link("Back to the map", href="/")],
        className="page",
    ),
)


def _error_layout(message: str) -> dmc.MantineProvider:
    return dmc.MantineProvider(
        html.Div(
            [
                html.H2("The air quality data is not available", className="page-title"),
                html.P(message),
                html.P("Run: python run_pipeline.py --skip-api"),
            ],
            className="page",
        ),
        id=ids.PROVIDER,
        theme=mantine_theme(),
        defaultColorScheme="dark",
    )


def serve_layout():
    try:
        data.info()
    except (FileNotFoundError, ValueError) as exc:
        return _error_layout(str(exc))
    from dash_app.shell import layout as shell_layout

    return dmc.MantineProvider(
        shell_layout(),
        id=ids.PROVIDER,
        theme=mantine_theme(),
        defaultColorScheme="dark",
    )


app.layout = serve_layout


@server.route("/geo/<name>")
def neighborhood_geometry(name: str) -> Response:
    """Simplified boundaries; the name carries a content hash, so browsers may cache it forever."""
    response = Response(data.display_geojson_bytes(), mimetype="application/json")
    if name == data.display_geojson_name():
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        response.headers["Cache-Control"] = "no-cache"
    return response


@server.route("/healthz")
def healthz() -> Response:
    """Cheap liveness check for Render and the keep-warm pinger (never touches the data)."""
    response = Response("ok", mimetype="text/plain")
    response.headers["Cache-Control"] = "no-store"
    return response


def warm() -> None:
    try:
        data.warm()
    except (FileNotFoundError, ValueError) as exc:  # the layout shows the error instead
        log.warning("Data not available at startup: %s", exc)


warm()
