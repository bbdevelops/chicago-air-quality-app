"""User-facing copy that is not tied to one component (tour steps, view descriptions)."""

from __future__ import annotations

# (element id(s) to highlight - first visible wins, "|" separated; text)
TOUR_STEPS: list[tuple[str, str]] = [
    (
        "map-toolbar",
        "Pick what the map colors by: the Air Quality Index, PM2.5, NO2, 311 complaints or sensor coverage. "
        "Switch between neighborhoods and a smooth heatmap, and toggle the sensor and complaint layers.",
    ),
    (
        "filter-button",
        "Choose the dates (the latest complete day is the default) and focus on specific neighborhoods. "
        "Presets put common windows one tap away.",
    ),
    (
        "panel-peek-button|panel",
        "The summary shows the AQI and key numbers compared with the previous period. "
        "Tap any neighborhood on the map to see its details here.",
    ),
    (
        "bottom-nav|main-nav",
        "Trends, Rankings, Lead-Lag and Coverage dig deeper into the same selection.",
    ),
    (
        "theme-toggle|settings-button",
        "Switch light/dark here. Settings holds colorblind-safe colors, legend and map options, and the "
        "neighborhood estimation controls. The share button copies a link to exactly what you see.",
    ),
]
