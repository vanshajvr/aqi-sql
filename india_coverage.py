"""
india_coverage.py

Coverage check for an India-wide comparison: which cities have enough PM2.5
data, and for which years. It looks only at how much data exists, never at the
values, so the analysis plan can still be written before any result is seen.

Sources, in the order the Delhi analysis uses them:
  Kaggle  to 30 June 2020   data/raw/kaggle_india/ (station_day.csv and
                            stations.csv from the full Kaggle download)
  OpenAQ  from 1 July 2020  hours reported per sensor per day, fetched here
                            and cached in data/raw/india_openaq_days.csv

A station-day counts when PM2.5 covers at least MIN_HOURS of the 24 (CPCB's
rule; Kaggle doesn't say, so any daily value counts). A city-day counts when at
least MIN_STATIONS stations have a station-day. Winter is November to February,
named by its first year. OpenAQ's older and newer entries for one monitor are
merged when they're within SAME_SITE_KM or share a name, unless two different
agencies run them.

Usage (from the repo root, OPENAQ_API_KEY in .env; ~15 min the first time, and
resumable):
    python3 india_coverage.py            # fetch what's missing, then report
    python3 india_coverage.py --report   # report only
Writes results/india_coverage.csv (city x winter).
"""
import csv
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

from api.latest import _get
from record_live import load_env

ROOT = Path(__file__).parent
RAW = ROOT / "data" / "raw"
KAGGLE = RAW / "kaggle_india"
DAYS = RAW / "india_openaq_days.csv"
SENSORS = RAW / "india_openaq_sensors.csv"
OUT = ROOT / "results" / "india_coverage.csv"
OPENAQ_FROM = "2020-07-01"
MIN_HOURS, MIN_STATIONS, SAME_SITE_KM = 16, 2, 1.0
RADIUS_M = 25000

# city: (region, latitude, longitude, names used in station names)
CITIES = {
    "Delhi": ("Northern plain", 28.63, 77.20, ["Delhi"]),
    "Amritsar": ("Northern plain", 31.63, 74.87, ["Amritsar"]),
    "Chandigarh": ("Northern plain", 30.74, 76.78, ["Chandigarh"]),
    "Agra": ("Northern plain", 27.18, 78.01, ["Agra"]),
    "Kanpur": ("Northern plain", 26.45, 80.33, ["Kanpur"]),
    "Lucknow": ("Northern plain", 26.85, 80.95, ["Lucknow"]),
    "Varanasi": ("Northern plain", 25.32, 82.99, ["Varanasi"]),
    "Patna": ("Northern plain", 25.60, 85.13, ["Patna"]),
    "Kolkata": ("Eastern", 22.57, 88.36, ["Kolkata", "Howrah"]),
    "Guwahati": ("Eastern", 26.14, 91.74, ["Guwahati"]),
    "Jaipur": ("Western / central", 26.91, 75.80, ["Jaipur"]),
    "Ahmedabad": ("Western / central", 23.03, 72.58, ["Ahmedabad"]),
    "Bhopal": ("Western / central", 23.26, 77.41, ["Bhopal"]),
    "Nagpur": ("Western / central", 21.15, 79.09, ["Nagpur"]),
    "Mumbai": ("Coast / south", 19.07, 72.88, ["Mumbai"]),
    "Pune": ("Coast / south", 18.52, 73.86, ["Pune"]),
    "Hyderabad": ("Coast / south", 17.39, 78.48, ["Hyderabad"]),
    "Visakhapatnam": ("Coast / south", 17.72, 83.30, ["Visakhapatnam"]),
    "Bengaluru": ("Coast / south", 12.97, 77.59, ["Bengaluru", "Bangalore"]),
    "Chennai": ("Coast / south", 13.08, 80.27, ["Chennai"]),
    "Thiruvananthapuram": ("Coast / south", 8.52, 76.94, ["Thiruvananthapuram"]),
}


def ask(path, key, params):
    """_get with retries; OpenAQ answers 408 or 5xx when it's busy."""
    for attempt in range(4):
        try:
            return _get(path, key, params)
        except requests.RequestException as err:
            code = err.response.status_code if err.response is not None else None
            if attempt == 3 or (code is not None and code not in (408, 429) and code < 500):
                raise
            time.sleep(15 * (attempt + 1))


def in_city(name, aliases):
    """'Lalbagh, Lucknow - CPCB' names its city; old entries ('Lalbagh') don't
    and are accepted on distance alone. 'X, Navi Mumbai - Y' isn't Mumbai."""
    if " - " not in name or "," not in name:
        return True
    city = name.rsplit(" - ", 1)[0].rsplit(",", 1)[1].strip().lower()
    return city in [a.lower() for a in aliases]


def km(a, b):
    return math.hypot((a[0] - b[0]) * 111, (a[1] - b[1]) * 111 * math.cos(math.radians(a[0])))


def group_sites(locations):
    """location id -> site number, merging entries for the same monitor."""
    site = {loc["id"]: i for i, loc in enumerate(locations)}
    for i, a in enumerate(locations):
        for b in locations[:i]:
            same_name = a["name"].split(",")[0].strip().lower() == b["name"].split(",")[0].strip().lower()
            ops = {loc["name"].rsplit(" - ", 1)[1].strip() for loc in (a, b) if " - " in loc["name"]}
            if len(ops) < 2 and (same_name or km(a["at"], b["at"]) <= SAME_SITE_KM):
                old, new = site[a["id"]], site[b["id"]]
                site = {k: new if v == old else v for k, v in site.items()}
    return site


