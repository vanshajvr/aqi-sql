import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime
from functools import lru_cache
from pathlib import Path
import os

import requests

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.assets import asset_version
from api.latest import fetch_day, fetch_latest, warm
from api.news import fetch_news
from api.tomorrow import tomorrow_alert

ROOT = Path(__file__).parent.parent
DB_PATH = ROOT / "data" / "aqi.db"
QUERIES_DIR = ROOT / "queries"
SITE_DIR = ROOT / "site"                          # build_dashboard.py writes the pages here
PAGES = {"/": "index.html", "/now": "now.html", "/map": "map.html", "/findings": "findings.html",
         "/explore": "explore.html", "/method": "method.html"}
STATIC_DIR = ROOT / "static"
DOWNLOAD_ZIP = ROOT / "data" / "downloads" / "delhi-air-quality.zip"   # build_download.py

# Maps a friendly URL name to the .sql file that backs it, so
# GET /api/queries/severity-breakdown runs 05_severity_breakdown.sql etc.
QUERY_FILES = {
    "rolling-average": "01_rolling_average.sql",
    "station-ranking": "02_station_ranking.sql",
    "yoy-comparison": "03_yoy_comparison.sql",
    "event-clustering": "04_event_clustering.sql",
    "severity-breakdown": "05_severity_breakdown.sql",
    "pipeline-summary": "06_pipeline_summary.sql",
    "diwali-effect": "07_diwali_effect.sql",
    "coverage": "08_coverage.sql",
    "lockdown-pollutants": "09_lockdown_pollutants.sql",
    "station-fingerprint": "10_station_fingerprint.sql",
    "health-limits": "11_health_limits.sql",
    "weather-by-month": "12_weather_by_month.sql",
    "weather-adjusted-excess": "13_weather_adjusted_excess.sql",
    "lockdown-weather": "14_lockdown_weather.sql",
    "lockdown-weather-adjusted": "15_lockdown_weather_adjusted.sql",
    "persistent-hotspots": "16_persistent_hotspots.sql",
    "alert-rules": "17_alert_rules.sql",
    "fires-and-wind": "18_fires_and_wind.sql",
    "then-vs-now": "19_then_vs_now.sql",
    "stubble-then-vs-now": "20_stubble_then_vs_now.sql",
    "station-then-vs-now": "21_station_then_vs_now.sql",
    "monthly-pm25": "22_monthly_pm25.sql",
    "rolling-pm25": "23_rolling_pm25.sql",
    "alert-rules-future": "24_alert_rules_future.sql",
    "then-vs-now-8-winters": "25_then_vs_now_8_winters.sql",
    "alert-rules-gap": "26_alert_rules_gap.sql",
    "fires-daynight": "27_fires_daynight.sql",
    "station-years": "28_station_years.sql",
    "india-winter": "29_india_winter.sql",
    "india-same-weather": "30_india_same_weather.sql",
    "india-moves-together": "31_india_moves_together.sql",
    "india-stubble-weeks": "32_india_stubble_weeks.sql",
}

# The version the built pages ask for their scripts and styles by
ASSET_VERSION = asset_version(STATIC_DIR) if STATIC_DIR.exists() else None

# Read the .sql files once at startup, not on every request.
QUERY_SQL = {name: (QUERIES_DIR / fname).read_text() for name, fname in QUERY_FILES.items()}

@asynccontextmanager
async def lifespan(app):
    # Start fetching the latest readings now, so the first visitor after a
    # deploy or a wake-up doesn't wait the minute or two OpenAQ takes.
    try:
        warm(_stations())
    except Exception as err:             # no database yet etc.: visitors fetch instead
        print(f"[startup] not warming the readings cache: {type(err).__name__}", flush=True)
    yield


app = FastAPI(
    lifespan=lifespan,
    title="AQI-SQL API",
    description="FastAPI service that serves the SQL-generated Delhi AQI "
                 "dashboard and backs its live station map. All chart data "
                 "in the dashboard itself is pre-baked at build time from "
                 "queries/*.sql; the /api endpoints run those same queries "
                 "live, on request, for the map and for programmatic access.",
)

# Same-origin now that this service serves both the dashboard and the API,
# so CORS isn't strictly required — kept permissive anyway since this is
# public, read-only historical data with no auth, in case someone wants to
# hit /api/* directly from elsewhere (a notebook, another site, etc.).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)



@app.middleware("http")
async def static_caching(request, call_next):
    """Pages ask for their scripts and styles by version (build_dashboard.py).
    The right version can be kept for good; during a deploy the other version
    can be asked for, and that answer must not be kept under its name."""
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        asked = request.query_params.get("v")
        response.headers["Cache-Control"] = ("no-cache" if asked is None else
            "public, max-age=31536000, immutable" if asked == ASSET_VERSION else "no-store")
    return response


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# Installable app (PWA). The service worker must be served from the site root
# to control every page; the manifest and favicon sit at their usual paths.
@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(STATIC_DIR / "icons" / "favicon.png", media_type="image/png")


