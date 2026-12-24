# Chicago Air Quality — Complaint & Sensor Analysis

An end-to-end data pipeline that links **311 air-pollution complaints** with
**Open Air Chicago sensor readings** (PM2.5 and NO2) to explore whether
citizen complaints align with measured air quality across Chicago's
neighborhoods.

See active demo here:
<a href="https://chicago-air-quality-app.onrender.com/">https://chicago-air-quality-app.onrender.com/</a>
---

## Project Goals

| Goal | Data Source |
|------|------------|
| Average **PM2.5** by sensor and by neighborhood | Open Air Chicago daily aggregations (Socrata) |
| Average **NO2** by sensor and by neighborhood | Open Air Chicago daily aggregations (Socrata) |
| **311 complaint counts** by neighborhood | CDPH Environmental Complaints (Socrata) |
| **Correlation analysis** between complaints and air quality | Merged dataset |

---

## Repository Structure

```
chicago-air-quality-app/
├── run_pipeline.py                 # Orchestrator — runs all steps in order
├── config.ini                      # API endpoints, thresholds, date range
├── .env                            # Local API tokens (ignored by git)
├── .env.example                    # Safe template for token variables
├── requirements.txt                # Pipeline + app dependencies (local development)
├── requirements-app.txt            # Pinned web-app dependencies (Docker image)
├── pyproject.toml                  # Project + testing configuration
├── aqi.py                          # AQI calculation functions
│
├── scripts/
│   ├── extract_complaints.py       # Pull 311 complaints from Socrata API
│   ├── extract_openair.py          # Pull Open Air daily aggregations from Socrata
│   ├── extract_epa.py              # Pull EPA AQS regulatory monitors (Cook County)
│   ├── clean_complaints.py         # Clean complaints, assign nearest sensor
│   ├── clean_openair.py            # Clean sensor data, flag PM2.5 outliers
│   ├── clean_epa.py                # Clean EPA AQS data
│   ├── export_neighborhoods_geojson.py  # Convert boundary CSV → GeoJSON
│   ├── assign_neighborhoods.py     # Point-in-polygon neighborhood assignment
│   ├── merge_datasets.py           # Join sensor readings + complaint counts
│   ├── build_neighborhood_summary.py   # One-row-per-neighborhood summary
│   ├── load_sqlite.py              # Load clean CSVs → SQLite database
│   ├── sql_queries.sql             # Example analytical SQL queries
│   ├── _common.py                  # Shared logic and paths
│   ├── _socrata.py                 # Shared Socrata client setup
│   └── _neighborhoods.py           # Shared spatial joins
│
├── data/
│   ├── Neighborhoods_2012b_20260228.csv  # Official Chicago neighborhood boundaries
│   ├── raw/                        # Raw API extracts (cached CSVs)
│   └── clean/                      # Cleaned, analysis-ready outputs
│
├── db/
│   └── chicago_air_quality.db      # SQLite database (3 tables)
│
├── notebooks/
│   ├── eda.ipynb                   # Exploratory analysis notebook
│   ├── architecture_tour.ipynb    # Step-by-step tour of the dashboard's data layer
│   └── complaint_air_correlation.ipynb  # Guided correlation walkthrough
│
├── logs/                           # Pipeline run logs (timestamped)
│
├── tests/                          # Pytest suite
│
├── aqcore/                         # Dashboard data layer (pure pandas; no web framework)
│   ├── loading.py · metrics.py · estimation.py · analytics.py
│   ├── selection.py                # One selection end to end (cached by the app)
│   ├── windows.py · kpis.py · markers.py · geo.py
│   ├── palettes.py · colorcheck.py # Themes (dark/light × standard/colorblind) + accessibility checks
│   ├── registry.py                 # Metrics, layers, labels: add new ones here
│   └── state.py                    # View state + shareable-URL encoding
│
└── dash_app/                       # Dash + Mantine web app
    ├── app.py · wsgi.py            # App, routes (/healthz, /geo), gunicorn entry
    ├── shell.py                    # Header, map, summary panel, mobile nav, settings
    ├── state.py · bindings.py      # How state flows (URL, preferences, theme)
    ├── data.py                     # Load once, cached selections
    ├── pages/                      # map · trends · rankings · lag · coverage
    ├── figures/ · legend.py · panel.py · theming.py
    └── assets/                     # CSS, browser-side JS, icons, font
```

---

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

For notebooks only (optional):

