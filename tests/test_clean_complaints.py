from pathlib import Path

import pandas as pd
import pytest

from scripts.clean_complaints import (
    build_sensor_locations,
    clear_impossible_resolved_dates,
    drop_duplicate_complaints,
    find_nearest_sensor,
)


def test_build_sensor_locations_uses_sensor_median_coordinates(tmp_path: Path) -> None:
    source = tmp_path / "openair_daily.csv"
    pd.DataFrame(
        {
            "sensor_name": ["A", "A", "B"],
            "latitude": [41.0, 41.3, 42.0],
            "longitude": [-87.7, -87.5, -87.9],
        }
    ).to_csv(source, index=False)

    sensors = build_sensor_locations(source)

    assert set(sensors["sensor_name"]) == {"A", "B"}
    sensor_a = sensors.loc[sensors["sensor_name"] == "A"].iloc[0]
    assert sensor_a["sensor_lat"] == pytest.approx(41.15)
    assert sensor_a["sensor_lon"] == pytest.approx(-87.6)


def test_find_nearest_sensor_returns_expected_sensor() -> None:
    sensors = pd.DataFrame(
        {
            "sensor_name": ["Near", "Far"],
            "sensor_lat": [41.88, 41.0],
            "sensor_lon": [-87.63, -88.0],
        }
    )

    sensor_name, distance_m = find_nearest_sensor(41.881, -87.629, sensors)

    assert sensor_name == "Near"
    assert distance_m < 500


def test_duplicate_complaints_are_kept_once() -> None:
    # The source repeats some complaints as exact duplicate rows.
    raw = pd.DataFrame(
        {
            "complaint_id": [601749077, 601749077, 601749114],
            "address": ["68 E WACKER PL", "68 E WACKER PL", "1214 S FEDERAL ST"],
        }
    )

    deduped = drop_duplicate_complaints(raw)

    assert deduped["complaint_id"].tolist() == [601749077, 601749114]


def test_impossible_resolved_dates_are_cleared() -> None:
    raw = pd.DataFrame(
        {
            "complaint_date": pd.to_datetime(["2026-09-23", "2026-10-25", "2026-11-01", "2026-11-02"]),
            "resolved_date": ["2206-09-24", "1993-10-28", "2026-11-05", None],
        }
    )

    clean = clear_impossible_resolved_dates(raw, latest=pd.Timestamp("2026-12-23"))

    assert clean["resolved_date"].isna().tolist() == [True, True, False, True]
    assert clean.loc[2, "resolved_date"] == pd.Timestamp("2026-11-05")


def test_resolved_dates_are_optional() -> None:
    raw = pd.DataFrame({"complaint_date": pd.to_datetime(["2026-09-23"])})

    assert clear_impossible_resolved_dates(raw, latest=pd.Timestamp("2026-12-23")).equals(raw)
