"""
build_map_data.py

Builds the one file behind the India Map tab, india_map.json: 48 hours back and
48 hours ahead in 3-hour steps, with

  model    PM2.5 from the CAMS global model, on a 0.5 degree grid over India
  weather  wind, mixing height (the "lid") and rain, forecast model, 1 degree grid
  stations every official monitor live on OpenAQ, with its readings so far
  cities   monitors against model over the last 24 hours, 19 cities

Each monitor carries its state, so the page can tell which region's alert
applies (analysis_plans/india_alert_preregistration.md). With --log, each run
also records the India alert's call for tomorrow in the 12 tested cities
outside the plain, to india_alerts.csv, so its real-forecast record can be
scored later.

The model isn't made from these monitors' readings here, which is the point of
showing both: where they disagree, the map shows it.

Run every few hours by .github/workflows/record-live.yaml, which pushes the
output to the `map-data` branch. That branch is overwritten each time (nothing
in it is a record; record_live.py keeps the record), so the repository doesn't
grow. The page reads it straight from GitHub, so Render does no work.

Each step is the mean of the 3 hours up to it, for model and monitors alike.
Open-Meteo counts one call per grid point (about 1,700 a refresh, 10,000 a day
allowed), and its models update once or twice a day, so the grids are fetched
again only when the last copy is MODEL_HOURS old.

With --log, it also saves each monitor's 3-hour readings next to the model's
value at the same place to <log>/model_vs_monitors/ (a file per IST day, plus
stations.csv). The map's own
file is overwritten every run; this keeps the comparison for later analysis.

Needs OPENAQ_API_KEY (environment or .env). ~8 min for the monitors, and ~4 min
more when the grids are due.
    python3 build_map_data.py [--out data/map] [--log data/live]
"""
import argparse
import csv
import json
import math
import os
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import fmean, median
from zoneinfo import ZoneInfo

import requests

from api.latest import _get
from record_live import load_env, with_retries

ROOT = Path(__file__).parent
IST = ZoneInfo("Asia/Kolkata")
STATES = ROOT / "static" / "india_states.json"
CAMS = "https://air-quality-api.open-meteo.com/v1/air-quality"
FORECAST = "https://api.open-meteo.com/v1/forecast"
STEP, BACK, AHEAD = 3, 48, 48                 # hours
MODEL_HOURS = 11
PM_GRID, WX_GRID = 0.5, 1.0                   # degrees
LAT, LON = (6.5, 37.5), (68.0, 97.5)
BATCH, BATCH_WAIT = 100, 20                   # Open-Meteo allows 600 points a minute; half that,
LIMIT_WAIT = 65                               # as runners share IPs. On a 429, wait out the minute
FETCH_BUDGET_SECONDS = 900                    # monitors
GRID_BUDGET_SECONDS = 1800                    # both grids; the job stops at 60 min
PM25_MAX = 999
COMPARE_FIELDS = ["step_end", "location_id", "monitor_pm25", "model_pm25", "model_run"]
STATION_FIELDS = ["location_id", "station", "city", "lat", "lon"]
# The India alert (analysis_plans/india_alert_preregistration.md): only the rest
# of India passed; the plain couldn't be judged and Delhi keeps its own rule
PLAIN_STATES = {"Punjab", "Haryana", "Chandigarh", "Uttar Pradesh", "Bihar"}
ALERT_T, ALERT_H, ALERT_RAIN = 75, 1000, 1
ALERT_CITIES = ["Jaipur", "Ahmedabad", "Bhopal", "Nagpur", "Mumbai", "Pune", "Hyderabad", "Bengaluru",
                "Chennai", "Thiruvananthapuram", "Kolkata", "Guwahati"]
ALERT_FIELDS = ["for_date", "city", "called_at", "today_pm25", "monitors", "lid_m", "rain_mm", "alert"]
CITIES = {                                    # the India winter comparison's 19
    "Delhi": (28.63, 77.20), "Chandigarh": (30.74, 76.78), "Agra": (27.18, 78.01), "Kanpur": (26.45, 80.33),
    "Lucknow": (26.85, 80.95), "Varanasi": (25.32, 82.99), "Patna": (25.60, 85.13), "Jaipur": (26.91, 75.80),
    "Ahmedabad": (23.03, 72.58), "Bhopal": (23.26, 77.41), "Nagpur": (21.15, 79.09), "Mumbai": (19.07, 72.88),
    "Pune": (18.52, 73.86), "Hyderabad": (17.39, 78.48), "Bengaluru": (12.97, 77.59), "Chennai": (13.08, 80.27),
    "Thiruvananthapuram": (8.52, 76.94), "Kolkata": (22.57, 88.36), "Guwahati": (26.14, 91.74),
}


