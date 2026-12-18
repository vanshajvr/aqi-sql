"""
ring_coverage.py

Coverage check for the "place or people?" plan
(analysis_plans/place_or_people_preregistration.md): which cities have enough
monitors in the towns around them, and which have lockdown-era data. Like
india_coverage.py it looks only at how much data exists. OpenAQ's daily endpoint
sends values with the counts; only the hour counts are kept, and no value is
stored, printed or used.

A city's ring is every CPCB PM2.5 station between RING_KM[0] and RING_KM[1] from
its centre, minus those within RING_KM[0] of another study city. A ring-day
needs MIN_RING stations from MIN_TOWNS towns. Panels follow the India plan:
stations present on 75% of the days their ring has any data.

Usage (OPENAQ_API_KEY in .env; resumable):
    python3 ring_coverage.py            # fetch what's missing, then report
    python3 ring_coverage.py --report   # report only
Writes results/ring_coverage.csv (city x winter x ring radius) and
results/lockdown_coverage.csv.
"""
import csv
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from api import latest
from fetch_india import GROUP_OF, PANEL_SHARE
from india_coverage import CITIES, KAGGLE, MIN_HOURS, RAW, ROOT, ask, group_sites, km, to_hours
from india_coverage import station_days as city_station_days
from record_live import load_env

SENSORS = RAW / "ring_sensors.csv"
DAYS = RAW / "ring_days.csv"
OUT = ROOT / "results" / "ring_coverage.csv"
LOCKDOWN_OUT = ROOT / "results" / "lockdown_coverage.csv"
RING_KM = (40, 250)
RADII = (150, 250, 350)                    # the plan's radius and its two sensitivity runs
MIN_RING, MIN_TOWNS, MIN_CITY, MIN_CITIES = 3, 2, 2, 15
MIN_SHARE = 0.60                           # of common days, or the city is dropped
POLLUTANTS = ("pm25", "pm10", "no2", "so2", "co")
FROM = "2025-11-01"
WINTERS = {"2025-26": ("2025-11-01", "2026-02-28"), "2026-27": ("2026-11-01", "2027-02-28")}
LOCKDOWN = ("03-25", "05-31")
REQUESTS_PER_MINUTE = 35                   # the live site shares this key's limit of 60
STUDY = {c: CITIES[c][1:3] for c in GROUP_OF}


def town_of(name):
    """'Anand Kala Kshetram, Rajamahendravaram - APPCB' -> 'rajamahendravaram'."""
    place = name.rsplit(" - ", 1)[0]
    return place.rsplit(",", 1)[-1].strip().lower()


def ring_members(sites, city, outer, inner=RING_KM[0], study=STUDY):
    """Sites inner..outer km from the city and not within inner km of another study city."""
    return [s for s in sites
            if inner <= km(study[city], s["at"]) <= outer
            and all(km(at, s["at"]) >= inner for other, at in study.items() if other != city)]


def panel_days(days):
    """days: site, town, date. Keeps sites present on PANEL_SHARE of the days any site reports."""
    if days.empty:
        return days
    n = days.groupby("site").date.nunique()
    return days[days.site.isin(n[n >= PANEL_SHARE * days.date.nunique()].index)]


def good_ring_days(days):
    """Dates with MIN_RING panel stations from MIN_TOWNS towns."""
    if days.empty:
        return set()
    g = days.groupby("date").agg(sites=("site", "nunique"), towns=("town", "nunique"))
    return set(g[(g.sites >= MIN_RING) & (g.towns >= MIN_TOWNS)].index)


def find_sensors(key):
    found, page = [], 1
    while True:
        got = ask("/locations", key, {"iso": "IN", "limit": 1000, "page": page})
        found += got
        if len(got) < 1000:
            break
        page += 1
    keep = [{"id": l["id"], "name": l["name"], "at": (l["coordinates"]["latitude"], l["coordinates"]["longitude"]),
             "sensors": [(s["parameter"]["name"], s["id"]) for s in l["sensors"] if s["parameter"]["name"] in POLLUTANTS]}
            for l in found
            if l["provider"]["name"] in ("CPCB", "caaqm") and l["datetimeLast"] and l["datetimeLast"]["utc"] >= FROM]
    site = group_sites(keep)
    near = [l for l in keep if any(km(at, l["at"]) <= max(RADII) for at in STUDY.values())]
    rows = [{"site": site[l["id"]], "name": l["name"], "town": town_of(l["name"]), "lat": l["at"][0], "lon": l["at"][1],
             "pollutant": p, "sensor_id": s} for l in near for p, s in l["sensors"]]
    print(f"{len(found)} Indian locations, {len(keep)} official and live since {FROM}, {len(near)} near a study city")
    pd.DataFrame(rows).to_csv(SENSORS, index=False)