```bash
pip install -r requirements-notebooks.txt
```

For development / CI tooling (ruff, pre-commit, nbstripout):

```bash
pip install -r requirements-dev.txt
```

### 2. Configure API tokens

Create `.env` from the template in the project root:

```bash
copy .env.example .env
```

Then edit `.env`:

```dotenv
SOCRATA_APP_TOKEN=your_app_token          # Developer Settings -> App Tokens (the App Token only)
SOCRATA_API_KEY_ID=your_api_key_id        # Developer Settings -> API Keys (optional)
SOCRATA_API_KEY_SECRET=your_api_key_secret
```

Both are free at https://data.cityofchicago.org/profile/edit/developer. The app token goes in the
`X-App-Token` header; the API key is sent as HTTP Basic auth, which Socrata recommends for scripts.
Check them with `python scripts/check_socrata_auth.py` (read-only; prints fingerprints, never secrets).

### 3. Run the pipeline

```bash
# Full run (extracts data from APIs, cleans, merges, loads SQLite)
python run_pipeline.py

# Skip API calls (use cached raw data)
python run_pipeline.py --skip-api

# Force re-download from API
python run_pipeline.py --force

# Also pull EPA AQS regulatory reference monitors (needs EPA_API_* in .env)
python run_pipeline.py --with-epa
```

### 4. Explore the data

