"""
check_aqi.py

Compares our AQI (OpenAQ readings, aqi.py) with the one CPCB published for the
same station and hours. Two checks, each by its own plan:
  1  analysis_plans/aqi_check_preregistration.md    -> results/aqi_check.csv
  2  analysis_plans/aqi_check_2_preregistration.md  -> results/aqi_check_2.csv

Needs OPENAQ_API_KEY (.env) and a CSV of CPCB's saved snapshot:
    python3 check_aqi.py 1 snapshot.csv
"""
import json
import random
import sys
import time
from statistics import mean, median

import pandas as pd
import requests

from aqi import aqi, category, sub_index
from india_coverage import ROOT, ask, km
from record_live import load_env
from ring_coverage import STUDY

SEED = 20261216
# stations wanted outside Delhi (None: all) and in Delhi, the fewest for a verdict,
# and whether CO and O3 use the highest 8-hour mean
CHECKS = {
    1: {"outside": 16, "delhi": 4, "one_per_city": True, "at_least": 20, "eight_hour": True, "out": "aqi_check.csv"},
    2: {"outside": None, "delhi": 10, "one_per_city": False, "at_least": 25, "eight_hour": False, "out": "aqi_check_2.csv"},
}
SAME_CATEGORY, MAX_GAP = 0.9, 10
FULL_FEED = 3000
MIN_KM, MATCH_KM = 350, 1.0
FEED = {"PM2.5": "pm25", "PM10": "pm10", "NO2": "no2", "SO2": "so2", "CO": "co", "OZONE": "o3", "NH3": "nh3"}
CACHE = ROOT / "data" / "raw" / "aqi_check_hours"     # so a rerun doesn't ask OpenAQ again
DAY = pd.Timedelta(hours=24)
PAUSE = 2.0                      # seconds a request: the live site shares the limit of 60 a minute


def official(rows):
    """CPCB's AQI from its sub-indices: {pollutant: index} -> (aqi, worst) or (None, None)."""
    if len(rows) < 3 or not {"pm25", "pm10"} & rows.keys():
        return None, None
    worst = max(rows, key=rows.get)
    return rows[worst], worst


def to_unit(pollutant, value, unit):
    """prepare_openaq.py's unit rules; None if the value can't be used."""
    if value is None or value <= 0 or (pollutant in ("pm25", "pm10") and value > 999):
        return None
    if pollutant == "co" and unit == "µg/m³":
        return value / 1000
    if pollutant == "o3" and unit == "ppm":
        return None
    return value


def average(pollutant, hours, eight_hour=True):
    """{hour 0-23: value} -> the average CPCB's method asks for, or None."""
    if pollutant in ("co", "o3") and eight_hour:
        blocks = [[hours[h] for h in range(s, s + 8) if h in hours] for s in range(17)]
        means = [mean(b) for b in blocks if len(b) >= 6]
        return max(means) if means else None
    return mean(hours.values()) if len(hours) >= 16 else None


def verdict(same, gap, n, at_least):
    if n < at_least:
        return "not enough stations"
    return "PASS" if same >= SAME_CATEGORY * n and gap <= MAX_GAP else "FAIL"


def feed_end(feed):
    """The feed's own time stamp ('16-12-2026 23:00:00', IST) in UTC; it covers the 24 hours before."""
    stamps = feed.last_update.unique()
    if len(stamps) != 1:
        raise SystemExit(f"the feed has {len(stamps)} time stamps")
    return pd.to_datetime(stamps[0], format="%d-%m-%Y %H:%M:%S").tz_localize("Asia/Kolkata").tz_convert("UTC")


def draw(stations):
    """Random order: one station per city outside every ring, and Delhi's."""
    rng = random.Random(SEED)
    far = stations[[min(km(c, at) for c in STUDY.values()) > MIN_KM for at in zip(stations.lat, stations.lon)]]
    outside = []
    for _, group in far.sort_values("station").groupby("city"):
        names = list(group.station)
        rng.shuffle(names)
        outside.append(names)
    rng.shuffle(outside)
    outside = [names[i] for i in range(max(map(len, outside))) for names in outside if i < len(names)]
    delhi = sorted(stations[stations.state == "Delhi"].station)
    rng.shuffle(delhi)
    return outside, delhi


def sensor_hours(sensor_id, end, key):
    saved = CACHE / f"{end:%Y%m%d%H%M}" / f"{sensor_id}.json"
    if not saved.exists():
        time.sleep(PAUSE)
        try:
            got = ask(f"/sensors/{sensor_id}/hours", key,
                      {"datetime_from": (end - DAY).isoformat(), "datetime_to": end.isoformat(), "limit": 100})
        except requests.HTTPError as err:
            if err.response.status_code != 500:
                raise
            print(f"  OpenAQ can't serve sensor {sensor_id}", flush=True)
            got = []
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps(got))
    return json.loads(saved.read_text())