# ---------- pure parts (tested) ----------

def steps(now):
    """IST step times (multiples of STEP hours) from BACK before to AHEAD after."""
    t = now.astimezone(IST).replace(minute=0, second=0, microsecond=0)
    t -= timedelta(hours=t.hour % STEP)
    return [t + timedelta(hours=h) for h in range(-BACK, AHEAD + 1, STEP)]


def rings(geojson):
    for f in geojson["features"]:
        g = f["geometry"]
        for poly in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]):
            yield poly[0]


def inside(lon, lat, ring):
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def grid_cells(geojson, size):
    """(nx, ny, indexes) of the grid points in India, plus one ring around it
    so the colours can be blended right up to the border."""
    shapes = [(r, min(p[0] for p in r), max(p[0] for p in r), min(p[1] for p in r), max(p[1] for p in r))
              for r in rings(geojson)]
    nx, ny = round((LON[1] - LON[0]) / size) + 1, round((LAT[1] - LAT[0]) / size) + 1

    def land(i, j):
        lon, lat = LON[0] + i * size, LAT[0] + j * size
        return any(w <= lon <= e and s <= lat <= n and inside(lon, lat, r) for r, w, e, s, n in shapes)
    core = {(i, j) for j in range(ny) for i in range(nx) if land(i, j)}
    # small shapes can fall between points: keep the grid square around each
    for _, w, e, s, n in shapes:
        i, j = math.floor(((w + e) / 2 - LON[0]) / size), math.floor(((s + n) / 2 - LAT[0]) / size)
        core |= {(i, j), (i + 1, j), (i, j + 1), (i + 1, j + 1)}
    around = {(i + a, j + b) for i, j in core for a in (-1, 0, 1) for b in (-1, 0, 1)}
    return nx, ny, sorted(j * nx + i for i, j in around if 0 <= i < nx and 0 <= j < ny)


