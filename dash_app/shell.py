"""App shell: header, full-bleed map (always mounted), summary panel, page area, mobile nav, drawers, stores.

Purpose: the persistent frame around every view. The map lives here (not in a page) so it never remounts:
         switching views keeps zoom and avoids re-initializing WebGL.
Inputs:  dash.page_registry (navigation is built from it) and dash_app.data.info() (date bounds, names).
Outputs: ``layout()`` for the Dash app.
Used by: dash_app.app.
"""

from __future__ import annotations

from typing import Any

import dash
import dash_mantine_components as dmc
from dash import dcc, html

from aqcore.palettes import APPEARANCES, VISION_LABELS
from aqcore.registry import (
    IDW_K_RANGE,
    IDW_MAX_KM_RANGE,
    IDW_POWER_RANGE,
    LAYERS,
    MAP_MODES,
    METRICS,
)
from aqcore.windows import PRESETS
from dash_app import ids
from dash_app.bindings import CUSTOM_PRESET, LEGEND_POSITIONS, LEGEND_SIZES
from dash_app.components import icon, icon_button, options, segmented
from dash_app.content import TOUR_STEPS
from dash_app.data import info

GRAPH_CONFIG = {
    "scrollZoom": True,
    "displayModeBar": False,
    "displaylogo": False,
    "responsive": True,
}


def _nav_links(where: str) -> list[Any]:
    links = []
    for page in sorted(dash.page_registry.values(), key=lambda p: p.get("order") if p.get("order") is not None else 99):
        if page.get("path") in (None, "/404") or page.get("nav") is False:
            continue
        links.append(
            dcc.Link(
                [icon(page.get("icon", "map")), html.Span(page.get("nav_label", page["name"]), className="nav-text")],
                href=page["path"],
                id=ids.nav(page["path"], where),
                className="nav-link",
                title=page.get("description", page["name"]),
            )
        )
    return links


def _header() -> dmc.AppShellHeader:
    meta = info()
    return dmc.AppShellHeader(
        html.Div(
            [
                dcc.Link(
                    [icon("logo", "1.4em"), html.Span("Chicago Air", className="brand-text")],
                    href="/",
                    className="brand",
                    title="Chicago Air Quality Explorer",
                ),
                html.Nav(_nav_links("top"), className="top-nav", id="main-nav", **{"aria-label": "Views"}),
                html.Div(className="header-spacer"),
                _filters_popover(),
                html.Span(f"Data through {meta.end:%b %d, %Y}", id=ids.DATA_THROUGH, className="data-through"),
                html.Div(
                    [
                        icon_button("moon", "Switch light/dark", ids.THEME_TOGGLE),
                        _share_popover(),
                        icon_button("help", "Quick tour", ids.HELP_BUTTON),
                        icon_button("settings", "Settings", ids.SETTINGS_BUTTON),
                    ],
                    className="header-actions",
                ),
            ],
            className="header-inner",
        ),
    )


