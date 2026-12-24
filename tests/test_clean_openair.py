from datetime import date

import pandas as pd
import pytest

from scripts.clean_openair import clean_openair

PM25 = "pm2_5concmass24hourmean_value"
NO2 = "no2conc24hourmean_value"


def _raw(rows: list[dict]) -> pd.DataFrame:
    base = {"datasourceid": "S1", "sensor_name": "Sensor 1", "latitude": 41.9, "longitude": -87.7, NO2: 15.0}
    return pd.DataFrame([{**base, **row} for row in rows])


@pytest.mark.parametrize(
    "startofperiod",
    [
        "2026-12-20T00:00:00.000",  # API format, winter (Chicago is UTC-6)
        "2026-12-20 00:00:00",  # how extract_openair.py writes it to the raw CSV
        "2026-07-04T00:00:00.000",  # summer (Chicago is UTC-5)
    ],
)
def test_each_row_is_labeled_with_its_utc_day(startofperiod: str) -> None:
    # The 24-hour mean covers the whole UTC day that starts at startofperiod.
    # Converting to Chicago time first would label it the day before.
    clean = clean_openair(_raw([{"startofperiod": startofperiod, PM25: 9.0}]))

    expected = pd.Timestamp(startofperiod).date()
    assert clean["date"].tolist() == [expected]


def test_the_newest_day_is_kept() -> None:
    raw = _raw([
        {"startofperiod": "2026-12-19T00:00:00.000", PM25: 8.0},
        {"startofperiod": "2026-12-20T00:00:00.000", PM25: 9.0},
    ])

    clean = clean_openair(raw)

    assert clean["date"].max() == date(2026, 12, 20)
    assert clean["date"].min() == date(2026, 12, 19)


def test_duplicate_sensor_days_are_averaged() -> None:
    raw = _raw([
        {"startofperiod": "2026-12-20T00:00:00.000", PM25: 8.0},
        {"startofperiod": "2026-12-20T00:00:00.000", PM25: 10.0},
    ])

    clean = clean_openair(raw)

    assert len(clean) == 1
    assert clean.loc[0, "pm25_mean"] == pytest.approx(9.0)


def test_outliers_are_flagged_and_kept() -> None:
    raw = _raw([
        {"startofperiod": "2026-12-19T00:00:00.000", PM25: 9.0},
        {"startofperiod": "2026-12-20T00:00:00.000", PM25: 900.0},
    ])

    clean = clean_openair(raw).set_index("date")

    assert not clean.loc[date(2026, 12, 19), "pm25_outlier"]
    assert clean.loc[date(2026, 12, 20), "pm25_outlier"]


def test_rows_without_any_pollutant_are_dropped() -> None:
    raw = _raw([
        {"startofperiod": "2026-12-19T00:00:00.000", PM25: None, NO2: None},
        {"startofperiod": "2026-12-20T00:00:00.000", PM25: 9.0},
    ])

    clean = clean_openair(raw)

    assert clean["date"].tolist() == [date(2026, 12, 20)]


def test_clean_column_names() -> None:
    clean = clean_openair(_raw([{"startofperiod": "2026-12-20T00:00:00.000", PM25: 9.0}]))

    assert list(clean.columns) == [
        "sensor_name", "date", "sensor_id", "pm25_mean", "lat", "lon", "pm25_outlier", "no2_mean"
    ]


def test_missing_pm25_column_is_an_error() -> None:
    raw = pd.DataFrame({"startofperiod": ["2026-12-20T00:00:00.000"], "sensor_name": ["Sensor 1"]})

    with pytest.raises(ValueError, match="PM2.5"):
        clean_openair(raw)