def find_sensors(key):
    rows = []
    for city, (_, lat, lon, aliases) in CITIES.items():
        found = ask("/locations", key, {"coordinates": f"{lat},{lon}", "radius": RADIUS_M, "limit": 1000})
        keep = [{"id": l["id"], "name": l["name"], "at": (l["coordinates"]["latitude"], l["coordinates"]["longitude"]),
                 "sensors": [s["id"] for s in l["sensors"] if s["parameter"]["name"] == "pm25"]}
                for l in found
                if l["provider"]["name"] in ("CPCB", "caaqm") and in_city(l["name"], aliases)
                and l["datetimeLast"] and l["datetimeLast"]["utc"] >= OPENAQ_FROM]
        site = group_sites(keep)
        rows += [{"city": city, "site": site[l["id"]], "location_id": l["id"], "name": l["name"], "sensor_id": s}
                 for l in keep for s in l["sensors"]]
    pd.DataFrame(rows).to_csv(SENSORS, index=False)
    return rows


def fetch(key):
    sensors = pd.read_csv(SENSORS).to_dict("records") if SENSORS.exists() else find_sensors(key)
    done = set(pd.read_csv(DAYS).sensor_id) if DAYS.exists() else set()
    todo = [s["sensor_id"] for s in sensors if s["sensor_id"] not in done]
    print(f"{len(sensors)} PM2.5 sensors, {len(todo)} to fetch", flush=True)

    def one(sensor):
        rows, page = [], 1
        while True:
            got = ask(f"/sensors/{sensor}/days", key, {"date_from": OPENAQ_FROM, "limit": 1000, "page": page})
            rows += [(sensor, r["period"]["datetimeFrom"]["local"][:10], r["coverage"]["observedCount"]) for r in got]
            if len(got) < 1000:
                return sensor, rows or [(sensor, "", 0)]      # remember the empty ones too
            page += 1

    new = not DAYS.exists()
    with open(DAYS, "a", newline="") as f, ThreadPoolExecutor(max_workers=5) as pool:
        w = csv.writer(f)
        if new:
            w.writerow(["sensor_id", "date", "hours"])
        for i, (_, rows) in enumerate(pool.map(one, todo), 1):
            w.writerows(rows)
            f.flush()
            if i % 25 == 0:
                print(f"  {i}/{len(todo)}", flush=True)


def to_hours(days):
    """
    OpenAQ counts readings, not hours, and its 2020-22 feeds hold up to two an
    hour (counts up to 48). A sensor-month whose busiest day has more than 24
    is treated as half-hourly and its counts halved. A month that mixes both
    is undercounted, never overcounted.
    """
    month = days.date.str[:7]
    busiest = days.groupby([days.sensor_id, month]).hours.transform("max")
    return days.hours.where(busiest <= 24, days.hours / 2)


def station_days():
    """One row per city, site and day with usable PM2.5: city, site, date, source."""
    st = pd.read_csv(KAGGLE / "stations.csv")
    kd = pd.read_csv(KAGGLE / "station_day.csv", usecols=["StationId", "Date", "PM2.5"]).dropna()
    kd = kd.merge(st[["StationId", "City"]], on="StationId")
    kd["City"] = kd.City.replace({alias: city for city, c in CITIES.items() for alias in c[3]})
    kd = kd[kd.City.isin(CITIES) & (kd.Date < OPENAQ_FROM)]
    kaggle = pd.DataFrame({"city": kd.City, "site": "K" + kd.StationId, "date": kd.Date, "source": "Kaggle"})
    oq = pd.read_csv(DAYS)
    oq["hours"] = to_hours(oq)
    oq = oq.merge(pd.read_csv(SENSORS), on="sensor_id")
    oq = oq[(oq.hours >= MIN_HOURS) & (oq.date >= OPENAQ_FROM)]
    openaq = pd.DataFrame({"city": oq.city, "site": "O" + oq.site.astype(str), "date": oq.date, "source": "OpenAQ"})
    return pd.concat([kaggle, openaq]).drop_duplicates(["city", "site", "date"])


def coverage(days, last_date):
    """City x winter: share of days with >= MIN_STATIONS stations, and with any."""
    n = days.groupby(["city", "date"]).site.nunique()
    out = []
    for city in CITIES:
        c = n[city] if city in n.index.get_level_values(0) else pd.Series(dtype=int)
        for y in range(2015, 2027):
            span = [d.strftime("%Y-%m-%d") for d in pd.date_range(f"{y}-11-01", f"{y + 1}-03-01", inclusive="left")]
            span = [d for d in span if d <= last_date]
            if not span:
                continue
            got = c.reindex(span).fillna(0)
            out.append({"city": city, "region": CITIES[city][0], "winter": f"{y}-{(y + 1) % 100:02d}",
                        "days": len(span), "pct_days_enough": round(100 * (got >= MIN_STATIONS).mean()),
                        "pct_days_any": round(100 * (got >= 1).mean()),
                        "median_stations": int(got[got > 0].median()) if (got > 0).any() else 0})
    return pd.DataFrame(out)


def main():
    load_env()
    if "--report" not in sys.argv[1:]:
        fetch(os.environ["OPENAQ_API_KEY"])
    days = station_days()
    cov = coverage(days, days.date.max())
    cov.to_csv(OUT, index=False)
    pd.set_option("display.width", 200)
    for col in ("pct_days_enough", "pct_days_any", "median_stations"):
        print(f"\n{col}")
        print(cov.pivot(index="city", columns="winter", values=col).reindex(CITIES).to_string())


if __name__ == "__main__":
    main()
