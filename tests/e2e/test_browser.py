"""Browser tests: the real app in Chromium at desktop, tablet and phone (touch) sizes.

Run:  pytest -m e2e          (first: python -m playwright install chromium)
Starts ``python -m dash_app`` on a free port against data/clean (set AQ_DATA_ROOT to use other data).
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e
playwright_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[2]
VIEWPORTS = {
    "desktop": {"viewport": {"width": 1440, "height": 900}},
    "tablet": {"viewport": {"width": 768, "height": 1024}, "has_touch": True},
    "phone": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True, "device_scale_factor": 2},
}
IGNORED_CONSOLE = ("WebGL", "GPU stall", "favicon")

# Browsers without WebGL (the owner's Firefox could not create any WebGL context, so the MapLibre map stayed blank).
# The init script makes the matching getContext("webgl"/"webgl2") calls return null, as such a browser does.
NO_WEBGL = {
    "off": "true",  # every WebGL request fails: WebGL is off or broken in this browser
    # The page's own check passes, but MapLibre's canvas fails (e.g. the GPU gives out after the page loaded).
    "maplibre": "this.classList && this.classList.contains('maplibregl-canvas')",
}
_NO_WEBGL_SCRIPT = """(() => {
  const real = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (type, ...rest) {
    if (/webgl/i.test(String(type)) && (%s)) { return null; }
    return real.call(this, type, ...rest);
  };
})();"""

# The MapLibre map really started (a canvas alone proves nothing: MapLibre adds it before asking for WebGL).
MAPLIBRE_READY = """() => {
  const gd = document.querySelector('#map-graph .js-plotly-plot');
  const sub = gd && gd._fullLayout && gd._fullLayout.map && gd._fullLayout.map._subplot;
  return !!(sub && sub.map && sub.map.painter && sub.map.painter.context && sub.map.painter.context.gl);
}"""
SIMPLIFIED_SHAPES = "#map-graph .geo .choroplethlocation"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def base_url():
    port = _free_port()
    env = {**os.environ, "PORT": str(port), "DASH_DEBUG": "0", "PYTHONPATH": str(ROOT)}
    proc = subprocess.Popen(
        [sys.executable, "-m", "dash_app"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            if urllib.request.urlopen(f"{url}/healthz", timeout=2).read() == b"ok":
                break
        except OSError:
            time.sleep(0.5)
    else:
        proc.terminate()
        pytest.fail("Dash server did not start")
    yield url
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="session")
def browser():
    with playwright_api.sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


def _new_page(browser, device: str, viewport: dict | None = None, webgl: str = "on"):
    options = {**VIEWPORTS[device], **({"viewport": viewport} if viewport else {})}
    ctx = browser.new_context(**options)
    # Skip the welcome card, but only on the first load (a reload must keep the prefs the test saved).
    ctx.add_init_script(
        "if (!localStorage.getItem('prefs')) localStorage.setItem('prefs', JSON.stringify({tour_seen: true}))"
    )
    if webgl != "on":
        ctx.add_init_script(_NO_WEBGL_SCRIPT % NO_WEBGL[webgl])
    pg = ctx.new_page()
    pg.errors = []
    pg.on("console", lambda m: pg.errors.append(m.text) if m.type == "error" and not m.text.startswith(IGNORED_CONSOLE) else None)
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.device = device
    return ctx, pg


@pytest.fixture(params=list(VIEWPORTS))
def page(request, browser):
    ctx, pg = _new_page(browser, request.param)
    yield pg
    ctx.close()


@pytest.fixture
def device_page(browser):
    """Factory for one device (optionally another viewport size, or no WebGL): ``device_page("phone", webgl="off")``."""
    contexts = []

    def make(device: str, viewport: dict | None = None, webgl: str = "on"):
        ctx, pg = _new_page(browser, device, viewport, webgl)
        contexts.append(ctx)
        return pg

    yield make
    for ctx in contexts:
        ctx.close()


def settle(pg, ms: int = 600) -> None:
    pg.wait_for_timeout(150)
    pg.wait_for_function("document.querySelectorAll('[data-dash-is-loading=\"true\"]').length === 0", timeout=30000)
    pg.wait_for_timeout(ms)


def open_app(pg, url: str, path: str = "/") -> None:
    pg.goto(url + path, wait_until="networkidle")
    settle(pg, 1200)


def test_map_is_the_first_thing_you_see(page, base_url):
    open_app(page, base_url)
    box = page.locator("#map-graph").bounding_box()
    viewport = page.viewport_size
    assert box["y"] < 80 and box["height"] > viewport["height"] * 0.5
    assert page.locator("#map-graph .maplibregl-canvas, #map-graph canvas").count() > 0
    assert page.evaluate(MAPLIBRE_READY), "the MapLibre map did not start (no WebGL context)"
    assert page.evaluate("document.documentElement.scrollWidth") <= viewport["width"]
    assert page.errors == []


def test_every_view_renders_a_chart_or_table(page, base_url):
    open_app(page, base_url)
    for path, selector in [("/trends", "#trends-graph .main-svg"), ("/rankings", "#rankings-graph .main-svg"),
                           ("/lag", "#lag-graph .main-svg"), ("/coverage", "#grid-all .ag-row")]:
        page.goto(base_url + path, wait_until="networkidle")
        settle(page)
        assert page.locator(selector).count() > 0, path
        assert page.evaluate("document.documentElement.scrollWidth") <= page.viewport_size["width"], path
    assert page.errors == []


def test_header_actions_fit_on_every_screen(page, base_url):
    open_app(page, base_url)
    width = page.viewport_size["width"]
    for button_id in ("theme-toggle", "share-button", "settings-button"):
        box = page.locator(f"#{button_id}").bounding_box()
        assert box and box["x"] + box["width"] <= width, button_id


def test_theme_and_colorblind_choices_persist(page, base_url):
    open_app(page, base_url)
    root = "document.documentElement"
    assert page.evaluate(f"{root}.getAttribute('data-mantine-color-scheme')") == "dark"  # default look
    page.locator("#theme-toggle").click()
    settle(page)
    assert page.evaluate(f"{root}.getAttribute('data-mantine-color-scheme')") == "light"
    page.locator("#settings-button").click()
    page.wait_for_timeout(400)
    page.locator(".mantine-Drawer-root").get_by_text("Colorblind-safe", exact=True).first.click()
    settle(page)
    assert page.evaluate(f"{root}.getAttribute('data-vision')") == "cvd"
    page.reload(wait_until="networkidle")
    settle(page)
    assert page.evaluate(f"{root}.getAttribute('data-mantine-color-scheme')") == "light"
    assert page.evaluate(f"{root}.getAttribute('data-vision')") == "cvd"
    assert page.errors == []


def test_share_link_restores_the_view(page, base_url):
    open_app(page, base_url, "/?m=no2&mode=heatmap")
    page.locator("#share-button").click()
    page.wait_for_timeout(500)
    link = page.locator("#share-url").input_value()
    assert "m=no2" in link and "mode=heatmap" in link and "s=" in link and "e=" in link
    fresh = page.context.new_page()
    fresh.goto(link, wait_until="networkidle")
    settle(fresh, 1000)
    assert "NO2" in fresh.locator("#map-legend").inner_text()
    assert "m=no2" in fresh.url


def test_switching_views_keeps_the_map_mounted(page, base_url):
    open_app(page, base_url)
    page.evaluate("document.getElementById('map-graph').dataset.probe = 'kept'")
    page.locator('a.nav-link[href="/trends"]:visible').click()
    settle(page)
    page.locator('a.nav-link[href="/"]:visible').click()
    settle(page)
    assert page.evaluate("document.getElementById('map-graph').dataset.probe") == "kept"
    assert "view-map" in page.locator("#main").get_attribute("class")


def test_presets_update_filters_and_url(page, base_url):
    open_app(page, base_url)
    page.locator("#filter-button").click()
    page.wait_for_timeout(400)
    page.locator(".preset-control").get_by_text("7D").click()
    settle(page)
    assert "s=" in page.url and "e=" in page.url
    assert "–" in page.locator("#filter-summary").inner_text()


def test_first_visit_offers_the_tour(browser, base_url):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    pg = ctx.new_page()
    pg.goto(base_url, wait_until="networkidle")
    settle(pg, 1000)
    assert pg.get_by_text("Welcome to the Chicago Air Quality Explorer").is_visible()
    pg.get_by_role("button", name="Take the 30-second tour").click()
    pg.wait_for_timeout(300)
    assert pg.locator(".tour-target").count() == 1
    ctx.close()


# ── Issue #5: mobile fixes ──────────────────────────────────────────────────
def touch_drag(pg, x: float, y: float, dx: float, dy: float, steps: int = 12) -> None:
    """A real one-finger drag through Chromium's input pipeline (so native scrolling and preventDefault apply)."""
    cdp = pg.context.new_cdp_session(pg)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    for i in range(1, steps + 1):
        point = {"x": x + dx * i / steps, "y": y + dy * i / steps}
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [point]})
        pg.wait_for_timeout(16)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    cdp.detach()
    pg.wait_for_timeout(600)