def fetch(key):
    if not SENSORS.exists():
        find_sensors(key)
    sensors = pd.read_csv(SENSORS)
    sensors = sensors.sort_values("pollutant", key=lambda p: p.map(POLLUTANTS.index))     # PM2.5 first
    done = set(pd.read_csv(DAYS).sensor_id) if DAYS.exists() else set()
    todo = [s for s in sensors.sensor_id if s not in done]
    print(f"{len(sensors)} sensors, {len(todo)} to fetch", flush=True)

    def one(sensor):
        got = ask(f"/sensors/{sensor}/days", key, {"date_from": FROM, "limit": 1000})
        return [(sensor, r["period"]["datetimeFrom"]["local"][:10], r["coverage"]["observedCount"])
                for r in got] or [(sensor, "", 0)]

    new = not DAYS.exists()
    with open(DAYS, "a", newline="") as f, ThreadPoolExecutor(max_workers=5) as pool:
        w = csv.writer(f)
        if new:
            w.writerow(["sensor_id", "date", "hours"])
        for i, rows in enumerate(pool.map(one, todo), 1):
            w.writerows(rows)
            f.flush()
            if i % 100 == 0:
                print(f"  {i}/{len(todo)}", flush=True)


def ring_station_days(pollutant="pm25"):
    """site, town, at, date: ring stations' days with MIN_HOURS hours."""
    s = pd.read_csv(SENSORS)
    d = pd.read_csv(DAYS).dropna(subset=["date"])
    d["hours"] = to_hours(d)
    d = d[d.hours >= MIN_HOURS].merge(s[s.pollutant == pollutant], on="sensor_id")
    return d.drop_duplicates(["site", "date"])


def report():
    ring = ring_station_days()
    sites = [{"site": r.site, "at": (r.lat, r.lon)} for r in
             pd.read_csv(SENSORS).query("pollutant == 'pm25'").drop_duplicates("site").itertuples()]
    city = city_station_days()
    city = city[(city.source == "OpenAQ") & city.city.isin(STUDY)]
    out = []
    for winter, (a, b) in WINTERS.items():
        b = min(b, city.date.max(), ring.date.max())
        cw = city[city.date.between(a, b)]
        good_city = {}
        for c in STUDY:
            p = panel_days(cw[cw.city == c])
            n = p.groupby("date").site.nunique()
            good_city[c] = set(n[n >= MIN_CITY].index)
        tally = pd.Series([d for ds in good_city.values() for d in ds]).value_counts()
        common = set(tally[tally >= MIN_CITIES].index)
        for outer in RADII:
            for c in STUDY:
                members = {s["site"] for s in ring_members(sites, c, outer)}
                p = panel_days(ring[ring.date.between(a, b) & ring.site.isin(members)])
                both = good_ring_days(p) & good_city[c] & common
                out.append({"city": c, "group": GROUP_OF[c], "winter": winter, "to": b, "ring_km": f"{RING_KM[0]}-{outer}",
                            "common_days": len(common), "ring_stations": len(members), "panel_stations": p.site.nunique(),
                            "panel_towns": p.town.nunique(), "pct_common_days": round(100 * len(both) / max(len(common), 1)),
                            "kept": len(both) >= MIN_SHARE * len(common) > 0})
    out = pd.DataFrame(out)
    out.to_csv(OUT, index=False)
    return out


def lockdown_coverage():
    """Stations with a PM2.5 value on 75% of the lockdown dates in both 2019 and 2020."""
    st = pd.read_csv(KAGGLE / "stations.csv")
    kd = pd.read_csv(KAGGLE / "station_day.csv", usecols=["StationId", "Date", "PM2.5"]).dropna()
    kd = kd[["StationId", "Date"]].merge(st[["StationId", "City"]], on="StationId")      # the values go here
    kd["City"] = kd.City.replace({alias: c for c, v in CITIES.items() for alias in v[3]})
    n_days = len(pd.date_range(f"2020-{LOCKDOWN[0]}", f"2020-{LOCKDOWN[1]}"))
    share = {}
    for y in (2019, 2020):
        n = kd[kd.Date.between(f"{y}-{LOCKDOWN[0]}", f"{y}-{LOCKDOWN[1]}")].groupby(["City", "StationId"]).size()
        share[y] = n[n >= PANEL_SHARE * n_days]
    both = share[2019].index.intersection(share[2020].index).to_frame(index=False).groupby("City").size()
    out = pd.DataFrame({"city": list(STUDY)})
    out["stations_both_years"] = out.city.map(both).fillna(0).astype(int)
    out.to_csv(LOCKDOWN_OUT, index=False)
    return out


def main():
    load_env()
    latest._limiter.per_minute = REQUESTS_PER_MINUTE
    if "--report" not in sys.argv[1:]:
        fetch(os.environ["OPENAQ_API_KEY"])
    pd.set_option("display.width", 200)
    out = report()
    for (winter, ring), g in out.groupby(["winter", "ring_km"]):
        print(f"\n{winter} (to {g.to.iloc[0]}), ring {ring} km, {g.common_days.iloc[0]} common days, {g.kept.sum()} cities kept")
        print(g[["city", "ring_stations", "panel_stations", "panel_towns", "pct_common_days", "kept"]].to_string(index=False))
    print("\nLockdown\n" + lockdown_coverage().to_string(index=False))


if __name__ == "__main__":
    main()
