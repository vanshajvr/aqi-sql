"""
fetch_india.py

Daily PM2.5 and weather for the 19 cities of the India winter comparison
(analysis_plans/india_winter_preregistration.md), cleaned by the plan's rules.

Writes, all committed:
  data/seed/india_cities.csv        city, group, coordinates
  data/seed/india_stations.csv      site, city, names, and whether a cleaning
                                    rule dropped it (with the reason)
  data/seed/india_pm25_daily.csv    one row per station per day: pm25, source
  data/seed/india_weather_daily.csv mixing height, wind and rain per city

Periods: OpenAQ 1 March 2025 - 30 September 2026, and Kaggle for winter
2019-20. END is deliberate: winter 2026-27 is the plan's confirmation test, so
nothing from it is downloaded until it's over.

Run india_coverage.py first (it finds the sensors and counts their hours).
Needs OPENAQ_API_KEY and the full Kaggle files in data/raw/kaggle_india/.
    python3 fetch_india.py            # ~5 min; raw values cached in data/raw/
"""
import os
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

from india_coverage import CITIES, DAYS, KAGGLE, RAW, ROOT, SENSORS, ask, to_hours
from record_live import load_env

SEED = ROOT / "data" / "seed"
RAW_VALUES = RAW / "india_openaq_values.csv"
START, END = "2025-03-01", "2026-09-30"
WINTER = ("2025-11-01", "2026-02-28")
OLD_WINTER = ("2019-11-01", "2020-02-29")
MIN_HOURS = 16
PM25_MAX = 999
STUCK_DAYS = 3
PANEL_SHARE = 0.75
ODD_FACTOR = 3
GROUPS = {
    "Delhi": ["Delhi"],
    "Plain": ["Chandigarh", "Agra", "Kanpur", "Lucknow", "Varanasi", "Patna"],
    "Rest": ["Jaipur", "Ahmedabad", "Bhopal", "Nagpur", "Mumbai", "Pune", "Hyderabad", "Bengaluru",
             "Chennai", "Thiruvananthapuram"],
    "East": ["Kolkata", "Guwahati"],
}
GROUP_OF = {city: g for g, cities in GROUPS.items() for city in cities}


# ---------- the plan's cleaning rules (tested) ----------

def drop_bad_values(df):
    return df[(df.pm25 > 0) & (df.pm25 <= PM25_MAX)]


def drop_stuck(df):
    """Drops runs of STUCK_DAYS or more consecutive days with one value (1 dp)."""
    df = df.sort_values(["site_id", "date"]).copy()
    day = pd.to_datetime(df.date)
    new_run = ((df.site_id != df.site_id.shift()) | (df.pm25.round(1) != df.pm25.round(1).shift())
               | (day.diff() != pd.Timedelta(days=1)))
    length = df.groupby(new_run.cumsum()).pm25.transform("size")
    return df[length < STUCK_DAYS]


def panel(df, winter):
    """Sites with a value on >= PANEL_SHARE of the winter days their city has any."""
    w = df[df.date.between(*winter)]
    city_days = w.groupby("city").date.nunique()
    n = w.groupby(["city", "site_id"]).size().reset_index(name="n")
    return n[n.n >= PANEL_SHARE * n.city.map(city_days)][["city", "site_id"]]


def odd_stations(df, winter):
    """Panel sites whose winter median is > ODD_FACTOR times, or < 1/ODD_FACTOR
    of, the median of their city's other panel sites (cities with >= 3)."""
    w = df[df.date.between(*winter)].merge(panel(df, winter), on=["city", "site_id"])
    medians = w.groupby(["city", "site_id"]).pm25.median().reset_index()
    out = {}
    for _, g in medians.groupby("city"):
        if len(g) < 3:
            continue
        for _, r in g.iterrows():
            others = g[g.site_id != r.site_id].pm25.median()
            if r.pm25 > ODD_FACTOR * others or r.pm25 < others / ODD_FACTOR:
                out[r.site_id] = f"winter median {r.pm25:.0f}, city's other stations {others:.0f}"
    return out


# ---------- network and files ----------

def fetch_values(key):
    if RAW_VALUES.exists():
        return pd.read_csv(RAW_VALUES)
    sensors = pd.read_csv(SENSORS)
    sensors = sensors[sensors.city.isin(GROUP_OF)].sensor_id

    def one(sensor):
        got = ask(f"/sensors/{sensor}/days", key, {"date_from": START, "date_to": END, "limit": 1000})
        return [(sensor, r["period"]["datetimeFrom"]["local"][:10], r["value"]) for r in got]

    with ThreadPoolExecutor(max_workers=5) as pool:
        rows = [r for got in pool.map(one, sensors) for r in got]
    df = pd.DataFrame(rows, columns=["sensor_id", "date", "pm25"])
    df = df[df.date.between(START, END)]
    df.to_csv(RAW_VALUES, index=False)
    return df