def tap_a_neighborhood(pg) -> None:
    """Tap (touch screens) or click (desktop) points on the map until one selects a neighborhood."""
    box = pg.locator("#map-graph").bounding_box()
    for fx, fy in [(0.55, 0.45), (0.6, 0.55), (0.5, 0.6), (0.65, 0.4)]:
        x, y = box["x"] + box["width"] * fx, box["y"] + box["height"] * fy
        if pg.device == "desktop":
            pg.mouse.click(x, y)
        else:
            pg.touchscreen.tap(x, y)
        settle(pg, 800)
        if "has-selection" in (pg.locator("#panel").get_attribute("class") or ""):
            return
    pytest.fail("no neighborhood under the tapped points")


def plot_box(pg, graph_id: str) -> dict:
    return pg.locator(f"#{graph_id} .nsewdrag").first.bounding_box()


def x_range(pg, graph_id: str) -> list:
    return pg.evaluate(f"document.querySelector('#{graph_id} .js-plotly-plot')._fullLayout.xaxis.range.slice()")


def test_tapping_a_neighborhood_previews_it_above_the_closed_sheet(device_page, base_url):
    pg = device_page("phone")
    open_app(pg, base_url)
    tap_a_neighborhood(pg)
    assert "is-open" not in pg.locator("#panel").get_attribute("class")
    peek = pg.locator("#panel-peek").inner_text()
    assert "Details" in peek
    assert pg.locator("#panel-peek-button").get_attribute("aria-label").startswith("Show details for ")
    label = pg.locator("#map-graph .hoverlayer .hovertext").first.bounding_box()
    assert label and label["y"] + label["height"] <= pg.locator("#panel").bounding_box()["y"]
    assert pg.errors == []


