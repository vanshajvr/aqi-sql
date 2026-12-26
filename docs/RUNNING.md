# Running it

Building the database and the site locally, every script, and where things live.

[← Back to the README](../README.md) · [The site](SITE.md) · [Method](METHOD.md) · [Future scope](ROADMAP.md)

**On this page:** [Quick start](#quick-start) · [Refreshing the data](#refreshing-the-data) · [Live data and the map](#live-data-and-the-map) · [The India analysis](#the-india-analysis) · [Checks and exports](#checks-and-exports) · [Project layout](#project-layout)

Keys go in `.env`: `OPENAQ_API_KEY` (OpenAQ), `FIRMS_MAP_KEY` (NASA FIRMS).
Only the optional steps need them; the quick start works without any key.

## Quick start

Builds the site from the committed data, the same way the Docker build does.

```bash
pip install -r requirements.txt -r api/requirements.txt   # add -r tests/requirements.txt for the tests

# 1. Build the database from the committed Delhi data
mkdir -p data/raw && cp data/seed/*.csv data/raw/
python3 fetch_data.py         # clean + load into data/aqi.db
python3 build_dashboard.py    # writes the pages to site/
python3 build_download.py     # the cleaned-data zip served at /download/ (optional locally)

# 2. Serve the pages and the API (the maps and live readings need it)
python3 -m uvicorn api.main:app --reload --port 8000   # then open http://localhost:8000
```

## Refreshing the data

All optional: the results of these are already committed in `data/seed/`.

```bash
python3 fetch_weather.py      # weather up to today, incremental (saved days are kept as they are)
python3 fetch_fires.py        # crop fires, incremental (needs FIRMS_MAP_KEY)
python3 fetch_openaq.py       # raw 2020-26 station data (needs OPENAQ_API_KEY; ~15 min)
python3 fetch_openaq.py --since 2026-10-01   # top up recent days only (~4 min), then prepare_openaq.py
python3 prepare_openaq.py     # units + stitching -> data/seed/openaq_daily.csv
python3 prepare_cpcb.py       # CPCB 2020-21 + 2022-26 daily files -> data/seed/cpcb_daily.csv
```

## Live data and the map

These normally run in the scheduled GitHub Action; run them locally to test.

```bash
python3 record_live.py        # last 7 days of hourly readings + today's alert call -> data/live/ (needs OPENAQ_API_KEY; ~4 min)
python3 build_map_data.py     # the India Map's data -> data/map/ (needs OPENAQ_API_KEY; ~12 min)
                              # the live page reads the map-data branch, not this copy
```

## The India analysis

```bash
python3 india_coverage.py     # which cities have enough data (needs OPENAQ_API_KEY and the full Kaggle files in data/raw/kaggle_india/; ~15 min)
python3 fetch_india.py        # 19 cities' PM2.5 and weather -> data/seed/india_*.csv (already committed)
python3 india_winter.py       # the pre-registered India test -> results/
python3 india_posthoc.py      # its post hoc checks -> results/
```

## Checks and exports

```bash
python3 validate_backfill.py  # the pre-registered backfill tests -> results/
python3 uncertainty.py        # 95% intervals -> results/ (~15 min, fixed seed)
python3 export_bi.py          # tidy CSVs for Tableau / Power BI, see exports/README.md
pytest tests/                 # the test suite
```

## Where the data lives

`data/seed/` holds everything the build needs: the Delhi subset of the Kaggle
data, the CPCB and OpenAQ daily records from 2020, station coordinates,
weather, crop fires and the US Embassy series. To start from the full Kaggle
download instead, put its `stations.csv` and `station_day.csv` in `data/raw/`,
and run `geocode_stations.py` to rebuild the coordinates.

## Project layout

```
aqi-sql/
├── FINDINGS.md           the write-up
├── queries/              32 SQL files, one question each
├── analysis_plans/       pre-registered tests, committed before the results
├── fetch_data.py         load + clean (sensor-fault rules live here)
├── fetch_weather.py      Open-Meteo weather download (incremental)
├── fetch_fires.py        NASA FIRMS crop-fire download (incremental)
├── fetch_openaq.py       OpenAQ download (stations + US Embassy)
├── prepare_openaq.py     OpenAQ unit rules + sensor stitching
├── prepare_cpcb.py       CPCB 2020-26 daily data: station mapping + value checks
├── validate_backfill.py  runs the pre-registered backfill tests
├── record_live.py        permanent log of live readings and alert calls (run by .github/workflows/record-live.yaml)
├── build_map_data.py     the India Map's data: model grid, wind, monitors (same workflow)
├── geocode_stations.py   station coordinates (only needed when starting from the full Kaggle download)
├── capture_live_fixture.py  test fixture from CPCB's old live API (optional)
├── aqi.py                CPCB AQI from concentrations
├── build_dashboard.py    renders the site pages (templates/) from the queries
├── build_download.py     the public cleaned-data zip (CSVs + README)
├── export_bi.py          CSVs for Tableau / Power BI
├── india_coverage.py     which Indian cities and winters have enough data
├── fetch_india.py        PM2.5 and weather for 19 cities, cleaned by the plan's rules
├── india_winter.py       the pre-registered India test, with intervals
├── india_posthoc.py      checks made after seeing its result
├── uncertainty.py        bootstrap / Wilson intervals → results/
├── results/              confidence intervals, backfill validation (pass and fail)
├── dashboard/            chart builders (Plotly), the station table
├── templates/            base.html (header, footer, tab bar) + pages/, one file per page
├── static/               site.css (layout, themes), site.js (starts each page), the maps, the Latest readings board, near_you.js (readings for any place), fx.js (card movement)
├── api/                  FastAPI service + Dockerfile (latest.py: live readings; tomorrow.py: the alert; news.py: headlines; assets.py: file versions, so a deploy never mixes old and new)
├── data/seed/            committed Delhi data, OpenAQ and CPCB backfills, weather, fires (Docker build input)
├── tests/                query, API, cleaning and live-parsing tests
├── exports/README.md     BI data dictionary
└── .github/workflows/    CI (tests + Docker build) and the scheduled live-data and India Map job
```