def _filters_popover() -> dmc.Popover:
    meta = info()
    preset_data = [{"value": key, "label": label} for key, (label, _days) in PRESETS.items()]
    preset_data.append({"value": CUSTOM_PRESET, "label": "Custom"})
    return dmc.Popover(
        [
            dmc.PopoverTarget(
                dmc.Button(
                    [icon("calendar"), html.Span("…", id=ids.FILTER_SUMMARY, className="filter-summary-text"),
                     icon("chevron-down")],
                    id="filter-button",
                    variant="default",
                    size="sm",
                    radius="xl",
                    className="filter-button",
                    **{"aria-label": "Date and neighborhood filters"},
                )
            ),
            dmc.PopoverDropdown(
                html.Div(
                    [
                        html.Div("Dates", className="section-label"),
                        segmented("preset", preset_data, fullWidth=True, size="xs", className="preset-control"),
                        dmc.DatePicker(
                            id=ids.ctl("window"),
                            type="range",
                            allowSingleDateInRange=True,
                            minDate=meta.start.isoformat(),
                            maxDate=meta.end.isoformat(),
                            defaultDate=meta.end.isoformat(),
                            size="sm",
                            className="date-picker",
                        ),
                        html.Div("Neighborhoods", className="section-label"),
                        dmc.MultiSelect(
                            id=ids.ctl("neighborhoods"),
                            data=list(meta.neighborhoods),
                            placeholder="All neighborhoods",
                            searchable=True,
                            clearable=True,
                            nothingFoundMessage="No matching neighborhood",
                            comboboxProps={"withinPortal": False},
                            maxDropdownHeight=220,
                            leftSection=icon("pin"),
                        ),
                        dmc.Group(
                            [
                                dmc.Button("Reset filters", id=ids.CLEAR_FILTERS, variant="subtle", size="xs"),
                                dmc.Button("Done", id="filters-done", size="xs"),
                            ],
                            justify="space-between",
                            mt="sm",
                        ),
                    ],
                    className="filters-body",
                ),
                className="filters-dropdown",
            ),
        ],
        id=ids.FILTER_POPOVER,
        position="bottom-end",
        width=360,
        trapFocus=False,
        closeOnEscape=True,
        zIndex=300,
        keepMounted=True,
    )


def _share_popover() -> dmc.Popover:
    return dmc.Popover(
        [
            dmc.PopoverTarget(
                dmc.Tooltip(
                    label="Share this view",
                    children=dmc.ActionIcon(
                        icon("share"), id="share-button", variant="subtle", size="lg", color="gray",
                        **{"aria-label": "Share this view"},
                    ),
                )
            ),
            dmc.PopoverDropdown(
                html.Div(
                    [
                        html.Div("Share this exact view", className="section-label"),
                        dmc.TextInput(id=ids.SHARE_URL, readOnly=True, size="xs", value=""),
                        dmc.Switch(
                            id=ids.SHARE_INCLUDE_VIEW, label="Include map position", checked=True, size="xs", mt="xs"
                        ),
                        dmc.CopyButton(
                            id=ids.SHARE_COPY, value="", children="Copy link", copiedChildren="Copied!",
                            size="xs", mt="sm", fullWidth=True,
                        ),
                        html.Div(
                            "Links keep the dates, filters, metric, layers and theme.", className="hint-text"
                        ),
                    ]
                )
            ),
        ],
        id=ids.SHARE_POPOVER,
        position="bottom-end",
        width=320,
        zIndex=300,
        keepMounted=True,
    )


def _map_notice() -> html.Div:
    """Shown (by CSS, html[data-webgl="false"]) when the browser cannot start WebGL and the map is simplified.

    It is the toolbar's last row, so it sits under the controls at any toolbar height and never under the
    map actions; it can be dismissed for the rest of the visit.
    """
    return html.Div(
        html.Div(
            [
                icon("info"),
                html.Span(
                    [
                        html.B("Simplified map: "),
                        "this browser couldn't start WebGL, so streets aren't shown. Turn on hardware acceleration "
                        "or try another browser for the full map.",
                    ],
                    className="map-notice-text",
                ),
                dmc.ActionIcon(
                    icon("close"), id=ids.MAP_NOTICE_CLOSE, variant="subtle", color="gray", size="sm",
                    **{"aria-label": "Dismiss this notice"},
                ),
            ],
            className="map-notice-box",
        ),
        id=ids.MAP_NOTICE,
        className="map-notice",
        role="status",
    )