- Open `notebooks/eda.ipynb` for exploratory analysis
- Open `notebooks/complaint_air_correlation.ipynb` for guided correlation analysis
- Launch the dashboard: `python -m dash_app` (then open http://127.0.0.1:8050)
- Query `db/chicago_air_quality.db` with any SQL client

---

## Dashboard

A map-first Dash + Mantine app over the pipeline outputs in `data/clean/`. It works on phones and desktops, in dark, light or auto mode, with an optional colorblind-safe palette.

**Understanding the code:** start with [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (module map, state model), then [docs/LIFE_OF_AN_INTERACTION.md](docs/LIFE_OF_AN_INTERACTION.md) (one click traced through the code). Extending it? See [docs/HOW_TO.md](docs/HOW_TO.md). For a runnable walkthrough of the data layer, open `notebooks/architecture_tour.ipynb`.

### Features

- **Map first**: a full-screen neighborhood map. Choose the metric (AQI, PM2.5, NO2, complaints, sensor coverage), switch between neighborhood fill and a continuous sensor heatmap, and toggle sensor and complaint layers. Tap a neighborhood for every number behind it.
- **EPA Air Quality Index (2024 breakpoints)**: the headline AQI defaults to the **latest complete day** of sensor data (a true 24-hour AQI), with health guidance and comparisons against the previous period.
- **Filters**: date presets (Latest day, 7D, 30D, 90D, All) or any custom range, plus a searchable neighborhood filter.
- **Analysis views**: Trends (pollution vs complaints, calendar heatmap), Rankings, Lead-Lag & spikes, and Coverage (how every value was obtained: direct reading, IDW estimate or unavailable; sortable tables with CSV export).
- **Themes**: Dark (the default "Terminal" look), Light or Auto, each in Standard or **Colorblind-safe** colors.
- **Settings**: legend position and size, map height, and the neighborhood-estimation (IDW) controls, all remembered per browser.
- **Share**: the URL always reflects what you see; the share button copies a link with exact dates and theme, useful for demos.
- **First-visit tour**: a 30-second guided tour, available again from the header or Settings.

### Map modes and coverage logic

- **Neighborhoods**: polygons show direct sensor averages where available. Neighborhoods without a sensor get **inverse-distance-weighted (IDW)** estimates from nearby sensors, flagged in the detail card, the legend and the Coverage view. Neighborhoods with no sensor in range are shown grey.
- **Heatmap**: a sensor-driven density surface with neighborhood outlines for orientation.

### "Simplified map" or a blank map?

The street map needs **WebGL**. If the browser can't start it, the map switches to a simplified version: the same neighborhoods, colors and taps, without streets. A note at the top of the map explains why. To get the full map back:

1. **Test WebGL.** Open https://get.webgl.org/ in the same browser. If the cube doesn't spin, the problem is in the browser or graphics setup, not in this app.
2. **Restart the browser.** Quit it completely and reopen it. Browsers can switch off graphics features after a graphics crash, until they restart.
3. **Turn on hardware acceleration** in the browser's settings. In Firefox it's under Settings → General → Performance.
4. **Update** the graphics driver and the browser.
5. **Firefox only:** if WebGL still fails, set `webgl.angle.force-warp` to `true` in `about:config`. Firefox then uses Windows' software renderer for WebGL. `about:support` → Graphics shows Firefox's reason for the failure.

### Run locally

```bash
pip install -r requirements.txt
python run_pipeline.py --skip-api
python -m dash_app
```

### Deploy

See [DEPLOY.md](DEPLOY.md) for Docker, Render settings (Docker runtime, `/healthz`), keeping the free tier awake for demos, and how to roll back.

```bash
docker build -t chicago-air-quality .
docker run --rm -p 8050:8050 chicago-air-quality
```

---

## Testing

Unit tests are under `tests/` and target core pipeline and analytics logic. See [TESTING.md](TESTING.md) for details.

Run tests:

```bash
pytest              # unit + Dash tests (fast)
pytest -m e2e       # browser tests (first: python -m playwright install chromium)
```

---

## Pipeline Steps

Run python run_pipeline.py --help for the full list of steps.

---

## Key Output Files

### `merged_complaints_air.csv`
The primary analysis dataset — one row per sensor per day:

| Column | Description |
|--------|-------------|
| `sensor_name` | Open Air sensor identifier |
| `date` | Sensor day: a UTC day (6 pm–6 pm Chicago standard time); complaints are matched by their Chicago date |
| `pm25_mean` | Daily mean PM2.5 (µg/m³) |
| `no2_mean` | Daily mean NO2 (ppb) |
| `complaint_count` | 311 complaints assigned to this sensor that day |
| `pm25_lag1` / `pm25_lag2` | Previous 1-2 days PM2.5 |
| `pm25_7d_mean` | Rolling 7-day mean PM2.5 |
| `pm25_spike` | Binary: PM2.5 > 35 µg/m³ (EPA 24-hr standard) |
| `neighborhood` | Chicago neighborhood name |

### `neighborhood_summary.csv`
One row per neighborhood (all 98), with:
- Sensor coverage info
- Mean/median/max PM2.5 and NO2
- Total complaint counts
- Spike day counts

### `epa_reference_daily.csv` (optional, `--with-epa`)
One row per EPA regulatory reference site per day (Cook County):
- `site_id`, `date`, `site_name`, `latitude`, `longitude`
- `pm25_mean` / `pm25_aqi` — daily mean PM2.5 and EPA's reported AQI
- `no2_mean` / `no2_aqi` — daily mean NO2 and AQI (NO2 present only at NO2 sites)

---

## Removed / Deferred Components

The following were planned but removed as non-functional stubs:

| Component | Reason | Status |
|-----------|--------|--------|
| EPA AirNow (real-time) integration | AirNow API stub, extraction never implemented | **Removed** — Removed in initial versions, re-added as optional EPA AQS integration (regulatory monitors), added as an optional reference source (`--with-epa`; see [Data Sources](#data-sources)) |
| Visual Crossing weather | API stub only, no downstream usage | **Removed** — can be re-added if weather correlation is needed |
| Census data cleaning | Stub only, no downstream usage | **Removed** — can be re-added for demographic analysis |

---

## Data Sources

| Source | Type | Access |
|--------|------|--------|
| [CDPH Environmental Complaints](https://data.cityofchicago.org/d/fypr-ksnz) | 311 air pollution work orders | Socrata API (free) |
| [Open Air Chicago Day Aggregations](https://data.cityofchicago.org/d/rtmx-vkjr) | PM2.5 and NO2 daily means | Socrata API (free) |
| [EPA Air Quality System (AQS)](https://aqs.epa.gov/aqsweb/documents/data_api.html) | Regulatory PM2.5/NO2 reference monitors + AQI (Cook County) | AQS API (free; optional, `--with-epa`) |
| Chicago Neighborhoods 2012b | Official boundary polygons | Included in `data/` |

---

## Analysis Guide

See `notebooks/complaint_air_correlation.ipynb` for a step-by-step notebook
that walks through:

1. Loading the merged dataset
2. Basic descriptive statistics by neighborhood
3. Pearson/Spearman correlation between PM2.5 and complaint counts
4. Time-lagged cross-correlation (do complaints follow spikes?)
5. Visual scatter plots and heatmaps
6. Neighborhood-level comparison charts

No advanced statistics knowledge required — each cell has explanatory comments.