def readings(at, locations, end, key):
    """{pollutant: {hour: value}} from OpenAQ locations within MATCH_KM; None if there are none."""
    near = [l for l in locations if km(at, (l["coordinates"]["latitude"], l["coordinates"]["longitude"])) <= MATCH_KM
            and l["datetimeLast"] and l["datetimeLast"]["utc"] >= (end - DAY).strftime("%Y-%m-%d")]
    if not near:
        return None
    best = {}
    for sensor in (s for l in near for s in l["sensors"]):
        p, unit = sensor["parameter"]["name"], sensor["parameter"]["units"]
        if p not in FEED.values():
            continue
        got = sensor_hours(sensor["id"], end, key)
        hours = {}
        for r in got:
            h = int((pd.Timestamp(r["period"]["datetimeFrom"]["utc"]) - (end - DAY)).total_seconds() // 3600)
            v = to_unit(p, r["value"], unit)
            if 0 <= h < 24 and v is not None:
                hours[h] = v
        if len(hours) > len(best.get(p, {})):
            best[p] = hours
    return best


def main(number, path):
    check = CHECKS[number]
    load_env()
    import os
    key = os.environ["OPENAQ_API_KEY"]
    feed = pd.read_csv(path)
    if len(feed) < FULL_FEED:
        raise SystemExit(f"incomplete snapshot: {len(feed)} rows")
    end = feed_end(feed)
    if number == 2 and pd.Timestamp.now(tz="UTC") < end + pd.Timedelta(hours=12):
        raise SystemExit("too early: OpenAQ is still filling in these hours")
    feed["p"] = feed.pollutant_id.map(FEED)
    feed["v"] = pd.to_numeric(feed.avg_value, errors="coerce")
    stations = feed.drop_duplicates("station")[["state", "city", "station", "latitude", "longitude"]].rename(
        columns={"latitude": "lat", "longitude": "lon"})
    place = stations.set_index("station")
    locations = []
    for page in range(1, 10):
        got = ask("/locations", key, {"iso": "IN", "limit": 1000, "page": page})
        locations += [l for l in got if l["provider"]["name"] in ("CPCB", "caaqm")]
        if len(got) < 1000:
            break
    rows, skipped = [], []
    outside, delhi = draw(stations)
    if number == 2:
        used = set(pd.read_csv(ROOT / "results" / CHECKS[1]["out"]).station)
        delhi = [name for name in delhi if name not in used]
    for names, wanted in ((outside, check["outside"]), (delhi, check["delhi"])):
        done, cities = 0, set()
        for name in names:
            if done == wanted:
                break
            s = place.loc[name]
            if check["one_per_city"] and s.state != "Delhi" and s.city in cities:
                continue                        # one per city
            mine = feed[(feed.station == name) & feed.v.notna()]
            theirs = dict(zip(mine.p, mine.v)) if not mine.p.duplicated().any() else {}
            cpcb, cpcb_worst = official(theirs)
            if cpcb is None:
                skipped.append((name, "CPCB gave no AQI"))
                continue
            hours = readings((s.lat, s.lon), locations, end, key)
            if hours is None:
                skipped.append((name, "not in OpenAQ"))
                continue
            conc = {p: average(p, h, check["eight_hour"]) for p, h in hours.items()}
            flat = {p: average(p, h, eight_hour=False) for p, h in hours.items()}
            ours, worst = aqi(conc)
            if ours is None:
                skipped.append((name, "too little OpenAQ data"))
                continue
            row = {"station": name, "city": s.city, "cpcb_aqi": round(cpcb), "our_aqi": round(ours),
                   "cpcb_category": category(cpcb), "our_category": category(ours),
                   "cpcb_worst": cpcb_worst, "our_worst": worst, "our_aqi_24h_gases": round(aqi(flat)[0] or ours)}
            for p in FEED.values():
                row[f"cpcb_{p}"] = theirs.get(p)
                got = sub_index(p, conc.get(p)) if p != "nh3" else None
                row[f"our_{p}"] = None if got is None else round(got)
            rows.append(row)
            cities.add(s.city)
            done += 1
            print(f"  {len(rows)} {name}", flush=True)
    r = pd.DataFrame(rows)
    r["gap_pct"] = (100 * (r.our_aqi - r.cpcb_aqi) / r.cpcb_aqi).round(1)
    r.to_csv(ROOT / "results" / check["out"], index=False)
    same, gap = (r.cpcb_category == r.our_category).sum(), median(r.gap_pct.abs())
    print(f"stations {len(r)}; same category {same}; median gap {gap:.1f}%")
    print("VERDICT:", verdict(same, gap, len(r), check["at_least"]))
    for where, part in r.groupby(r.station.str.contains(", Delhi - ").map({True: "Delhi", False: "outside"})):
        print(f"  {where}: same category {(part.cpcb_category == part.our_category).sum()} of {len(part)}, "
              f"median gap {part.gap_pct.abs().median():.1f}%")
    print("same worst pollutant:", (r.cpcb_worst == r.our_worst).sum())
    for p in FEED.values():
        d = (r[f"our_{p}"].astype(float) - r[f"cpcb_{p}"]).dropna()
        print(f"  {p}: n {len(d)}, median difference {d.median():.0f} points, worst {d.abs().max():.0f}" if len(d) else f"  {p}: none")
    print("skipped:", skipped)


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