def _map_area() -> html.Div:
    metric_data = [{"value": m.id, "label": m.short_label} for m in METRICS.values()]
    return html.Div(
        [
            dcc.Graph(id=ids.MAP_GRAPH, config=GRAPH_CONFIG, className="map-graph", style={"height": "100%"}),
            html.Div(
                [
                    html.Div(segmented("metric", metric_data, className="metric-control"), className="toolbar-scroll"),
                    html.Div(
                        [
                            segmented("mode", options(MAP_MODES), className="mode-control"),
                            dmc.Popover(
                                [
                                    dmc.PopoverTarget(
                                        dmc.Button(
                                            [icon("layers"), html.Span("Layers", className="btn-text")],
                                            variant="default", size="xs", className="layers-button",
                                            **{"aria-label": "Map layers"},
                                        )
                                    ),
                                    dmc.PopoverDropdown(
                                        [
                                            html.Div("Show on map", className="section-label"),
                                            dmc.ChipGroup(
                                                [
                                                    dmc.Chip(layer.label, value=layer.id, size="xs")
                                                    for layer in LAYERS.values()
                                                ],
                                                id=ids.ctl("layers"),
                                                multiple=True,
                                            ),
                                        ]
                                    ),
                                ],
                                position="bottom-start",
                                zIndex=300,
                                keepMounted=True,
                            ),
                        ],
                        className="toolbar-row",
                    ),
                    _map_notice(),
                ],
                id="map-toolbar",
                className="map-toolbar",
            ),
            html.Div(
                icon_button("locate", "Reset map view", ids.RESET_VIEW),
                className="map-actions",
            ),
            html.Div(id=ids.LEGEND, className="map-legend legend-bottom-left", **{"aria-live": "polite"}),
        ],
        id=ids.MAP_WRAP,
        className="map-wrap",
    )


def _panel() -> html.Aside:
    return html.Aside(
        [
            html.Button(
                [html.Span(id=ids.PEEK, className="peek-summary"), icon("chevron-up")],
                id=ids.PEEK_BUTTON,
                className="panel-peek",
                **{"aria-label": "Show air quality summary"},
            ),
            # The Loading wrapper is the sheet's scroll container on phones (it is the flex child, not the body).
            dcc.Loading(
                html.Div(id=ids.PANEL_BODY, className="panel-body"),
                type="dot", delay_show=400, parent_className="panel-scroll",
            ),
        ],
        id=ids.PANEL,
        className="panel",
        **{"aria-label": "Air quality summary"},
    )


