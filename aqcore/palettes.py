"""Theme tokens: the one source of colors and fonts for charts, maps, legends and page chrome.

Purpose: build the four themes from two independent choices - color scheme (dark | light) and color vision
         (standard | cvd) - so Plotly templates, generated CSS and HTML legends can never drift apart.
Inputs:  a scheme and a vision id.
Outputs: ``ThemeTokens`` (frozen) with chrome colors, fonts, explicit color scales (lists of [pos, color])
         and the AQI category colors.
Used by: dash_app.theming (Plotly templates, Mantine theme, CSS variables) and dash_app.legend.

* dark + standard  = the original "Terminal" look, unchanged (#0a0a0a, #00ff41, monospace, EPA AQI).
* light + standard = the original "Accessible" look, unchanged (white, #0b6bcb, sans, YlOrRd, EPA AQI).
* cvd variants keep the chrome and swap every data scale for a colorblind-safe one: viridis (dark) /
  cividis (light) ramps, a blue<->orange diverging scale and the AQI_CVD_COLORS categories.
Scales are explicit stop lists (copied from Plotly's named scales where those were used before) so the
browser legend can render the exact same gradient.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from aqi import AQI_CVD_COLORS, AQI_EPA_COLORS, build_aqi_colorscale, build_aqi_css_gradient

Scheme = Literal["dark", "light"]
Vision = Literal["standard", "cvd"]
Scale = list[list]  # [[position 0..1, css color], ...]

SCHEMES: tuple[str, ...] = ("dark", "light")
VISIONS: tuple[str, ...] = ("standard", "cvd")
APPEARANCES: dict[str, str] = {"dark": "Dark", "light": "Light", "auto": "Auto"}
VISION_LABELS: dict[str, str] = {"standard": "Standard", "cvd": "Colorblind-safe"}
DEFAULT_SCHEME: Scheme = "dark"
DEFAULT_VISION: Vision = "standard"

MONO_FONT = "'Source Code Pro', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
SANS_FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif"


def _even(colors: list[str]) -> Scale:
    n = len(colors) - 1
    return [[i / n, c] for i, c in enumerate(colors)]


# Terminal (original dark) ramps.
TERMINAL_SEQUENTIAL: Scale = [[0, "#001a00"], [0.25, "#005500"], [0.5, "#00aa33"], [0.75, "#00ff41"], [1, "#aaffaa"]]
TERMINAL_DENSITY: Scale = [[0, "#000000"], [0.25, "#003300"], [0.5, "#00aa33"], [0.75, "#00ff41"], [1, "#ccffcc"]]
TERMINAL_DIVERGING: Scale = [[0, "#550000"], [0.5, "#1a3a1a"], [1, "#00ff41"]]
TERMINAL_MARKERS: Scale = [[0, "#003300"], [0.25, "#00aa33"], [0.5, "#00ff41"], [0.75, "#aaff44"], [1, "#ffffff"]]

# Plotly's named scales, as explicit stops (identical rendering to the old named-scale usage).
YLORRD: Scale = _even(
    ["#ffffcc", "#ffeda0", "#fed976", "#feb24c", "#fd8d3c", "#fc4e2a", "#e31a1c", "#bd0026", "#800026"]
)
RDBU_R: Scale = _even(
    [
        "#053061", "#2166ac", "#4393c3", "#92c5de", "#d1e5f0", "#f7f7f7",
        "#fddbc7", "#f4a582", "#d6604d", "#b2182b", "#67001f",
    ]
)
VIRIDIS: Scale = _even(
    ["#440154", "#482878", "#3e4989", "#31688e", "#26828e", "#1f9e89", "#35b779", "#6ece58", "#b5de2b", "#fde725"]
)
CIVIDIS: Scale = _even(
    ["#00224e", "#123570", "#3b496c", "#575d6d", "#707173", "#8a8678", "#a59c74", "#c3b369", "#e1cc55", "#fee838"]
)
# Blue <-> orange: distinguishable under all common color-vision deficiencies.
DIVERGING_CVD_DARK: Scale = [[0, "#2c7bb6"], [0.25, "#73add4"], [0.5, "#2a2a2a"], [0.75, "#f2a55a"], [1, "#e66101"]]
DIVERGING_CVD_LIGHT: Scale = [[0, "#2166ac"], [0.25, "#92c5de"], [0.5, "#f7f7f7"], [0.75, "#fdb863"], [1, "#e66101"]]


@dataclass(frozen=True)
class ThemeTokens:
    scheme: Scheme
    vision: Vision
    # Chrome
    app_bg: str
    paper_bg: str
    plot_bg: str
    secondary_bg: str
    font_color: str
    font_family: str
    accent: str
    grid: str
    muted: str
    panel_bg: str
    panel_border: str
    map_style: str
    boundary_line: str
    # Data
    sequential: Scale
    density: Scale
    diverging: Scale
    marker_scale: Scale
    marker_solid: str
    bar_secondary: str
    aqi_colors: tuple[str, ...]
    aqi_colorscale: Scale = field(default_factory=list)

    @property
    def id(self) -> str:
        return f"{self.scheme}-{self.vision}"

    @property
    def aqi_css_gradient(self) -> str:
        return build_aqi_css_gradient(self.aqi_colors)

    def scale_for(self, scale_kind: str) -> Scale:
        """Choropleth/heatmap scale for a registry ``scale_kind``."""
        return self.aqi_colorscale if scale_kind == "aqi" else self.sequential


def scale_to_css_gradient(scale: Scale, direction: str = "to right") -> str:
    stops = ",".join(f"{color} {float(pos) * 100:.1f}%" for pos, color in scale)
    return f"linear-gradient({direction},{stops})"


def _dark(vision: Vision) -> ThemeTokens:
    cvd = vision == "cvd"
    aqi_colors = AQI_CVD_COLORS if cvd else AQI_EPA_COLORS
    return ThemeTokens(
        scheme="dark",
        vision=vision,
        app_bg="#0a0a0a",
        paper_bg="#0a0a0a",
        plot_bg="#0a0a0a",
        secondary_bg="#111111",
        font_color="#e0e0e0",
        font_family=MONO_FONT,
        accent="#00ff41",
        grid="#1a3a1a",
        muted="#888888",
        panel_bg="rgba(10, 10, 10, 0.88)",
        panel_border="rgba(0, 255, 65, 0.40)",
        map_style="carto-darkmatter",
        boundary_line="rgba(0, 255, 65, 0.25)",
        sequential=VIRIDIS if cvd else TERMINAL_SEQUENTIAL,
        density=VIRIDIS if cvd else TERMINAL_DENSITY,
        diverging=DIVERGING_CVD_DARK if cvd else TERMINAL_DIVERGING,
        marker_scale=VIRIDIS if cvd else TERMINAL_MARKERS,
        marker_solid="#ffffff" if cvd else "#00ff41",
        bar_secondary="#56b4e9" if cvd else "#4a9a5a",
        aqi_colors=aqi_colors,
        aqi_colorscale=build_aqi_colorscale(colors=aqi_colors),
    )


def _light(vision: Vision) -> ThemeTokens:
    cvd = vision == "cvd"
    aqi_colors = AQI_CVD_COLORS if cvd else AQI_EPA_COLORS
    return ThemeTokens(
        scheme="light",
        vision=vision,
        app_bg="#ffffff",
        paper_bg="#ffffff",
        plot_bg="#ffffff",
        secondary_bg="#f0f2f6",
        font_color="#1a1a1a",
        font_family=SANS_FONT,
        accent="#0b6bcb",
        grid="#dcdcdc",
        muted="#5a5a5a",
        panel_bg="rgba(255, 255, 255, 0.92)",
        panel_border="rgba(0, 0, 0, 0.22)",
        map_style="carto-positron",
        boundary_line="rgba(40, 40, 40, 0.35)",
        sequential=CIVIDIS if cvd else YLORRD,
        density=CIVIDIS if cvd else YLORRD,
        diverging=DIVERGING_CVD_LIGHT if cvd else RDBU_R,
        marker_scale=CIVIDIS if cvd else YLORRD,
        marker_solid="#1a1a1a" if cvd else "#d62728",
        bar_secondary="#e69f00" if cvd else "#f4a259",
        aqi_colors=aqi_colors,
        aqi_colorscale=build_aqi_colorscale(colors=aqi_colors),
    )


THEMES: dict[str, ThemeTokens] = {
    f"{scheme}-{vision}": (_dark if scheme == "dark" else _light)(vision)  # type: ignore[arg-type]
    for scheme in SCHEMES
    for vision in VISIONS
}


def get_tokens(scheme: str | None, vision: str | None) -> ThemeTokens:
    """Tokens for a scheme/vision pair; unknown values fall back to the defaults (dark, standard)."""
    scheme = scheme if scheme in SCHEMES else DEFAULT_SCHEME
    vision = vision if vision in VISIONS else DEFAULT_VISION
    return THEMES[f"{scheme}-{vision}"]
