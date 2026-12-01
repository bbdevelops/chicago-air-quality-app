"""Two-way bindings between UI controls and the app's state, as pure functions (unit-testable).

Purpose: every control that edits the view state has the id ``{"type": "ctl", "field": <field>}`` and every
         viewer-preference control ``{"type": "pref", "field": <field>}``. One hub callback per store
         (dash_app.state) merges control changes into the store and pushes the store back into whichever
         controls are mounted. This module defines how each field converts in both directions.
Inputs:  ViewState / prefs dicts, control values, data bounds.
Outputs: state changes (dicts) and control values.
Used by: dash_app.state (hub callbacks) and the control factories in dash_app.components.

Controls are created with ``value=None``; a None coming from a control means "just mounted, please fill
me in", never a user edit. A half-picked date range ([start, None]) is ignored and left untouched so the
picker can finish.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from dash import no_update

from aqcore.palettes import APPEARANCES, VISIONS
from aqcore.state import ViewState
from aqcore.windows import PRESETS, matching_preset, preset_window

CUSTOM_PRESET = "custom"

# ── Viewer preferences (persisted in localStorage, never in the URL) ─────────
LEGEND_POSITIONS = {"bottom-left": "Bottom left", "bottom-right": "Bottom right", "top-right": "Top right",
                    "custom": "Custom", "hidden": "Hidden"}
LEGEND_SIZES = {"sm": "S", "md": "M", "lg": "L"}
PREF_DEFAULTS: dict[str, Any] = {
    "appearance": "dark",
    "vision": "standard",
    "map_height_mode": "auto",
    "map_height_px": 760,
    "legend_position": "bottom-left",
    "legend_size": "md",
    "legend_bar_px": 14,
    "legend_length_pct": 58,
    "legend_offset": 0.02,
    "show_tour": True,
    "tour_seen": False,
}
_PREF_RANGES = {
    "map_height_px": (400, 1400),
    "legend_bar_px": (8, 56),
    "legend_length_pct": (20, 95),
    "legend_offset": (0.0, 1.0),
}
_PREF_CHOICES = {
    "appearance": set(APPEARANCES),
    "vision": set(VISIONS),
    "map_height_mode": {"auto", "custom"},
    "legend_position": set(LEGEND_POSITIONS),
    "legend_size": set(LEGEND_SIZES),
}


def normalize_prefs(raw: dict | None) -> dict[str, Any]:
    """Defaults + every valid stored value (stale or tampered localStorage cannot break the app)."""
    prefs = dict(PREF_DEFAULTS)
    for key, value in (raw or {}).items():
        if key in _PREF_CHOICES:
            if value in _PREF_CHOICES[key]:
                prefs[key] = value
        elif key in _PREF_RANGES:
            lo, hi = _PREF_RANGES[key]
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if lo <= number <= hi:
                prefs[key] = number if isinstance(PREF_DEFAULTS[key], float) else int(number)
        elif key in ("show_tour", "tour_seen") and isinstance(value, bool):
            prefs[key] = value
    return prefs


def apply_pref_changes(prefs: dict | None, changes: dict[str, Any]) -> dict[str, Any]:
    merged = {**normalize_prefs(prefs), **{k: v for k, v in changes.items() if v is not None}}
    return normalize_prefs(merged)


def pref_control_value(prefs: dict, field: str) -> Any:
    return normalize_prefs(prefs).get(field, no_update)


# ── View state ───────────────────────────────────────────────────────────────
def _iso(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def control_changes(field: str, value: Any, *, bounds: tuple[date, date], default_day: date) -> dict | None:
    """State changes for one control edit, or None to ignore it (mount fill, half-picked range, ...)."""
    if value is None:
        return None
    if field == "window":
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            return None
        start, end = _iso(value[0]), _iso(value[1])
        if start is None or end is None:
            return None  # range still being picked
        return {"start": start, "end": end}
    if field == "preset":
        if value == CUSTOM_PRESET or value not in PRESETS:
            return None
        start, end = preset_window(value, data_start=bounds[0], data_end=bounds[1], latest_complete=default_day)
        if (start, end) == (default_day, default_day):
            return {"start": None, "end": None}  # keep "latest day" implicit so links stay short
        return {"start": start, "end": end}
    if field in ("neighborhoods", "layers"):
        return {field: tuple(value or ())}
    return {field: value}


def control_value(state: ViewState, field: str, *, bounds: tuple[date, date], default_day: date) -> Any:
    """What a mounted control should display for the current state."""
    start, end = state.resolved_window(default_day, *bounds)
    if field == "window":
        return [start.isoformat(), end.isoformat()]
    if field == "preset":
        preset = matching_preset(start, end, data_start=bounds[0], data_end=bounds[1], latest_complete=default_day)
        return preset or CUSTOM_PRESET
    if field in ("neighborhoods", "layers"):
        return list(getattr(state, field))
    if field == "calendar_month":
        return state.calendar_month or f"{end:%Y-%m}"
    if field == "idw_power":
        return float(state.idw_power)
    if hasattr(state, field):
        return getattr(state, field)
    return no_update


def apply_control_changes(
    state: ViewState, edits: list[tuple[str, Any]], *, bounds: tuple[date, date], default_day: date
) -> ViewState:
    changes: dict[str, Any] = {}
    for field, value in edits:
        delta = control_changes(field, value, bounds=bounds, default_day=default_day)
        if delta:
            changes.update(delta)
    return state.with_changes(**changes) if changes else state


def is_partial_window(value: Any) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 2 and (not value[0] or not value[1])
