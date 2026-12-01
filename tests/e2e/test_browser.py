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


@pytest.fixture(params=list(VIEWPORTS))
def page(request, browser):
    ctx = browser.new_context(**VIEWPORTS[request.param])
    # Skip the welcome card, but only on the first load (a reload must keep the prefs the test saved).
    ctx.add_init_script(
        "if (!localStorage.getItem('prefs')) localStorage.setItem('prefs', JSON.stringify({tour_seen: true}))"
    )
    pg = ctx.new_page()
    pg.errors = []
    pg.on("console", lambda m: pg.errors.append(m.text) if m.type == "error" and not m.text.startswith(IGNORED_CONSOLE) else None)
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.device = request.param
    yield pg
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