def test_the_sheet_opens_on_the_neighborhood_and_scrolls(device_page, base_url):
    pg = device_page("phone")
    open_app(pg, base_url)
    tap_a_neighborhood(pg)
    pg.locator("#panel-peek-button").tap()
    settle(pg)
    assert "is-open" in pg.locator("#panel").get_attribute("class")
    assert pg.locator("#neighborhood-detail").bounding_box()["y"] < pg.locator(".aqi-card").bounding_box()["y"]
    scroller = pg.locator("#panel > .panel-scroll")
    sizes = scroller.evaluate("el => [el.scrollHeight, el.clientHeight]")
    assert sizes[0] > sizes[1], "the sheet's content should be taller than the sheet here"
    box = scroller.bounding_box()
    touch_drag(pg, box["x"] + box["width"] / 2, box["y"] + box["height"] * 0.8, 0, -300)
    assert scroller.evaluate("el => el.scrollTop") > 100  # a finger scrolls the sheet (it used to be cut off)
    button = pg.locator("#detail-filter")
    button.scroll_into_view_if_needed()
    bb = button.bounding_box()
    assert pg.evaluate(
        "([x, y]) => !!document.elementFromPoint(x, y).closest('#detail-filter')",
        [bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2],
    ), "the card's button is covered or clipped"
    end = pg.evaluate("""() => {
        const sc = document.querySelector('#panel > .panel-scroll');
        sc.scrollTop = sc.scrollHeight;
        const kids = [...document.querySelectorAll('#panel-body > *')].filter(k => k.getBoundingClientRect().height > 0);
        const last = kids.reduce((a, b) => (a.getBoundingClientRect().bottom > b.getBoundingClientRect().bottom ? a : b));
        const r = last.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + r.width / 2, r.bottom - 4);
        return {reachable: last.contains(hit), lastBottom: r.bottom, sheetBottom: sc.getBoundingClientRect().bottom};
    }""")
    assert end["reachable"] and end["lastBottom"] <= end["sheetBottom"] + 1, end  # the end of the sheet is visible
    assert pg.errors == []


def test_legend_taps_never_reach_the_map(device_page, base_url):
    pg = device_page("phone")
    open_app(pg, base_url)
    head = pg.locator("#legend-toggle").bounding_box()
    legend = pg.locator("#map-legend").bounding_box()
    assert head["height"] >= 44
    pg.touchscreen.tap(legend["x"] + 4, legend["y"] + legend["height"] / 2)  # the very edge of the legend
    settle(pg)
    assert "is-toggled" in pg.locator("#map-legend").get_attribute("class")
    panel_class = pg.locator("#panel").get_attribute("class")
    assert "has-selection" not in panel_class and "is-open" not in panel_class


