"""Sensor-marker sizing for the map: complaint totals -> marker pixels, plus the size-legend bins.

Purpose: keep marker sizes and their legend in one place so the map and the legend always agree.
Inputs:  a Series of per-sensor complaint totals.
Outputs: marker sizes (px) and a short list of (complaint count, px) legend bins.
Used by: dash_app.figures.map and dash_app.legend.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MIN_MARKER_PX = 6
MAX_MARKER_PX = 18


def sensor_marker_sizes(complaint_counts: pd.Series) -> np.ndarray:
    """Translate complaint totals into marker sizes for sensor points."""
    counts = pd.to_numeric(complaint_counts, errors="coerce").fillna(0)
    return np.clip(((counts + 1) ** 0.65) * 1.6, MIN_MARKER_PX, MAX_MARKER_PX)


def marker_size_for_count(count: float) -> float:
    return float(sensor_marker_sizes(pd.Series([count], dtype=float))[0])


def sensor_size_legend_counts(complaint_counts: pd.Series) -> list[int]:
    """Choose visually distinct complaint bins for the marker-size legend."""
    counts = pd.to_numeric(complaint_counts, errors="coerce").fillna(0)
    if counts.empty:
        return [0, 10, 40]

    low = max(0, int(np.floor(float(counts.min()))))
    high = max(low, int(np.ceil(float(counts.max()))))

    if high == low:
        return [low]

    # For wide ranges, geometric spacing avoids bins like 1 / 2 / 50.
    if high / max(low, 1) >= 6:
        mid = int(round(np.sqrt(max(low, 2.75) * high)))
        candidates = [low, mid, high]
    else:
        q35, q70 = counts.quantile([0.35, 0.70]).tolist()
        candidates = [low, int(round(float(q35))), int(round(float(q70))), high]

    ordered_candidates: list[int] = []
    for value in candidates:
        clean_value = max(0, int(value))
        if clean_value not in ordered_candidates:
            ordered_candidates.append(clean_value)

    # Keep bins only when their legend marker sizes are visibly different.
    bins: list[int] = []
    min_size_gap = 2.5
    for idx, value in enumerate(ordered_candidates):
        marker_size = marker_size_for_count(value)
        is_last = idx == len(ordered_candidates) - 1
        if not bins:
            bins.append(value)
            continue

        prev_size = marker_size_for_count(bins[-1])
        if abs(marker_size - prev_size) >= min_size_gap or is_last:
            bins.append(value)

    if bins[-1] != high:
        bins.append(high)

    unique_bins: list[int] = []
    for value in bins:
        if value not in unique_bins:
            unique_bins.append(value)

    if len(unique_bins) > 3:
        mid_idx = len(unique_bins) // 2
        unique_bins = [unique_bins[0], unique_bins[mid_idx], unique_bins[-1]]

    return unique_bins


def size_legend_bins(complaint_counts: pd.Series) -> list[tuple[int, float]]:
    """(complaint count, marker px) pairs for the size legend."""
    return [(count, marker_size_for_count(count)) for count in sensor_size_legend_counts(complaint_counts)]
