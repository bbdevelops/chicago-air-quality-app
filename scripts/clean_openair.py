"""
clean_openair.py
----------------
Clean the raw Open Air Chicago Day Aggregations:
  - Label each row with its UTC day (see "Day labels" below)
  - Drop rows where both PM2.5 and NO2 are missing
  - Rename to clean snake_case columns
  - Flag outliers

Day labels: each row is a 24-hour mean over one complete UTC day, and
``startofperiod`` is that day's start (UTC midnight). The row is labeled with
that UTC date. Converting the start to Chicago time first would turn midnight
UTC into 18:00 or 19:00 the previous day, labeling every reading a day early.
A UTC day runs 6 pm to 6 pm Chicago standard time (7 pm to 7 pm daylight time).

Input:   data/raw/openair_daily.csv
Output:  data/clean/openair_daily_cleaned.csv
"""

import pandas as pd
from _common import CLEAN_DIR, OPENAIR_CLEANED, OPENAIR_RAW, setup_logging

from aqi import PM25_OUTLIER_LOWER, PM25_OUTLIER_UPPER

log = setup_logging(__name__)


def find_pollutant_columns(columns: pd.Index) -> tuple[str | None, str | None]:
    """The PM2.5 and NO2 24-hour mean value columns (lowercase names), or None when absent."""
    pm25_col = None
    no2_col = None
    for c in columns:
        if "pm2_5" in c and "mass" in c and "mean" in c and "value" in c:
            pm25_col = c
        if "no2" in c and "mean" in c and "value" in c:
            no2_col = c
    return pm25_col, no2_col


def clean_openair(raw: pd.DataFrame) -> pd.DataFrame:
    """Raw Day Aggregations rows -> one row per sensor and UTC day with the clean column names."""
    df = raw.copy()
    df.columns = df.columns.str.lower()

    pm25_col, no2_col = find_pollutant_columns(df.columns)
    if pm25_col is None:
        raise ValueError(f"Could not identify the PM2.5 mean column. Available: {list(df.columns)}")
    log.info("PM2.5 column: %s", pm25_col)
    log.info("NO2 column:   %s", no2_col or "(not found)")

    # ---- Day label: the UTC date of the period start (see module docstring) --
    # Day Aggregations use "startofperiod"; files built from individual measurements use "time".
    time_col = "startofperiod" if "startofperiod" in df.columns else "time"
    df["date"] = pd.to_datetime(df[time_col], errors="coerce", utc=True).dt.date

    # ---- Numeric coercion ---------------------------------------------------
    df[pm25_col] = pd.to_numeric(df[pm25_col], errors="coerce")
    if no2_col:
        df[no2_col] = pd.to_numeric(df[no2_col], errors="coerce")
    for col in ("latitude", "longitude"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # ---- Drop rows only when all pollutant values are missing --------------
    before = len(df)
    pollutant_cols = [pm25_col] + ([no2_col] if no2_col else [])
    df = df.dropna(subset=pollutant_cols, how="all")
    log.info(
        "Dropped %d rows with both PM2.5 and NO2 missing (%d remaining).",
        before - len(df),
        len(df),
    )

    # ---- Flag outliers (keep them — just add flag) --------------------------
    df["pm25_outlier"] = (df[pm25_col] > PM25_OUTLIER_UPPER) | (df[pm25_col] < PM25_OUTLIER_LOWER)
    n_outliers = df["pm25_outlier"].sum()
    if n_outliers:
        log.warning("%d outlier rows flagged (PM2.5 outside [%.0f, %.0f]).",
                    n_outliers, PM25_OUTLIER_LOWER, PM25_OUTLIER_UPPER)

    # ---- Rename to clean schema --------------------------------------------
    rename_map = {
        "datasourceid": "sensor_id",
        pm25_col: "pm25_mean",
        "latitude": "lat",
        "longitude": "lon",
    }
    if no2_col:
        rename_map[no2_col] = "no2_mean"
    df = df.rename(columns=rename_map)

    # Keep only the columns we need
    keep = ["sensor_id", "sensor_name", "date", "pm25_mean", "lat", "lon", "pm25_outlier"]
    if "no2_mean" in df.columns:
        keep.insert(4, "no2_mean")
    df = df[[c for c in keep if c in df.columns]]

    # ---- Aggregate duplicates by sensor_name and date -----------------------
    agg_dict = {
        "sensor_id": "first",
        "pm25_mean": "mean",
        "lat": "median",
        "lon": "median",
        "pm25_outlier": "max",
    }
    if "no2_mean" in df.columns:
        agg_dict["no2_mean"] = "mean"

    before_agg = len(df)
    df = df.groupby(["sensor_name", "date"], as_index=False).agg(agg_dict)
    log.info("Aggregated %d rows into %d unique sensor-days.", before_agg, len(df))
    return df


def main() -> None:
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)

    if not OPENAIR_RAW.exists():
        log.error("Raw file not found: %s  — run extract_openair.py first.", OPENAIR_RAW)
        return

    raw = pd.read_csv(OPENAIR_RAW)
    log.info("Loaded %d raw rows.", len(raw))

    df = clean_openair(raw)

    # ---- Save ---------------------------------------------------------------
    df.to_csv(OPENAIR_CLEANED, index=False)
    log.info("Saved cleaned file → %s  (%d rows)", OPENAIR_CLEANED, len(df))

    # Summary
    log.info("Date range:     %s → %s", df["date"].min(), df["date"].max())
    log.info("Unique sensors: %d", df["sensor_name"].nunique() if "sensor_name" in df.columns else "?")
    log.info("PM2.5 stats:    mean=%.1f  median=%.1f  max=%.1f",
             df["pm25_mean"].mean(), df["pm25_mean"].median(), df["pm25_mean"].max())


if __name__ == "__main__":
    main()