@pytest.mark.parametrize("device,viewport", [("phone", {"width": 390, "height": 600}),
                                             ("tablet", {"width": 768, "height": 700})])
@pytest.mark.parametrize("path,graph_id", [("/trends", "trends-graph"), ("/rankings", "rankings-graph")])
def test_swiping_over_a_chart_scrolls_the_page(device_page, base_url, device, viewport, path, graph_id):
    pg = device_page(device, viewport)
    open_app(pg, base_url, path)
    before = x_range(pg, graph_id)
    box = plot_box(pg, graph_id)
    y = min(box["y"] + box["height"] * 0.6, viewport["height"] - 120)
    touch_drag(pg, box["x"] + box["width"] / 2, y, 20, -200)
    assert pg.evaluate("document.querySelector('.page-wrap').scrollTop") > 50
    assert x_range(pg, graph_id) == before  # not zoomed
    assert pg.errors == []


def test_zoom_button_unlocks_a_chart_and_reset_restores_it(device_page, base_url):
    pg = device_page("phone")
    open_app(pg, base_url, "/trends")
    frame = pg.locator("#trends-frame")
    assert pg.locator("#trends-zoom").is_visible() and not pg.locator("#trends-reset").is_visible()
    initial = x_range(pg, "trends-graph")
    pg.locator("#trends-zoom").tap()
    pg.wait_for_timeout(400)
    assert "is-unlocked" in frame.get_attribute("class")
    box = plot_box(pg, "trends-graph")
    touch_drag(pg, box["x"] + box["width"] * 0.25, box["y"] + box["height"] * 0.5, box["width"] * 0.4, 0)
    assert x_range(pg, "trends-graph") != initial
    assert pg.locator("#trends-reset").is_visible()
    pg.locator("#trends-reset").tap()
    settle(pg)
    assert frame.get_attribute("class") == "chart-frame"
    assert x_range(pg, "trends-graph") == initial
    assert pg.evaluate("document.querySelector('#trends-graph .js-plotly-plot')._fullLayout.dragmode") is False
    assert pg.errors == []


def test_desktop_zoom_shows_a_reset_button(device_page, base_url):
    pg = device_page("desktop")
    open_app(pg, base_url, "/trends")
    assert not pg.locator("#trends-zoom").is_visible()  # mouse users drag to zoom directly
    initial = x_range(pg, "trends-graph")

    def drag_zoom():
        box = plot_box(pg, "trends-graph")
        pg.mouse.move(box["x"] + box["width"] * 0.3, box["y"] + box["height"] * 0.5)
        pg.mouse.down()
        pg.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.5, steps=8)
        pg.mouse.up()
        pg.wait_for_timeout(500)

    drag_zoom()
    assert pg.locator("#trends-reset").is_visible() and x_range(pg, "trends-graph") != initial
    # The chart keeps its size when zoomed (it used to collapse and let the calendar section cover it).
    graph_h = pg.locator("#trends-graph").bounding_box()["height"]
    svg_h = pg.locator("#trends-graph .main-svg").first.bounding_box()["height"]
    assert abs(graph_h - svg_h) <= 2
    pg.locator("#trends-reset").click()
    settle(pg)
    assert not pg.locator("#trends-reset").is_visible() and x_range(pg, "trends-graph") == initial
    drag_zoom()
    box = plot_box(pg, "trends-graph")
    pg.mouse.dblclick(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    pg.wait_for_timeout(600)
    assert not pg.locator("#trends-reset").is_visible()  # double-click resets too
    assert pg.errors == []


@pytest.mark.parametrize("width", [360, 390])
def test_trends_legend_stays_inside_its_chart(device_page, base_url, width):
    pg = device_page("phone", {"width": width, "height": 800})
    open_app(pg, base_url, "/trends")
    graph = pg.locator("#trends-graph").bounding_box()
    legend = pg.locator("#trends-graph .legend").bounding_box()
    plot = plot_box(pg, "trends-graph")
    assert graph["y"] <= legend["y"] and legend["y"] + legend["height"] <= graph["y"] + graph["height"]
    assert legend["y"] + legend["height"] <= plot["y"] + 1  # above the plot, not on it
    # The x-axis ends with the data (the selection label used to stretch it weeks into the future).
    assert pg.evaluate("""() => {
        const gd = document.querySelector('#trends-graph .js-plotly-plot');
        const xs = gd.data[0].x, last = new Date(xs[xs.length - 1]);
        return new Date(gd._fullLayout.xaxis.range[1]) <= new Date(last.getTime() + 36 * 3600 * 1000);
    }""")


def test_calendar_uses_the_full_width_in_portrait(device_page, base_url):
    pg = device_page("phone")
    open_app(pg, base_url, "/trends")
    graph = pg.locator("#calendar-graph").bounding_box()
    assert plot_box(pg, "calendar-graph")["width"] >= 0.7 * graph["width"]
    ticks = "[...document.querySelectorAll('#calendar-graph .ytick text')].map(t => t.textContent).join('|')"
    assert "Week of" not in pg.evaluate(ticks)
    pg.set_viewport_size({"width": 844, "height": 390})  # rotate to landscape: the wide layout comes back
    settle(pg, 1200)
    assert "Week of" in pg.evaluate(ticks)
    assert pg.errors == []


# ── Browsers without WebGL: a simplified (SVG) map instead of a blank one ────────
def _overlaps(a: dict, b: dict) -> bool:
    return a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"] and a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"]


