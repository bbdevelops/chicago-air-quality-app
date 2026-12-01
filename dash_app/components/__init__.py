"""Small reusable UI building blocks (icons, control factories, cards)."""

from __future__ import annotations

from typing import Any

import dash_mantine_components as dmc
from dash import html

from dash_app import ids


def icon(name: str, size: str | None = None, **kwargs: Any) -> html.Span:
    """Monochrome icon from assets/icons/<name>.svg, colored with the current text color (CSS mask)."""
    style = {"width": size, "height": size} if size else None
    return html.Span(className=f"aq-icon aq-icon-{name}", style=style, **{"aria-hidden": "true"}, **kwargs)


def icon_button(name: str, label: str, button_id: Any, **kwargs: Any) -> dmc.Tooltip:
    """Square icon button with an accessible label and a tooltip."""
    return dmc.Tooltip(
        label=label,
        children=dmc.ActionIcon(
            icon(name),
            id=button_id,
            variant="subtle",
            size="lg",
            radius="md",
            color="gray",
            **{"aria-label": label},
            **kwargs,
        ),
    )


def segmented(field: str, data: list[dict] | list[str], *, pref: bool = False, **kwargs: Any) -> dmc.SegmentedControl:
    """SegmentedControl bound to a state field (or a viewer preference).

    Bound controls are created WITHOUT a value: a freshly mounted control reports None, which the hub
    callback (dash_app.state) answers by filling in the current state; user edits are never None.
    """
    return dmc.SegmentedControl(
        id=ids.pref(field) if pref else ids.ctl(field),
        data=data,
        size=kwargs.pop("size", "xs"),
        **kwargs,
    )


def options(mapping: dict[str, str]) -> list[dict]:
    return [{"value": key, "label": label} for key, label in mapping.items()]