def step_means(times, hourly, at):
    """Mean of the STEP hourly values up to each step in `at`; None if none exist.
    times: ISO hours, local, as Open-Meteo gives them."""
    by = dict(zip(times, hourly))
    out = []
    for t in at:
        v = [by.get((t - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M")) for h in range(STEP)]
        v = [x for x in v if x is not None]
        out.append(fmean(v) if v else None)
    return out


def wind_parts(speed, direction):
    """Eastward and northward wind from speed and the direction it comes FROM."""
    pairs = [(None, None) if s is None or d is None else
             (-s * math.sin(math.radians(d)), -s * math.cos(math.radians(d))) for s, d in zip(speed, direction)]
    return [p[0] for p in pairs], [p[1] for p in pairs]


def station_steps(hours, at, now):
    """hours: [(hour end, value)]. Steps in the future, or without data, are None."""
    out = []
    for t in at:
        v = [x for end, x in hours if t - timedelta(hours=STEP) < end <= t and x is not None and 0 < x <= PM25_MAX]
        out.append(round(fmean(v)) if v and t <= now else None)
    return out


def city_of(name):
    """'Lalbagh, Lucknow - CPCB' -> 'Lucknow'"""
    if " - " not in name or "," not in name:
        return None
    return name.rsplit(" - ", 1)[0].rsplit(",", 1)[1].strip()


def state_of(lat, lon, geojson):
    """The state a point falls in, or None."""
    for f in geojson["features"]:
        g = f["geometry"]
        for poly in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]):
            if inside(lon, lat, poly[0]):
                return f["properties"]["name"]
    return None


def tomorrow_steps(at, now):
    """Indices of the 3-hour steps that make up tomorrow (IST), if all are there."""
    day = now.astimezone(IST).date() + timedelta(days=1)
    start = datetime.combine(day, datetime.min.time(), IST)
    ks = [k for k, t in enumerate(at) if start < t <= start + timedelta(days=1)]
    return ks if len(ks) == 24 // STEP else None


def tomorrow_weather(wx, ks, lat, lon):
    """Tomorrow's mean lid (m) and total rain (mm) at a place, or None if any step is missing."""
    if not ks or "rain" not in wx:
        return None
    lids = [value_at(wx, wx["lid"][k], lat, lon) for k in ks]
    rain = [value_at(wx, wx["rain"][k], lat, lon) for k in ks]
    if any(v is None for v in lids + rain):
        return None
    return fmean(lids), sum(rain)


def alert_calls(stations, wx, at, now):
    """Tomorrow's call in each tested city, as the test scored it: today is the mean
    of the city's monitors' 24-hour means (at least 2 monitors)."""
    past = [k for k, t in enumerate(at) if now - timedelta(hours=24) < t <= now]
    ks = tomorrow_steps(at, now)
    day = (now.astimezone(IST).date() + timedelta(days=1)).isoformat()
    rows = []
    for city in ALERT_CITIES:
        series = [[s["v"][k] for k in past] for s in stations if city_of(s["name"]) == city]
        means = [fmean([v for v in r if v is not None]) for r in series if sum(v is not None for v in r) * 2 >= len(past)]
        today = fmean(means) if len(means) >= 2 else None
        weather = tomorrow_weather(wx, ks, *CITIES[city])
        call = "" if today is None or weather is None else int(
            today > ALERT_T and weather[0] < ALERT_H and weather[1] < ALERT_RAIN)
        rows.append({"for_date": day, "city": city, "called_at": now.isoformat(),
                     "today_pm25": "" if today is None else round(today, 1), "monitors": len(means),
                     "lid_m": "" if weather is None else round(weather[0]),
                     "rain_mm": "" if weather is None else round(weather[1], 1), "alert": call})
    return rows


def save_alert_calls(folder, rows):
    """Merged by (for_date, city): the last call made before the day replaces earlier ones."""
    n = _merge_csv(folder / "india_alerts.csv", ALERT_FIELDS, lambda r: (r["for_date"], r["city"]), rows)
    print(f"  india_alerts.csv: {n:,} calls")


def value_at(grid, series, lat, lon):
    """Blend of the four grid points around a place (series: one step's values)."""
    x, y = (lon - LON[0]) / grid["size"], (lat - LAT[0]) / grid["size"]
    i, j = math.floor(x), math.floor(y)
    where = {c: k for k, c in enumerate(grid["cells"])}
    total = weight = 0
    for a, b, w in ((0, 0, (1 - x + i) * (1 - y + j)), (1, 0, (x - i) * (1 - y + j)),
                    (0, 1, (1 - x + i) * (y - j)), (1, 1, (x - i) * (y - j))):
        k = where.get((j + b) * grid["nx"] + i + a)
        if k is not None and series[k] is not None:
            total, weight = total + w * series[k], weight + w
    return total / weight if weight else None


def city_table(stations, grid, pm, at, now):
    """Last 24 hours, each city's median station against the model, over the
    steps where the city has readings. A station needs half the steps."""
    past = [k for k, t in enumerate(at) if now - timedelta(hours=24) < t <= now]
    out = []
    for city, (lat, lon) in CITIES.items():
        rows = [[s["v"][k] for k in past] for s in stations if city_of(s["name"]) == city]
        means = [fmean([v for v in r if v is not None]) for r in rows if sum(v is not None for v in r) * 2 >= len(past)]
        seen = [k for n, k in enumerate(past) if any(r[n] is not None for r in rows)]
        model = [m for k in seen if (m := value_at(grid, pm[k], lat, lon)) is not None]
        if means and model:
            out.append({"city": city, "lat": lat, "lon": lon, "stations": len(means),
                        "monitors": round(median(means)), "model": round(fmean(model))})
    return out


def comparison_rows(stations, grid, pm25, at, model_run):
    """One row per monitor per step it has a reading for: its 3-hour mean
    against the model's at the same place. step_end is the window's IST end."""
    run = datetime.fromisoformat(model_run).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    rows = []
    for k, t in enumerate(at):
        for s in stations:
            if s["v"][k] is None:
                continue
            model = value_at(grid, pm25[k], s["lat"], s["lon"])
            rows.append({"step_end": t.strftime("%Y-%m-%dT%H:%M"), "location_id": str(s["id"]), "monitor_pm25": s["v"][k],
                         "model_pm25": "" if model is None else round(model, 1), "model_run": run})
    return rows


def _merge_csv(path, fields, key, new):
    """Rows keyed by key(row); new ones replace old ones with the same key."""
    old = {}
    if path.exists():
        with open(path, newline="") as f:
            old = {key(r): r for r in csv.DictReader(f)}
    old.update({key(r): r for r in new})
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(old[k] for k in sorted(old))
    return len(old)


def save_comparison(folder, rows, stations):
    """A file per IST day, merged by (step_end, location_id), so readings
    OpenAQ fills in late are kept and a newer run's row replaces an older one.
    Station details go once into stations.csv."""
    folder = folder / "model_vs_monitors"
    by_day = defaultdict(list)
    for row in rows:
        by_day[row["step_end"][:10]].append(row)
    for day, new in sorted(by_day.items()):
        n = _merge_csv(folder / f"{day}.csv", COMPARE_FIELDS, lambda r: (r["step_end"], r["location_id"]), new)
        print(f"  {folder.name}/{day}.csv: {n:,} station-steps")
    _merge_csv(folder / "stations.csv", STATION_FIELDS, lambda r: int(r["location_id"]),
               [{"location_id": str(s["id"]), "station": s["name"], "city": city_of(s["name"]) or "",
                 "lat": s["lat"], "lon": s["lon"]} for s in stations])


# ---------- network ----------

def fetch_grid(url, size, cells, nx, variables, deadline):
    """[hourly dict per cell]. Past the deadline it gives up (and the last
    grids are kept), so a slow Open-Meteo can't run the job out of time."""
    out, start = [], time.monotonic()
    for n in range(0, len(cells), BATCH):
        part = cells[n:n + BATCH]
        params = {"latitude": ",".join(str(LAT[0] + (c // nx) * size) for c in part),
                  "longitude": ",".join(str(LON[0] + (c % nx) * size) for c in part),
                  "hourly": ",".join(variables), "past_days": 3, "forecast_days": 4, "timezone": "Asia/Kolkata"}

        def ask():
            r = requests.get(url, params=params, timeout=60)
            if r.status_code == 429:              # the minute's allowance is used up
                time.sleep(LIMIT_WAIT)
                r = requests.get(url, params=params, timeout=60)
            r.raise_for_status()
            return r.json()
        if time.monotonic() > deadline:
            raise requests.Timeout(f"grid fetch out of time after {len(out)} of {len(cells)} points")
        got = with_retries(ask, deadline)
        out += [g["hourly"] for g in (got if isinstance(got, list) else [got])]
        time.sleep(BATCH_WAIT)
    print(f"    {len(cells)} points in {time.monotonic() - start:.0f} s", flush=True)
    return out


def fetch_model(now):
    """Both grids at 3-hour steps, over a longer window than one map needs, so
    later runs can cut their own window from it."""
    shapes = json.loads(STATES.read_text())
    deadline = time.monotonic() + GRID_BUDGET_SECONDS
    first = steps(now)[0]
    at = [first + timedelta(hours=h) for h in range(0, BACK + AHEAD + 24, STEP)]

    def whole(rows, places=None):             # one list per step, rounded
        return [[None if r[k] is None else round(r[k], places) for r in rows] for k in range(len(at))]
    nx, ny, cells = grid_cells(shapes, PM_GRID)
    print(f"  model grid: {len(cells)} points", flush=True)
    raw = fetch_grid(CAMS, PM_GRID, cells, nx, ["pm2_5"], deadline)
    pm = {"size": PM_GRID, "nx": nx, "ny": ny, "cells": cells,
          "pm25": whole([step_means(h["time"], h["pm2_5"], at) for h in raw])}
    nx, ny, cells = grid_cells(shapes, WX_GRID)
    time.sleep(LIMIT_WAIT)                    # a fresh minute's allowance for the second grid
    print(f"  weather grid: {len(cells)} points", flush=True)
    raw = fetch_grid(FORECAST, WX_GRID, cells, nx, ["wind_speed_10m", "wind_direction_10m", "boundary_layer_height", "precipitation"], deadline)
    uv = [wind_parts(h["wind_speed_10m"], h["wind_direction_10m"]) for h in raw]
    wx = {"size": WX_GRID, "nx": nx, "ny": ny, "cells": cells,
          "u": whole([step_means(h["time"], u, at) for h, (u, _) in zip(raw, uv)]),
          "v": whole([step_means(h["time"], v, at) for h, (_, v) in zip(raw, uv)]),
          "lid": whole([step_means(h["time"], h["boundary_layer_height"], at) for h in raw]),
          # mm in each 3-hour step: the hourly mean times the step's hours
          "rain": whole([[None if m is None else m * STEP for m in step_means(h["time"], h["precipitation"], at)]
                         for h in raw], 1)}
    return {"fetched": now.isoformat(), "times": [t.isoformat() for t in at], "pm": pm, "wx": wx}


def model_for(now, cache):
    """The cached grids if fresh enough; if a refresh fails, the old ones while
    they still reach today."""
    old = json.loads(cache.read_text()) if cache.exists() else None
    if old and now - datetime.fromisoformat(old["fetched"]) < timedelta(hours=MODEL_HOURS):
        return old
    try:
        return fetch_model(now)
    except requests.RequestException as err:
        if old and datetime.fromisoformat(old["times"][-1]) > now:
            code = err.response.status_code if err.response is not None else ""
            print(f"::warning::grid refresh failed ({type(err).__name__} {code}); keeping the last one")
            return old
        raise


# OpenAQ coordinates known to be wrong, by location id: (lat, lon, why).
FIXED_PLACES = {
    7292: (22.717, 75.869, "Chhoti Gwaltoli is in central Indore, near the railway station; "
                           "OpenAQ puts it about 48 km south-west (22.431, 75.521)"),
}


def place_of(loc):
    """(lat, lon) for an OpenAQ location, corrected where FIXED_PLACES says so."""
    if loc["id"] in FIXED_PLACES:
        return FIXED_PLACES[loc["id"]][:2]
    return round(loc["coordinates"]["latitude"], 3), round(loc["coordinates"]["longitude"], 3)


def fetch_stations(key, now, at):
    found = with_retries(lambda: _get("/locations", key, {"iso": "IN", "parameters_id": 2, "limit": 1000}))
    recent = (now - timedelta(hours=BACK)).strftime("%Y-%m-%dT%H:%M:%SZ")
    live = [(loc, s["id"]) for loc in found for s in loc["sensors"]
            if loc["isMonitor"] and s["parameter"]["name"] == "pm25" and loc["provider"]["name"] in ("CPCB", "caaqm")
            and loc["datetimeLast"] and loc["datetimeLast"]["utc"] >= recent]
    print(f"  {len(live)} monitors", flush=True)
    params = {"datetime_from": (at[0] - timedelta(hours=STEP)).astimezone(timezone.utc).isoformat(),
              "datetime_to": now.isoformat(), "limit": 200}
    deadline = time.monotonic() + FETCH_BUDGET_SECONDS

    def one(item):
        loc, sensor = item
        if time.monotonic() > deadline:
            return None
        try:
            got = with_retries(lambda: _get(f"/sensors/{sensor}/hours", key, params), deadline)
        except requests.RequestException as err:
            if err.response is not None and err.response.status_code in (401, 403):
                raise
            return None
        hours = [(datetime.fromisoformat(r["period"]["datetimeTo"]["local"]), r["value"]) for r in got]
        v = station_steps(hours, at, now)
        if all(x is None for x in v):
            return {}
        lat, lon = place_of(loc)
        return {"id": loc["id"], "name": loc["name"], "lat": lat, "lon": lon, "v": v}
    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = list(pool.map(one, live))
    failed = sum(r is None for r in rows)
    if failed > len(rows) / 2:
        raise SystemExit(f"OpenAQ failed for {failed} of {len(rows)} monitors; keeping the last map")
    if failed:
        print(f"::warning::OpenAQ failed for {failed} of {len(rows)} monitors, left off the map")
    return [r for r in rows if r]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "map")
    parser.add_argument("--log", type=Path, help="also save the monitor-vs-model rows here (e.g. data/live)")
    args = parser.parse_args()
    load_env()
    args.out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    cache = args.out / "model.json"
    model = model_for(now, cache)
    cache.write_text(json.dumps(model, separators=(",", ":")))

    at = [t for t in steps(now) if t.isoformat() in model["times"]]
    pick = [model["times"].index(t.isoformat()) for t in at]
    pm, wx = model["pm"], model["wx"]
    stations = fetch_stations(os.environ["OPENAQ_API_KEY"], now, at)
    shapes = json.loads(STATES.read_text())
    for s in stations:
        s["state"] = state_of(s["lat"], s["lon"], shapes)
    pm25 = [pm["pm25"][k] for k in pick]
    data = {
        "generated": now.isoformat(), "model_fetched": model["fetched"], "times": [t.isoformat() for t in at],
        "origin": [LON[0], LAT[0]],
        "pm": {**{k: pm[k] for k in ("size", "nx", "ny", "cells")}, "pm25": pm25},
        "wx": {**{k: wx[k] for k in ("size", "nx", "ny", "cells")},
               **{v: [wx[v][k] for k in pick] for v in ("u", "v", "lid", "rain") if v in wx}},
        "stations": stations, "cities": city_table(stations, pm, pm25, at, now),
    }
    if args.log:
        save_comparison(args.log, comparison_rows(stations, pm, pm25, at, model["fetched"]), stations)
        sub = {**{k: wx[k] for k in ("size", "nx", "ny", "cells")},
               **{v: [wx[v][k] for k in pick] for v in ("lid", "rain") if v in wx}}
        save_alert_calls(args.log, alert_calls(stations, sub, at, now))
    path = args.out / "india_map.json"
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    print(f"Wrote {path} ({path.stat().st_size / 1e6:.2f} MB): {len(at)} steps, {len(stations)} monitors, {len(data['cities'])} cities")


if __name__ == "__main__":
    main()