@pytest.mark.parametrize("device", ["desktop", "phone"])
def test_map_falls_back_without_webgl(device_page, base_url, device):
    pg = device_page(device, webgl="off")
    open_app(pg, base_url)
    assert pg.evaluate("document.documentElement.getAttribute('data-webgl')") == "false"
    shapes = pg.locator(SIMPLIFIED_SHAPES)
    assert shapes.count() > 50, "the neighborhoods should be drawn without WebGL"
    notice = pg.locator("#map-notice")
    assert notice.is_visible() and "WebGL" in notice.inner_text()
    box = pg.locator("#map-notice .map-notice-box").bounding_box()
    for other in ("#map-toolbar .toolbar-scroll", "#map-toolbar .toolbar-row", ".map-actions", "#map-legend"):
        assert not _overlaps(box, pg.locator(other).bounding_box()), f"the notice covers {other}"

    if device == "desktop":
        # Zooming the simplified map works, and puts no (MapLibre-only) map position into share links.
        scale = "document.querySelector('#map-graph .geo .choroplethlayer').getBoundingClientRect().width"
        before = pg.evaluate(scale)
        graph = pg.locator("#map-graph").bounding_box()
        pg.mouse.move(graph["x"] + graph["width"] / 2, graph["y"] + graph["height"] / 2)
        pg.mouse.wheel(0, -400)
        settle(pg)
        assert pg.evaluate(scale) > before
        pg.locator("#share-button").click()
        pg.wait_for_timeout(500)
        assert "z=" not in pg.locator("#share-url").input_value()
        pg.keyboard.press("Escape")
        settle(pg)

    tap_a_neighborhood(pg)  # tap / click to select still works
    if device == "phone":
        assert "Details" in pg.locator("#panel-peek").inner_text()
    else:
        assert pg.locator("#neighborhood-detail").is_visible()

    reset = pg.locator("#reset-view")
    reset.tap() if device == "phone" else reset.click()
    settle(pg)
    pg.locator("#theme-toggle").click()
    settle(pg)
    assert shapes.count() > 50  # still drawn after a viewport reset and a theme switch

    close = pg.locator("#map-notice-close")
    close.tap() if device == "phone" else close.click()
    settle(pg)
    assert not notice.is_visible()
    pg.reload(wait_until="networkidle")
    settle(pg, 1200)
    assert shapes.count() > 50 and not notice.is_visible()  # dismissed for the rest of the visit
    assert pg.errors == []


def test_map_falls_back_when_maplibre_fails_after_the_check(device_page, base_url):
    pg = device_page("desktop", webgl="maplibre")
    loads = []
    pg.on("load", lambda _: loads.append(1))
    open_app(pg, base_url, "/?m=no2")
    pg.wait_for_function(f"document.querySelectorAll('{SIMPLIFIED_SHAPES}').length > 50", timeout=30000)
    settle(pg, 800)
    assert len(loads) == 2, "expected exactly one reload into the simplified map"
    assert "m=no2" in pg.url and "NO2" in pg.locator("#map-legend").inner_text()  # the view survived the reload
    assert pg.evaluate("document.documentElement.getAttribute('data-webgl')") == "false"
    assert pg.locator("#map-notice").is_visible()
    tap_a_neighborhood(pg)  # nothing left over from the failed map sits on top of the new one
    assert pg.locator("#neighborhood-detail").is_visible()
    assert pg.errors == []
