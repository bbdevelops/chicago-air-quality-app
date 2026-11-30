"""Color accessibility checks: colorblindness simulation, CIEDE2000 color difference, WCAG contrast.

Purpose: let tests (and palette design) prove that palettes stay distinguishable and readable.
Inputs:  hex colors such as "#00e400".
Outputs: floats (ΔE2000, contrast ratios) and simulated hex colors.
Used by: tests/test_palettes.py and aqcore.palettes (readable text color on colored backgrounds).

Simulation uses the Machado, Oliveira & Fernandes (2009) matrices at severity 1.0, applied in linear sRGB.
No third-party dependencies, so CI needs nothing extra.
"""

from __future__ import annotations

import math

VISIONS = ("normal", "protanopia", "deuteranopia", "tritanopia")

_MACHADO = {
    "protanopia": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deuteranopia": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501, 0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
    "tritanopia": (
        (1.255528, -0.076749, -0.178779),
        (-0.078411, 0.930809, 0.147602),
        (0.004733, 0.691367, 0.303900),
    ),
}

_D65_WHITE = (0.95047, 1.0, 1.08883)


def hex_to_rgb(color: str) -> tuple[float, float, float]:
    """'#rrggbb' (or 'rgb(r,g,b)') -> sRGB floats in [0, 1]."""
    color = color.strip()
    if color.startswith("rgb"):
        parts = color[color.index("(") + 1 : color.index(")")].split(",")
        r, g, b = (float(p) for p in parts[:3])
        return r / 255.0, g / 255.0, b / 255.0
    value = color.lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return tuple(int(value[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


def rgb_to_hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(min(max(c, 0.0), 1.0) * 255):02x}" for c in rgb)


def _to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _to_srgb(c: float) -> float:
    c = min(max(c, 0.0), 1.0)
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def simulate(color: str, vision: str) -> str:
    """Hex color as seen with the given vision ('normal' returns the input)."""
    if vision == "normal":
        return rgb_to_hex(hex_to_rgb(color))
    matrix = _MACHADO[vision]
    lin = [_to_linear(c) for c in hex_to_rgb(color)]
    out = tuple(_to_srgb(sum(m * v for m, v in zip(row, lin, strict=True))) for row in matrix)
    return rgb_to_hex(out)  # type: ignore[arg-type]


def blend(color: str, background: str, alpha: float) -> str:
    """Alpha-composite ``color`` over ``background`` (sRGB, as browsers do)."""
    fg, bg = hex_to_rgb(color), hex_to_rgb(background)
    return rgb_to_hex(tuple(alpha * f + (1 - alpha) * b for f, b in zip(fg, bg, strict=True)))  # type: ignore[arg-type]


def relative_luminance(color: str) -> float:
    r, g, b = (_to_linear(c) for c in hex_to_rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: str, b: str) -> float:
    """WCAG 2.x contrast ratio (1..21)."""
    la, lb = relative_luminance(a), relative_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def readable_text_color(background: str, dark: str = "#111111", light: str = "#ffffff") -> str:
    """Whichever of ``dark``/``light`` text has more contrast on ``background``."""
    return dark if contrast_ratio(background, dark) >= contrast_ratio(background, light) else light


def _to_lab(color: str) -> tuple[float, float, float]:
    r, g, b = (_to_linear(c) for c in hex_to_rgb(color))
    x = 0.4124564 * r + 0.3575761 * g + 0.1804375 * b
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = 0.0193339 * r + 0.1191920 * g + 0.9503041 * b

    def f(t: float) -> float:
        return t ** (1 / 3) if t > (6 / 29) ** 3 else t / (3 * (6 / 29) ** 2) + 4 / 29

    fx, fy, fz = (f(v / w) for v, w in zip((x, y, z), _D65_WHITE, strict=True))
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e2000(a: str, b: str) -> float:
    """CIEDE2000 color difference between two hex colors (~1 = just noticeable)."""
    return delta_e2000_lab(_to_lab(a), _to_lab(b))


def delta_e2000_lab(lab_a: tuple[float, float, float], lab_b: tuple[float, float, float]) -> float:
    """CIEDE2000 between two CIELAB triples (Sharma, Wu & Dalal 2005 formulation)."""
    l1, a1, b1 = lab_a
    l2, a2, b2 = lab_b

    c1 = math.hypot(a1, b1)
    c2 = math.hypot(a2, b2)
    c_bar = (c1 + c2) / 2
    g = 0.5 * (1 - math.sqrt(c_bar**7 / (c_bar**7 + 25**7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360
    h2p = math.degrees(math.atan2(b2, a2p)) % 360

    dlp = l2 - l1
    dcp = c2p - c1p
    if c1p * c2p == 0:
        dhp = 0.0
    else:
        dh = h2p - h1p
        if dh > 180:
            dh -= 360
        elif dh < -180:
            dh += 360
        dhp = dh
    dHp = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(dhp / 2))

    lp_bar = (l1 + l2) / 2
    cp_bar = (c1p + c2p) / 2
    if c1p * c2p == 0:
        hp_bar = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        hp_bar = (h1p + h2p) / 2
    elif h1p + h2p < 360:
        hp_bar = (h1p + h2p + 360) / 2
    else:
        hp_bar = (h1p + h2p - 360) / 2

    t = (
        1
        - 0.17 * math.cos(math.radians(hp_bar - 30))
        + 0.24 * math.cos(math.radians(2 * hp_bar))
        + 0.32 * math.cos(math.radians(3 * hp_bar + 6))
        - 0.20 * math.cos(math.radians(4 * hp_bar - 63))
    )
    d_theta = 30 * math.exp(-(((hp_bar - 275) / 25) ** 2))
    r_c = 2 * math.sqrt(cp_bar**7 / (cp_bar**7 + 25**7))
    s_l = 1 + (0.015 * (lp_bar - 50) ** 2) / math.sqrt(20 + (lp_bar - 50) ** 2)
    s_c = 1 + 0.045 * cp_bar
    s_h = 1 + 0.015 * cp_bar * t
    r_t = -math.sin(math.radians(2 * d_theta)) * r_c

    return math.sqrt(
        (dlp / s_l) ** 2
        + (dcp / s_c) ** 2
        + (dHp / s_h) ** 2
        + r_t * (dcp / s_c) * (dHp / s_h)
    )


def min_adjacent_delta_e(colors: list[str], vision: str = "normal") -> float:
    """Smallest ΔE2000 between neighboring colors in an ordered palette, as seen with ``vision``."""
    seen = [simulate(c, vision) for c in colors]
    return min(delta_e2000(a, b) for a, b in zip(seen, seen[1:], strict=False))
