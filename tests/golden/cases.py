"""Golden-snapshot cases for aqcore.compute_selection on the synthetic data.

The snapshots were recorded from the original (loop-based) IDW and the logic extracted verbatim from the
Streamlit app, so later optimizations (vectorized IDW, categorical dtypes) must reproduce them.

Re-record ONLY for an intentional behavior change:  python -m tests.golden.record
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from pathlib import Path

import pandas as pd

from aqcore.selection import Selection, SelectionParams

GOLDEN_DIR = Path(__file__).resolve().parent

CASES: dict[str, SelectionParams] = {
    "full_window": SelectionParams(date(2026, 1, 1), date(2026, 2, 14)),
    "single_day": SelectionParams(date(2026, 2, 14), date(2026, 2, 14)),
    "filtered_idw_tuned": SelectionParams(
        date(2026, 1, 10), date(2026, 1, 20), neighborhoods=("C", "A"), idw_k=2, idw_power=3.0, idw_max_km=50
    ),
    "idw_unreachable": SelectionParams(date(2026, 1, 1), date(2026, 1, 31), idw_k=1, idw_power=1.0, idw_max_km=2),
    "before_data": SelectionParams(date(2025, 12, 1), date(2025, 12, 5)),
}

FRAMES = ("map_metrics", "sensors", "complaint_points", "city_daily")


def serialize(selection: Selection) -> dict:
    out: dict = {
        "kpis": asdict(selection.kpis),
        "row_count": selection.row_count,
        "prior_window": [d.isoformat() for d in selection.prior_window],
    }
    for name in FRAMES:
        frame: pd.DataFrame = getattr(selection, name)
        out[name] = json.loads(frame.to_json(orient="split", date_format="iso", double_precision=15))
    return out


def golden_path(case: str) -> Path:
    return GOLDEN_DIR / f"selection_{case}.json"