def _settings_drawer() -> dmc.Drawer:
    k_lo, k_hi = IDW_K_RANGE
    p_lo, p_hi = IDW_POWER_RANGE
    km_lo, km_hi = IDW_MAX_KM_RANGE
    section = dmc.AccordionItem
    return dmc.Drawer(
        dmc.Accordion(
            [
                section(
                    [
                        dmc.AccordionControl("Appearance"),
                        dmc.AccordionPanel(
                            [
                                html.Div("Theme", className="section-label"),
                                segmented("appearance", options(APPEARANCES), pref=True, fullWidth=True, size="sm"),
                                html.Div("Color vision", className="section-label"),
                                segmented("vision", options(VISION_LABELS), pref=True, fullWidth=True, size="sm"),
                                html.Div(
                                    "Colorblind-safe swaps every data color scale (including the AQI categories) for "
                                    "palettes that stay distinguishable with red-green or blue-yellow color blindness.",
                                    className="hint-text",
                                ),
                            ]
                        ),
                    ],
                    value="appearance",
                ),
                section(
                    [
                        dmc.AccordionControl("Map display"),
                        dmc.AccordionPanel(
                            [
                                html.Div("Map height", className="section-label"),
                                segmented(
                                    "map_height_mode",
                                    [{"value": "auto", "label": "Fill screen"}, {"value": "custom", "label": "Custom"}],
                                    pref=True, fullWidth=True, size="sm",
                                ),
                                dmc.Slider(
                                    id=ids.pref("map_height_px"), min=400, max=1400, step=20, mt="sm",
                                    label="{value}px", updatemode="mouseup",
                                ),
                                html.Div("Legend position", className="section-label"),
                                dmc.Select(
                                    id=ids.pref("legend_position"), data=options(LEGEND_POSITIONS), size="sm",
                                    allowDeselect=False, comboboxProps={"withinPortal": False},
                                ),
                                html.Div("Legend size", className="section-label"),
                                segmented("legend_size", options(LEGEND_SIZES), pref=True, fullWidth=True, size="sm"),
                                dmc.Accordion(
                                    dmc.AccordionItem(
                                        [
                                            dmc.AccordionControl("Fine-tune legend"),
                                            dmc.AccordionPanel(
                                                [
                                                    dmc.Text("Color bar thickness (px)", size="xs"),
                                                    dmc.Slider(id=ids.pref("legend_bar_px"), min=8, max=56, step=1,
                                                               updatemode="mouseup"),
                                                    dmc.Text("Legend width (% of map)", size="xs", mt="sm"),
                                                    dmc.Slider(id=ids.pref("legend_length_pct"), min=20, max=95,
                                                               step=1, updatemode="mouseup"),
                                                    dmc.Text("Horizontal position (Custom position)", size="xs", mt="sm"),
                                                    dmc.Slider(id=ids.pref("legend_offset"), min=0, max=1, step=0.01,
                                                               updatemode="mouseup"),
                                                ]
                                            ),
                                        ],
                                        value="fine",
                                    ),
                                    variant="contained",
                                    mt="md",
                                ),
                            ]
                        ),
                    ],
                    value="map",
                ),
                section(
                    [
                        dmc.AccordionControl("Neighborhood estimation"),
                        dmc.AccordionPanel(
                            [
                                html.Div(
                                    "Neighborhoods without a sensor are filled by inverse-distance weighting (IDW) "
                                    "from nearby sensors.",
                                    className="hint-text",
                                ),
                                dmc.Text("Nearest sensors used (k)", size="xs", mt="sm"),
                                dmc.Slider(id=ids.ctl("idw_k"), min=k_lo, max=k_hi, step=1, updatemode="mouseup",
                                           marks=[{"value": v, "label": str(v)} for v in range(k_lo, k_hi + 1)]),
                                dmc.Text("Distance power (higher = nearest sensor dominates)", size="xs", mt="xl"),
                                dmc.Slider(id=ids.ctl("idw_power"), min=p_lo, max=p_hi, step=0.5,
                                           updatemode="mouseup"),
                                dmc.Text("Max sensor distance (km)", size="xs", mt="sm"),
                                dmc.Slider(id=ids.ctl("idw_max_km"), min=km_lo, max=km_hi, step=1,
                                           updatemode="mouseup", label="{value} km"),
                            ]
                        ),
                    ],
                    value="estimation",
                ),
                section(
                    [
                        dmc.AccordionControl("Help & reset"),
                        dmc.AccordionPanel(
                            [
                                dmc.Switch(id=ids.pref_check("show_tour"), label="Show the welcome tour on start",
                                           size="sm"),
                                dmc.Group(
                                    [
                                        dmc.Button("Restart tour", id="restart-tour", variant="light", size="xs"),
                                        dmc.Button("Reset all settings", id=ids.RESET_PREFS, variant="subtle",
                                                   color="red", size="xs"),
                                    ],
                                    mt="md",
                                ),
                            ]
                        ),
                    ],
                    value="help",
                ),
            ],
            id=ids.SETTINGS_ACCORDION,
            multiple=True,
            value=["appearance"],
            variant="separated",
        ),
        id=ids.SETTINGS_DRAWER,
        title="Settings",
        position="right",
        size="min(420px, 100vw)",
        padding="md",
        zIndex=400,
        withinPortal=True,
        keepMounted=True,
    )


