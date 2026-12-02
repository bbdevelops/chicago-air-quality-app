"""Component ids shared across modules (one place, so callbacks and layouts cannot drift apart)."""

from __future__ import annotations

# Stores
APP_STATE = "app-state"  # ViewState dict (memory) - the single source of truth for selections
STATE_PATCH = "state-patch"  # partial ViewState updates from buttons/clicks (merged by the hub)
PREFS = "prefs"  # viewer preferences (localStorage)
PREFS_PATCH = "prefs-patch"
THEME = "theme"  # resolved {"scheme", "vision", "id"} (computed in the browser)
OS_SCHEME = "os-scheme"  # "dark" | "light" from prefers-color-scheme (for Auto)
DEVICE = "device"  # {"touch", "compact"} from media queries (touch screen; narrower than 768px)
WEBGL = "webgl"  # False when the browser cannot start WebGL (the map then draws its simplified SVG version)
MAP_NOTICE_DISMISSED = "map-notice-dismissed"  # the "simplified map" notice was closed (session)
URL_QUERY = "url-query"  # current state as a query string (URL bar sync)
SHARE_QUERY = "share-query"  # query string for the share link (explicit dates + theme + map view)
MAP_VIEW = "map-view"  # {"zoom", "lat", "lon"} from the map's relayoutData
MAP_UIREV = "map-uirev"  # bump to reset the map viewport
MAP_KEY = "map-key"  # last rendered map inputs (skip identical re-renders)
SELECTED_HOOD = "selected-hood"  # clicked neighborhood name
SHEET_OPEN = "sheet-open"  # mobile bottom sheet state
TOUR_STEP = "tour-step"  # -1 = closed

# Layout
PROVIDER = "mantine-provider"
URL = "url"
SHELL = "shell"
MAIN = "main"
MAP_WRAP = "map-wrap"
MAP_GRAPH = "map-graph"
LEGEND = "map-legend"
MAP_NOTICE = "map-notice"
MAP_NOTICE_CLOSE = "map-notice-close"
PANEL = "panel"
PANEL_BODY = "panel-body"
PEEK = "panel-peek"
PEEK_BUTTON = "panel-peek-button"
DETAIL = "neighborhood-detail"
DATA_THROUGH = "data-through"
FILTER_SUMMARY = "filter-summary"
FILTER_POPOVER = "filter-popover"
SETTINGS_DRAWER = "settings-drawer"
SETTINGS_BUTTON = "settings-button"
THEME_TOGGLE = "theme-toggle"
HELP_BUTTON = "help-button"
SHARE_POPOVER = "share-popover"
SHARE_URL = "share-url"
SHARE_COPY = "share-copy"
SHARE_INCLUDE_VIEW = "share-include-view"
RESET_VIEW = "reset-view"
CLEAR_FILTERS = "clear-filters"
WELCOME = "welcome-modal"
WELCOME_TOUR = "welcome-tour"
WELCOME_SKIP = "welcome-skip"
TOUR_CARD = "tour-card"
TOUR_TEXT = "tour-text"
TOUR_NEXT = "tour-next"
TOUR_BACK = "tour-back"
TOUR_CLOSE = "tour-close"
NOTICES = "notices"
RESET_PREFS = "reset-prefs"
SETTINGS_ACCORDION = "settings-accordion"


def ctl(field: str) -> dict:
    """Id of a control bound to a ViewState field (see dash_app.bindings)."""
    return {"type": "ctl", "field": field}


def pref(field: str) -> dict:
    """Id of a control bound to a viewer preference (value prop)."""
    return {"type": "pref", "field": field}


def pref_check(field: str) -> dict:
    """Id of a switch bound to a boolean viewer preference (checked prop)."""
    return {"type": "pref-check", "field": field}


def nav(path: str, where: str) -> dict:
    return {"type": "nav", "path": path, "where": where}