# The cleaned dataset (build_download.py, run during the Docker build)
@app.get("/download/delhi-air-quality.zip", include_in_schema=False)
def download_dataset():
    if not DOWNLOAD_ZIP.exists():
        raise HTTPException(status_code=404, detail="The dataset download hasn't been built (run build_download.py).")
    return FileResponse(DOWNLOAD_ZIP, media_type="application/zip", filename="delhi-air-quality.zip")


def _page(name):
    def serve():
        path = SITE_DIR / name
        if not path.exists():
            raise HTTPException(status_code=500,
                                detail=f"{path} not found: run build_dashboard.py before deploying.")
        return FileResponse(path, media_type="text/html", 
                            # X-Page is read by sw.js; no-cache: always ask for the newest page
                            headers={"X-Page": name, "Cache-Control": "no-cache"})
    return serve


for _route, _file in PAGES.items():
    app.get(_route, include_in_schema=False)(_page(_file))


def get_conn():
    if not DB_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail=f"{DB_PATH} not found on the server — the image was built without a database.",
        )
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@lru_cache(maxsize=None)
def run_query_cached(name):
    """
    Run one of the canned queries and cache the result for the life of the
    process. The dataset is historical and baked into the image, so every
    call returns the same rows — no reason to hit SQLite more than once.
    Returns a tuple so the cached value can't be mutated by a caller.
    """
    conn = get_conn()
    try:
        return tuple(dict(row) for row in conn.execute(QUERY_SQL[name]).fetchall())
    finally:
        conn.close()


@app.get("/api/health")
def health():
    # Render's healthCheckPath hits this — fail loudly if the image was built
    # without a database rather than reporting a green "ok".
    if not DB_PATH.exists():
        raise HTTPException(status_code=503, detail="database not present")
    return {"status": "ok", "db_present": True}


@app.get("/api/stations")
def list_stations():
    """
    Station-level summary for the map: one row per station with its
    coordinates (if geocoded), PM2.5 average and rank on network days
    (2018-2026), worst-month info, and
    the values behind each map view (PM2.5 then/now and change, NO2 hotspot
    index, persistence) - everything a marker/popup needs, in one call.

    Reuses 06_pipeline_summary.sql (already covered by the dashboard) for
    the station stats, then merges in lat/lon separately, rather than
    re-deriving the same ranking logic inline here.
    """
    summary_rows = {r["station_id"]: r for r in run_query_cached("pipeline-summary")}
    periods = {r["station_id"]: r for r in run_query_cached("station-then-vs-now")}
    no2_index = {r["station_id"]: r["index_vs_city_median"]
                 for r in run_query_cached("station-fingerprint") if r["pollutant"] == "NO2"}
    persistence = {r["station_id"]: r["pct_months_top5"] for r in run_query_cached("persistent-hotspots")}
    years = {}
    for r in run_query_cached("station-years"):     # the map's time slider (28)
        years.setdefault(r["station_id"], {})[str(r["year"])] = {
            "pm25": r["mean_pm25"], "days": r["n_days"], "coverage": r["coverage"],
            "complete": bool(r["year_complete"])}

    conn = get_conn()
    try:
        coord_rows = conn.execute(
            "SELECT station_id, station_name, latitude, longitude FROM stations"
        ).fetchall()
    finally:
        conn.close()

    stations = []
    for row in coord_rows:
        station_id = row["station_id"]
        stats = summary_rows.get(station_id, {})
        stations.append({
            "station_id": station_id,
            "station_name": row["station_name"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "avg_pm25": stats.get("avg_pm25"),
            "worst_overall_rank": stats.get("worst_overall_rank"),
            "worst_month": stats.get("worst_month"),
            "worst_month_avg_pm25": stats.get("worst_month_avg_pm25"),
            # map views (see 21, 10, 16)
            "pm25_2018_19": periods.get(station_id, {}).get("pm25_2018_19"),
            "pm25_2025_26": periods.get(station_id, {}).get("pm25_2025_26"),
            "change_pct": periods.get(station_id, {}).get("change_pct"),
            "no2_index": no2_index.get(station_id),
            "pct_months_top5": persistence.get(station_id),
            "years": years.get(station_id, {}),
        })

    # Stations with no summary row (no readings) sort last; `or 0` keeps the
    # secondary key comparable when the rank is None.
    stations.sort(key=lambda s: (s["worst_overall_rank"] is None, s["worst_overall_rank"] or 0))
    return stations


@app.get("/api/stations/{station_id}")
def station_detail(station_id: str):
    """Single station: metadata + its full severity breakdown."""
    conn = get_conn()
    try:
        station = conn.execute(
            "SELECT * FROM stations WHERE station_id = ?", (station_id,)
        ).fetchone()
        if station is None:
            raise HTTPException(status_code=404, detail=f"Unknown station_id: {station_id}")

    finally:
        conn.close()

    # Reuse the canonical bucket logic from 05_severity_breakdown.sql rather
    # than re-inlining the CPCB breakpoints here, then filter to this station.
    severity = [
        r for r in run_query_cached("severity-breakdown") if r["station_id"] == station_id
    ]

    return {
        "station": dict(station),
        "severity_breakdown": severity,
    }


@app.get("/api/queries/{name}")
def run_named_query(name: str):
    """Generic passthrough for the six canned analytical queries."""
    if name not in QUERY_SQL:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown query '{name}'. Available: {list(QUERY_SQL)}",
        )
    return run_query_cached(name)