def _welcome() -> dmc.Modal:
    return dmc.Modal(
        [
            html.Ul(
                [
                    html.Li("The map shows air quality for the latest complete day of sensor data."),
                    html.Li("Change the metric on the map, or the dates and neighborhoods at the top."),
                    html.Li("Tap a neighborhood for details; use the tabs for trends and deeper analysis."),
                ],
                className="welcome-list",
            ),
            dmc.Group(
                [
                    dmc.Button("Skip", id=ids.WELCOME_SKIP, variant="subtle"),
                    dmc.Button("Take the 30-second tour", id=ids.WELCOME_TOUR),
                ],
                justify="flex-end",
                mt="md",
            ),
        ],
        id=ids.WELCOME,
        title="Welcome to the Chicago Air Quality Explorer",
        opened=False,
        centered=True,
        zIndex=500,
    )


def _tour_card() -> html.Div:
    return html.Div(
        [
            html.Div(id=ids.TOUR_TEXT, className="tour-text"),
            dmc.Group(
                [
                    dmc.Button("Back", id=ids.TOUR_BACK, variant="subtle", size="xs"),
                    dmc.Button("Next", id=ids.TOUR_NEXT, size="xs"),
                    dmc.ActionIcon(icon("close"), id=ids.TOUR_CLOSE, variant="subtle", color="gray",
                                   **{"aria-label": "Close tour"}),
                ],
                justify="flex-end",
                gap="xs",
            ),
        ],
        id=ids.TOUR_CARD,
        className="tour-card",
        style={"display": "none"},
        role="dialog",
        **{"aria-live": "polite"},
    )


def _stores() -> list[Any]:
    return [
        dcc.Location(id=ids.URL, refresh="callback-nav"),
        dcc.Store(id=ids.APP_STATE, storage_type="memory"),
        dcc.Store(id=ids.STATE_PATCH, storage_type="memory"),
        dcc.Store(id=ids.PREFS, storage_type="local"),
        dcc.Store(id=ids.PREFS_PATCH, storage_type="memory"),
        dcc.Store(id=ids.THEME, storage_type="memory"),
        dcc.Store(id=ids.OS_SCHEME, storage_type="memory"),
        dcc.Store(id=ids.DEVICE, storage_type="memory"),
        dcc.Store(id=ids.WEBGL, storage_type="memory"),
        dcc.Store(id=ids.MAP_NOTICE_DISMISSED, storage_type="session", data=False),
        dcc.Store(id=ids.URL_QUERY, storage_type="memory"),
        dcc.Store(id=ids.SHARE_QUERY, storage_type="memory"),
        dcc.Store(id=ids.MAP_VIEW, storage_type="memory"),
        dcc.Store(id=ids.MAP_UIREV, storage_type="memory", data=0),
        dcc.Store(id=ids.MAP_KEY, storage_type="memory"),
        dcc.Store(id=ids.SELECTED_HOOD, storage_type="memory"),
        dcc.Store(id=ids.SHEET_OPEN, storage_type="memory", data=False),
        dcc.Store(id=ids.TOUR_STEP, storage_type="memory", data=-1),
        dcc.Store(id="tour-steps", data=[{"target": t, "text": x} for t, x in TOUR_STEPS]),
        dcc.Store(id="url-sync", storage_type="memory"),
        dcc.Store(id="legend-expanded", storage_type="memory", data=False),
        dcc.Store(id="welcome-decided", storage_type="memory", data=False),
    ]


def _footer() -> dmc.AppShellFooter:
    return dmc.AppShellFooter(
        html.Nav(_nav_links("bottom"), className="bottom-nav", id="bottom-nav", **{"aria-label": "Views"}),
        hiddenFrom="sm",
    )


def layout() -> dmc.AppShell:
    return dmc.AppShell(
        [
            *_stores(),
            _header(),
            dmc.AppShellMain(
                html.Div(
                    [
                        html.Div([_map_area(), _panel()], className="map-view"),
                        html.Div(dash.page_container, className="page-wrap"),
                    ],
                    id=ids.MAIN,
                    className="aq-main view-map",
                )
            ),
            _footer(),
            _settings_drawer(),
            _welcome(),
            _tour_card(),
        ],
        id=ids.SHELL,
        header={"height": 56},
        footer={"height": {"base": 60, "sm": 0}},
        padding=0,
    )
