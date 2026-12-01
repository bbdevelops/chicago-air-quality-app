"""View state: every user selection, plus its URL query-string encoding for shareable links.

Purpose: one frozen, validated description of "what the viewer is looking at", independent of any UI
         framework, that round-trips through a URL (``to_query`` / ``from_query``) and a JSON store
         (``to_dict`` / ``from_dict``).
Inputs:  query strings / dicts from the browser; data bounds and valid neighborhood names for validation.
Outputs: ``ViewState`` and encoded query strings. Invalid or unknown values silently fall back to defaults.
Used by: dash_app.state (URL <-> store sync), dash_app pages and callbacks, tests.

Only values that differ from the defaults are written to the URL, so links stay short. Dates are always
explicit in shared links (see ``to_query(..., explicit_dates=True)``) because "latest day" moves daily.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from typing import Any
from urllib.parse import parse_qs, urlencode

from aqcore.palettes import APPEARANCES, VISIONS
from aqcore.registry import (
    CALENDAR_METRICS,
    CHART_STYLES,
    DEFAULT_LAYERS,
    DEFAULT_MAP_MODE,
    DEFAULT_METRIC,
    DEFAULT_POLLUTANT,
    DEFAULT_SPIKE_PCT,
    IDW_DEFAULTS,
    IDW_K_RANGE,
    IDW_MAX_KM_RANGE,
    IDW_POWER_RANGE,
    LAYERS,
    MAP_MODES,
    METRICS,
    POLLUTANTS,
    SPIKE_PCT_RANGE,
)
from aqcore.windows import clamp_window

# URL parameter names (short, stable). Neighborhoods repeat: ?n=Loop&n=Little+Italy%2C+UIC
_KEYS = {
    "start": "s",
    "end": "e",
    "neighborhoods": "n",
    "metric": "m",
    "mode": "mode",
    "layers": "l",
    "pollutant": "p",
    "chart_style": "cs",
    "calendar_metric": "cm",
    "calendar_month": "cmo",
    "spike_pct": "sp",
    "idw_k": "k",
    "idw_power": "pw",
    "idw_max_km": "km",
    "appearance": "theme",
    "vision": "vision",
    "map_zoom": "z",
    "map_lat": "lat",
    "map_lon": "lon",
}
_NO_LAYERS = "none"  # explicit "all layers off" marker (an empty param would be ambiguous)


@dataclass(frozen=True)
class ViewState:
    # Global filters (None = default window: the latest complete data day)
    start: date | None = None
    end: date | None = None
    neighborhoods: tuple[str, ...] = ()
    # Map
    metric: str = DEFAULT_METRIC
    mode: str = DEFAULT_MAP_MODE
    layers: tuple[str, ...] = DEFAULT_LAYERS
    map_zoom: float | None = None
    map_lat: float | None = None
    map_lon: float | None = None
    # Trends / Rankings / Lead-Lag
    pollutant: str = DEFAULT_POLLUTANT
    chart_style: str = "line"
    calendar_metric: str = "pm25"
    calendar_month: str | None = None  # "YYYY-MM"; None = month of the window's end date
    spike_pct: int = DEFAULT_SPIKE_PCT
    # Estimation
    idw_k: int = IDW_DEFAULTS["k"]
    idw_power: float = IDW_DEFAULTS["power"]
    idw_max_km: int = IDW_DEFAULTS["max_km"]
    # Theme overrides carried by shared links (None = use the viewer's saved preference)
    appearance: str | None = None
    vision: str | None = None
    _extra: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    # ── JSON store ────────────────────────────────────────────────────────────
    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out.pop("_extra", None)
        out["start"] = self.start.isoformat() if self.start else None
        out["end"] = self.end.isoformat() if self.end else None
        out["neighborhoods"] = list(self.neighborhoods)
        out["layers"] = list(self.layers)
        return out

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any] | None) -> ViewState:
        if not raw:
            return cls()
        return _validated(
            cls(),
            {k: v for k, v in raw.items() if k in cls.__dataclass_fields__ and not k.startswith("_")},
        )

    def with_changes(self, **changes: Any) -> ViewState:
        return _validated(self, changes)

    def resolved_window(self, default_day: date, data_start: date, data_end: date) -> tuple[date, date]:
        """Concrete (start, end): the stored window clipped to the data, or the default day."""
        if self.start is None or self.end is None:
            return default_day, default_day
        return clamp_window(self.start, self.end, data_start, data_end)

    # ── URL ───────────────────────────────────────────────────────────────────
    def to_query(
        self,
        *,
        resolved_window: tuple[date, date] | None = None,
        explicit_dates: bool = False,
        include_theme: bool = True,
    ) -> str:
        """Query string (without '?') holding only non-default values.

        ``explicit_dates`` + ``resolved_window`` force concrete dates into the link (share button).
        """
        default = ViewState()
        params: list[tuple[str, str]] = []
        start, end = self.start, self.end
        if explicit_dates and resolved_window is not None:
            start, end = resolved_window
        if start is not None and end is not None:
            params += [(_KEYS["start"], start.isoformat()), (_KEYS["end"], end.isoformat())]
        params += [(_KEYS["neighborhoods"], name) for name in self.neighborhoods]
        for name in ("metric", "mode", "pollutant", "chart_style", "calendar_metric", "calendar_month"):
            value = getattr(self, name)
            if value is not None and value != getattr(default, name):
                params.append((_KEYS[name], str(value)))
        if tuple(self.layers) != tuple(default.layers):
            params.append((_KEYS["layers"], ",".join(self.layers) if self.layers else _NO_LAYERS))
        for name in ("spike_pct", "idw_k", "idw_power", "idw_max_km"):
            value = getattr(self, name)
            if value != getattr(default, name):
                params.append((_KEYS[name], _fmt_number(value)))
        for name in ("map_zoom", "map_lat", "map_lon"):
            value = getattr(self, name)
            if value is not None:
                params.append((_KEYS[name], f"{value:.4f}".rstrip("0").rstrip(".")))
        if include_theme:
            if self.appearance is not None:
                params.append((_KEYS["appearance"], self.appearance))
            if self.vision is not None:
                params.append((_KEYS["vision"], self.vision))
        return urlencode(params)

    @classmethod
    def from_query(
        cls,
        query: str | None,
        *,
        valid_neighborhoods: Iterable[str] | None = None,
        data_bounds: tuple[date, date] | None = None,
    ) -> ViewState:
        """Parse a query string; anything invalid is dropped (falls back to the default)."""
        if not query:
            return cls()
        parsed = parse_qs(query.lstrip("?"), keep_blank_values=False)
        inverse = {v: k for k, v in _KEYS.items()}
        raw: dict[str, Any] = {}
        for key, values in parsed.items():
            name = inverse.get(key)
            if name is None or not values:
                continue
            raw[name] = values if name == "neighborhoods" else values[-1]
        if "layers" in raw:
            raw["layers"] = () if raw["layers"] == _NO_LAYERS else tuple(raw["layers"].split(","))
        state = _validated(cls(), raw)
        if valid_neighborhoods is not None:
            allowed = set(valid_neighborhoods)
            state = replace(state, neighborhoods=tuple(n for n in state.neighborhoods if n in allowed))
        if data_bounds is not None and state.start is not None and state.end is not None:
            s, e = clamp_window(state.start, state.end, *data_bounds)
            state = replace(state, start=s, end=e)
        return state


def _fmt_number(value: float | int) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def _parse_date(value: Any) -> date | None:
    if value is None or isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _parse_int(value: Any, lo: int, hi: int) -> int | None:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return None
    return number if lo <= number <= hi else None


def _parse_float(value: Any, lo: float, hi: float) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if lo <= number <= hi else None


def _validated(base: ViewState, changes: Mapping[str, Any]) -> ViewState:
    """Apply only the valid changes on top of ``base``."""
    ok: dict[str, Any] = {}
    for name, value in changes.items():
        if name in ("start", "end"):
            ok[name] = _parse_date(value) if value not in ("", None) else None
        elif name == "neighborhoods":
            items = [value] if isinstance(value, str) else list(value or [])
            ok[name] = tuple(dict.fromkeys(str(v) for v in items if str(v).strip()))
        elif name == "metric" and value in METRICS:
            ok[name] = value
        elif name == "mode" and value in MAP_MODES:
            ok[name] = value
        elif name == "layers":
            items = value.split(",") if isinstance(value, str) else list(value or [])
            ok[name] = tuple(layer for layer in LAYERS if layer in items)  # registry order, no dupes
        elif name == "pollutant" and value in POLLUTANTS:
            ok[name] = value
        elif name == "chart_style" and value in CHART_STYLES:
            ok[name] = value
        elif name == "calendar_metric" and value in CALENDAR_METRICS:
            ok[name] = value
        elif name == "calendar_month":
            if value is None or (isinstance(value, str) and len(value) == 7 and _parse_date(f"{value}-01")):
                ok[name] = value
        elif name == "spike_pct":
            parsed = _parse_int(value, *SPIKE_PCT_RANGE)
            if parsed is not None:
                ok[name] = parsed
        elif name == "idw_k":
            parsed = _parse_int(value, *IDW_K_RANGE)
            if parsed is not None:
                ok[name] = parsed
        elif name == "idw_power":
            parsed = _parse_float(value, *IDW_POWER_RANGE)
            if parsed is not None:
                ok[name] = parsed
        elif name == "idw_max_km":
            parsed = _parse_int(value, *IDW_MAX_KM_RANGE)
            if parsed is not None:
                ok[name] = parsed
        elif name == "map_zoom":
            ok[name] = _parse_float(value, 3.0, 20.0) if value is not None else None
        elif name == "map_lat":
            ok[name] = _parse_float(value, 41.0, 43.0) if value is not None else None
        elif name == "map_lon":
            ok[name] = _parse_float(value, -89.0, -87.0) if value is not None else None
        elif name == "appearance" and (value is None or value in APPEARANCES):
            ok[name] = value
        elif name == "vision" and (value is None or value in VISIONS):
            ok[name] = value
    state = replace(base, **ok)
    # A half-specified window is meaningless; drop both ends.
    if (state.start is None) != (state.end is None):
        state = replace(state, start=None, end=None)
    if state.start is not None and state.end is not None and state.start > state.end:
        state = replace(state, start=state.end, end=state.start)
    return state