def _stations():
    conn = get_conn()
    try:
        rows = conn.execute("SELECT station_id, station_name, latitude, longitude FROM stations").fetchall()
    finally:
        conn.close()
    return {r["station_id"]: dict(r) for r in rows}


@app.get("/api/latest")
def latest_readings():
    """
    Latest reading per station and pollutant, from OpenAQ (see api/latest.py),
    cached for 30 minutes and refreshed in the background. Powers the Live tab now that CPCB's own live API
    (data.gov.in) refuses connections. Each reading carries its timestamp:
    OpenAQ usually lags real time by a few days.
    """
    stations = _stations()
    try:
        return fetch_latest(stations)
    except RuntimeError as err:          # not configured on this server
        raise HTTPException(status_code=503, detail=str(err))
    except Exception as err:             # OpenAQ unreachable or erroring
        raise HTTPException(status_code=502, detail=f"OpenAQ request failed: {type(err).__name__}")


@app.get("/api/latest/day")
def latest_day():
    """
    The last 24 hours of PM2.5 (see api/latest.py, fetch_day): each station's
    24-hour average, the city median of those (the basis of CPCB's AQI), and
    the city's hour-by-hour median and peak. Cached for 30 minutes.
    """
    stations = _stations()
    try:
        return fetch_day(stations)
    except RuntimeError as err:
        raise HTTPException(status_code=503, detail=str(err))
    except Exception as err:
        raise HTTPException(status_code=502, detail=f"OpenAQ request failed: {type(err).__name__}")


def _todays_pm25():
    """Today's city mean and when its 24 hours end (None, None without readings)."""
    day = fetch_day(_stations())["day"]
    return (day["pm25_24h_mean"], datetime.fromisoformat(day["end"])) if day else (None, None)


@app.get("/api/tomorrow")
def bad_air_tomorrow():
    """
    The analysis's alert rule (rule E) on today's 24-hour PM2.5 and
    tomorrow's weather forecast (see api/tomorrow.py). Uses the cached
    24-hour data, so it answers instantly once /api/latest/day has loaded.
    """
    try:
        pm25, end = _todays_pm25()
        result = tomorrow_alert(pm25, readings_end=end)
    except RuntimeError as err:
        raise HTTPException(status_code=503, detail=str(err))
    except requests.HTTPError as err:   # e.g. Open-Meteo refusing Render's shared IP
        code = err.response.status_code if err.response is not None else "?"
        raise HTTPException(status_code=502, detail=f"Forecast request refused (HTTP {code})")
    except Exception as err:
        raise HTTPException(status_code=502, detail=f"Forecast or readings failed: {type(err).__name__}")
    if result is None:
        raise HTTPException(status_code=502, detail="No usable forecast or 24-hour data")
    return result


@app.post("/api/tomorrow")
def bad_air_tomorrow_with_forecast(forecast: dict):
    """The same rule with a forecast the browser fetched from Open-Meteo, for
    when the server's own request is refused (see api/tomorrow.py)."""
    try:
        pm25, end = _todays_pm25()
        result = tomorrow_alert(pm25, forecast_json=forecast, readings_end=end)
    except RuntimeError as err:
        raise HTTPException(status_code=503, detail=str(err))
    except Exception as err:
        raise HTTPException(status_code=502, detail=f"Readings failed: {type(err).__name__}")
    if result is None:
        raise HTTPException(status_code=422, detail="That forecast has no usable data for tomorrow")
    return result


@app.get("/api/news")
def news():
    """Recent Delhi air-quality headlines (Google News RSS), cached for an hour."""
    try:
        return fetch_news()
    except Exception as err:
        raise HTTPException(status_code=502, detail=f"News feed failed: {type(err).__name__}")


@app.get("/api/config")
def get_config():
    """
    Hands the browser the CPCB API key needed for client-side live data
    calls. This is a deliberate architecture decision, not an oversight -
    see the commit history for the full reasoning: server-side calls to
    CPCB's API consistently timed out from Render (confirmed even at 50s),
    while direct browser calls work instantly - strongly suggesting CPCB's
    infrastructure silently drops requests from cloud-provider IP ranges.
    Client-side calling was the only path that actually works.

    CPCB_PUBLIC_API_KEY is a SEPARATE, DEDICATED key from any other
    personal use of the developer's data.gov.in account - isolated so
    that if this specific key is ever abused or needs revoking, nothing
    else is affected. It's a free, read-only, government open-data key
    with no financial exposure and no access beyond public AQI readings.
    """
    return {
        "cpcb_api_key": os.environ.get("CPCB_PUBLIC_API_KEY"),
    }