def openaq_daily(key):
    hours = pd.read_csv(DAYS)
    hours["hours"] = to_hours(hours)
    df = fetch_values(key).merge(hours, on=["sensor_id", "date"]).merge(pd.read_csv(SENSORS), on="sensor_id")
    df = df[(df.hours >= MIN_HOURS) & df.pm25.notna()]
    # two sensors for one monitor: the day with more hours wins
    df = df.sort_values(["hours", "sensor_id"], ascending=[False, True]).drop_duplicates(["city", "site", "date"])
    df["site_id"] = df.city.str[:4].str.upper() + "-" + df.site.astype(str).str.zfill(2)
    names = df.sort_values("date").groupby("site_id").name.last()
    return df[["site_id", "city", "date", "pm25"]].assign(source="OpenAQ"), names


def kaggle_winter():
    st = pd.read_csv(KAGGLE / "stations.csv")
    df = pd.read_csv(KAGGLE / "station_day.csv", usecols=["StationId", "Date", "PM2.5"]).dropna()
    df = df[df.Date.between(*OLD_WINTER)].merge(st[["StationId", "StationName", "City"]], on="StationId")
    df["City"] = df.City.replace({alias: city for city, c in CITIES.items() for alias in c[3]})
    df = df[df.City.isin(GROUP_OF)]
    df = df.rename(columns={"StationId": "site_id", "Date": "date", "PM2.5": "pm25", "City": "city"})
    return df[["site_id", "city", "date", "pm25"]].assign(source="Kaggle"), df.groupby("site_id").StationName.first()


def fetch_weather():
    rows = []
    for city in GROUP_OF:
        for start, end in ((START, END), OLD_WINTER):
            for attempt in range(4):
                r = requests.get("https://archive-api.open-meteo.com/v1/archive", timeout=90, params={
                    "latitude": CITIES[city][1], "longitude": CITIES[city][2], "start_date": start, "end_date": end,
                    "timezone": "Asia/Kolkata", "daily": "precipitation_sum,wind_speed_10m_mean",
                    "hourly": "boundary_layer_height"})
                if r.ok:
                    break
                time.sleep(30 * (attempt + 1))
            r.raise_for_status()
            data = r.json()
            h = pd.DataFrame(data["hourly"])
            g = h.groupby(h.time.str[:10]).boundary_layer_height.agg(["mean", "count"])
            d = pd.DataFrame(data["daily"]).set_index("time")
            rows.append(pd.DataFrame({"city": city, "date": d.index,
                                      "mixing_height_mean_m": g["mean"].where(g["count"] >= 18).round().reindex(d.index).values,
                                      "wind_speed_kmh": d.wind_speed_10m_mean.values,
                                      "rain_mm": d.precipitation_sum.values}))
            time.sleep(2)
    return pd.concat(rows)


def main():
    load_env()
    new, new_names = openaq_daily(os.environ["OPENAQ_API_KEY"])
    old, old_names = kaggle_winter()
    raw = pd.concat([new, old])
    clean = drop_stuck(drop_bad_values(raw))
    odd = {**odd_stations(clean[clean.source == "OpenAQ"], WINTER),
           **odd_stations(clean[clean.source == "Kaggle"], OLD_WINTER)}
    names = pd.concat([new_names, old_names])
    stations = clean[["site_id", "city", "source"]].drop_duplicates().sort_values("site_id")
    stations["station_name"] = stations.site_id.map(names)
    stations["dropped_because"] = stations.site_id.map(odd)
    print(f"{len(raw):,} station-days; {len(raw) - len(clean):,} removed as bad or stuck; {len(odd)} stations dropped")
    for sid, why in odd.items():
        print(f"  {sid} {names[sid]}: {why}")

    SEED.mkdir(exist_ok=True)
    pd.DataFrame([{"city": c, "city_group": g, "latitude": CITIES[c][1], "longitude": CITIES[c][2]}
                  for c, g in GROUP_OF.items()]).to_csv(SEED / "india_cities.csv", index=False)
    stations.to_csv(SEED / "india_stations.csv", index=False)
    clean[~clean.site_id.isin(odd)].assign(pm25=lambda d: d.pm25.round(2))[["site_id", "date", "pm25", "source"]] \
        .sort_values(["site_id", "date"]).to_csv(SEED / "india_pm25_daily.csv", index=False)
    fetch_weather().to_csv(SEED / "india_weather_daily.csv", index=False)


if __name__ == "__main__":
    main()
