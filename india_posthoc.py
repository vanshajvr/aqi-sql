"""
india_posthoc.py

POST HOC checks on the India winter test, written after its result was seen
(see the amendment in analysis_plans/india_winter_preregistration.md). They
can't change its verdict. They ask whether the plain cities' low 2025-26
readings can be taken at face value:

  1. same stations, winter 2021-22 vs 2025-26 (OpenAQ, days with >= 16 hours,
     stations with >= 40 such days in both winters)
  2. the CAMS atmospheric model (via Open-Meteo), which doesn't come from these
     monitors, on the same winter days

Run after fetch_india.py (needs OPENAQ_API_KEY; ~4 min, cached in data/raw/):
    python3 india_posthoc.py
Writes results/india_posthoc_stations.csv and results/india_posthoc_cams.csv.
"""
import os
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

from fetch_india import GROUP_OF, MIN_HOURS, PM25_MAX, RAW_VALUES, WINTER, drop_stuck
from india_coverage import CITIES, DAYS, RAW, ROOT, SENSORS, ask, to_hours
from record_live import load_env

OLD = ("2021-11-01", "2022-02-28")
OLD_VALUES = RAW / "india_openaq_values_2021.csv"
MIN_DAYS = 40


def old_values(key):
    if OLD_VALUES.exists():
        return pd.read_csv(OLD_VALUES)
    sensors = pd.read_csv(SENSORS)
    sensors = sensors[sensors.city.isin(GROUP_OF)].sensor_id

    def one(s):
        got = ask(f"/sensors/{s}/days", key, {"date_from": OLD[0], "date_to": OLD[1], "limit": 1000})
        return [(s, r["period"]["datetimeFrom"]["local"][:10], r["value"]) for r in got]
    with ThreadPoolExecutor(max_workers=5) as pool:
        df = pd.DataFrame([r for g in pool.map(one, sensors) for r in g], columns=["sensor_id", "date", "pm25"])
    df.to_csv(OLD_VALUES, index=False)
    return df


def station_winter(values, winter, hours, sensors):
    df = values[values.date.between(*winter)].merge(hours, on=["sensor_id", "date"]).merge(sensors, on="sensor_id")
    df = df[(df.hours >= MIN_HOURS) & (df.pm25 > 0) & (df.pm25 <= PM25_MAX)]
    df = df.sort_values("hours", ascending=False).drop_duplicates(["city", "site", "date"])
    df["site_id"] = df.city + df.site.astype(str)
    g = drop_stuck(df).groupby(["city", "site"]).pm25.agg(["mean", "size"])
    return g[g["size"] >= MIN_DAYS]["mean"]


def main():
    load_env()
    sensors = pd.read_csv(SENSORS)
    hours = pd.read_csv(DAYS)
    hours["hours"] = to_hours(hours)
    pair = pd.DataFrame({"pm25_2021_22": station_winter(old_values(os.environ["OPENAQ_API_KEY"]), OLD, hours, sensors),
                         "pm25_2025_26": station_winter(pd.read_csv(RAW_VALUES), WINTER, hours, sensors)}).dropna().reset_index()
    names = sensors.drop_duplicates(["city", "site"], keep="last").set_index(["city", "site"]).name
    pair["station"] = [names[(c, s)] for c, s in zip(pair.city, pair.site)]
    pair["run_by"] = pair.station.str.rsplit(" - ", n=1).str[-1]
    pair["city_group"] = pair.city.map(GROUP_OF)
    pair["pct_change"] = 100 * (pair.pm25_2025_26 / pair.pm25_2021_22 - 1)
    out = pair[["city_group", "city", "station", "run_by", "pm25_2021_22", "pm25_2025_26", "pct_change"]].round(1)
    out.to_csv(ROOT / "results" / "india_posthoc_stations.csv", index=False)
    print(out[out.city_group == "Plain"].to_string(index=False))
    print(pair.groupby(["city_group", "city"]).agg(stations=("site", "size"), before=("pm25_2021_22", "mean"),
                                                   after=("pm25_2025_26", "mean"), median_change=("pct_change", "median")).round(0))
    print(pair.assign(cpcb=pair.run_by == "CPCB").groupby(["city_group", "cpcb"])["pct_change"].agg(["median", "size"]).round(0))

    obs = pd.read_csv(ROOT / "results" / "india_winter_cities.csv").set_index("city")
    values = pd.read_csv(RAW_VALUES)
    days = values[values.date.between(*WINTER)].date.unique()
    cams = {}
    for city in GROUP_OF:
        r = requests.get("https://air-quality-api.open-meteo.com/v1/air-quality", timeout=90, params={
            "latitude": CITIES[city][1], "longitude": CITIES[city][2], "hourly": "pm2_5",
            "start_date": WINTER[0], "end_date": WINTER[1], "timezone": "Asia/Kolkata"})
        r.raise_for_status()
        h = pd.DataFrame(r.json()["hourly"])
        cams[city] = h.groupby(h.time.str[:10]).pm2_5.mean().loc[lambda s: s.index.isin(days)].mean()
        time.sleep(1)
    t = pd.DataFrame({"city_group": pd.Series(GROUP_OF), "cams_pm25": pd.Series(cams)})
    t["cams_vs_delhi"] = t.cams_pm25 / t.cams_pm25["Delhi"]
    t["monitors_vs_delhi"] = obs.vs_delhi
    t = t.round(2).rename_axis("city").reset_index()
    t.to_csv(ROOT / "results" / "india_posthoc_cams.csv", index=False)
    print(t.to_string(index=False))
    med = t.groupby("city_group").cams_pm25.median()
    print(f"CAMS: reach {med['Plain'] / med['Delhi']:.2f}, divide {med['Plain'] / med['Rest']:.2f}")


if __name__ == "__main__":
    main()
