"""Theme tokens: the default look is unchanged, every combo is complete and readable, and the
colorblind-safe AQI palette stays distinguishable under simulated color-vision deficiencies."""

from __future__ import annotations

import itertools

import pytest

from aqcore.colorcheck import (
    VISIONS,
    blend,
    contrast_ratio,
    delta_e2000,
    min_adjacent_delta_e,
    readable_text_color,
    simulate,
)
from aqcore.palettes import THEMES, YLORRD, get_tokens, scale_to_css_gradient
from aqi import AQI_CATEGORIES, AQI_CVD_COLORS, AQI_EPA_COLORS, aqi_category, build_aqi_colorscale

DARK_BASEMAP, LIGHT_BASEMAP = "#111111", "#f5f5f3"
MAP_OPACITY = 0.58


def _min_pair_delta_e(colors, vision) -> float:
    seen = [simulate(c, vision) for c in colors]
    return min(delta_e2000(a, b) for a, b in itertools.combinations(seen, 2))


# ── The default look must not change ────────────────────────────────────────
def test_dark_standard_reproduces_the_original_terminal_theme() -> None:
    t = get_tokens("dark", "standard")
    assert (t.app_bg, t.secondary_bg, t.font_color, t.accent, t.grid, t.muted) == (
        "#0a0a0a", "#111111", "#e0e0e0", "#00ff41", "#1a3a1a", "#888888",
    )
    assert t.map_style == "carto-darkmatter"
    assert t.sequential[0] == [0, "#001a00"] and t.sequential[-1] == [1, "#aaffaa"]
    assert t.aqi_colors == AQI_EPA_COLORS
    assert "Source Code Pro" in t.font_family


def test_light_standard_reproduces_the_original_accessible_theme() -> None:
    t = get_tokens("light", "standard")
    assert (t.app_bg, t.accent, t.map_style, t.marker_solid) == ("#ffffff", "#0b6bcb", "carto-positron", "#d62728")
    assert t.sequential == YLORRD
    assert t.aqi_colors == AQI_EPA_COLORS


def test_unknown_theme_ids_fall_back_to_the_default() -> None:
    assert get_tokens("neon", None) is THEMES["dark-standard"]


def test_epa_colors_are_still_the_default_aqi_palette() -> None:
    assert AQI_EPA_COLORS == ("#00e400", "#ffff00", "#ff7e00", "#ff0000", "#8f3f97", "#7e0023")
    assert aqi_category(42)[1] == "#00e400"
    assert aqi_category(42, AQI_CVD_COLORS)[1] == AQI_CVD_COLORS[0]
    assert build_aqi_colorscale()[0] == [0.0, "#00e400"]


# ── Every combination is complete and readable ──────────────────────────────
@pytest.mark.parametrize("theme_id", sorted(THEMES))
def test_text_tokens_meet_wcag_aa_contrast(theme_id) -> None:
    t = THEMES[theme_id]
    assert contrast_ratio(t.font_color, t.app_bg) >= 4.5
    assert contrast_ratio(t.font_color, t.secondary_bg) >= 4.5
    assert contrast_ratio(t.muted, t.app_bg) >= 4.5
    assert contrast_ratio(t.accent, t.app_bg) >= 3.0  # accent is used for large text / UI only


@pytest.mark.parametrize("theme_id", sorted(THEMES))
def test_scales_are_well_formed(theme_id) -> None:
    t = THEMES[theme_id]
    for scale in (t.sequential, t.density, t.diverging, t.marker_scale, t.aqi_colorscale):
        positions = [float(p) for p, _ in scale]
        assert positions[0] == 0 and positions[-1] == 1
        assert positions == sorted(positions)
    assert len(t.aqi_colors) == len(AQI_CATEGORIES)
    assert scale_to_css_gradient(t.sequential).startswith("linear-gradient(")


@pytest.mark.parametrize("color", list(AQI_EPA_COLORS) + list(AQI_CVD_COLORS))
def test_aqi_card_text_is_readable_on_every_category_color(color) -> None:
    assert contrast_ratio(readable_text_color(color), color) >= 4.5


# ── Colorblind-safe AQI palette ─────────────────────────────────────────────
@pytest.mark.parametrize("vision", VISIONS)
def test_cvd_aqi_palette_categories_are_distinct_as_swatches(vision) -> None:
    assert min_adjacent_delta_e(list(AQI_CVD_COLORS), vision) >= 10
    assert _min_pair_delta_e(AQI_CVD_COLORS, vision) >= 10


@pytest.mark.parametrize("vision", VISIONS)
@pytest.mark.parametrize("basemap", [DARK_BASEMAP, LIGHT_BASEMAP])
def test_cvd_aqi_palette_stays_distinct_when_blended_onto_the_map(vision, basemap) -> None:
    blended = [blend(c, basemap, MAP_OPACITY) for c in AQI_CVD_COLORS]
    assert min_adjacent_delta_e(blended, vision) >= 6
    assert _min_pair_delta_e(blended, vision) >= 6


@pytest.mark.parametrize("basemap", [None, DARK_BASEMAP, LIGHT_BASEMAP])
def test_cvd_aqi_palette_beats_epa_colors_for_colorblind_viewers(basemap) -> None:
    def worst(colors) -> float:
        shown = [blend(c, basemap, MAP_OPACITY) for c in colors] if basemap else list(colors)
        return min(_min_pair_delta_e(shown, v) for v in VISIONS if v != "normal")

    assert worst(AQI_CVD_COLORS) > worst(AQI_EPA_COLORS)


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_cvd_themes_avoid_red_green_diverging_scales(scheme) -> None:
    t = get_tokens(scheme, "cvd")
    low, high = t.diverging[0][1], t.diverging[-1][1]
    for vision in VISIONS:
        assert delta_e2000(simulate(low, vision), simulate(high, vision)) >= 25
